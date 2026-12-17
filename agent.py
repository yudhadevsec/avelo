"""
Avelo.

Agent untuk laptop Windows milik tim sendiri. Dipakai lewat Tailscale.
Semua endpoint butuh token. Aksi yang mengubah laptop butuh session claim.

Jangan expose port agent ke internet publik.
Token tidak pernah dicetak dan tidak ditulis ke log.
"""
from __future__ import annotations

import base64
import getpass
import hashlib
import io
import ipaddress
import json
import logging
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

import avelo_core
import browser_cdp
import crypto_hardening
import audit_report
import dashboard
import detection
import i18n
import license_client
import live_state
import navigation
import performance
import ocr_windows
import playbooks
import rbac
import safety
import task_engine
import ui_automation
import update_checker
import verify as visual_verify

VERSION = "1.9.7"
BASE_DIR = Path(__file__).resolve().parent
IS_WINDOWS = platform.system() == "Windows"
STARTED_AT = time.time()

_INTEGRITY = None


def _integrity_state() -> dict:
    """Status integritas file inti, dicek sekali lalu di-cache."""
    global _INTEGRITY
    if _INTEGRITY is None:
        _INTEGRITY = crypto_hardening.integrity_status(BASE_DIR)
        if _INTEGRITY.get("modified"):
            log.warning("Integritas file inti berubah: %s",
                        ", ".join(_INTEGRITY.get("changed") or []))
    return _INTEGRITY


def _require_license_feature(feature):
    """Fitur Pro/Team butuh lisensi aktif. Free tetap jalan dasar.

    Build yang file intinya berubah tidak menjalankan fitur Pro,
    termasuk live state, sampai dipasang ulang resmi. Remote dasar
    pemilik dan Stop/Exit tetap jalan.
    """
    if _integrity_state().get("modified"):
        raise HTTPException(status_code=403, detail={
            "error": "integrity_modified", "feature": feature,
            "message": "File inti Avelo berubah dari paket resmi. "
                       "Pasang ulang Avelo untuk fitur Pro."})
    info = license_client.status()
    if feature not in info["features"]:
        raise HTTPException(status_code=402, detail={
            "error": "license_required", "feature": feature,
            "tier": info["tier"], "reason": info.get("reason") or ""})
    return info


def _security_mode_state() -> dict:
    """Mode Keamanan efektif. Turun tier mereset Bebas."""
    info = license_client.status()
    state = avelo_core.effective_security_mode(info.get("tier"))
    if state["mode"] == "free" and _integrity_state().get("modified"):
        # Build termodifikasi tidak boleh Bebas tanpa filter.
        state = dict(state, mode="balanced",
                     integrity_blocked=True)
    if state["reset_to_balanced"]:
        audit("security_mode.reset", "Owner", "", "local",
              "mode=balanced reason=tier_free")
    state["plan"] = info.get("plan")
    return state


def _scan_untrusted(text, source="screen") -> dict:
    """Scan konten layar mengikuti mode Keamanan pemilik."""
    return safety.scan_untrusted(
        text, source=source, mode=_security_mode_state()["mode"])


def hidden_subprocess_kwargs(is_windows: bool | None = None) -> dict:
    """Kwargs agar helper Windows tidak memunculkan jendela console.

    Di luar Windows hasilnya kosong. Pipes stdin/stdout/stderr tetap diatur
    pemanggil seperti biasa.
    """
    if is_windows is None:
        is_windows = IS_WINDOWS
    if not is_windows:
        return {}
    kwargs = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    startupinfo_type = getattr(subprocess, "STARTUPINFO", None)
    if startupinfo_type is not None:
        startupinfo = startupinfo_type()
        startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0x00000001)
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        kwargs["startupinfo"] = startupinfo
    return kwargs


CONFIG_FILE = Path(os.environ.get("AGENT_REMOTE_CONFIG", BASE_DIR / "config.json"))
TOKEN_FILE = Path(os.environ.get("AGENT_REMOTE_TOKEN_FILE", BASE_DIR / "token.txt"))
LOG_FILE = Path(os.environ.get("AGENT_REMOTE_LOG_FILE", BASE_DIR / "agent.log"))
AUDIT_FILE = Path(os.environ.get("AGENT_REMOTE_AUDIT_FILE", BASE_DIR / "audit.jsonl"))
SESSION_FILE = Path(os.environ.get("AGENT_REMOTE_SESSION_FILE", BASE_DIR / "sessions.jsonl"))
STATE_FILE = Path(os.environ.get("AGENT_REMOTE_STATE_FILE", BASE_DIR / "state.json"))
PID_FILE = Path(os.environ.get("AGENT_REMOTE_PID_FILE", BASE_DIR / "agent.pid"))
PAIRING_FILE = Path(os.environ.get("AGENT_REMOTE_PAIRING_FILE", BASE_DIR / "pairing.json"))
CLIENTS_FILE = Path(os.environ.get("AGENT_REMOTE_CLIENTS_FILE", BASE_DIR / "clients.json"))
TASKS_FILE = Path(os.environ.get("AGENT_REMOTE_TASKS_FILE", BASE_DIR / "tasks.json"))
DEVICE_RULES_FILE = Path(os.environ.get("AGENT_REMOTE_DEVICE_RULES_FILE", BASE_DIR / "device-rules.json"))
PERMISSIONS_FILE = Path(os.environ.get("AGENT_REMOTE_PERMISSIONS_FILE", BASE_DIR / "permissions.json"))
PERMISSION_STORE = rbac.PermissionStore(PERMISSIONS_FILE)
EMERGENCY_FILE = Path(os.environ.get(
    "AGENT_REMOTE_EMERGENCY_FILE", BASE_DIR / "emergency-stop.json"))
EMERGENCY_STOP = safety.EmergencyStop(EMERGENCY_FILE)
JOB_STORE = safety.JobStore()
_LAST_MARKS = []

DEFAULT_CONFIG = {
    "owner_label": "",
    "host": "auto",
    "port": 8765,
    "allowed_ips": [],
    "allowed_roots": [],
    "allowed_apps": [],
    "allowed_commands": [],
    "allowed_domains": [],
    "allowed_tools": [],
    "cdp_opt_in": False,
    "dev_mode": False,
    "idle_timeout_seconds": 600,
    "cors_origins": ["http://127.0.0.1:8765", "http://localhost:8765"],
}


def _split_env(name: str) -> list[str]:
    raw = os.environ.get(name, "")
    return [item.strip() for item in re.split(r"[;,]", raw) if item.strip()]


def load_config(path: Path = CONFIG_FILE) -> dict:
    config = dict(DEFAULT_CONFIG)
    if path.exists():
        try:
            # utf-8-sig: config hasil PowerShell ber-BOM tetap terbaca.
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                # Kunci asing pemilik dipertahankan, bukan dibuang.
                config.update(data)
        except (OSError, ValueError):
            pass
    if os.environ.get("AGENT_REMOTE_HOST"):
        config["host"] = os.environ.get("AGENT_REMOTE_HOST")
    if os.environ.get("AGENT_REMOTE_PORT"):
        try:
            config["port"] = int(os.environ.get("AGENT_REMOTE_PORT"))
        except ValueError:
            pass
    if os.environ.get("AGENT_REMOTE_OWNER_LABEL"):
        config["owner_label"] = os.environ["AGENT_REMOTE_OWNER_LABEL"]
    allowed_ips = _split_env("AGENT_REMOTE_ALLOWED_IPS")
    if allowed_ips:
        config["allowed_ips"] = allowed_ips
    allowed_roots = _split_env("AGENT_REMOTE_ALLOWED_ROOTS")
    if allowed_roots:
        config["allowed_roots"] = allowed_roots
    if os.environ.get("AVELO_DEV_MODE") == "1":
        config["dev_mode"] = True
    if os.environ.get("AVELO_CDP_OPT_IN") == "1":
        config["cdp_opt_in"] = True
    return config


def ensure_config_file(path: Path = CONFIG_FILE) -> dict:
    config = load_config(path)
    if not path.exists():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
            _restrict_file(path)
        except OSError:
            pass
    return config


def _restrict_file(path: Path) -> None:
    if not IS_WINDOWS:
        try:
            path.chmod(0o600)
        except OSError:
            pass


CONFIG = ensure_config_file()
PORT = int(CONFIG.get("port") or 8765)
SESSION_IDLE_SECONDS = int(CONFIG.get("idle_timeout_seconds") or 600)
SESSION_HEARTBEAT_SECONDS = 300
SESSION_RETRY_SECONDS = 60
SESSION_HISTORY_MAX = 20
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_OUTPUT_CHARS = 20000

for _path in (LOG_FILE, AUDIT_FILE, SESSION_FILE, STATE_FILE, PID_FILE):
    try:
        _path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8")],
)
log = logging.getLogger("avelo")


def _default_roots() -> list[Path]:
    home = Path.home()
    roots = [home / "Documents", home / "Downloads", home / "Desktop"]
    return [root for root in roots if root.exists()] or [home]


def _load_roots() -> list[Path]:
    raw = CONFIG.get("allowed_roots") or []
    if raw:
        return [Path(str(item)).expanduser() for item in raw]
    return _default_roots()


ALLOWED_ROOTS = _load_roots()
CORS_ORIGINS = [str(item) for item in (CONFIG.get("cors_origins") or []) if str(item).strip()]


def is_admin() -> bool:
    if IS_WINDOWS:
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False


def _is_tailscale_ip(value: str) -> bool:
    try:
        return ipaddress.ip_address(value) in ipaddress.ip_network("100.64.0.0/10")
    except ValueError:
        return False


def detect_tailscale_ip() -> str:
    env_ip = os.environ.get("AGENT_REMOTE_TAILSCALE_IP", "").strip()
    if _is_tailscale_ip(env_ip):
        return env_ip
    for command in (["tailscale", "ip", "-4"], ["tailscale.exe", "ip", "-4"]):
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=2, **hidden_subprocess_kwargs())
            for line in result.stdout.splitlines():
                candidate = line.strip()
                if _is_tailscale_ip(candidate):
                    return candidate
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            candidate = item[4][0]
            if _is_tailscale_ip(candidate):
                return candidate
    except OSError:
        pass
    return ""


def choose_bind_host(configured: str, tailscale_ip: str, allow_any: bool = False) -> tuple[str, str]:
    host = (configured or "auto").strip()
    if host.lower() == "auto":
        if tailscale_ip:
            return tailscale_ip, "tailscale"
        return "127.0.0.1", "localhost-fallback"
    if host == "0.0.0.0" and not allow_any:
        return "127.0.0.1", "any-bind-refused"
    return host, "configured"


TAILSCALE_IP = detect_tailscale_ip()
HOST, BIND_MODE = choose_bind_host(
    str(CONFIG.get("host") or "auto"),
    TAILSCALE_IP,
    allow_any=os.environ.get("AGENT_REMOTE_ALLOW_ANY_BIND") == "1",
)


def load_or_create_token() -> str:
    env_token = os.environ.get("AGENT_REMOTE_TOKEN")
    if env_token:
        return env_token.strip()
    if TOKEN_FILE.exists():
        try:
            # File lama teks asli dimigrasi ke DPAPI di Windows.
            token = crypto_hardening.read_secret_text(
                TOKEN_FILE, restrict=_restrict_file).strip()
        except Exception as exc:
            log.warning("Token master tidak bisa dibuka: %s", exc)
            token = ""
        if token:
            return token
    token = secrets.token_urlsafe(32)
    try:
        result = crypto_hardening.write_secret_text(
            TOKEN_FILE, token, restrict=_restrict_file)
        if not result["encrypted"]:
            log.warning("DPAPI tidak tersedia, token master fallback "
                        "file terbatasi izin di %s.", TOKEN_FILE)
        log.warning("Token baru dibuat di %s. Jangan kirim token lewat chat.", TOKEN_FILE)
    except OSError as exc:
        log.warning("Token tidak bisa disimpan ke %s (%s). Token hanya untuk proses ini.", TOKEN_FILE, exc)
    return token


AGENT_TOKEN = load_or_create_token()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _redact(text: str) -> str:
    text = re.sub(r"(?i)(bearer\s+)[^\s]+", r"\1[redacted]", text)
    text = re.sub(r"(?i)((?:token|password|passwd|secret|api[_-]?key)\s*[:=]\s*)[^\s,;]+", r"\1[redacted]", text)
    return text[:500]


_AUDIT_WRITER = None
_AUDIT_WRITER_LOCK = threading.Lock()


def _write_audit_entry(entry: dict) -> None:
    with AUDIT_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    avelo_core.append_log(
        BASE_DIR / "avelo.log",
        "WARN" if entry.get("result") not in ("ok", "passed")
        else "INFO",
        entry.get("action") or "", entry.get("agent") or "",
        entry.get("result") or "ok", entry.get("detail") or "")


def _audit_writer():
    global _AUDIT_WRITER
    with _AUDIT_WRITER_LOCK:
        if _AUDIT_WRITER is None:
            _AUDIT_WRITER = performance.AsyncAuditWriter(
                AUDIT_FILE,
                on_error=lambda exc: log.warning(
                    "Audit log tidak bisa ditulis: %s", exc),
                writer=_write_audit_entry)
        return _AUDIT_WRITER


def flush_audit(timeout: float = 10.0) -> bool:
    """Flush audit async. Wajib sebelum baca audit dan shutdown."""
    if _AUDIT_WRITER is None:
        return True
    return _AUDIT_WRITER.flush(timeout=timeout)


def audit(action: str, agent: str, task: str, source: str, detail: str = "", result: str = "ok") -> None:
    entry = {
        "time": _now_iso(),
        "action": action,
        "agent": agent,
        "task": task,
        "source": source,
        "detail": _redact(detail),
        "result": result,
    }
    try:
        if performance.flag("AVELO_ASYNC_AUDIT", True):
            _audit_writer().write(entry)
        else:
            _write_audit_entry(entry)
    except OSError as exc:
        log.warning("Audit log tidak bisa ditulis: %s", exc)
    # Popup status dinamis: keterangan mengikuti aksi terakhir
    # agent yang sedang bekerja, real-time. Aksi sesudah release
    # tidak memunculkan popup lagi (dijaga di update_activity).
    _activity = avelo_core.activity_for_action(action)
    if _activity:
        try:
            avelo_core.TRACKER.update_activity(agent, _activity)
        except Exception:
            pass


class AuthRateLimiter:
    def __init__(self, limit: int = 10, window_seconds: int = 300):
        self.limit = limit
        self.window_seconds = window_seconds
        self.failures: dict[str, deque[float]] = defaultdict(deque)
        self.lock = threading.Lock()

    def is_limited(self, key: str, now: Optional[float] = None) -> bool:
        now = time.time() if now is None else now
        with self.lock:
            queue = self.failures[key]
            while queue and queue[0] <= now - self.window_seconds:
                queue.popleft()
            return len(queue) >= self.limit

    def record_failure(self, key: str, now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        with self.lock:
            queue = self.failures[key]
            while queue and queue[0] <= now - self.window_seconds:
                queue.popleft()
            queue.append(now)

    def clear(self, key: str) -> None:
        with self.lock:
            self.failures.pop(key, None)


AUTH_LIMITER = AuthRateLimiter()


def _client_ip(request: Optional[Request]) -> str:
    if request is not None and request.client:
        return request.client.host
    return "unknown"


def _ip_allowed(client_ip: str) -> bool:
    allowed = [str(item).strip() for item in (CONFIG.get("allowed_ips") or []) if str(item).strip()]
    if not allowed:
        return True
    if client_ip in {"127.0.0.1", "::1", "localhost", "testclient"}:
        return True
    try:
        address = ipaddress.ip_address(client_ip)
    except ValueError:
        return client_ip in allowed
    for item in allowed:
        try:
            if "/" in item:
                if address in ipaddress.ip_network(item, strict=False):
                    return True
            elif address == ipaddress.ip_address(item):
                return True
        except ValueError:
            if client_ip == item:
                return True
    return False


def _read_json_file(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json_file(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    _restrict_file(tmp)
    tmp.replace(path)
    _restrict_file(path)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


_CLIENTS_CACHE = {"signature": None, "clients": []}
_CLIENTS_CACHE_LOCK = threading.Lock()


def _clients_cached() -> list:
    """Cache parse clients.json saja, bukan keputusan izin.

    Signature mtime dan ukuran file. Disabled, expiry, role,
    scope, HMAC, nonce, RBAC, dan Jenis Izin tetap dicek tiap
    request dari record hasil parse ini.
    """
    try:
        stat = CLIENTS_FILE.stat()
        signature = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        signature = None
    with _CLIENTS_CACHE_LOCK:
        if signature is not None and \
                _CLIENTS_CACHE["signature"] == signature:
            return list(_CLIENTS_CACHE["clients"])
    clients = _read_json_file(CLIENTS_FILE).get("clients") or []
    clients = [dict(item) for item in clients
               if isinstance(item, dict)]
    with _CLIENTS_CACHE_LOCK:
        _CLIENTS_CACHE["signature"] = signature
        _CLIENTS_CACHE["clients"] = clients
    return list(clients)


def _client_record(supplied: str):
    # Hash lama dan hash domain-separated record baru sama-sama
    # diterima untuk Bearer loopback pemilik. Signing memakai kunci
    # turunan token, bukan hash ini.
    digests = (_token_hash(supplied), hashlib.sha256(
        b"avelo-token-hash-v1\0" + supplied.encode()).hexdigest())
    clients = _clients_cached()
    for client in clients:
        if isinstance(client, dict) and any(
                secrets.compare_digest(
                    str(client.get("token_hash") or ""), digest)
                for digest in digests):
            if client.get("disabled") or client.get("emergency_stopped"):
                return None
            expires = client.get("token_expires_at")
            if expires and time.time() > float(expires):
                return None
            return client
    return None


def _client_token_ok(supplied: str) -> bool:
    return _client_record(supplied) is not None


def _record_from_client(client: dict) -> dict:
    try:
        scopes = task_engine.normalize_scopes(client.get("scopes"))
    except ValueError:
        scopes = ["read"]
    try:
        role = rbac.normalize_role(client.get("role"))
    except ValueError:
        role = "viewer"
    # Scope lama tidak boleh melewati batas role.
    scopes = [item for item in scopes
              if item in rbac.ROLE_MAX_SCOPES[role]]
    return {"name": client.get("name") or "client", "kind": "client",
            "id": client.get("id") or "", "role": role, "scopes": scopes,
            "provider": client.get("provider") or "",
            "model": client.get("model") or "",
            "session_type": client.get("session_type") or "permanent"}


def _auth_record(supplied: Optional[str]):
    if supplied and secrets.compare_digest(supplied, AGENT_TOKEN):
        return {"name": "Owner", "kind": "master", "role": "owner",
                "scopes": sorted(task_engine.SCOPES)}
    if supplied:
        client = _client_record(supplied)
        if client:
            return _record_from_client(client)
    return None


_NONCE_CACHE = crypto_hardening.NonceCache()
LOOPBACK_IPS = ("127.0.0.1", "::1", "localhost", "testclient")


def _signed_record(key_id_value: str):
    """Record dan kunci HMAC untuk key id, atau (None, None).

    Record baru menyimpan kunci signing terenkripsi DPAPI. Record
    lama sebelum 1.9.6 hanya punya token_hash yang sama dengan kunci
    turunan token, jadi client lama tetap bisa signed tanpa pairing
    ulang. Kebocoran clients.json lama berarti kunci signing ikut
    bocor, pairing ulang menutupnya.
    """
    if not key_id_value:
        return None, None
    if secrets.compare_digest(
            key_id_value, crypto_hardening.key_id(AGENT_TOKEN)):
        return ({"name": "Owner", "kind": "master", "role": "owner",
                 "scopes": sorted(task_engine.SCOPES)},
                crypto_hardening.signing_key(AGENT_TOKEN))
    clients = _clients_cached()
    for client in clients:
        if not isinstance(client, dict):
            continue
        stored_id = str(client.get("key_id") or "")
        legacy_id = str(client.get("token_hash") or "")[:16]
        if not (secrets.compare_digest(stored_id, key_id_value)
                or (not stored_id and secrets.compare_digest(
                    legacy_id, key_id_value))):
            continue
        if client.get("disabled") or client.get("emergency_stopped"):
            return None, None
        expires = client.get("token_expires_at")
        if expires and time.time() > float(expires):
            return None, None
        envelope = client.get("signing_key_enc") or ""
        if envelope:
            try:
                key = crypto_hardening.decrypt_envelope(envelope)
            except Exception:
                return None, None
            return _record_from_client(client), key
        plain = client.get("signing_key_fallback") or ""
        if plain:
            try:
                return (_record_from_client(client),
                        base64.b64decode(plain))
            except ValueError:
                return None, None
        try:
            key = bytes.fromhex(str(client.get("token_hash") or ""))
        except ValueError:
            return None, None
        return _record_from_client(client), key
    return None, None


def _auth_reject(client_ip: str, reason: str):
    AUTH_LIMITER.record_failure(client_ip)
    audit("auth.rejected", "unknown", "", client_ip,
          "reason=%s" % reason, result="error")
    raise HTTPException(
        status_code=401,
        detail="Unauthorized: signed request required (%s)" % reason)


def _check_token(supplied: Optional[str], client_ip: str) -> None:
    """Bearer hanya loopback pemilik. Tailnet wajib signed."""
    if AUTH_LIMITER.is_limited(client_ip):
        raise HTTPException(status_code=429, detail="Terlalu banyak percobaan token gagal. Coba lagi nanti.")
    if not _ip_allowed(client_ip):
        AUTH_LIMITER.record_failure(client_ip)
        log.warning("Request ditolak allowlist dari %s", client_ip)
        raise HTTPException(status_code=403, detail="IP tidak ada di allowlist agent.")
    if client_ip not in LOOPBACK_IPS:
        _auth_reject(client_ip, "bearer_not_accepted")
    record = _auth_record(supplied)
    if not record:
        _auth_reject(client_ip, "bad_token")
    AUTH_LIMITER.clear(client_ip)
    return record


def _verify_signed(method: str, path: str, headers, body: bytes,
                   client_ip: str):
    """Verifikasi HMAC, jendela waktu, dan nonce anti-replay."""
    if AUTH_LIMITER.is_limited(client_ip):
        raise HTTPException(status_code=429, detail="Terlalu banyak percobaan token gagal. Coba lagi nanti.")
    if not _ip_allowed(client_ip):
        AUTH_LIMITER.record_failure(client_ip)
        raise HTTPException(status_code=403, detail="IP tidak ada di allowlist agent.")
    key_id_value = (headers.get(crypto_hardening.HEADER_KEY_ID)
                    or "").strip()
    record, key = _signed_record(key_id_value)
    if not record or not key:
        _auth_reject(client_ip, "unknown_key")
    reason = crypto_hardening.verify_signature(
        key, method, path,
        headers.get(crypto_hardening.HEADER_TIMESTAMP),
        (headers.get(crypto_hardening.HEADER_NONCE) or "").strip(),
        headers.get(crypto_hardening.HEADER_SIGNATURE) or "",
        body or b"")
    if reason:
        _auth_reject(client_ip, reason)
    nonce = (headers.get(crypto_hardening.HEADER_NONCE) or "").strip()
    if not _NONCE_CACHE.check_and_add(key_id_value, nonce):
        _auth_reject(client_ip, "nonce_replay")
    AUTH_LIMITER.clear(client_ip)
    record = dict(record, auth_method="signed")
    return record


async def require_auth(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    token: Optional[str] = None,
) -> bool:
    client_ip = _client_ip(request)
    if request.headers.get(crypto_hardening.HEADER_SIGNATURE):
        path = request.url.path
        if request.url.query:
            path += "?" + request.url.query
        return _verify_signed(request.method, path, request.headers,
                              await request.body(), client_ip)
    supplied = None
    if authorization and authorization.startswith("Bearer "):
        supplied = authorization[7:].strip()
    elif token:
        supplied = token.strip()
    return _check_token(supplied, client_ip)


def require_scope(scope: str):
    def dependency(auth: dict = Depends(require_auth)):
        if not task_engine.has_scope(auth.get("scopes"), scope):
            raise HTTPException(status_code=403, detail="Token tidak punya scope %s." % scope)
        return auth
    return dependency


def require_capability(capability: str):
    def dependency(auth: dict = Depends(require_auth)):
        if not rbac.role_can(auth.get("role"), capability):
            raise HTTPException(
                status_code=403,
                detail="Role %s tidak boleh %s." % (auth.get("role"), capability))
        return auth
    return dependency


def require_capability_scope(capability: str, scope: str):
    def dependency(auth: dict = Depends(require_auth)):
        if not rbac.role_can(auth.get("role"), capability):
            raise HTTPException(
                status_code=403,
                detail="Role %s tidak boleh %s." % (auth.get("role"), capability))
        if not task_engine.has_scope(auth.get("scopes"), scope):
            raise HTTPException(status_code=403,
                                detail="Token tidak punya scope %s." % scope)
        return auth
    return dependency


def _is_owner_or_admin(auth: dict) -> bool:
    return (auth.get("role") == "owner"
            or task_engine.has_scope(auth.get("scopes"), "admin"))


def require_owner_or_admin(auth: dict = Depends(require_auth)):
    if not _is_owner_or_admin(auth):
        raise HTTPException(status_code=403,
                            detail="Hanya owner atau token admin yang boleh.")
    return auth


def _loopback_master(request: Request, authorization) -> bool:
    supplied = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else None
    return (_client_ip(request) in ("127.0.0.1", "::1", "localhost", "testclient")
            and bool(supplied) and secrets.compare_digest(supplied, AGENT_TOKEN))


def enforce_permission(action, auth: dict, agent_name: str, task_label: str,
                       source: str) -> None:
    """Pagar mode izin untuk aksi kontrol langsung.

    Owner dengan token master bebas. Client operator mengikuti mode:
    strict dan balanced meminta approval untuk aksi kuning, free bebas,
    merah diblokir kecuali strict yang meminta approval pemilik.
    Approval dibuat sebagai approval mandiri dan diputuskan di menu CMD.
    """
    if not auth or auth.get("role") == "owner":
        return
    policy = task_engine.classify_action(action)
    kind = rbac.action_type(action)
    verdict = PERMISSION_STORE.evaluate(policy["level"], auth.get("role"), kind)
    if verdict["decision"] == "allow":
        if (verdict.get("grant") or {}).get("scope") == "once":
            PERMISSION_STORE.consume_once(auth.get("role"), kind)
        if verdict.get("grant") or verdict["mode"] == "free":
            audit("permission.allow", agent_name, task_label, source,
                  "mode=%s role=%s action_type=%s level=%s" % (
                      verdict["mode"], auth.get("role"), kind, policy["level"]))
        return
    if verdict["decision"] == "blocked":
        audit("permission.blocked", agent_name, task_label, source,
              "mode=%s role=%s action_type=%s level=%s" % (
                  verdict["mode"], auth.get("role"), kind, policy["level"]),
              result="blocked")
        raise HTTPException(status_code=403, detail={
            "ok": False, "error": "permission_blocked",
            "message": verdict["reason"], "mode": verdict["mode"],
            "role": auth.get("role"), "action_type": kind,
            "level": policy["level"]})
    approval = TASK_STORE.request_approval(
        "", action, requested_by=agent_name, role=auth.get("role"))
    audit("permission.approval_required", agent_name, task_label, source,
          "mode=%s role=%s action_type=%s approval=%s" % (
              verdict["mode"], auth.get("role"), kind, approval.get("id")),
          result="waiting_approval")
    raise HTTPException(status_code=403, detail={
        "ok": False, "error": "approval_required",
        "message": "Aksi perlu persetujuan pemilik di menu CMD Avelo.",
        "approval_id": approval.get("id"), "mode": verdict["mode"],
        "role": auth.get("role"), "action_type": kind,
        "level": policy["level"]})


def _enforce_session(action, session: dict) -> None:
    if EMERGENCY_STOP.active:
        raise HTTPException(status_code=423, detail={
            "ok": False, "error": "emergency_stop",
            "message": "Emergency stop aktif. Pemilik membersihkannya "
                       "dari menu Avelo di laptop ini.",
            "hotkey": safety.HOTKEY_LABEL})
    enforce_permission(action, session.get("auth") or {}, session["agent"],
                       session["task"], session["source"])


def _enforce_allowlist(kind, value):
    verdict = safety.check_allowlist(CONFIG, kind, value)
    if not verdict["allowed"]:
        raise HTTPException(status_code=403, detail={
            "ok": False, "error": "allowlist_blocked",
            "kind": kind, "message": verdict["reason"]})
    return verdict


# Session lock: satu agent dalam satu waktu.
_session_lock = threading.Lock()
_session_active = None
_session_history = []


def _log_session(event, agent, task, how=None, source=None):
    entry = {"time": _now_iso(), "event": event, "agent": agent, "task": task}
    if how:
        entry["how"] = how
    if source:
        entry["source"] = source
    try:
        with SESSION_FILE.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as exc:
        log.warning("Session log tidak bisa ditulis: %s", exc)


def _session_view(session):
    if not session:
        return {
            "active": False,
            "agent": None,
            "task": None,
            "started_at": None,
            "last_active_at": None,
            "idle_seconds": None,
        }
    return {
        "active": True,
        "agent": session["agent"],
        "provider": session.get("provider") or "",
        "model": session.get("model") or "",
        "status": session.get("status") or "working",
        "task": session["task"],
        "started_at": session["started_at"],
        "last_active_at": session["last_active_at"],
        "idle_seconds": round(time.time() - session["last_active_ts"], 1),
    }


def _expire_session_locked():
    global _session_active
    if _session_active and (time.time() - _session_active["last_active_ts"]) > SESSION_IDLE_SECONDS:
        old = _session_active
        _session_active = None
        _session_history.append(
            {
                "agent": old["agent"],
                "task": old["task"],
                "started_at": old["started_at"],
                "ended_at": _now_iso(),
                "how": "idle",
            }
        )
        del _session_history[:-SESSION_HISTORY_MAX]
        _log_session("idle timeout", old["agent"], old["task"], how="idle")
        return old
    return None


def _track_current(activity):
    """Keterangan popup dari endpoint baca tanpa audit."""
    try:
        with _session_lock:
            holder = _session_active
        if holder:
            avelo_core.TRACKER.update_activity(holder["agent"], activity)
    except Exception:
        pass


def _identity(x_agent_name, x_agent_task):
    return (x_agent_name or "").strip() or "unknown", (x_agent_task or "").strip()


def _busy_response(holder):
    return JSONResponse(
        status_code=409,
        content={
            "ok": False,
            "error": "busy",
            "holder": holder["agent"],
            "task": holder["task"],
            "started_at": holder["started_at"],
            "message": "Agent %s sedang remote sejak %s untuk tugas %s. Tunggu sampai sesi selesai. "
            "Coba lagi paling cepat %d detik kemudian."
            % (holder["agent"], holder["started_at"], holder["task"], SESSION_RETRY_SECONDS),
        },
    )


def require_session(
    request: Request,
    x_agent_name: Optional[str] = Header(default=None),
    x_agent_task: Optional[str] = Header(default=None),
    auth: dict = Depends(require_auth),
):
    name, task = _identity(x_agent_name, x_agent_task)
    with _session_lock:
        _expire_session_locked()
        if _session_active is None:
            raise HTTPException(
                status_code=409,
                detail="No active session. Claim a session first with POST /session/claim.",
            )
        holder = _session_active
        if name != "unknown" and name != holder["agent"]:
            raise HTTPException(
                status_code=409,
                detail="Agent %s sedang remote sejak %s untuk tugas %s. Tunggu sampai sesi selesai."
                % (holder["agent"], holder["started_at"], holder["task"]),
            )
        if name == "unknown":
            log.warning("Request tanpa identity headers, sesi dipegang %s", holder["agent"])
        holder["last_active_at"] = _now_iso()
        holder["last_active_ts"] = time.time()
        return {
            "agent": name,
            "holder": holder["agent"],
            "task": task or holder["task"],
            "source": _client_ip(request),
            "auth": auth,
        }


def require_session_scope(scope: str):
    def dependency(session: dict = Depends(require_session)):
        auth = session.get("auth") or {}
        if not rbac.role_can(auth.get("role"), scope):
            raise HTTPException(
                status_code=403,
                detail="Role %s tidak boleh %s." % (auth.get("role"), scope))
        if not task_engine.has_scope(auth.get("scopes"), scope):
            raise HTTPException(status_code=403, detail="Token tidak punya scope %s." % scope)
        return session
    return dependency



def require_session_or_owner(scope: str):
    """Sesi agent, atau pemilik lokal loopback dengan token master.

    CLI pemilik di laptop ini tidak perlu claim sesi dan tidak
    merebut sesi agent yang sedang jalan.
    """
    def dependency(
            request: Request,
            x_agent_name: Optional[str] = Header(default=None),
            x_agent_task: Optional[str] = Header(default=None),
            authorization: Optional[str] = Header(default=None),
            auth: dict = Depends(require_auth)):
        if _loopback_master(request, authorization):
            return {"agent": "Owner", "holder": "Owner",
                    "task": x_agent_task or "CLI lokal",
                    "source": _client_ip(request),
                    "auth": {"role": "owner", "scopes": ["admin"]}}
        session = require_session(request, x_agent_name,
                                  x_agent_task, auth)
        if not rbac.role_can(auth.get("role"), scope):
            raise HTTPException(
                status_code=403,
                detail="Role %s tidak boleh %s."
                       % (auth.get("role"), scope))
        if not task_engine.has_scope(auth.get("scopes"), scope):
            raise HTTPException(
                status_code=403,
                detail="Token tidak punya scope %s." % scope)
        return session
    return dependency

# Windows helpers.
_mss = None
_win32 = None


def _lazy_mss():
    global _mss
    if _mss is None:
        if not IS_WINDOWS:
            raise RuntimeError("Screenshot requires Windows 11 (mss). This host is %s." % platform.system())
        import mss  # type: ignore

        _mss = mss
    return _mss


def _lazy_win32():
    global _win32
    if _win32 is None:
        if not IS_WINDOWS:
            raise RuntimeError("Mouse/keyboard control requires Windows 11. This host is %s." % platform.system())
        import ctypes

        _win32 = ctypes.windll.user32
    return _win32


MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_KEYUP = 0x0002
VK = {
    "enter": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "insert": 0x2D,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
    "ctrl": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
}


def capture_jpeg(quality: int = 70) -> bytes:
    mss_mod = _lazy_mss()
    from PIL import Image

    with mss_mod.mss() as sct:
        shot = sct.grab(sct.monitors[1])
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=max(10, min(95, quality)))
        return buffer.getvalue()


def frame_hash(frame: bytes) -> str:
    return hashlib.sha256(frame).hexdigest()


def frame_changed(previous_hash: str, frame: bytes) -> tuple[bool, str]:
    current = frame_hash(frame)
    return current != previous_hash, current


def screen_size() -> dict:
    try:
        mss_mod = _lazy_mss()
        with mss_mod.mss() as sct:
            monitor = sct.monitors[1]
            return {"width": int(monitor["width"]), "height": int(monitor["height"])}
    except Exception:
        return {"width": 0, "height": 0}


def validate_region(x, y, width, height, screen: dict) -> dict:
    """Validasi wilayah screenshot dan potong ke batas layar.

    Semua parameter wajib ada bila salah satu diisi. Wilayah yang
    setelah dipotong menjadi kosong ditolak dengan ValueError.
    """
    values = {"x": x, "y": y, "width": width, "height": height}
    if any(value is None for value in values.values()):
        raise ValueError("region butuh x, y, width, dan height lengkap")
    try:
        x, y, width, height = (int(x), int(y), int(width), int(height))
    except (TypeError, ValueError):
        raise ValueError("region harus angka bulat")
    if width <= 0 or height <= 0:
        raise ValueError("region width dan height harus lebih dari 0")
    screen_w = int(screen.get("width") or 0)
    screen_h = int(screen.get("height") or 0)
    if screen_w <= 0 or screen_h <= 0:
        raise ValueError("ukuran layar tidak diketahui")
    left = max(0, x)
    top = max(0, y)
    right = min(screen_w, x + width)
    bottom = min(screen_h, y + height)
    if right <= left or bottom <= top:
        raise ValueError("region di luar layar")
    return {"x": left, "y": top, "width": right - left, "height": bottom - top,
            "screen_width": screen_w, "screen_height": screen_h}


def capture_jpeg_region(quality: int = 70, region: Optional[dict] = None) -> tuple[bytes, dict]:
    """Ambil screenshot layar penuh atau satu wilayah.

    Mengembalikan (jpeg, meta). Meta berisi wilayah nyata yang diambil
    dan ukuran layar penuh, untuk mengubah koordinat gambar wilayah
    balik ke koordinat layar.
    """
    mss_mod = _lazy_mss()
    from PIL import Image

    with mss_mod.mss() as sct:
        monitor = sct.monitors[1]
        screen = {"width": int(monitor["width"]), "height": int(monitor["height"])}
        if region is None:
            meta = {"x": 0, "y": 0, "width": screen["width"], "height": screen["height"],
                    "screen_width": screen["width"], "screen_height": screen["height"]}
            shot = sct.grab(monitor)
        else:
            meta = validate_region(region.get("x"), region.get("y"),
                                   region.get("width"), region.get("height"), screen)
            shot = sct.grab({"left": int(monitor["left"]) + meta["x"],
                             "top": int(monitor["top"]) + meta["y"],
                             "width": meta["width"], "height": meta["height"]})
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=max(10, min(95, quality)))
        return buffer.getvalue(), meta


def capture_image_region(region: Optional[dict] = None):
    """Ambil gambar wilayah layar sebagai PIL Image dan meta."""
    mss_mod = _lazy_mss()
    from PIL import Image

    with mss_mod.mss() as sct:
        monitor = sct.monitors[1]
        screen = {"width": int(monitor["width"]), "height": int(monitor["height"])}
        if region is None:
            meta = {"x": 0, "y": 0, "width": screen["width"],
                    "height": screen["height"],
                    "screen_width": screen["width"],
                    "screen_height": screen["height"]}
            shot = sct.grab(monitor)
        else:
            meta = validate_region(region.get("x"), region.get("y"),
                                   region.get("width"), region.get("height"), screen)
            shot = sct.grab({"left": int(monitor["left"]) + meta["x"],
                             "top": int(monitor["top"]) + meta["y"],
                             "width": meta["width"], "height": meta["height"]})
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        return image, meta


def capture_png_region(region: Optional[dict] = None) -> tuple[bytes, dict, float]:
    """Ambil PNG wilayah untuk OCR. Wilayah kecil diperbesar 2x.

    Mengembalikan png, meta wilayah layar, dan scale gambar.
    Koordinat OCR dibagi scale lalu digeser offset meta.
    """
    image, meta = capture_image_region(region)
    scale = 1.0
    if image.width < 1200 and image.width * 2 <= 2600:
        image = image.resize((image.width * 2, image.height * 2))
        scale = 2.0
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue(), meta, scale


def region_hash(region: Optional[dict] = None, quality: int = 45,
                capture=None) -> dict:
    """Hash satu wilayah layar untuk deteksi perubahan."""
    capture = capture or capture_jpeg_region
    data, meta = capture(quality, region)
    return {"ok": True, "hash": frame_hash(data), "region": meta,
            "bytes": len(data)}


def wait_region_change(region: Optional[dict] = None,
                       previous_hash: str = "",
                       timeout_ms: int = 10000, poll_ms: int = 250,
                       hash_provider=None, sleep=time.sleep,
                       clock=time.monotonic) -> dict:
    """Tunggu hash wilayah berubah. Tanpa screenshot penuh berulang."""
    timeout_ms = max(0, min(120000, int(timeout_ms)))
    poll_ms = max(50, min(5000, int(poll_ms)))
    provider = hash_provider or (lambda: region_hash(region))
    first = provider()
    baseline = previous_hash or first["hash"]
    if previous_hash and first["hash"] != baseline:
        return {"ok": True, "changed": True, "attempts": 1,
                "previous_hash": baseline, "hash": first["hash"],
                "region": first.get("region")}
    deadline = clock() + timeout_ms / 1000.0
    attempts = 1
    current = first
    while clock() < deadline:
        sleep(poll_ms / 1000.0)
        current = provider()
        attempts += 1
        if current["hash"] != baseline:
            return {"ok": True, "changed": True, "attempts": attempts,
                    "previous_hash": baseline, "hash": current["hash"],
                    "region": current.get("region")}
    return {"ok": False, "changed": False, "timeout": True,
            "attempts": attempts, "previous_hash": baseline,
            "hash": current["hash"], "region": current.get("region")}


# Batas wajar drag_path. Di luar ini request ditolak sebelum mouse bergerak.
DRAG_PATH_MAX_POINTS = 12
DRAG_PATH_MAX_DURATION_MS = 30000
DRAG_PATH_MAX_HOLD_MS = 5000
DRAG_PATH_MAX_STEPS = 400


def validate_drag_path(action: dict, screen: Optional[dict] = None) -> dict:
    """Validasi dan normalisasi aksi drag_path.

    Titik wajib 2 sampai 12, koordinat di dalam layar bila ukuran
    layar diketahui. Durasi, jeda tahan, dan langkah dibatasi.
    """
    points = action.get("points")
    if not isinstance(points, list) or not (2 <= len(points) <= DRAG_PATH_MAX_POINTS):
        raise ValueError("drag_path.points harus list 2 sampai %d titik" % DRAG_PATH_MAX_POINTS)
    normalized_points = []
    for index, point in enumerate(points):
        if isinstance(point, dict):
            raw_x, raw_y = point.get("x"), point.get("y")
        elif isinstance(point, (list, tuple)) and len(point) == 2:
            raw_x, raw_y = point
        else:
            raise ValueError("drag_path.points[%d] harus [x, y]" % index)
        try:
            px, py = int(raw_x), int(raw_y)
        except (TypeError, ValueError):
            raise ValueError("drag_path.points[%d] harus angka bulat" % index)
        if px < 0 or py < 0:
            raise ValueError("drag_path.points[%d] tidak boleh negatif" % index)
        if screen and int(screen.get("width") or 0) > 0:
            if px >= int(screen["width"]) or py >= int(screen["height"]):
                raise ValueError("drag_path.points[%d] di luar layar" % index)
        normalized_points.append([px, py])

    def bounded(name, default, low, high):
        try:
            value = int(action.get(name, default))
        except (TypeError, ValueError):
            raise ValueError("drag_path.%s harus angka bulat" % name)
        if value < low or value > high:
            raise ValueError("drag_path.%s harus %d sampai %d" % (name, low, high))
        return value

    return {
        "type": "drag_path",
        "points": normalized_points,
        "duration_ms": bounded("duration_ms", 900, 0, DRAG_PATH_MAX_DURATION_MS),
        "hold_start_ms": bounded("hold_start_ms", 150, 0, DRAG_PATH_MAX_HOLD_MS),
        "hold_end_ms": bounded("hold_end_ms", 250, 0, DRAG_PATH_MAX_HOLD_MS),
        "steps": bounded("steps", 40, 1, DRAG_PATH_MAX_STEPS),
        "retries": bounded("retries", 0, 0, 2),
    }


def do_drag_path(action: dict, user32=None, sleep=time.sleep) -> dict:
    """Jalankan drag bertahap melewati semua titik singgah.

    Gerakan dibagi rata per ruas. Tombol mouse selalu dilepas,
    termasuk bila ada error di tengah jalan.
    """
    spec = validate_drag_path(action, screen_size() if user32 is None else None)
    if user32 is None:
        user32 = _lazy_win32()
    points = spec["points"]
    steps = spec["steps"]
    segments = len(points) - 1
    steps_per_segment = max(1, steps // segments)
    total_steps = steps_per_segment * segments
    delay = (spec["duration_ms"] / 1000.0 / total_steps) if total_steps else 0
    started = time.time()
    pressed = False
    try:
        user32.SetCursorPos(points[0][0], points[0][1])
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        pressed = True
        if spec["hold_start_ms"]:
            sleep(spec["hold_start_ms"] / 1000.0)
        for seg in range(segments):
            x1, y1 = points[seg]
            x2, y2 = points[seg + 1]
            for index in range(1, steps_per_segment + 1):
                next_x = int(x1 + (x2 - x1) * index / steps_per_segment)
                next_y = int(y1 + (y2 - y1) * index / steps_per_segment)
                user32.SetCursorPos(next_x, next_y)
                if delay:
                    sleep(delay)
        if spec["hold_end_ms"]:
            sleep(spec["hold_end_ms"] / 1000.0)
    finally:
        if pressed:
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    return {"ok": True, "from": points[0], "to": points[-1],
            "points": len(points),
            "duration_ms": round((time.time() - started) * 1000, 1)}


def summarize_metrics(results: list[dict]) -> dict:
    """Ringkas metrik per jenis aksi dari hasil batch.

    Hanya hitungan dan waktu. Tidak ada isi teks, isi layar,
    atau token di metrik.
    """
    by_type: dict = {}
    total_ms = 0.0
    for item in results:
        kind = str(item.get("type") or "unknown")
        elapsed = float(item.get("elapsed_ms") or 0)
        total_ms += elapsed
        bucket = by_type.setdefault(kind, {"count": 0, "ms": 0.0, "retries": 0, "failed": 0})
        bucket["count"] += 1
        bucket["ms"] = round(bucket["ms"] + elapsed, 1)
        bucket["retries"] += int(item.get("retries") or 0)
        if not item.get("ok"):
            bucket["failed"] += 1
    return {"total_ms": round(total_ms, 1), "by_type": by_type}


# Metrik baca global sejak agent start, untuk screenshot dan live view.
_read_metrics = {"screenshot": {"count": 0, "ms": 0.0, "retries": 0, "failed": 0}}
_read_metrics_lock = threading.Lock()


def record_read_metric(kind: str, elapsed_ms: float, ok: bool = True) -> None:
    with _read_metrics_lock:
        bucket = _read_metrics.setdefault(
            kind, {"count": 0, "ms": 0.0, "retries": 0, "failed": 0})
        bucket["count"] += 1
        bucket["ms"] = round(bucket["ms"] + float(elapsed_ms), 1)
        if not ok:
            bucket["failed"] += 1


def read_metrics() -> dict:
    with _read_metrics_lock:
        return {kind: dict(bucket) for kind, bucket in _read_metrics.items()}


OCR_NOT_AVAILABLE = ocr_windows.OCR_UNAVAILABLE


class MouseRequest(BaseModel):
    x: Optional[int] = None
    y: Optional[int] = None
    click: Optional[str] = Field(default=None, description="left | right | middle | double")
    scroll: Optional[int] = None
    drag_x: Optional[int] = None
    drag_y: Optional[int] = None


class KeyboardRequest(BaseModel):
    text: Optional[str] = Field(default=None, max_length=10000)
    keys: Optional[list[str]] = None


class ShellRequest(BaseModel):
    command: str = Field(max_length=20000)
    timeout: int = Field(default=30, ge=1, le=300)


class LaunchRequest(BaseModel):
    name: str = Field(max_length=1000)
    args: Optional[str] = Field(default="", max_length=4000)


class SessionClaimRequest(BaseModel):
    agent: Optional[str] = None
    task: Optional[str] = ""
    provider: Optional[str] = ""
    model: Optional[str] = ""


class SessionReleaseRequest(BaseModel):
    agent: Optional[str] = None
    reason: Optional[str] = ""


class SessionHeartbeatRequest(BaseModel):
    agent: Optional[str] = None
    # Keterangan singkat dinamis untuk popup status agent.
    task: Optional[str] = None
    activity: Optional[str] = None


class ProcessKillRequest(BaseModel):
    pid: int = Field(ge=1)


class ServiceControlRequest(BaseModel):
    name: str = Field(max_length=200)
    action: str = Field(pattern="^(start|stop|restart)$")


class NetworkDiagnoseRequest(BaseModel):
    target: Optional[str] = Field(default=None, max_length=253)
    port: Optional[int] = Field(default=None, ge=1, le=65535)


class UiQueryRequest(BaseModel):
    id: Optional[str] = None
    element_id: Optional[str] = None
    name: Optional[str] = Field(default=None, max_length=500)
    name_contains: Optional[str] = Field(default=None, max_length=500)
    element_name_contains: Optional[str] = Field(default=None, max_length=500)
    automation_id: Optional[str] = Field(default=None, max_length=500)
    element_automation_id: Optional[str] = Field(default=None, max_length=500)
    role: Optional[str] = Field(default=None, max_length=200)
    class_name: Optional[str] = Field(default=None, max_length=200)
    window_title: Optional[str] = Field(default=None, max_length=500)
    exact: bool = False
    value: Optional[str] = Field(default=None, max_length=10000)
    max_depth: int = Field(default=8, ge=1, le=12)
    max_elements: int = Field(default=1000, ge=1, le=2000)


class UiWaitRequest(BaseModel):
    window_title_contains: Optional[str] = Field(default=None, max_length=500)
    element_name_contains: Optional[str] = Field(default=None, max_length=500)
    element_automation_id: Optional[str] = Field(default=None, max_length=500)
    screen_stable_ms: int = Field(default=0, ge=0, le=30000)
    timeout_ms: int = Field(default=10000, ge=0, le=120000)
    poll_ms: int = Field(default=250, ge=50, le=5000)


class BatchRequest(BaseModel):
    actions: list[dict] = Field(min_length=1, max_length=100)
    stop_on_error: bool = True
    task_id: str = Field(default="", max_length=100)


class RegionFields(BaseModel):
    """Region bersarang atau datar, keduanya diterima.

    Bentuk resmi: {"region": {"x":0,"y":0,"width":640,"height":360}}
    Bentuk datar: {"x":0,"y":0,"width":640,"height":360}
    Bentuk datar dulu diabaikan diam-diam sehingga hash selalu
    layar penuh. Sekarang keduanya sama.
    """

    region: Optional[dict] = None
    x: Optional[int] = None
    y: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None

    def resolved_region(self) -> Optional[dict]:
        flat = {key: getattr(self, key)
                for key in ("x", "y", "width", "height")}
        if any(value is not None for value in flat.values()):
            return flat
        return self.region


def action_region(action: dict) -> Optional[dict]:
    flat = {key: action.get(key) for key in ("x", "y", "width", "height")}
    if any(value is not None for value in flat.values()):
        return flat
    return action.get("region")


class FindTextRequest(RegionFields):
    text: str = Field(min_length=1, max_length=500)
    exact: bool = False
    occurrence: Optional[int] = Field(default=None, ge=1, le=100)


class DetectRequest(RegionFields):
    text: str = Field(min_length=1, max_length=500)
    exact: bool = False
    occurrence: Optional[int] = Field(default=None, ge=1, le=100)
    layers: Optional[list[str]] = None
    window_title: Optional[str] = Field(default=None, max_length=500)


class ScreenHashRequest(RegionFields):
    quality: int = Field(default=45, ge=10, le=95)


class ScreenWaitRequest(RegionFields):
    previous_hash: str = Field(default="", max_length=128)
    timeout_ms: int = Field(default=10000, ge=0, le=120000)
    poll_ms: int = Field(default=250, ge=50, le=5000)


BLOCKED_SHELL = (
    "format ",
    "bcdedit",
    "shutdown /s",
    "del /f /s /q c:\\",
    "rmdir /s /q c:\\",
    "cipher /w",
    "reg delete hklm",
)


def run_bounded(command: list[str], timeout: int = 10) -> dict:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, **hidden_subprocess_kwargs())
        return {
            "ok": result.returncode == 0,
            "exit_code": result.returncode,
            "stdout": result.stdout[-MAX_OUTPUT_CHARS:],
            "stderr": result.stderr[-MAX_OUTPUT_CHARS:],
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "exit_code": None, "stdout": "", "stderr": "timeout"}
    except OSError as exc:
        return {"ok": False, "exit_code": None, "stdout": "", "stderr": str(exc)}


def _memory_info() -> dict:
    if IS_WINDOWS:
        try:
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(MemoryStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            total = int(status.ullTotalPhys)
            available = int(status.ullAvailPhys)
            return {"total_bytes": total, "available_bytes": available, "used_percent": int(status.dwMemoryLoad)}
        except Exception:
            return {}
    try:
        values = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            key, _, rest = line.partition(":")
            if key in {"MemTotal", "MemAvailable"}:
                values[key] = int(rest.strip().split()[0]) * 1024
        total = values.get("MemTotal", 0)
        available = values.get("MemAvailable", 0)
        used = round((total - available) * 100 / total, 1) if total else None
        return {"total_bytes": total, "available_bytes": available, "used_percent": used}
    except (OSError, ValueError, IndexError):
        return {}


def _disk_info() -> dict:
    try:
        usage = shutil.disk_usage(Path.home())
        return {
            "path": str(Path.home()),
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
            "used_percent": round(usage.used * 100 / usage.total, 1) if usage.total else None,
        }
    except OSError:
        return {}


def _local_ips() -> list[str]:
    result = []
    try:
        for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = item[4][0]
            if ip not in result:
                result.append(ip)
    except OSError:
        pass
    return result


def _parse_json_output(text: str):
    text = text.strip()
    if not text:
        return []
    try:
        data = json.loads(text)
        return data if isinstance(data, list) else [data]
    except ValueError:
        return []


def list_processes(limit: int = 100) -> list[dict]:
    limit = max(1, min(limit, 300))
    if IS_WINDOWS:
        command = [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            "Get-Process | Sort-Object CPU -Descending | Select-Object -First %d Id,ProcessName,CPU,WorkingSet64 | ConvertTo-Json -Compress" % limit,
        ]
        data = _parse_json_output(run_bounded(command, timeout=10)["stdout"])
        return [
            {
                "pid": item.get("Id"),
                "name": item.get("ProcessName"),
                "cpu_seconds": item.get("CPU"),
                "memory_bytes": item.get("WorkingSet64"),
            }
            for item in data
            if isinstance(item, dict)
        ]
    result = run_bounded(["ps", "-eo", "pid=,comm=,%cpu=,rss="], timeout=10)
    processes = []
    for line in result["stdout"].splitlines()[:limit]:
        parts = line.split(None, 3)
        if len(parts) == 4:
            processes.append(
                {"pid": int(parts[0]), "name": parts[1], "cpu_percent": float(parts[2]), "memory_bytes": int(parts[3]) * 1024}
            )
    return processes


def list_services(limit: int = 100) -> list[dict]:
    limit = max(1, min(limit, 300))
    if IS_WINDOWS:
        command = [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            "Get-Service | Select-Object -First %d Name,DisplayName,Status | ConvertTo-Json -Compress" % limit,
        ]
        data = _parse_json_output(run_bounded(command, timeout=10)["stdout"])
        return [
            {"name": item.get("Name"), "display_name": item.get("DisplayName"), "status": str(item.get("Status"))}
            for item in data
            if isinstance(item, dict)
        ]
    result = run_bounded(
        ["systemctl", "list-units", "--type=service", "--no-legend", "--no-pager"], timeout=10
    )
    services = []
    for line in result["stdout"].splitlines()[:limit]:
        parts = line.split(None, 4)
        if len(parts) >= 4:
            services.append({"name": parts[0], "status": parts[2], "display_name": parts[4] if len(parts) > 4 else ""})
    return services


def vm_processes() -> list[dict]:
    markers = ("vmware", "virtualbox", "vbox", "qemu", "hyper-v", "vmwp", "vmware-vmx", "wsl")
    return [
        process
        for process in list_processes(limit=300)
        if any(marker in str(process.get("name", "")).lower() for marker in markers)
    ]


def inventory() -> dict:
    return {
        "version": VERSION,
        "hostname": platform.node(),
        "owner_label": CONFIG.get("owner_label") or "",
        "user": getpass.getuser(),
        "os": "%s %s (%s)" % (platform.system(), platform.release(), platform.version()),
        "is_windows": IS_WINDOWS,
        "is_admin": is_admin(),
        "agent_uptime_seconds": round(time.time() - STARTED_AT, 1),
        "bind_host": HOST,
        "bind_mode": BIND_MODE,
        "port": PORT,
        "tailscale_ip": TAILSCALE_IP,
        "local_ips": _local_ips(),
        "cpu_count": os.cpu_count(),
        "load_average": list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
        "memory": _memory_info(),
        "disk": _disk_info(),
        "screen": screen_size(),
        "allowed_roots": [str(path) for path in ALLOWED_ROOTS],
        "services": list_services(limit=50),
        "vm_processes": vm_processes(),
    }


TASK_STORE = task_engine.TaskStore(TASKS_FILE, DEVICE_RULES_FILE, permission_store=PERMISSION_STORE)
PLAYBOOK_STORE = playbooks.PlaybookStore()
NAVIGATION_MAP = navigation.NavigationMap()

app = FastAPI(title="Avelo", version=VERSION, docs_url=None, redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "X-Agent-Name", "X-Agent-Task",
                   "X-Avelo-Key-Id", "X-Avelo-Timestamp",
                   "X-Avelo-Nonce", "X-Avelo-Signature"],
)
_server = None


class PairRedeemRequest(BaseModel):
    code: str = Field(max_length=32)
    client_name: str = Field(default="client", max_length=80)
    provider: str = Field(default="", max_length=60)
    model: str = Field(default="", max_length=60)


PAIR_LIMITER = AuthRateLimiter(limit=5, window_seconds=300)
_pair_lock = threading.Lock()
PAIR_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class PairCreateRequest(BaseModel):
    minutes: int = Field(default=5, ge=1, le=15)
    scopes: Optional[list[str]] = None
    role: str = Field(default="operator", max_length=20)
    session_type: str = Field(default="one_session", max_length=20)


@app.post("/pair/create")
def pair_create(req: PairCreateRequest, request: Request,
                authorization: Optional[str] = Header(default=None)):
    # Hanya CLI lokal pemilik laptop: loopback + token master.
    # Token client hasil pairing tidak boleh membuat kode baru.
    client_ip = _client_ip(request)
    supplied = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else None
    if client_ip not in ("127.0.0.1", "::1", "localhost", "testclient") or not supplied \
            or not secrets.compare_digest(supplied, AGENT_TOKEN):
        raise HTTPException(status_code=401, detail="Pairing hanya bisa dibuat dari laptop ini.")
    try:
        role = rbac.normalize_role(req.role)
        scopes = rbac.scopes_for_role(role, req.scopes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    raw = "".join(secrets.choice(PAIR_ALPHABET) for _ in range(8))
    code = raw[:4] + "-" + raw[4:]
    now = int(time.time())
    normalized = "".join(ch for ch in code.upper() if ch.isalnum())
    with _pair_lock:
        _write_json_file(PAIRING_FILE, {
            "code_hash": hashlib.sha256(normalized.encode()).hexdigest(),
            "created_at": now,
            "expires_at": now + req.minutes * 60,
            "attempts": 0,
            "max_attempts": 5,
            "scopes": scopes,
            "role": role,
            "session_type": req.session_type if req.session_type in
            ("one_session", "permanent") else "one_session",
        })
    audit("pair.create", "Owner", "pairing", client_ip,
          "role=%s scopes=%s" % (role, ",".join(scopes)))
    return {"ok": True, "code": code, "expires_in_minutes": req.minutes,
            "role": role, "scopes": scopes,
            "session_type": req.session_type if req.session_type in
            ("one_session", "permanent") else "one_session"}


@app.post("/pair/cancel")
def pair_cancel(request: Request,
                authorization: Optional[str] = Header(default=None)):
    """Batalkan pairing. Hanya CLI lokal pemilik, sama seperti create."""
    client_ip = _client_ip(request)
    supplied = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else None
    if client_ip not in ("127.0.0.1", "::1", "localhost", "testclient") or not supplied \
            or not secrets.compare_digest(supplied, AGENT_TOKEN):
        raise HTTPException(status_code=401, detail="Pairing hanya bisa dibatalkan dari laptop ini.")
    with _pair_lock:
        try:
            PAIRING_FILE.unlink(missing_ok=True)
        except OSError:
            pass
    audit("pair.cancel", "Owner", "pairing", client_ip, "")
    return {"ok": True, "cancelled": True}


@app.post("/pair/redeem")
def pair_redeem(req: PairRedeemRequest, request: Request):
    client_ip = _client_ip(request)
    if PAIR_LIMITER.is_limited(client_ip) or not _ip_allowed(client_ip):
        raise HTTPException(status_code=429, detail="Pairing ditolak. Coba lagi nanti.")
    with _pair_lock:
        pairing = _read_json_file(PAIRING_FILE)
        now = int(time.time())
        if not pairing or int(pairing.get("expires_at") or 0) < now:
            try:
                PAIRING_FILE.unlink(missing_ok=True)
            except OSError:
                pass
            PAIR_LIMITER.record_failure(client_ip)
            raise HTTPException(status_code=401, detail="Kode pairing tidak berlaku.")
        attempts = int(pairing.get("attempts") or 0) + 1
        pairing["attempts"] = attempts
        normalized = "".join(ch for ch in req.code.upper() if ch.isalnum())
        digest = hashlib.sha256(normalized.encode()).hexdigest()
        if attempts > int(pairing.get("max_attempts") or 5) or not secrets.compare_digest(
            str(pairing.get("code_hash") or ""), digest
        ):
            if attempts >= int(pairing.get("max_attempts") or 5):
                try:
                    PAIRING_FILE.unlink(missing_ok=True)
                except OSError:
                    pass
            else:
                _write_json_file(PAIRING_FILE, pairing)
            PAIR_LIMITER.record_failure(client_ip)
            raise HTTPException(status_code=401, detail="Kode pairing tidak berlaku.")
        try:
            PAIRING_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        token = secrets.token_urlsafe(32)
        data = _read_json_file(CLIENTS_FILE)
        clients = data.get("clients") if isinstance(data.get("clients"), list) else []
        # Kunci signing disimpan terenkripsi DPAPI. Hash token
        # domain-separated, kebocoran clients.json tidak memberi
        # kunci signing. Fallback non-Windows dicatat apa adanya.
        signing = {}
        try:
            signing["signing_key_enc"] = \
                crypto_hardening.encrypt_envelope(
                    crypto_hardening.signing_key(token))
        except Exception:
            signing["signing_key_fallback"] = base64.b64encode(
                crypto_hardening.signing_key(token)).decode("ascii")
            log.warning("DPAPI tidak tersedia, kunci signing client "
                        "fallback di clients.json terbatasi izin.")
        clients.append({
            "id": "client-" + secrets.token_hex(6),
            "name": (req.client_name or "client").strip()[:80],
            "key_id": crypto_hardening.key_id(token),
            "token_hash": hashlib.sha256(
                b"avelo-token-hash-v1\0" + token.encode()).hexdigest(),
            **signing,
            "role": rbac.normalize_role(pairing.get("role")),
            "scopes": rbac.scopes_for_role(
                pairing.get("role"), pairing.get("scopes")),
            "disabled": False,
            "created_at": _now_iso(),
            "source_ip": client_ip,
            "provider": (req.provider or "").strip()[:60],
            "model": (req.model or "").strip()[:60],
            "status": "connected",
            "session_type": pairing.get("session_type")
            if pairing.get("session_type") in ("one_session", "permanent")
            else "one_session",
            # One Session: token hangus 12 jam atau saat sesi dilepas.
            # Permanent: tanpa kedaluwarsa, berlaku sampai dicabut.
            "token_expires_at": (int(time.time()) + 12 * 3600)
            if pairing.get("session_type") != "permanent" else None,
        })
        _write_json_file(CLIENTS_FILE, {"clients": clients})
    PAIR_LIMITER.clear(client_ip)
    audit("pair.redeem", req.client_name or "client", "pairing", client_ip,
          "role=%s" % clients[-1]["role"])
    return {"ok": True, "token": token, "hostname": platform.node(), "version": VERSION,
            "role": clients[-1]["role"], "scopes": clients[-1]["scopes"],
            "client_id": clients[-1]["id"],
            "session_type": clients[-1]["session_type"]}


@app.get("/health")
def health(auth: dict = Depends(require_capability("status"))):
    return {
        "ok": True,
        "version": VERSION,
        "hostname": platform.node(),
        "is_admin": is_admin(),
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
    }


@app.get("/status")
def status(auth: dict = Depends(require_capability("status"))):
    with _session_lock:
        _expire_session_locked()
        session = _session_view(_session_active)
    warning = None
    if BIND_MODE == "localhost-fallback":
        warning = "Tailscale IP tidak terdeteksi. Agent hanya bisa diakses dari laptop ini."
    elif BIND_MODE == "any-bind-refused":
        warning = "Bind 0.0.0.0 ditolak. Agent hanya jalan di localhost."
    if not is_admin():
        admin_warning = "Agent tidak jalan sebagai administrator. Jalankan ulang lewat Start.bat agar UAC muncul."
        warning = "%s %s" % (warning, admin_warning) if warning else admin_warning
    return {
        "agent": "avelo",
        "version": VERSION,
        "pid": os.getpid(),
        "os": "%s %s (%s)" % (platform.system(), platform.release(), platform.version()),
        "hostname": platform.node(),
        "owner_label": CONFIG.get("owner_label") or "",
        "user": getpass.getuser(),
        "is_windows": IS_WINDOWS,
        "is_admin": is_admin(),
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
        "bind_host": HOST,
        "bind_mode": BIND_MODE,
        "port": PORT,
        "tailscale_ip": TAILSCALE_IP,
        "screen": screen_size(),
        "allowed_roots": [str(path) for path in ALLOWED_ROOTS],
        "windows_features_available": IS_WINDOWS,
        "session": session,
        "role": auth.get("role"),
        "permission_mode": PERMISSION_STORE.mode(),
        "security_mode": _security_mode_state()["mode"],
        "pending_approvals": len(TASK_STORE.pending_approvals()),
        "detection_layers": list(detection.LAYERS),
        "dashboard_url": "http://127.0.0.1:%s/dashboard" % PORT,
        "features": ["update_checker", "playbooks", "navigation",
                     "visual_verify", "owner_dashboard"],
        "license": license_client.status(),
        "tasks": TASK_STORE.live_status(),
        "warning": warning,
    }


@app.get("/license")
def license_status(auth: dict = Depends(require_capability("status"))):
    """Status tier lisensi. Key dan token tidak pernah ditampilkan."""
    return {"ok": True, "license": license_client.status()}


@app.get("/security-mode")
def security_mode_get(auth: dict = Depends(
        require_capability("status"))):
    """Mode Keamanan aktif: strict, balanced, atau free."""
    return {"ok": True, **_security_mode_state()}


class SecurityModeRequest(BaseModel):
    mode: str = Field(max_length=20)
    confirmed: bool = False


@app.post("/security-mode")
def security_mode_set(req: SecurityModeRequest, request: Request,
                      authorization: Optional[str] = Header(
                          default=None)):
    """Ubah mode Keamanan. Hanya pemilik dari laptop ini.

    Bebas hanya Pro/Team dan butuh confirmed true dari layar
    peringatan menu atau CLI pemilik.
    """
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Mode Keamanan hanya bisa diubah pemilik "
                   "dari laptop ini.")
    info = license_client.status()
    try:
        result = avelo_core.set_security_mode(
            req.mode, tier=info.get("tier"),
            confirmed=bool(req.confirmed))
    except ValueError as exc:
        code = str(exc)
        status = 402 if code == "security_mode_pro_required" else 400
        raise HTTPException(status_code=status, detail={
            "ok": False, "error": code,
            "message": "Mode Bebas hanya untuk Pro dan Team."
            if code == "security_mode_pro_required" else code})
    audit("security_mode.change", "Owner", "security",
          _client_ip(request),
          "mode=%s previous=%s tier=%s via=api" % (
              result["mode"], result["previous"], info.get("tier")))
    return {"ok": True, **result, "plan": info.get("plan")}


@app.get("/inventory")
def get_inventory(auth: dict = Depends(require_capability("inventory"))):
    return {"ok": True, "inventory": inventory()}


@app.get("/processes")
def get_processes(limit: int = 100, auth: dict = Depends(require_capability("inventory"))):
    return {"ok": True, "processes": list_processes(limit=limit)}


@app.get("/services")
def get_services(limit: int = 100, auth: dict = Depends(require_capability("inventory"))):
    return {"ok": True, "services": list_services(limit=limit)}


@app.get("/update-check")
def update_check(force: bool = False, lang: str = "",
                 auth: dict = Depends(require_capability("inventory"))):
    """Cek GitHub Releases, maksimal sehari sekali tanpa force.

    Repo private tanpa token baca gagal jujur dengan pesan
    sederhana. Token tidak pernah ada di respons.
    Fitur Pro priority_update, sama seperti menu Update.
    """
    _require_license_feature("priority_update")
    language = lang if lang in ("en", "id") else i18n.language()
    result = update_checker.check_for_update(
        VERSION, lang=language, force=force)
    latest_local = VERSION
    version_file = BASE_DIR.parent / "VERSION"
    try:
        if version_file.exists():
            latest_local = version_file.read_text(
                encoding="utf-8").strip() or VERSION
    except OSError:
        pass
    return {**result, "latest_local_version": latest_local}


@app.post("/update-check/skip")
def update_check_skip(request: Request,
                      authorization: Optional[str] = Header(default=None),
                      version: str = ""):
    _require_license_feature("priority_update")
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Lewati versi hanya untuk pemilik dari laptop ini.")
    if not version:
        raise HTTPException(status_code=400, detail="version wajib diisi.")
    return update_checker.skip_version(version)


class PlaybookCandidateRequest(BaseModel):
    playbook: dict
    evidence: str = Field(max_length=4000)
    verified: bool = False
    source: str = Field(default="", max_length=200)


@app.get("/playbooks")
def playbooks_list(auth: dict = Depends(require_capability("status"))):
    """Katalog saja. Tidak mengunduh playbook apa pun."""
    try:
        catalog = playbooks.load_catalog()
        books = playbooks.list_playbooks(catalog=catalog)
    except playbooks.PlaybookError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"ok": True, "count": len(books),
            "catalog_source": catalog.get("source"),
            "playbooks": [playbooks.playbook_summary(book) for book in books]}


@app.get("/playbooks/select")
def playbooks_select(task: str,
                     auth: dict = Depends(require_capability("status"))):
    """Pilih playbook dari teks tugas, tanpa mengunduh isinya."""
    try:
        ranked = playbooks.select_playbooks(
            task,
            include_custom=license_client.has_feature("custom_playbook"),
            include_team=license_client.has_feature("team_playbooks"))
    except playbooks.PlaybookError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"ok": bool(ranked), "task": task,
            "selected": (playbooks.playbook_summary(ranked[0])
                         if ranked else None),
            "candidates": [playbooks.playbook_summary(item)
                           for item in ranked]}


class PlaybookEnsureRequest(BaseModel):
    task: str = Field(default="", max_length=2000)
    playbook_id: str = Field(default="", max_length=200)


@app.post("/playbooks/ensure")
def playbooks_ensure(req: PlaybookEnsureRequest, request: Request,
                     auth: dict = Depends(
                         require_capability_scope("task_write", "read"))):
    """Unduh on-demand hanya playbook yang dibutuhkan tugas."""
    query = req.playbook_id or req.task
    if not query:
        raise HTTPException(
            status_code=400, detail="Isi task atau playbook_id.")
    try:
        result = playbooks.ensure_playbook(
            query,
            include_custom=license_client.has_feature("custom_playbook"),
            include_team=license_client.has_feature("team_playbooks"))
    except playbooks.PlaybookOffline as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except playbooks.PlaybookError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit("playbook.ensure", auth.get("name") or "unknown",
          str(result["entry"].get("id") or ""), _client_ip(request),
          "source=%s version=%s" % (result["source"], result["version"]))
    return {"ok": True, "source": result["source"],
            "version": result["version"], "sha256": result["sha256"],
            "entry": playbooks.playbook_summary(result["entry"]),
            "playbook": result["playbook"]}


@app.get("/playbooks/candidates")
def playbooks_candidates(request: Request,
                         authorization: Optional[str] = Header(default=None)):
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Kandidat playbook hanya untuk pemilik dari laptop ini.")
    return {"ok": True,
            "candidates": PLAYBOOK_STORE.list_candidates(status="pending")}


@app.post("/playbooks/candidates")
def playbooks_propose(req: PlaybookCandidateRequest, request: Request,
                      auth: dict = Depends(
                          require_capability_scope("task_write", "read"))):
    try:
        candidate = PLAYBOOK_STORE.propose(
            req.playbook, req.evidence, verified=req.verified,
            source=req.source or auth.get("name") or "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit("playbook.candidate", auth.get("name") or "unknown",
          str((req.playbook or {}).get("id") or ""), _client_ip(request))
    return {"ok": True, "candidate": candidate,
            "note": "Kandidat menunggu persetujuan pemilik."}


@app.post("/playbooks/candidates/{candidate_id}/approve")
def playbooks_approve(candidate_id: str, request: Request,
                      authorization: Optional[str] = Header(default=None)):
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Persetujuan playbook hanya untuk pemilik dari laptop ini.")
    try:
        candidate = PLAYBOOK_STORE.approve(candidate_id, owner_approved=True)
    except (LookupError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit("playbook.approve", "Owner", candidate_id, _client_ip(request))
    return {"ok": True, "candidate": candidate}


@app.post("/playbooks/candidates/{candidate_id}/reject")
def playbooks_reject(candidate_id: str, request: Request,
                     authorization: Optional[str] = Header(default=None)):
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Penolakan playbook hanya untuk pemilik dari laptop ini.")
    try:
        candidate = PLAYBOOK_STORE.reject(candidate_id, owner_approved=True)
    except (LookupError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit("playbook.reject", "Owner", candidate_id, _client_ip(request))
    return {"ok": True, "candidate": candidate}


class PlaybookImportRequest(BaseModel):
    filename: str = Field(max_length=200)
    content: str = Field(max_length=200000)
    overwrite: bool = False


@app.get("/playbooks/custom")
def playbooks_custom(auth: dict = Depends(require_capability("status"))):
    """Custom playbook lokal pengguna, valid dan tidak valid.

    Fitur Pro custom_playbook, sama seperti validasi dan impor.
    Daftar custom tidak tampil saat Free.
    """
    _require_license_feature("custom_playbook")
    entries = playbooks.list_custom_playbooks()
    return {"ok": True, "count": len(entries),
            "directory": str(playbooks.custom_playbook_dir()),
            "playbooks": [playbooks.playbook_summary(entry)
                          for entry in entries]}


@app.post("/playbooks/custom/validate")
def playbooks_custom_validate(req: PlaybookImportRequest,
                              request: Request,
                              authorization: str = Header(default="")):
    """Validasi isi custom playbook. Pemilik dari laptop ini saja."""
    _require_license_feature("custom_playbook")
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Validasi playbook hanya untuk pemilik dari laptop ini.")
    suffix = Path(req.filename).suffix.lower()
    try:
        data = playbooks.parse_playbook_text(
            req.content, suffix.lstrip("."))
    except playbooks.PlaybookError as exc:
        return {"ok": False, "problems": [str(exc)]}
    problems = playbooks.validate_playbook_schema(data)
    return {"ok": not problems, "problems": problems}


@app.post("/playbooks/custom/import")
def playbooks_custom_import(req: PlaybookImportRequest,
                            request: Request,
                            authorization: str = Header(default="")):
    """Impor custom playbook. Pemilik dari laptop ini saja."""
    _require_license_feature("custom_playbook")
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Impor playbook hanya untuk pemilik dari laptop ini.")
    suffix = Path(req.filename).suffix.lower()
    if suffix not in playbooks.CUSTOM_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Format playbook harus .json, .yaml, atau .yml.")
    directory = playbooks.custom_playbook_dir()
    directory.mkdir(parents=True, exist_ok=True)
    staging = directory / (".import-staging" + suffix)
    try:
        staging.write_text(req.content, encoding="utf-8")
        result = playbooks.import_playbook(
            staging, overwrite=req.overwrite)
    except playbooks.PlaybookError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        try:
            staging.unlink(missing_ok=True)
        except OSError:
            pass
    audit("playbook.custom_import", "Owner",
          str(result["playbook"].get("id") or ""), _client_ip(request))
    return {"ok": True, "path": result["path"],
            "version": result["version"], "sha256": result["sha256"],
            "playbook": result["playbook"]}


@app.get("/playbooks/team")
def playbooks_team(auth: dict = Depends(require_capability("status"))):
    """Playbook tim bersama. Fitur Team team_playbooks.

    Daftar tidak tampil saat Free atau Pro.
    """
    _require_license_feature("team_playbooks")
    entries = playbooks.list_team_playbooks()
    return {"ok": True, "count": len(entries),
            "directory": str(playbooks.team_playbook_dir()),
            "playbooks": [playbooks.playbook_summary(entry)
                          for entry in entries]}


class PlaybookShareRequest(BaseModel):
    playbook_id: str = Field(max_length=200)
    overwrite: bool = False


@app.post("/playbooks/team/share")
def playbooks_team_share(req: PlaybookShareRequest, request: Request,
                         authorization: str = Header(default="")):
    """Bagikan custom playbook ke folder tim. Pemilik lokal saja."""
    _require_license_feature("team_playbooks")
    _require_license_feature("custom_playbook")
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Bagikan playbook tim hanya untuk pemilik "
                   "dari laptop ini.")
    try:
        result = playbooks.share_playbook(
            req.playbook_id, overwrite=req.overwrite)
    except playbooks.PlaybookError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit("playbook.team_share", "Owner",
          str(result["playbook"].get("id") or ""), _client_ip(request))
    return {"ok": True, "path": result["path"],
            "version": result["version"], "sha256": result["sha256"],
            "playbook": result["playbook"]}


@app.get("/playbooks/{playbook_id}")
def playbooks_get(playbook_id: str,
                  auth: dict = Depends(require_capability("status"))):
    """Ambil satu playbook, dari cache atau unduh on-demand."""
    try:
        result = playbooks.ensure_playbook(
            playbook_id,
            include_custom=license_client.has_feature("custom_playbook"),
            include_team=license_client.has_feature("team_playbooks"))
    except playbooks.PlaybookOffline as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except playbooks.PlaybookError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"ok": True, "source": result["source"],
            "version": result["version"],
            "entry": playbooks.playbook_summary(result["entry"]),
            "playbook": result["playbook"]}


class NavigationRecordRequest(BaseModel):
    app: str = Field(max_length=200)
    goal: str = Field(max_length=500)
    path: list = Field(default_factory=list, max_length=50)
    duration_ms: Optional[float] = None
    detection: str = Field(default="", max_length=100)
    success: bool = True


@app.get("/navigation/plan")
def navigation_plan(app: str, goal: str,
                    auth: dict = Depends(require_capability("status"))):
    return NAVIGATION_MAP.plan(app, goal)


@app.post("/navigation/record")
def navigation_record(req: NavigationRecordRequest, request: Request,
                      auth: dict = Depends(
                          require_capability_scope("task_write", "read"))):
    try:
        if req.success:
            route = NAVIGATION_MAP.record_success(
                req.app, req.goal, req.path,
                duration_ms=req.duration_ms, detection=req.detection)
            result = {"ok": True, "route": route}
        else:
            result = NAVIGATION_MAP.record_failure(
                req.app, req.goal, req.path or None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit("navigation.record", auth.get("name") or "unknown",
          req.goal[:100], _client_ip(request),
          "app=%s success=%s" % (req.app, req.success))
    return result


class VisualVerifyRequest(RegionFields):
    target_text: str = Field(default="", max_length=500)
    before_hash: str = Field(default="", max_length=128)
    require_change: bool = True


@app.post("/verify/visual")
def verify_visual(req: VisualVerifyRequest,
                  session: dict = Depends(require_session_scope("gui"))):
    """Screenshot sekarang, hash perubahan, dan OCR teks target."""
    try:
        image, meta = capture_image_region(req.resolved_region())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    after = buffer.getvalue()
    after_hash = visual_verify.image_hash(after)
    ocr_text = None
    ocr_error = ""
    if req.target_text:
        try:
            parsed, _info = ocr_windows.recognize_screen_image(
                image, offset_x=meta["x"], offset_y=meta["y"],
                query=req.target_text)
            ocr_text = parsed.get("text") or ""
        except Exception as exc:
            ocr_error = str(exc)[:500]
    problems = []
    evidence = []
    changed = None
    if req.before_hash:
        changed = req.before_hash != after_hash
        if changed:
            evidence.append("Hash screenshot berubah dari sebelum aksi.")
        elif req.require_change:
            problems.append("Hash screenshot tidak berubah setelah aksi.")
    found = None
    if req.target_text:
        if ocr_text is None:
            found = False
            problems.append("OCR gagal: %s" % ocr_error)
        else:
            found = visual_verify.text_found(req.target_text, ocr_text)
            if found:
                evidence.append(
                    "OCR menemukan teks target: %s" % req.target_text)
            else:
                problems.append(
                    "OCR tidak menemukan teks target: %s" % req.target_text)
    if not req.before_hash and not req.target_text:
        problems.append(
            "Isi before_hash atau target_text supaya verifikasi punya bukti.")
    passed = not problems
    result = {
        "ok": passed, "passed": passed, "changed": changed,
        "before_hash": req.before_hash or None, "after_hash": after_hash,
        "target_text": req.target_text, "text_found": found,
        "region": meta, "evidence": evidence, "problems": problems,
        "message": ("Verifikasi visual lulus." if passed else
                    "Verifikasi visual gagal. " + " ".join(problems)),
    }
    audit("verify.visual", session["agent"], session["task"],
          session["source"], "passed=%s" % passed,
          result="ok" if passed else "failed")
    return result


ROLE_LABELS = {"owner": "Full Access", "operator": "Control",
               "viewer": "View Only", "auditor": "Log Only"}


def _dashboard_data() -> dict:
    with _session_lock:
        _expire_session_locked()
        session = _session_view(_session_active)
    team = []
    for client in _read_json_file(CLIENTS_FILE).get("clients") or []:
        if not isinstance(client, dict):
            continue
        try:
            role = rbac.normalize_role(client.get("role"))
        except ValueError:
            role = "viewer"
        team.append({"name": client.get("name") or "client",
                     "provider": client.get("provider") or "",
                     "model": client.get("model") or "",
                     "status": client.get("status") or "connected",
                     "task": client.get("task") or "",
                     "session_type": client.get("session_type") or "permanent",
                     "role": role, "role_label": ROLE_LABELS[role],
                     "disabled": bool(client.get("disabled"))})
    approvals = []
    for item in TASK_STORE.pending_approvals():
        entry = dict(item)
        try:
            role = rbac.normalize_role(entry.get("role"))
        except ValueError:
            role = "operator"
        entry["role_label"] = ROLE_LABELS[role]
        approvals.append(entry)
    license_info = license_client.status()
    laptops = [{
        "name": platform.node() or "laptop",
        "this_laptop": True, "version": VERSION,
        "tier": license_info.get("tier") or "free",
        "role": "owner", "role_label": ROLE_LABELS["owner"],
        "disabled": False,
    }]
    live = TASK_STORE.live_status()
    counts = live.get("counts") or {}
    active = sum(int(counts.get(name) or 0)
                 for name in ("running", "waiting_approval", "queued"))
    profile = avelo_core.active_profile()
    return {
        "status": "RUNNING", "version": VERSION, "session": session,
        "team": team, "laptops": laptops, "approvals": approvals,
        "tasks": {"active": active},
        "plan": avelo_core.plan_label(license_info.get("tier")),
        "tier": license_info.get("tier") or "free",
        "security_mode": _security_mode_state()["mode"],
        "agents": avelo_core.TRACKER.snapshot(),
        "agent_state": avelo_core.TRACKER.agent_state(
            session.get("agent") or ""),
        "columns": profile.get("dashboard_columns"),
        "theme": profile.get("dashboard_theme") or "dark",
        "ram_mb": avelo_core.process_rss_mb(),
        "ram_process": "agent",
    }


def _dashboard_response(lang: str, notice: str = "",
                        status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(
        dashboard.render_dashboard(_dashboard_data(), lang, notice),
        status_code=status_code,
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": (
                "default-src 'none'; style-src 'unsafe-inline'; "
                "form-action 'self'; frame-ancestors 'none'; "
                "base-uri 'none'"),
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        })


@app.get("/dashboard")
def dashboard_page(request: Request, lang: str = ""):
    """Dashboard pemilik. Loopback saja, tidak untuk publik."""
    if not dashboard.is_loopback(_client_ip(request)):
        raise HTTPException(
            status_code=403,
            detail="Dashboard hanya bisa dibuka dari laptop ini.")
    _require_license_feature("dashboard")
    language = lang if lang in ("en", "id") else i18n.language()
    return _dashboard_response(language)


@app.post("/dashboard/approvals/{approval_id}/decide")
def dashboard_decide(approval_id: str, request: Request,
                     token: str = Form(default=""),
                     decision: str = Form(default=""),
                     pin: str = Form(default=""),
                     lang: str = Form(default="")):
    language = lang if lang in ("en", "id") else i18n.language()
    text = dashboard.STRINGS[language]
    origin = request.headers.get("origin") or ""
    origin_ok = (not origin or "://127.0.0.1" in origin
                 or "://localhost" in origin or "://[::1]" in origin)
    if not dashboard.is_loopback(_client_ip(request)) or not origin_ok \
            or not token or not secrets.compare_digest(token, AGENT_TOKEN) \
            or decision not in ("allow_once", "always_allow", "deny"):
        return _dashboard_response(
            language, text["decision_failed"], status_code=403)
    try:
        rotated = TASK_STORE.rotate_approval_token(approval_id)
        result = TASK_STORE.decide_approval(
            approval_id, rotated["approval_token"],
            decision != "deny", "Owner", pin, decision=decision)
    except Exception:
        return _dashboard_response(
            language, text["decision_failed"], status_code=400)
    audit("task.approval.decide", "Owner", approval_id,
          _client_ip(request),
          "decision=%s via=dashboard" % result.get("decision"),
          result=result["status"])
    return _dashboard_response(language, text["decision_done"])


@app.get("/screenshot")
def screenshot(quality: int = 70, x: Optional[int] = None, y: Optional[int] = None,
               width: Optional[int] = None, height: Optional[int] = None,
               auth: dict = Depends(require_capability("screenshot"))):
    if not task_engine.has_scope(auth.get("scopes"), "read"):
        raise HTTPException(status_code=403, detail="Token tidak punya scope read.")
    region = None
    if any(value is not None for value in (x, y, width, height)):
        region = {"x": x, "y": y, "width": width, "height": height}
    started = time.time()
    try:
        data, meta = capture_jpeg_region(quality, region)
    except ValueError as exc:
        record_read_metric("screenshot", (time.time() - started) * 1000, ok=False)
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        record_read_metric("screenshot", (time.time() - started) * 1000, ok=False)
        log.warning("Screenshot gagal: %s", exc)
        raise HTTPException(status_code=501, detail=str(exc))
    record_read_metric("screenshot", (time.time() - started) * 1000, ok=True)
    _track_current("screenshot")
    headers = {
        "X-Screenshot-X": str(meta["x"]),
        "X-Screenshot-Y": str(meta["y"]),
        "X-Screenshot-Width": str(meta["width"]),
        "X-Screenshot-Height": str(meta["height"]),
        "X-Screen-Width": str(meta["screen_width"]),
        "X-Screen-Height": str(meta["screen_height"]),
    }
    return Response(content=data, media_type="image/jpeg", headers=headers)


def _expire_one_session_client(client_id):
    """Token One Session hangus begitu sesi dilepas."""
    data = _read_json_file(CLIENTS_FILE)
    clients = data.get("clients") if isinstance(data.get("clients"), list) else []
    changed = False
    for client in clients:
        if isinstance(client, dict) and client.get("id") == client_id \
                and client.get("session_type") == "one_session":
            client["disabled"] = True
            client["status"] = "session_ended"
            changed = True
    if changed:
        _write_json_file(CLIENTS_FILE, {"clients": clients})



def _remember_client_activity(client_id, name, provider="", model="",
                              task="", status="connected"):
    """Tulis provider/model/tugas terakhir ke record client."""
    try:
        data = _read_json_file(CLIENTS_FILE)
        clients = data.get("clients") or []
        changed = False
        for client in clients:
            if not isinstance(client, dict):
                continue
            if (client_id and client.get("id") == client_id) or \
                    (not client_id and client.get("name") == name):
                for field, value in (("provider", provider),
                                     ("model", model), ("task", task),
                                     ("status", status)):
                    if value and client.get(field) != value:
                        client[field] = value
                        changed = True
                if status == "connected" and client.get("task") \
                        and not task:
                    client["task"] = ""
                    changed = True
        if changed:
            _write_json_file(CLIENTS_FILE, {"clients": clients})
    except Exception:
        pass

@app.post("/session/claim")
def session_claim(
    req: SessionClaimRequest,
    request: Request,
    x_agent_name: Optional[str] = Header(default=None),
    x_agent_task: Optional[str] = Header(default=None),
    auth: dict = Depends(require_auth),
):
    if not rbac.role_can(auth.get("role"), "gui"):
        raise HTTPException(
            status_code=403,
            detail="Role %s tidak boleh claim session kontrol." % auth.get("role"))
    global _session_active
    header_name, header_task = _identity(x_agent_name, x_agent_task)
    name = (req.agent or "").strip() or header_name
    task = (req.task or "").strip() or header_task
    source = _client_ip(request)
    with _session_lock:
        _expire_session_locked()
        if _session_active is not None:
            holder = _session_active
            if holder["agent"] == name:
                holder["last_active_at"] = _now_iso()
                holder["last_active_ts"] = time.time()
                if task:
                    holder["task"] = task
                avelo_core.TRACKER.update(
                    name, holder.get("provider") or "",
                    holder.get("model") or "", holder["task"],
                    "working", activity="starting")
                return {"ok": True, "session": _session_view(holder), "message": "Session already held by you."}
            _log_session("busy", name, task, source=source)
            return _busy_response(holder)
        now = _now_iso()
        _session_active = {
            "agent": name,
            "provider": (req.provider or auth.get("provider") or ""),
            "model": (req.model or auth.get("model") or ""),
            "status": "working",
            "client_id": auth.get("id") or "",
            "session_type": auth.get("session_type") or "permanent",
            "task": task,
            "started_at": now,
            "last_active_at": now,
            "last_active_ts": time.time(),
        }
        _log_session("claim", name, task, source=source)
        avelo_core.TRACKER.update(
            name, _session_active["provider"], _session_active["model"],
            task, "working", activity="starting")
        _remember_client_activity(
            _session_active["client_id"], name,
            _session_active["provider"], _session_active["model"],
            task, "working")
        audit("session.claim", name, task, source)
        return {
            "ok": True,
            "session": _session_view(_session_active),
            "idle_timeout_seconds": SESSION_IDLE_SECONDS,
            "heartbeat_seconds": SESSION_HEARTBEAT_SECONDS,
        }


@app.post("/session/release")
def session_release(
    req: SessionReleaseRequest,
    request: Request,
    x_agent_name: Optional[str] = Header(default=None),
    x_agent_task: Optional[str] = Header(default=None),
    auth: bool = Depends(require_auth),
):
    global _session_active
    header_name, _header_task = _identity(x_agent_name, x_agent_task)
    name = (req.agent or "").strip() or header_name
    source = _client_ip(request)
    with _session_lock:
        _expire_session_locked()
        if _session_active is None:
            return {"ok": True, "session": _session_view(None), "message": "No active session."}
        holder = _session_active
        if name != "Owner" and name != "unknown" and name != holder["agent"]:
            _log_session("busy", name, req.reason or "", source=source)
            return _busy_response(holder)
        how = "owner stop" if name == "Owner" else "normal"
        _session_history.append(
            {
                "agent": holder["agent"],
                "task": holder["task"],
                "started_at": holder["started_at"],
                "ended_at": _now_iso(),
                "how": how,
            }
        )
        del _session_history[:-SESSION_HISTORY_MAX]
        _log_session("release", holder["agent"], holder["task"], how=how, source=source)
        avelo_core.TRACKER.finish(holder["agent"], "done")
        _remember_client_activity(holder.get("client_id") or "",
                                  holder["agent"], status="connected")
        if holder.get("session_type") == "one_session" and holder.get("client_id"):
            _expire_one_session_client(holder["client_id"])
        audit("session.release", holder["agent"], holder["task"], source, req.reason or "")
        _session_active = None
        return {"ok": True, "session": _session_view(None), "message": "Session released."}


@app.post("/session/heartbeat")
def session_heartbeat(
    req: SessionHeartbeatRequest,
    x_agent_name: Optional[str] = Header(default=None),
    x_agent_task: Optional[str] = Header(default=None),
    auth: bool = Depends(require_auth),
):
    header_name, _header_task = _identity(x_agent_name, x_agent_task)
    name = (req.agent or "").strip() or header_name
    with _session_lock:
        _expire_session_locked()
        if _session_active is None:
            raise HTTPException(status_code=409, detail="No active session. Claim a session first with POST /session/claim.")
        holder = _session_active
        if name != "unknown" and name != holder["agent"]:
            return _busy_response(holder)
        holder["last_active_at"] = _now_iso()
        holder["last_active_ts"] = time.time()
        if (req.task or "").strip():
            holder["task"] = req.task.strip()[:160]
        _log_session("heartbeat", holder["agent"], holder["task"])
        if (req.activity or "").strip():
            avelo_core.TRACKER.update_activity(
                holder["agent"], req.activity.strip(),
                source="agent")
        elif (req.task or "").strip():
            avelo_core.TRACKER.update(
                holder["agent"], holder.get("provider") or "",
                holder.get("model") or "", holder["task"], "working")
        return {"ok": True, "session": _session_view(holder)}


@app.get("/sessions")
def sessions(auth: dict = Depends(require_capability("inventory"))):
    with _session_lock:
        _expire_session_locked()
        return {"ok": True, "active": _session_view(_session_active), "history": list(reversed(_session_history)), "queue": []}


def do_mouse(req: MouseRequest) -> dict:
    user32 = _lazy_win32()
    if req.x is not None and req.y is not None:
        user32.SetCursorPos(int(req.x), int(req.y))
    if req.drag_x is not None and req.drag_y is not None and req.x is not None and req.y is not None:
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        steps = 20
        for index in range(1, steps + 1):
            next_x = int(req.x + (req.drag_x - req.x) * index / steps)
            next_y = int(req.y + (req.drag_y - req.y) * index / steps)
            user32.SetCursorPos(next_x, next_y)
            time.sleep(0.01)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    if req.scroll:
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, int(req.scroll) * 120, 0)
    if req.click:
        click = req.click.lower()
        down, up = {
            "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
            "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
            "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
        }.get(click, (None, None))
        if click == "double":
            for _ in range(2):
                user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        elif down is not None:
            user32.mouse_event(down, 0, 0, 0, 0)
            user32.mouse_event(up, 0, 0, 0, 0)
        else:
            raise HTTPException(status_code=400, detail="click must be left|right|middle|double")
    import ctypes

    point = ctypes.wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return {"ok": True, "position": [int(point.x), int(point.y)]}


def _vk_scan(user32, char):
    """VkKeyScanW: byte rendah VK, byte tinggi status modifier.

    Bit 1 Shift, 2 Ctrl, 4 Alt. Membuang byte tinggi membuat
    titik dua jadi titik koma dan huruf besar jadi kecil,
    jadi modifier harus ditekan bersama tombolnya.
    Hasil -1 berarti karakter tidak ada di layout keyboard.
    """
    scanned = user32.VkKeyScanW(ord(char))
    if scanned == -1 or scanned == 0xFFFF:
        return None, []
    modifiers = []
    if scanned & 0x0100:
        modifiers.append(0x10)  # VK_SHIFT
    if scanned & 0x0200:
        modifiers.append(0x11)  # VK_CONTROL
    if scanned & 0x0400:
        modifiers.append(0x12)  # VK_MENU (Alt)
    return scanned & 0xFF, modifiers


def do_keyboard(req: KeyboardRequest) -> dict:
    user32 = _lazy_win32()
    if req.text:
        # Periksa semua karakter dulu, jangan ketik separuh
        # lalu gagal. Isi teks tidak ditampilkan di error.
        plan = []
        unmapped = 0
        for char in req.text:
            if char in ("\n", "\r"):
                plan.append((VK["enter"], []))
                continue
            if char == "\t":
                plan.append((VK["tab"], []))
                continue
            vk, modifiers = _vk_scan(user32, char)
            if vk is None:
                unmapped += 1
            else:
                plan.append((vk, modifiers))
        if unmapped:
            raise HTTPException(
                status_code=400,
                detail="%d character(s) not on this keyboard layout"
                       % unmapped)
        for vk, modifiers in plan:
            for modifier in modifiers:
                user32.keybd_event(modifier, 0, 0, 0)
            user32.keybd_event(vk, 0, 0, 0)
            user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
            for modifier in reversed(modifiers):
                user32.keybd_event(modifier, 0, KEYEVENTF_KEYUP, 0)
    if req.keys:
        codes = []
        for key in req.keys:
            lowered = key.lower()
            if lowered in VK:
                codes.append((VK[lowered], []))
            elif len(key) == 1:
                vk, modifiers = _vk_scan(user32, key)
                if vk is None:
                    raise HTTPException(
                        status_code=400,
                        detail="key not on this keyboard layout")
                codes.append((vk, modifiers))
            else:
                raise HTTPException(status_code=400, detail="unknown key: %s" % key)
        pressed = []
        for vk, modifiers in codes:
            for modifier in modifiers:
                if modifier not in pressed:
                    user32.keybd_event(modifier, 0, 0, 0)
                    pressed.append(modifier)
            user32.keybd_event(vk, 0, 0, 0)
            pressed.append(vk)
        for vk in reversed(pressed):
            user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    return {"ok": True}


@app.post("/mouse")
def mouse(req: MouseRequest, session: dict = Depends(require_session_scope("gui"))):
    _enforce_session({"type": "mouse"}, session)
    try:
        result = do_mouse(req)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    audit("mouse", session["agent"], session["task"], session["source"], "x=%s y=%s click=%s" % (req.x, req.y, req.click))
    return result


@app.post("/keyboard")
def keyboard(req: KeyboardRequest, session: dict = Depends(require_session_scope("gui"))):
    _enforce_session({"type": "keyboard"}, session)
    try:
        result = do_keyboard(req)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    audit(
        "keyboard",
        session["agent"],
        session["task"],
        session["source"],
        "text_len=%d keys=%s" % (len(req.text or ""), req.keys),
    )
    return result



BATCH_ACTION_TYPES = {
    "mouse", "keyboard", "text", "keys", "wait_ms", "wait_ui",
    "click_element", "set_value", "invoke_element", "drag_path",
    "click_text", "find_text", "click_smart", "find_smart",
    "wait_text", "click_mark", "state_act",
}


def validate_batch_actions(actions: list[dict]) -> list[dict]:
    if not isinstance(actions, list) or not actions:
        raise ValueError("actions harus list tidak kosong")
    if len(actions) > 100:
        raise ValueError("actions maksimal 100")
    normalized = []
    for index, action in enumerate(actions):
        if not isinstance(action, dict):
            raise ValueError(f"actions[{index}] harus object")
        kind = str(action.get("type") or "").strip().lower()
        if kind not in BATCH_ACTION_TYPES:
            raise ValueError(f"actions[{index}].type tidak dikenal: {kind}")
        item = dict(action)
        item["type"] = kind
        if kind == "wait_ms":
            ms = int(item.get("ms", item.get("wait_ms", 0)))
            if ms < 0 or ms > 60000:
                raise ValueError(f"actions[{index}].ms harus 0 sampai 60000")
            item["ms"] = ms
        if kind in {"text", "set_value"} and not isinstance(item.get("value", item.get("text", "")), str):
            raise ValueError(f"actions[{index}].value harus string")
        if kind == "keys" and not isinstance(item.get("keys"), list):
            raise ValueError(f"actions[{index}].keys harus list")
        if kind == "drag_path":
            try:
                item = validate_drag_path(item)
            except ValueError as exc:
                raise ValueError(f"actions[{index}]: {exc}")
        retries = item.get("retries", 0)
        try:
            retries = int(retries)
        except (TypeError, ValueError):
            raise ValueError(f"actions[{index}].retries harus angka bulat")
        if retries < 0 or retries > 2:
            raise ValueError(f"actions[{index}].retries harus 0 sampai 2")
        item["retries"] = retries
        normalized.append(item)
    return normalized


def _ui_query_from_action(action: dict) -> dict:
    query = dict(action.get("query") or {})
    for key in ("id", "element_id", "name", "name_contains", "element_name_contains",
                "automation_id", "element_automation_id", "role", "class_name",
                "window_title", "exact"):
        if key in action and key not in query:
            query[key] = action[key]
    return query


def _click_element(query: dict) -> dict:
    found = ui_automation.find_elements(query)
    if not found["matches"]:
        raise HTTPException(status_code=404, detail="Element tidak ditemukan")
    element = found["matches"][0]
    center = element["center"]
    result = do_mouse(MouseRequest(x=center["x"], y=center["y"], click="left"))
    return {"ok": True, "source": found["source"], "element": element, "mouse": result}


def _execute_one_action(action: dict) -> dict:
    kind = action["type"]
    if kind == "mouse":
        return do_mouse(MouseRequest(**{k: action.get(k) for k in
            ("x", "y", "click", "scroll", "drag_x", "drag_y") if k in action}))
    if kind == "drag_path":
        return do_drag_path(action)
    if kind == "keyboard":
        return do_keyboard(KeyboardRequest(text=action.get("text"), keys=action.get("keys")))
    if kind == "text":
        return do_keyboard(KeyboardRequest(text=str(action.get("value", action.get("text", "")))))
    if kind == "keys":
        return do_keyboard(KeyboardRequest(keys=list(action.get("keys") or [])))
    if kind == "wait_ms":
        time.sleep(action["ms"] / 1000.0)
        return {"ok": True, "waited_ms": action["ms"]}
    if kind == "wait_ui":
        condition = dict(action.get("condition") or {})
        for key in ("window_title_contains", "element_name_contains",
                    "element_automation_id", "screen_stable_ms"):
            if key in action and key not in condition:
                condition[key] = action[key]
        result = ui_automation.wait_for_ui(
            condition,
            timeout_ms=int(action.get("timeout_ms", 10000)),
            poll_ms=int(action.get("poll_ms", 250)),
            frame_hash_provider=lambda: frame_hash(capture_jpeg(quality=45)),
        )
        if not result.get("ok"):
            raise HTTPException(status_code=408, detail="wait_ui timeout")
        return result
    if kind == "click_element":
        return _click_element(_ui_query_from_action(action))
    if kind == "set_value":
        return ui_automation.set_element_value(
            _ui_query_from_action(action),
            str(action.get("value", action.get("text", ""))),
        )
    if kind == "invoke_element":
        return ui_automation.invoke_element(_ui_query_from_action(action))
    if kind in {"find_text", "click_text"}:
        req = FindTextRequest(
            text=str(action.get("text") or action.get("name") or ""),
            region=action_region(action), exact=bool(action.get("exact")),
            occurrence=action.get("occurrence"))
        result = _ocr_find(req)
        if kind == "find_text":
            return result
        return _click_detection(result)
    if kind == "wait_text":
        req = FindTextRequest(
            text=str(action.get("text") or action.get("name") or ""),
            region=action_region(action), exact=bool(action.get("exact")))
        waited = safety.wait_until(
            lambda: _ocr_find(req),
            lambda result: bool(result.get("ok")),
            timeout_ms=int(action.get("timeout_ms", 10000)),
            poll_ms=int(action.get("poll_ms", 500)))
        if not waited["ok"]:
            raise HTTPException(status_code=408,
                                detail="wait_text timeout")
        return waited
    if kind == "click_mark":
        item = safety.resolve_mark(_LAST_MARKS, action.get("mark") or 0)
        if not item:
            raise HTTPException(
                status_code=404,
                detail="Mark tidak ditemukan. Ambil Set-of-Mark dulu.")
        center = item["center"]
        mouse = do_mouse(MouseRequest(
            x=center["x"], y=center["y"],
            click=str(action.get("click") or "left")))
        return {"ok": True, "mark": item, "mouse": mouse}
    if kind == "state_act":
        result = _live_engine().act(
            action.get("snapshot_id"), action.get("ref"),
            action.get("action") or "click",
            value=action.get("value", action.get("text")),
            require_settled=bool(action.get("require_settled", True)),
            verify=action.get("verify"))
        if not result.get("ok"):
            raise HTTPException(status_code=409, detail=result)
        return result
    if kind in {"find_smart", "click_smart"}:
        req = DetectRequest(
            text=str(action.get("text") or action.get("name") or ""),
            region=action_region(action), exact=bool(action.get("exact")),
            occurrence=action.get("occurrence"),
            layers=action.get("layers"),
            window_title=action.get("window_title"))
        result = _detect_find(req)
        if kind == "find_smart":
            return result
        return _click_detection(result)
    raise ValueError(kind)  # pragma: no cover - validated above


def execute_batch(actions: list[dict], stop_on_error: bool = True) -> dict:
    normalized = validate_batch_actions(actions)
    results = []
    batch_started = time.time()
    for index, action in enumerate(normalized):
        kind = action["type"]
        max_retries = int(action.get("retries") or 0)
        started = time.time()
        retries_used = 0
        while True:
            try:
                result = _execute_one_action(action)
                verdict = safety.verify_step(
                    result, action.get("verify"))
                if not verdict["passed"]:
                    raise ValueError(
                        "verifier gagal: " + "; ".join(
                            verdict["problems"]))
                if isinstance(result, dict):
                    result = {**result, "verifier": verdict}
                results.append({"index": index, "type": kind, "ok": True,
                                "elapsed_ms": round((time.time() - started) * 1000, 1),
                                "retries": retries_used,
                                "result": result})
                break
            except Exception as exc:
                if retries_used < max_retries:
                    retries_used += 1
                    continue
                detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
                results.append({"index": index, "type": kind, "ok": False,
                                "elapsed_ms": round((time.time() - started) * 1000, 1),
                                "retries": retries_used,
                                "error": str(detail)[:500]})
                break
        if stop_on_error and not results[-1]["ok"]:
            break
    ok = all(item["ok"] for item in results) and len(results) == len(normalized)
    metrics = summarize_metrics(results)
    metrics["wall_ms"] = round((time.time() - batch_started) * 1000, 1)
    return {"ok": ok, "results": results, "completed": len(results),
            "total": len(normalized), "metrics": metrics}


@app.post("/actions/batch")
def actions_batch(req: BatchRequest, session: dict = Depends(require_session_scope("gui"))):
    _enforce_session({"type": "batch"}, session)
    try:
        result = execute_batch(req.actions, stop_on_error=req.stop_on_error)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    types = ",".join(str(item.get("type")) for item in req.actions)
    drag_points = sum(len(item.get("points") or []) for item in req.actions
                      if isinstance(item, dict) and item.get("type") == "drag_path")
    audit("actions.batch", session["agent"], session["task"], session["source"],
          f"count={len(req.actions)} types={types} drag_points={drag_points} "
          f"total_ms={result['metrics']['total_ms']}",
          result="ok" if result["ok"] else "error")
    if req.task_id:
        try:
            TASK_STORE.record_metrics(req.task_id, result["metrics"])
        except Exception as exc:
            result["metrics_recorded"] = False
            result["metrics_error"] = str(exc)[:300]
        else:
            result["metrics_recorded"] = True
    return result


@app.get("/ui/tree")
def ui_tree(max_depth: int = 6, max_elements: int = 500, window_title: str = "",
            session: dict = Depends(require_session_scope("gui"))):
    _track_current("read_screen")
    try:
        return ui_automation.get_tree(max_depth=max_depth, max_elements=max_elements,
                                      window_title=window_title)
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))


@app.post("/ui/find")
def ui_find(req: UiQueryRequest, session: dict = Depends(require_session_scope("gui"))):
    _track_current("read_screen")
    try:
        return ui_automation.find_elements(req.model_dump(exclude_none=True),
                                           max_depth=req.max_depth, max_elements=req.max_elements)
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))


@app.post("/ui/click")
def ui_click(req: UiQueryRequest, session: dict = Depends(require_session_scope("gui"))):
    _enforce_session({"type": "ui.click"}, session)
    try:
        result = _click_element(req.model_dump(exclude_none=True))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    audit("ui.click", session["agent"], session["task"], session["source"],
          "name=%s automation_id=%s" % (req.name or req.name_contains or "", req.automation_id or ""))
    return result


@app.post("/ui/set-value")
def ui_set_value(req: UiQueryRequest, session: dict = Depends(require_session_scope("gui"))):
    _enforce_session({"type": "ui.set-value"}, session)
    if req.value is None:
        raise HTTPException(status_code=400, detail="value wajib diisi")
    try:
        result = ui_automation.set_element_value(req.model_dump(exclude_none=True), req.value)
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    audit("ui.set_value", session["agent"], session["task"], session["source"],
          "name=%s automation_id=%s value_len=%d" % (
              req.name or req.name_contains or "", req.automation_id or "", len(req.value)))
    return result


@app.post("/ui/invoke")
def ui_invoke(req: UiQueryRequest, session: dict = Depends(require_session_scope("gui"))):
    _enforce_session({"type": "ui.invoke"}, session)
    try:
        result = ui_automation.invoke_element(req.model_dump(exclude_none=True))
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    audit("ui.invoke", session["agent"], session["task"], session["source"],
          "name=%s automation_id=%s" % (req.name or req.name_contains or "", req.automation_id or ""))
    return result


@app.post("/ui/wait")
def ui_wait(req: UiWaitRequest, session: dict = Depends(require_session_scope("gui"))):
    _track_current("wait")
    condition = req.model_dump(exclude_none=True)
    timeout_ms = int(condition.pop("timeout_ms", 10000))
    poll_ms = int(condition.pop("poll_ms", 250))
    try:
        return ui_automation.wait_for_ui(
            condition, timeout_ms=timeout_ms, poll_ms=poll_ms,
            frame_hash_provider=lambda: frame_hash(capture_jpeg(quality=45)),
        )
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))


def _ocr_find(req: FindTextRequest) -> dict:
    """OCR wilayah layar lalu cari teks. Kandidat ganda tidak ditebak."""
    try:
        image, meta = capture_image_region(req.resolved_region())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    try:
        # Layar besar dibagi tile bila perlu, kata pendek
        # diperbesar, varian kontras/invert jadi cadangan.
        parsed, ocr_info = ocr_windows.recognize_screen_image(
            image, offset_x=meta["x"], offset_y=meta["y"],
            query=req.text, exact=req.exact)
    except ocr_windows.OcrUnavailable as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    candidates = ocr_windows.find_text(parsed, req.text, exact=req.exact)
    result = {
        "ok": bool(candidates), "path": "ocr", "source": "ocr",
        "query": req.text, "region": meta, "scale": ocr_info["scale"],
        "ocr_attempts": ocr_info["attempts"], "tiles": ocr_info["tiles"],
        "language": parsed.get("language"),
        "candidates": candidates, "count": len(candidates),
        "text_preview": (parsed.get("text") or "")[:1000],
        "untrusted_content": _scan_untrusted(
            parsed.get("text") or "", source="ocr"),
    }
    if candidates:
        try:
            chosen = ocr_windows.choose_candidate(candidates, req.occurrence)
        except ocr_windows.AmbiguousText as exc:
            result["ambiguous"] = True
            result["error"] = str(exc)
        except LookupError as exc:
            result["ok"] = False
            result["error"] = str(exc)
        else:
            result["match"] = chosen
            result["center"] = chosen["center"]
    return result


def _detect_find(req: DetectRequest) -> dict:
    """Lapisan berurutan: CDP, UI tree, OCR, screenshot manual."""
    def cdp_provider():
        result = browser_cdp.cdp_elements(req.text, exact=req.exact)
        return {"active": result.get("active"), "matches": result.get("elements") or [],
                "hint": result.get("hint") or ""}

    def ui_provider():
        query = {"name": req.text, "exact": req.exact,
                 "window_title": req.window_title or ""}
        result = ui_automation.find_elements(query, max_depth=12, max_elements=2000)
        return {"matches": result.get("matches") or [],
                "hint": "source=%s" % result.get("source")}

    def ocr_provider():
        result = _ocr_find(FindTextRequest(
            text=req.text, region=req.resolved_region(), exact=req.exact))
        return {"matches": result.get("candidates") or []}

    started = time.monotonic()
    if performance.flag("AVELO_PARALLEL_DETECT", True):
        result = detection.parallel_layered_find(
            req.text, exact=req.exact, occurrence=req.occurrence,
            layers=req.layers, cdp_provider=cdp_provider,
            ui_provider=ui_provider, ocr_provider=ocr_provider)
    else:
        result = detection.layered_find(
            req.text, exact=req.exact, occurrence=req.occurrence,
            layers=req.layers, cdp_provider=cdp_provider,
            ui_provider=ui_provider, ocr_provider=ocr_provider)
    performance.METRICS.record(
        "detection", (time.monotonic() - started) * 1000)
    return result


def _click_detection(result: dict) -> dict:
    if result.get("ambiguous"):
        raise HTTPException(status_code=409, detail={
            "ok": False, "error": "ambiguous", "path": result.get("path"),
            "candidates": result.get("candidates") or [],
            "message": result.get("error")})
    center = result.get("center") or (result.get("match") or {}).get("center")
    if not result.get("ok") or not center:
        raise HTTPException(status_code=404, detail={
            "ok": False, "error": "not_found", "path": result.get("path"),
            "attempts": result.get("attempts") or [],
            "candidates": result.get("candidates") or [],
            "message": result.get("error") or "Tidak ditemukan."})
    mouse = do_mouse(MouseRequest(x=int(center["x"]), y=int(center["y"]), click="left"))
    return {"ok": True, "path": result.get("path"),
            "attempts": result.get("attempts") or [],
            "match": result.get("match"), "center": center, "mouse": mouse}


@app.get("/ocr/status")
def ocr_status(session: dict = Depends(require_session_scope("gui"))):
    return {"ok": True, **ocr_windows.ocr_status()}


@app.post("/ui/find-text")
def ui_find_text(req: FindTextRequest, session: dict = Depends(require_session_scope("gui"))):
    _require_license_feature("ocr")
    result = _ocr_find(req)
    audit("ui.find_text", session["agent"], session["task"], session["source"],
          "path=ocr count=%d" % result["count"],
          result="ok" if result["ok"] else "not_found")
    return result


@app.post("/ui/click-text")
def ui_click_text(req: FindTextRequest, session: dict = Depends(require_session_scope("gui"))):
    _require_license_feature("ocr")
    _enforce_session({"type": "ui.click_text"}, session)
    result = _click_detection(_ocr_find(req))
    audit("ui.click_text", session["agent"], session["task"], session["source"],
          "path=ocr x=%d y=%d" % (result["center"]["x"], result["center"]["y"]))
    return result


@app.post("/detect/find")
def detect_find(req: DetectRequest, session: dict = Depends(require_session_scope("gui"))):
    _require_license_feature("layered_detection")
    result = _detect_find(req)
    audit("detect.find", session["agent"], session["task"], session["source"],
          "path=%s ok=%s" % (result.get("path"), result.get("ok")),
          result="ok" if result.get("ok") else "not_found")
    return result


@app.post("/detect/click")
def detect_click(req: DetectRequest, session: dict = Depends(require_session_scope("gui"))):
    _require_license_feature("layered_detection")
    _enforce_session({"type": "detect.click"}, session)
    result = _click_detection(_detect_find(req))
    audit("detect.click", session["agent"], session["task"], session["source"],
          "path=%s x=%d y=%d" % (result.get("path"),
                                 result["center"]["x"], result["center"]["y"]))
    return result


@app.get("/browser/cdp")
def browser_cdp_status(session: dict = Depends(require_session_scope("gui"))):
    return {"ok": True, **browser_cdp.detect_cdp()}


@app.post("/browser/elements")
def browser_elements(req: FindTextRequest,
                     session: dict = Depends(require_session_scope("gui"))):
    result = browser_cdp.cdp_elements(req.text, exact=req.exact)
    audit("browser.elements", session["agent"], session["task"], session["source"],
          "active=%s count=%d" % (result.get("active"), result.get("count") or 0))
    return result


@app.post("/screen/hash")
def screen_hash(req: ScreenHashRequest,
                session: dict = Depends(require_session_scope("gui"))):
    try:
        return region_hash(req.resolved_region(), quality=req.quality)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))


@app.post("/screen/wait-change")
def screen_wait_change(req: ScreenWaitRequest,
                       session: dict = Depends(require_session_scope("gui"))):
    try:
        result = wait_region_change(
            req.resolved_region(), previous_hash=req.previous_hash,
            timeout_ms=req.timeout_ms, poll_ms=req.poll_ms)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    audit("screen.wait_change", session["agent"], session["task"],
          session["source"], "changed=%s attempts=%d"
          % (result.get("changed"), result.get("attempts") or 0))
    return result


@app.post("/shell")
def shell(req: ShellRequest, session: dict = Depends(require_session_scope("shell"))):
    _enforce_session({"type": "shell", "command": req.command}, session)
    _enforce_allowlist("command", safety.command_name(req.command))
    lowered = req.command.strip().lower()
    for blocked in BLOCKED_SHELL:
        if blocked in lowered:
            audit("shell", session["agent"], session["task"], session["source"], req.command, result="blocked")
            raise HTTPException(status_code=403, detail="Blocked command pattern: %r" % blocked)
    command = (
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", req.command]
        if IS_WINDOWS
        else ["bash", "-lc", req.command]
    )
    result = run_bounded(command, timeout=req.timeout)
    if result["stderr"] == "timeout" and result["exit_code"] is None:
        audit("shell", session["agent"], session["task"], session["source"], req.command, result="timeout")
        raise HTTPException(status_code=504, detail="Command timed out after %ds" % req.timeout)
    audit(
        "shell",
        session["agent"],
        session["task"],
        session["source"],
        "sha256=%s command=%s" % (hashlib.sha256(req.command.encode()).hexdigest()[:12], req.command),
        result="exit=%s" % result["exit_code"],
    )
    return {"ok": True, "exit_code": result["exit_code"], "stdout": result["stdout"], "stderr": result["stderr"]}


@app.post("/apps/launch")
def launch(req: LaunchRequest, session: dict = Depends(require_session_scope("gui"))):
    _enforce_session({"type": "apps.launch", "name": req.name}, session)
    _enforce_allowlist("app", safety.command_name(req.name))
    try:
        if IS_WINDOWS:
            subprocess.Popen(
                ["cmd", "/c", "start", "", req.name, req.args or ""],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **hidden_subprocess_kwargs(),
            )
        else:
            subprocess.Popen(req.name.split() + ([req.args] if req.args else []), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **hidden_subprocess_kwargs())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit("apps.launch", session["agent"], session["task"], session["source"], "%s %s" % (req.name, req.args or ""))
    return {"ok": True, "launched": req.name}


@app.post("/processes/kill")
def kill_process(req: ProcessKillRequest, session: dict = Depends(require_session_scope("admin"))):
    _enforce_session({"type": "processes.kill"}, session)
    if req.pid in {os.getpid(), os.getppid(), 0, 1, 4}:
        raise HTTPException(status_code=403, detail="PID ini dilindungi.")
    if IS_WINDOWS:
        result = run_bounded(["taskkill", "/PID", str(req.pid), "/T", "/F"], timeout=15)
    else:
        result = run_bounded(["kill", "-TERM", str(req.pid)], timeout=15)
    audit("processes.kill", session["agent"], session["task"], session["source"], "pid=%d" % req.pid, result=str(result["exit_code"]))
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["stderr"] or result["stdout"] or "Gagal menghentikan proses.")
    return {"ok": True, "pid": req.pid}


@app.post("/services/control")
def control_service(req: ServiceControlRequest, session: dict = Depends(require_session_scope("admin"))):
    _enforce_session({"type": "services.control",
                      "command": "%s service %s" % (req.action, req.name)}, session)
    if not re.fullmatch(r"[A-Za-z0-9_.@\- ]+", req.name):
        raise HTTPException(status_code=400, detail="Nama service tidak valid.")
    if IS_WINDOWS:
        if req.action == "restart":
            first = run_bounded(["sc.exe", "stop", req.name], timeout=30)
            second = run_bounded(["sc.exe", "start", req.name], timeout=30)
            result = second if second["ok"] else first
        else:
            result = run_bounded(["sc.exe", req.action, req.name], timeout=30)
    else:
        result = run_bounded(["systemctl", req.action, req.name], timeout=30)
    audit(
        "services.control",
        session["agent"],
        session["task"],
        session["source"],
        "%s %s" % (req.action, req.name),
        result=str(result["exit_code"]),
    )
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["stderr"] or result["stdout"] or "Gagal mengontrol service.")
    return {"ok": True, "name": req.name, "action": req.action}


@app.post("/network/diagnose")
def network_diagnose(req: NetworkDiagnoseRequest, auth: dict = Depends(require_capability("inventory"))):
    result = {
        "ok": True,
        "hostname": platform.node(),
        "tailscale_ip": TAILSCALE_IP,
        "local_ips": _local_ips(),
        "bind_host": HOST,
        "bind_mode": BIND_MODE,
    }
    if req.target:
        if not re.fullmatch(r"[A-Za-z0-9.\-:]+", req.target):
            raise HTTPException(status_code=400, detail="Target tidak valid.")
        try:
            result["resolved_ips"] = sorted({item[4][0] for item in socket.getaddrinfo(req.target, None)})
        except OSError as exc:
            result["resolved_ips"] = []
            result["dns_error"] = str(exc)
        ping = ["ping", "-n", "2", req.target] if IS_WINDOWS else ["ping", "-c", "2", "-W", "2", req.target]
        result["ping"] = run_bounded(ping, timeout=8)
        if req.port:
            started = time.time()
            try:
                with socket.create_connection((req.target, req.port), timeout=3):
                    result["tcp"] = {"ok": True, "port": req.port, "seconds": round(time.time() - started, 3)}
            except OSError as exc:
                result["tcp"] = {"ok": False, "port": req.port, "error": str(exc)}
    return result


def _resolve_inside_root(path_str: str) -> Path:
    path = Path(path_str).expanduser()
    if not path.is_absolute():
        path = ALLOWED_ROOTS[0] / path
    path = path.resolve()
    if not any(path == root.resolve() or path.is_relative_to(root.resolve()) for root in ALLOWED_ROOTS):
        raise HTTPException(status_code=403, detail="Path is outside the allowed roots")
    return path


@app.get("/files")
def list_files(path: str = "", auth: dict = Depends(require_capability_scope("file", "file"))):
    target = _resolve_inside_root(path or str(ALLOWED_ROOTS[0]))
    if not target.exists():
        raise HTTPException(status_code=404, detail="Path not found")
    if target.is_file():
        return {"path": str(target), "is_file": True, "size": target.stat().st_size}
    items = []
    for child in sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower())):
        try:
            items.append(
                {
                    "name": child.name,
                    "path": str(child),
                    "is_dir": child.is_dir(),
                    "size": child.stat().st_size if child.is_file() else 0,
                }
            )
        except OSError:
            continue
    return {"path": str(target), "is_dir": True, "items": items, "allowed_roots": [str(path) for path in ALLOWED_ROOTS]}


@app.get("/files/download")
def download_file(path: str, request: Request, auth: dict = Depends(require_capability_scope("file", "file"))):
    target = _resolve_inside_root(path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    audit("files.download", "unknown", "", _client_ip(request), str(target))
    return StreamingResponse(
        target.open("rb"),
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="%s"' % target.name},
    )


@app.post("/files/upload")
async def upload_file(path: str = "", file: UploadFile = File(...), session: dict = Depends(require_session_scope("file"))):
    _enforce_session({"type": "files.upload"}, session)
    target_dir = _resolve_inside_root(path or str(ALLOWED_ROOTS[0]))
    if not target_dir.is_dir():
        raise HTTPException(status_code=400, detail="Upload target must be a directory inside an allowed root")
    destination = target_dir / Path(file.filename or "upload.bin").name
    total = 0
    try:
        with destination.open("wb") as handle:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    handle.close()
                    destination.unlink(missing_ok=True)
                    raise HTTPException(status_code=413, detail="File terlalu besar. Batas 50 MB.")
                handle.write(chunk)
    except HTTPException:
        raise
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    audit("files.upload", session["agent"], session["task"], session["source"], "%s (%d bytes)" % (destination, total))
    return {"ok": True, "path": str(destination), "size": total,
            "sha256": digest, "allowed_roots": [
                str(path) for path in ALLOWED_ROOTS]}



class EmergencyStopRequest(BaseModel):
    reason: str = Field(default="", max_length=200)


@app.get("/emergency-stop")
def emergency_stop_status(auth: dict = Depends(
        require_capability("status"))):
    return {"ok": True, **EMERGENCY_STOP.status(),
            "hotkey": safety.HOTKEY_LABEL}


@app.post("/emergency-stop")
def emergency_stop_trigger(req: EmergencyStopRequest, request: Request,
                           authorization: Optional[str] = Header(
                               default=None),
                           auth: dict = Depends(require_auth)):
    if not (_loopback_master(request, authorization)
            or _is_owner_or_admin(auth)):
        raise HTTPException(
            status_code=403,
            detail="Hanya pemilik atau admin yang boleh emergency stop.")
    status = EMERGENCY_STOP.trigger(req.reason)
    global _session_active
    with _session_lock:
        if _session_active:
            _log_session("emergency stop", _session_active.get("agent"),
                         _session_active.get("task"),
                         how="emergency stop", source=_client_ip(request))
            _session_active = None
    audit("emergency_stop", auth.get("name") or "Owner", "",
          _client_ip(request), req.reason[:200], result="blocked")
    flush_audit()
    return {"ok": True, **status, "hotkey": safety.HOTKEY_LABEL}


@app.post("/emergency-stop/clear")
def emergency_stop_clear(request: Request,
                         authorization: Optional[str] = Header(
                             default=None)):
    # Membersihkan hanya dari laptop ini, bukan jarak jauh.
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Emergency stop hanya dibersihkan pemilik "
                   "dari laptop ini.")
    status = EMERGENCY_STOP.clear()
    audit("emergency_stop.clear", "Owner", "", _client_ip(request))
    return {"ok": True, **status}



def _allowlist_detail() -> str:
    summary = safety.allowlist_summary(CONFIG,
                                       effective_roots=ALLOWED_ROOTS)
    configured = sum(1 for value in summary.values() if value)
    folders = summary.get("folder") or 0
    return "%d/5 configured, %d %s" % (
        configured, folders, "folder" if folders == 1 else "folders")

@app.get("/doctor")
def doctor(auth: dict = Depends(require_capability("status"))):
    """Satu cek kesiapan: lisensi, emergency, allowlist, OCR."""
    info = license_client.status()
    checks = [
        {"name": "version", "ok": True, "detail": VERSION},
        {"name": "license", "ok": True, "detail": info["tier"]},
        {"name": "security_mode", "ok": True,
         "detail": _security_mode_state()["mode"]},
        {"name": "emergency_stop", "ok": not EMERGENCY_STOP.active,
         "detail": safety.HOTKEY_LABEL},
        {"name": "tailscale", "ok": bool(TAILSCALE_IP),
         "detail": TAILSCALE_IP or "not detected"},
        {"name": "admin", "ok": is_admin(), "detail": str(is_admin())},
        {"name": "ocr", "ok": bool(
            ocr_windows.ocr_status().get("available")),
         "detail": str(ocr_windows.ocr_status().get("engine") or "")},
        {"name": "allowlist", "ok": True,
         "detail": _allowlist_detail()},
        {"name": "file_roots", "ok": bool(ALLOWED_ROOTS),
         "detail": "%d folder" % len(ALLOWED_ROOTS)},
        {"name": "ram", "ok": avelo_core.process_rss_mb() < 250,
         "detail": ("agent: %.1f MB" % avelo_core.process_rss_mb()
                    if avelo_core.process_rss_mb() else "-")},
        {"name": "request_signing", "ok": True,
         "detail": "HMAC-SHA256, Bearer loopback saja"},
        {"name": "dpapi", "ok": crypto_hardening.dpapi_available(),
         "detail": crypto_hardening.dpapi_status()["detail"]},
        {"name": "integrity", "ok": _integrity_state()["ok"],
         "detail": _integrity_state()["detail"]},
        {"name": "transport", "ok": BIND_MODE == "tailscale",
         "detail": ("Tailscale WireGuard" if BIND_MODE == "tailscale"
                    else BIND_MODE)},
        {"name": "performance", "ok": True,
         "detail": "optimistic=%s adaptive=%s parallel=%s audit_q=%d"
                   % (performance.flags()["optimistic"],
                      performance.flags()["adaptive_settle"],
                      performance.flags()["parallel_detect"],
                      (_AUDIT_WRITER.stats()["queued"]
                       if _AUDIT_WRITER else 0))},
    ]
    return {"ok": all(c["ok"] for c in checks), "checks": checks,
            "account": info["tier"], "features": info["features"],
            "ram_mb": avelo_core.process_rss_mb(),
            "ram_process": "agent",
            "performance": {
                "flags": performance.flags(),
                "latency": performance.METRICS.summary(),
                "audit": (_AUDIT_WRITER.stats()
                          if _AUDIT_WRITER else {"queued": 0}),
            }}


@app.get("/metrics/latency")
def metrics_latency(auth: dict = Depends(
        require_capability("status"))):
    """Latensi per tahap dan counter cache. Tanpa isi layar."""
    engine = _LIVE_ENGINE
    return {
        "ok": True, "version": VERSION,
        "flags": performance.flags(),
        "latency": performance.METRICS.summary(),
        "counters": performance.COUNTERS.summary(),
        "ocr_timeout_ms": performance.ocr_timeout_ms(),
        "live_state": (engine.performance_stats()
                       if engine is not None else None),
        "audit": (_AUDIT_WRITER.stats()
                  if _AUDIT_WRITER else {"queued": 0}),
    }


class GuardScanRequest(BaseModel):
    text: str = Field(max_length=20000)
    source: str = Field(default="screen", max_length=40)


@app.post("/guard/scan")
def guard_scan(req: GuardScanRequest,
               session: dict = Depends(require_session_scope("gui"))):
    _require_license_feature("layered_detection")
    return {"ok": True, **_scan_untrusted(req.text, req.source)}


@app.post("/ui/marks")
def ui_marks(req: UiQueryRequest,
             session: dict = Depends(require_session_scope("gui"))):
    """Set-of-Mark: elemen UI bernomor untuk dipilih agent."""
    _require_license_feature("layered_detection")
    global _LAST_MARKS
    # Set-of-Mark adaptif dari elemen terstruktur live state.
    # Nomor menunjuk ref snapshot, bukan detektor model baru.
    result = _live_engine().marks(
        limit=60, sources=("uia",), max_depth=req.max_depth,
        max_elements=req.max_elements)
    _LAST_MARKS = result["marks"]
    audit("ui.marks", session["agent"], session["task"],
          session["source"], "count=%d" % len(_LAST_MARKS))
    return {"ok": True, "marks": _LAST_MARKS,
            "count": len(_LAST_MARKS),
            "snapshot_id": result["snapshot_id"],
            "untrusted_content": result["untrusted_content"]}



# --- Live state 1.9.6 ---------------------------------------------------
# Struktur layar lebih dulu, screenshot jalan terakhir. Provider
# memakai UI Automation, CDP, OCR, dan capture yang sudah ada.
_LIVE_ENGINE = None


def _cdp_opted_in() -> bool:
    return bool(CONFIG.get("cdp_opt_in")) or \
        os.environ.get("AVELO_CDP_OPT_IN", "").strip() == "1"


def _live_uia(max_depth, max_elements):
    return ui_automation.live_tree(
        max_depth=max_depth, max_elements=max_elements, timeout=20)


def _live_cdp():
    if not _cdp_opted_in():
        return {"elements": [], "error": "cdp_not_opted_in"}
    result = browser_cdp.accessibility_tree()
    if not result.get("ok"):
        return {"elements": [],
                "error": result.get("hint") or "cdp_unavailable"}
    elements = live_state.cdp_ax_elements(
        result.get("nodes") or [], url=result.get("url") or "")
    return {"elements": elements,
            "window": {"title": result.get("title") or "",
                       "process": "browser"}}


def _live_ocr(regions):
    """OCR hanya daerah berubah sesudah mask popup.

    Daerah kosong berarti tidak OCR. Satu lintasan per daerah,
    tanpa tiling dan varian cadangan, batas daerah dan waktu
    jelas. Benchmark: OCR jendela penuh 12,69 detik.
    """
    targets = list(regions or [])
    out = []
    started = time.monotonic()
    for region in targets[:live_state.MAX_OCR_REGIONS]:
        if out and time.monotonic() - started > 4.0:
            break
        capture_region = None
        if region:
            capture_region = {
                "x": region.get("x", region.get("left", 0)),
                "y": region.get("y", region.get("top", 0)),
                "width": region.get("w", region.get("width", 0)),
                "height": region.get("h", region.get("height", 0)),
            }
        image, meta = capture_image_region(capture_region)
        parsed = ocr_windows.recognize_region_image(
            image, offset_x=meta["x"], offset_y=meta["y"])
        out += live_state.ocr_elements(
            parsed, regions=[region] if region else None)
        if len(out) >= live_state.MAX_OCR_ELEMENTS:
            break
    return out[:live_state.MAX_OCR_ELEMENTS]


def _live_frame():
    image, _meta = capture_image_region(None)
    gray = image.convert("L")
    return gray.width, gray.height, gray.tobytes()


def _element_center(element):
    bounds = element.get("bounds") or {}
    return (int(bounds.get("x") or 0) + int(bounds.get("w") or 0) // 2,
            int(bounds.get("y") or 0) + int(bounds.get("h") or 0) // 2)


def _element_query(element):
    return {
        "automation_id": element.get("automation_id") or "",
        "runtime_id": element.get("runtime_id") or "",
        "name": element.get("name") or "",
        "role": element.get("role") or "",
        "window_title": element.get("_window_title")
        or element.get("window_title") or "",
        "bounds": element.get("bounds") or {},
        "exact": True,
    }


def _read_back_value(element):
    """Baca balik nilai elemen yang sama, runtime id lebih dulu.

    Query exact nama+runtime sekaligus rapuh. Urutan: runtime
    id saja, automation id+peran, nama+peran+bounds, lalu pohon
    segar dicocokkan sidik jari. Ketemu nilai beda berarti
    berhenti, itu hasil asli. Tidak ketemu berarti None.
    """
    queries = []
    if element.get("runtime_id"):
        queries.append({"runtime_id": element["runtime_id"],
                        "exact": True})
    if element.get("automation_id"):
        queries.append({
            "automation_id": element["automation_id"],
            "role": element.get("role") or "", "exact": True})
    queries.append({
        "name": element.get("name") or "",
        "role": element.get("role") or "",
        "window_title": element.get("window_title") or "",
        "bounds": element.get("bounds") or {}, "exact": True})
    for query in queries:
        try:
            result = ui_automation.read_element_value(query)
        except Exception:
            continue
        if isinstance(result, dict) and \
                result.get("value") is not None:
            return result.get("value")
    try:
        tree = ui_automation.live_tree(max_depth=8, max_elements=140)
        match = ui_automation.match_readback_element(
            tree.get("elements") or [], element)
        if match is not None and not match.get("is_password"):
            return match.get("value")
    except Exception:
        pass
    return None


def _live_executor(element, action, value):
    """Jalankan aksi terstruktur. Pola UIA lebih dulu, koordinat
    terverifikasi hanya sebagai fallback."""
    bounds = element.get("bounds") or {}
    has_bounds = bool(bounds.get("w") and bounds.get("h"))
    source = element.get("source") or "uia"
    if source == "cdp" and action in (
            "click", "right_click", "double_click", "focus",
            "scroll_to", "scroll", "select", "toggle"):
        # Klik web lewat Input CDP di koordinat viewport, terikat
        # backend node id ref ini. Bounds nol tetap tidak diklik,
        # kecuali scroll halaman yang memakai tengah viewport.
        if not has_bounds and action != "scroll":
            return {"ok": False, "error": "no_bounds",
                    "message": "Elemen web tanpa bounds nyata. "
                               "Tidak diklik buta."}
        cdp_action = "click" if action in ("select", "toggle") \
            else action
        result = browser_cdp.element_action(
            element.get("automation_id"), cdp_action, value=value,
            url=element.get("url") or "")
        if not result.get("ok") and not result.get("error"):
            result["error"] = "cdp_action_failed"
        return result
    if source == "uia" and action in (
            "click", "set_text", "select", "toggle", "scroll_to",
            "focus"):
        query = _element_query(element)
        uia_action = {"click": "invoke", "set_text": "set_value"}.get(
            action, action)
        try:
            result = ui_automation.element_action(
                query, uia_action, str(value or ""))
            if isinstance(result, dict) and result.get("ok"):
                if action == "set_text" and \
                        not element.get("is_password") and \
                        not live_state.value_matches(
                            result.get("value"), value):
                    # Nilai di hasil SetValue bisa kosong atau
                    # berakhiran editor. Baca balik elemen yang
                    # sama dulu sebelum menyimpulkan gagal.
                    read_back = _read_back_value(element)
                    if live_state.value_matches(read_back, value):
                        return {"ok": True, "path": "uia",
                                "action": action,
                                "value": read_back,
                                "_value_full": read_back}
                    # SetValue tidak mengganti persis, misalnya
                    # menempel sesudah isi lama di Notepad.
                    # Jangan ok palsu, jatuh ke ganti koordinat.
                    if not has_bounds:
                        return {"ok": False,
                                "error": "verify_failed",
                                "message": "Nilai elemen tidak "
                                           "sama dengan yang "
                                           "diminta.",
                                "value": read_back,
                                "_value_full": read_back,
                                "diagnosis":
                                    live_state.verify_diagnosis(
                                        read_back, value)}
                else:
                    out = {"ok": True, "path": "uia",
                           "action": action}
                    if action == "set_text" and \
                            not element.get("is_password"):
                        out["value"] = result.get("value")
                        out["_value_full"] = result.get("value")
                    return out
        except Exception:
            if not has_bounds:
                raise
            # Jatuh ke koordinat terverifikasi di bawah.
    if not has_bounds:
        return {"ok": False, "error": "no_bounds",
                "message": "Elemen tanpa bounds dan tanpa pola "
                           "aksi. Tidak diklik buta."}
    x, y = _element_center(element)
    if action == "click" or action in ("select", "toggle", "focus"):
        mouse = do_mouse(MouseRequest(x=x, y=y, click="left"))
        return {"ok": True, "path": "coordinate", "mouse": mouse}
    if action == "right_click":
        mouse = do_mouse(MouseRequest(x=x, y=y, click="right"))
        return {"ok": True, "path": "coordinate", "mouse": mouse}
    if action == "double_click":
        mouse = do_mouse(MouseRequest(x=x, y=y, click="double"))
        return {"ok": True, "path": "coordinate", "mouse": mouse}
    if action == "set_text":
        # Ganti isi, bukan menempel di kursor: fokus, pilih
        # semua, hapus, ketik, lalu baca balik persis.
        do_mouse(MouseRequest(x=x, y=y, click="left"))
        do_keyboard(KeyboardRequest(keys=["ctrl", "a"]))
        do_keyboard(KeyboardRequest(keys=["delete"]))
        if str(value or ""):
            do_keyboard(KeyboardRequest(text=str(value or "")))
        if element.get("is_password"):
            return {"ok": True, "path": "coordinate",
                    "value": None}
        read_back = _read_back_value(element)
        if not live_state.value_matches(read_back, value):
            return {"ok": False, "error": "verify_failed",
                    "message": "Nilai elemen sesudah set_text "
                               "tidak sama persis dengan yang "
                               "diminta.",
                    "value": read_back, "_value_full": read_back,
                    "diagnosis": live_state.verify_diagnosis(
                        read_back, value)}
        return {"ok": True, "path": "coordinate",
                "value": read_back, "_value_full": read_back}
    if action == "scroll_to":
        mouse = do_mouse(MouseRequest(x=x, y=y, scroll=-3))
        return {"ok": True, "path": "coordinate", "mouse": mouse}
    return {"ok": False, "error": "unknown_action",
            "message": "Aksi tidak dikenal: %s" % action}


def _popup_mask_regions():
    """Daerah popup Avelo sendiri, dimask dari frame diff.

    Animasi loading boxes popup bukan layar bergerak. Posisi
    mengikuti profil hasil drag, fallback atas tengah.
    """
    width = 1920
    if IS_WINDOWS:
        try:
            import ctypes
            width = int(ctypes.windll.user32.GetSystemMetrics(0)) or width
        except Exception:
            pass
    region = avelo_core.popup_mask_region(screen_width=width)
    return [region] if region else []


def _targeted_revalidate(target):
    """Cari ulang satu elemen UIA, bukan seluruh pohon foreground.

    Hanya elemen beridentitas automation_id atau runtime_id.
    Tanpa identitas kuat, fallback snapshot penuh oleh engine.
    """
    if target.get("source") != "uia":
        return None
    if not (target.get("automation_id")
            or target.get("runtime_id")):
        return None
    # Pohon foreground yang sama dengan snapshot. Jalur lama
    # find_elements dari root semua jendela jatuh ke Win32 HWND
    # dan tidak melihat tombol XAML, targeted selalu gagal di
    # Windows lalu fallback snapshot penuh.
    tree = ui_automation.live_tree(max_depth=8, max_elements=200)
    if tree.get("source") != "uia":
        return None
    expected = target.get("_window_title") \
        or target.get("window_title") or ""
    live_title = (tree.get("window") or {}).get("title") or ""
    if expected and live_title.lower() != expected.lower():
        return None
    matches = ui_automation.targeted_matches(
        tree.get("elements") or [], target,
        window_title=expected or live_title)
    for match in matches:
        match["window_title"] = expected or live_title
        match["source"] = "uia"
    settled = live_state.wait_settle(
        _live_frame, quiet_ms=50, timeout_ms=350, poll_ms=40)
    return {
        "elements": matches,
        "window": {"title": target.get("_window_title")
                   or target.get("window_title") or ""},
        "settled": bool(settled.get("settled")),
        "changed_regions": settled.get("changed_regions") or [],
        "changed_ratio": settled.get("changed_ratio") or 0.0,
    }


def _live_engine():
    global _LIVE_ENGINE
    if _LIVE_ENGINE is None:
        _LIVE_ENGINE = live_state.LiveStateEngine(
            uia_provider=_live_uia, cdp_provider=_live_cdp,
            ocr_provider=_live_ocr, frame_provider=_live_frame,
            executor=_live_executor,
            targeted_revalidator=_targeted_revalidate,
            mask_provider=_popup_mask_regions,
            security_mode=lambda: _security_mode_state()["mode"])
    return _LIVE_ENGINE


def _live_sources(raw):
    sources = [item.strip().lower()
               for item in str(raw or "uia").split(",")
               if item.strip()]
    unknown = [item for item in sources
               if item not in ("uia", "cdp", "ocr")]
    if unknown:
        raise HTTPException(
            status_code=400,
            detail="Sumber live state tidak dikenal: %s"
                   % ", ".join(unknown))
    if "cdp" in sources and not _cdp_opted_in():
        raise HTTPException(status_code=403, detail={
            "ok": False, "error": "cdp_not_opted_in",
            "message": "CDP hanya untuk browser yang diluncurkan "
                       "atau diaktifkan pemilik. Aktifkan "
                       "cdp_opt_in di config atau AVELO_CDP_OPT_IN=1."})
    if "ocr" in sources:
        _require_license_feature("ocr")
    return tuple(sources) or ("uia",)


def _with_agent_state(payload, session):
    if isinstance(payload, dict):
        payload = dict(payload)
        payload["agent_state"] = avelo_core.TRACKER.agent_state(
            session.get("agent") or "")
        if isinstance(payload.get("snapshot"), dict):
            snap = dict(payload["snapshot"])
            snap["agent_state"] = payload["agent_state"]
            payload["snapshot"] = snap
    return payload


@app.get("/state")
def state_read(since: Optional[int] = None, sources: str = "uia",
               max_depth: int = 8, max_elements: int = 100,
               marks: bool = False, refresh: bool = False,
               session: dict = Depends(require_session_or_owner("gui"))):
    """Live state: snapshot ringkas, atau delta sejak snapshot."""
    _require_license_feature("layered_detection")
    _track_current("read_screen")
    wanted = _live_sources(sources)
    engine = _live_engine()
    kwargs = {"sources": wanted, "max_depth": max_depth,
              "max_elements": max_elements,
              "include_marks": marks, "refresh": refresh}
    try:
        result = engine.delta(since, **kwargs) if since \
            else engine.snapshot(**kwargs)
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    audit("state.read", session["agent"], session["task"],
          session["source"],
          "sources=%s snapshot=%s delta=%s" % (
              ",".join(wanted), result.get("snapshot_id"),
              bool(result.get("delta"))))
    return _with_agent_state(result, session)


class StateActRequest(BaseModel):
    snapshot_id: Optional[int] = None
    ref: str = Field(default="", max_length=40)
    action: str = Field(default="", max_length=40)
    value: Optional[str] = Field(default=None, max_length=10000)
    require_settled: bool = True
    verify: Optional[dict] = None
    actions: Optional[list[dict]] = Field(default=None, max_length=100)
    stop_on_error: bool = True


@app.post("/state/act")
def state_act(req: StateActRequest,
              session: dict = Depends(require_session_or_owner("gui"))):
    """Aksi pada ref elemen dengan revalidasi sebelum jalan."""
    _require_license_feature("layered_detection")
    kind = "ui.set-value" if req.action == "set_text" else "ui.click"
    _enforce_session({"type": kind}, session)
    engine = _live_engine()
    if req.actions:
        result = engine.act_batch(
            req.snapshot_id, req.actions,
            stop_on_error=req.stop_on_error)
        audit("state.act", session["agent"], session["task"],
              session["source"],
              "batch=%d ok=%s" % (len(req.actions), result["ok"]),
              result="ok" if result["ok"] else "error")
        return _with_agent_state(result, session)
    if req.snapshot_id is None or not req.ref or not req.action:
        raise HTTPException(
            status_code=400,
            detail="snapshot_id, ref, dan action wajib diisi.")
    result = engine.act(
        req.snapshot_id, req.ref, req.action, value=req.value,
        require_settled=req.require_settled, verify=req.verify)
    audit("state.act", session["agent"], session["task"],
          session["source"],
          "action=%s ref=%s ok=%s" % (
              req.action, req.ref, result.get("ok")),
          result="ok" if result.get("ok") else
          str(result.get("error") or "error"))
    if not result.get("ok"):
        status = {"stale_ref": 409, "ambiguous": 409,
                  "blocked_elevated": 403, "not_settled": 409,
                  "unknown_action": 400}.get(
                      result.get("error"), 501)
        raise HTTPException(status_code=status, detail=result)
    return _with_agent_state(result, session)


class StateWaitRequest(BaseModel):
    condition: dict = Field(default_factory=dict)
    timeout_ms: int = Field(default=10000, ge=0, le=120000)
    poll_ms: int = Field(default=250, ge=10, le=5000)
    sources: str = "uia"


@app.post("/state/wait")
def state_wait(req: StateWaitRequest,
               session: dict = Depends(require_session_or_owner("gui"))):
    """Tunggu elemen, teks, jendela, atau layar settle."""
    _require_license_feature("layered_detection")
    _track_current("wait")
    wanted = _live_sources(req.sources)
    result = _live_engine().wait(
        req.condition, timeout_ms=req.timeout_ms,
        poll_ms=req.poll_ms, sources=wanted)
    audit("state.wait", session["agent"], session["task"],
          session["source"], "ok=%s" % result.get("ok"),
          result="ok" if result.get("ok") else "timeout")
    return _with_agent_state(result, session)


@app.get("/agent-state")
def agent_state_read(
        session: dict = Depends(require_session_or_owner("gui"))):
    """Status agent satu bahasa untuk popup, dashboard, MCP."""
    return {"ok": True,
            **avelo_core.TRACKER.agent_state(session.get("agent") or "")}


class JobBatchRequest(BaseModel):
    actions: list[dict] = Field(max_length=100)
    stop_on_error: bool = True
    label: str = Field(default="batch", max_length=120)


@app.post("/jobs/batch")
def jobs_batch(req: JobBatchRequest,
               session: dict = Depends(require_session_scope("gui"))):
    _require_license_feature("dashboard")
    _enforce_session({"type": "batch"}, session)
    actions = req.actions
    stop = req.stop_on_error

    def run(cancel):
        # Cancel kooperatif dicek antar aksi oleh execute_batch
        # lewat stop_on_error; job pendek selesai apa adanya.
        if cancel.is_set():
            return {"ok": False, "cancelled": True}
        return execute_batch(actions, stop_on_error=stop)

    job = JOB_STORE.submit(run, label=req.label)
    audit("jobs.batch", session["agent"], session["task"],
          session["source"], job["id"])
    return {"ok": True, "job": job}


@app.get("/jobs")
def jobs_list(session: dict = Depends(require_session_scope("gui"))):
    _require_license_feature("dashboard")
    return {"ok": True, "jobs": JOB_STORE.list()}


@app.get("/jobs/{job_id}")
def jobs_get(job_id: str,
             session: dict = Depends(require_session_scope("gui"))):
    _require_license_feature("dashboard")
    job = JOB_STORE.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job tidak ada.")
    return {"ok": True, "job": job}


@app.post("/jobs/{job_id}/cancel")
def jobs_cancel(job_id: str,
                session: dict = Depends(require_session_scope("gui"))):
    _require_license_feature("dashboard")
    job = JOB_STORE.cancel(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job tidak ada.")
    audit("jobs.cancel", session["agent"], session["task"],
          session["source"], job_id)
    return {"ok": True, "job": job}


@app.post("/agent/stop")
def stop_agent(session: dict = Depends(require_session_scope("admin"))):
    _enforce_session({"type": "agent.stop"}, session)
    audit("agent.stop", session["agent"], session["task"], session["source"])
    flush_audit()

    def shutdown():
        time.sleep(0.5)
        if _server is not None:
            _server.should_exit = True
        else:
            os._exit(0)

    threading.Thread(target=shutdown, daemon=True).start()
    return {"ok": True, "message": "Agent berhenti."}


def _active_session_holder(agent_name: str = ""):
    with _session_lock:
        _expire_session_locked()
        if _session_active is None:
            return None
        holder = dict(_session_active)
    if agent_name and agent_name != "unknown" and agent_name != holder["agent"]:
        return None
    return holder


# v1.8 task queue, policy, approval, watchdog, verifier, report.
class TaskCreateRequest(BaseModel):
    goal: str = Field(max_length=2000)
    target: str = Field(default="", max_length=1000)
    timeout_seconds: int = Field(default=3600, ge=1, le=86400)
    completion_condition: str = Field(default="", max_length=2000)
    agent: str = Field(default="", max_length=80)
    checkpoint_hook: str = Field(default="", max_length=2000)
    recovery_hook: str = Field(default="", max_length=2000)
    screenshot_before: str = Field(default="", max_length=1000)
    items: list[dict] = Field(default_factory=list, max_length=500)


class TaskItemsRequest(BaseModel):
    items: list[dict] = Field(max_length=500)


class TaskItemUpdateRequest(BaseModel):
    status: str = Field(max_length=20)
    evidence: str = Field(default="", max_length=4000)


class TaskMetricsRequest(BaseModel):
    metrics: dict


class TaskHeartbeatRequest(BaseModel):
    active_step: str = Field(default="", max_length=1000)
    last_error: str = Field(default="", max_length=2000)
    screenshot: str = Field(default="", max_length=1000)
    step_timeout_seconds: Optional[int] = Field(default=None, ge=1, le=86400)


class TaskNoteRequest(BaseModel):
    title: str = Field(default="", max_length=1000)
    message: str = Field(default="", max_length=1000)
    evidence: str = Field(default="", max_length=4000)
    detail: str = Field(default="", max_length=4000)
    cause: str = Field(default="", max_length=4000)

    @property
    def resolved_title(self) -> str:
        return self.title or self.message

    @property
    def resolved_evidence(self) -> str:
        return self.evidence or self.detail


class CheckpointRequest(BaseModel):
    name: str = Field(max_length=500)
    kind: str = Field(default="manual", max_length=100)
    detail: str = Field(default="", max_length=2000)
    ok: bool = True


class ApprovalRequest(BaseModel):
    action: dict
    requested_by: str = Field(default="", max_length=80)
    expires_in_seconds: int = Field(default=900, ge=30, le=86400)


class ApprovalDecisionRequest(BaseModel):
    approval_token: str = Field(default="", max_length=200)
    approved: Optional[bool] = None
    decision: str = Field(default="", max_length=40)
    decided_by: str = Field(default="Owner", max_length=80)
    pin: str = Field(default="", max_length=100)


class SettingsModeRequest(BaseModel):
    mode: str = Field(max_length=20)


class SettingsRevokeRequest(BaseModel):
    role: str = Field(default="", max_length=20)
    action_type: str = Field(default="", max_length=80)
    all: bool = False


class ApprovalPinRequest(BaseModel):
    pin: str = Field(min_length=4, max_length=100)


class VerifyRequest(BaseModel):
    passed: bool
    evidence: str = Field(default="", max_length=8000)
    method: str = Field(default="", max_length=1000)


class TaskFinishRequest(BaseModel):
    cause: str = Field(default="", max_length=4000)
    remaining_risk: str = Field(default="", max_length=4000)
    next_step: str = Field(default="", max_length=4000)
    screenshot_after: str = Field(default="", max_length=1000)


def _task_error(exc: Exception):
    if isinstance(exc, KeyError):
        raise HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, PermissionError):
        raise HTTPException(status_code=403, detail=str(exc))
    raise HTTPException(status_code=400, detail=str(exc))


@app.get("/tasks/live-status")
def tasks_live_status(auth: dict = Depends(require_capability_scope("task_read", "read"))):
    return {"ok": True, **TASK_STORE.live_status()}


@app.get("/tasks")
def tasks_list(status: str = "", auth: dict = Depends(require_capability_scope("task_read", "read"))):
    return {"ok": True, "tasks": TASK_STORE.list_tasks(status)}


@app.post("/tasks")
def tasks_create(req: TaskCreateRequest, request: Request,
                 x_agent_name: Optional[str] = Header(default=None),
                 auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        task = TASK_STORE.create_task(
            req.goal, req.target, req.timeout_seconds, req.completion_condition,
            req.agent or x_agent_name or auth.get("name") or "unknown",
            req.checkpoint_hook, req.recovery_hook, req.screenshot_before,
            items=req.items)
    except Exception as exc:
        _task_error(exc)
    audit("task.create", task["agent"], task["goal"], _client_ip(request), task["id"])
    return {"ok": True, "task": task}


@app.get("/tasks/{task_id}")
def tasks_get(task_id: str, auth: dict = Depends(require_capability_scope("task_read", "read"))):
    try:
        return {"ok": True, "task": TASK_STORE.get_task(task_id)}
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/{task_id}/items")
def tasks_set_items(task_id: str, req: TaskItemsRequest,
                    auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        return {"ok": True, "task": TASK_STORE.set_items(task_id, req.items)}
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/{task_id}/items/{item_id}")
def tasks_update_item(task_id: str, item_id: str, req: TaskItemUpdateRequest,
                      auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        return {"ok": True, "task": TASK_STORE.update_item(
            task_id, item_id, req.status, req.evidence)}
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/{task_id}/metrics")
def tasks_record_metrics(task_id: str, req: TaskMetricsRequest,
                         auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        return {"ok": True, "task": TASK_STORE.record_metrics(task_id, req.metrics)}
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/{task_id}/start")
def tasks_start(task_id: str, auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        return {"ok": True, "task": TASK_STORE.start_task(task_id)}
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/{task_id}/heartbeat")
def tasks_heartbeat(task_id: str, req: TaskHeartbeatRequest,
                    auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        return {"ok": True, "task": TASK_STORE.heartbeat(
            task_id, req.active_step, req.last_error, req.screenshot, req.step_timeout_seconds)}
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/{task_id}/success")
def tasks_success(task_id: str, req: TaskNoteRequest, auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        return {"ok": True, "task": TASK_STORE.add_success(task_id, req.resolved_title, req.resolved_evidence)}
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/{task_id}/failure")
def tasks_failure(task_id: str, req: TaskNoteRequest, auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        return {"ok": True, "task": TASK_STORE.add_failure(task_id, req.resolved_title, req.cause or req.resolved_evidence)}
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/{task_id}/checkpoint")
def tasks_checkpoint(task_id: str, req: CheckpointRequest,
                     auth: dict = Depends(require_capability_scope("admin", "admin"))):
    try:
        return {"ok": True, "task": TASK_STORE.add_checkpoint(
            task_id, req.name, req.kind, req.detail, req.ok)}
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/{task_id}/approvals")
def tasks_request_approval(task_id: str, req: ApprovalRequest, request: Request,
                           x_agent_name: Optional[str] = Header(default=None),
                           auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        result = TASK_STORE.request_approval(
            task_id, req.action, req.requested_by or x_agent_name or auth.get("name") or "unknown",
            req.expires_in_seconds, role=auth.get("role"))
    except Exception as exc:
        _task_error(exc)
    audit("task.approval.request", req.requested_by or x_agent_name or "unknown",
          task_id, _client_ip(request),
          "role=%s mode=%s action_type=%s required=%s" % (
              auth.get("role"), result.get("mode") or PERMISSION_STORE.mode(),
              result.get("action_type"), result.get("approval_required")))
    return {"ok": True, **result}


@app.get("/tasks/{task_id}/approvals")
def tasks_list_approvals(task_id: str, auth: dict = Depends(require_capability_scope("task_read", "read"))):
    return {"ok": True, "approvals": TASK_STORE.list_approvals(task_id)}


@app.post("/approvals/{approval_id}/decide")
def approvals_decide(approval_id: str, req: ApprovalDecisionRequest, request: Request):
    # Endpoint approval terpisah: approval token + PIN bila dipasang.
    # Token executor tidak cukup, dan nama peminta tidak boleh jadi penentu.
    try:
        result = TASK_STORE.decide_approval(
            approval_id, req.approval_token, req.approved, req.decided_by,
            req.pin, decision=req.decision)
    except Exception as exc:
        _task_error(exc)
    audit("task.approval.decide", req.decided_by, approval_id, _client_ip(request),
          "decision=%s role=%s action_type=%s" % (
              result.get("decision"), result.get("role"),
              result.get("action_type")),
          result=result["status"])
    return {"ok": True, "approval": result}


@app.get("/settings")
def settings_get(auth: dict = Depends(require_owner_or_admin)):
    return {"ok": True, **PERMISSION_STORE.settings()}


@app.post("/settings/mode")
def settings_mode(req: SettingsModeRequest, request: Request,
                  authorization: Optional[str] = Header(default=None)):
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Mode izin hanya bisa diubah pemilik dari laptop ini.")
    try:
        result = PERMISSION_STORE.set_mode(req.mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit("settings.mode", "Owner", "settings", _client_ip(request),
          "mode=%s" % result["mode"])
    return {"ok": True, **result}


@app.post("/settings/revoke-forever")
def settings_revoke_forever(req: SettingsRevokeRequest, request: Request,
                            authorization: Optional[str] = Header(default=None)):
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Izin forever hanya bisa dicabut pemilik dari laptop ini.")
    try:
        result = PERMISSION_STORE.revoke_forever(
            "" if req.all else req.role, "" if req.all else req.action_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit("settings.revoke_forever", "Owner", "settings", _client_ip(request),
          "role=%s action_type=%s removed=%s" % (
              req.role, req.action_type, result["removed"]))
    return result


@app.post("/settings/clear-session")
def settings_clear_session(request: Request,
                           authorization: Optional[str] = Header(default=None)):
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Izin session hanya bisa dibersihkan pemilik dari laptop ini.")
    result = PERMISSION_STORE.clear_session_grants()
    audit("settings.clear_session", "Owner", "settings", _client_ip(request),
          "removed=%s" % result["removed"])
    return result


@app.get("/approvals/pending")
def approvals_pending(request: Request,
                      authorization: Optional[str] = Header(default=None)):
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Daftar approval hanya untuk pemilik dari laptop ini.")
    return {"ok": True, "mode": PERMISSION_STORE.mode(),
            "approvals": TASK_STORE.pending_approvals()}


@app.post("/approvals/{approval_id}/decide-local")
def approvals_decide_local(approval_id: str, req: ApprovalDecisionRequest,
                           request: Request,
                           authorization: Optional[str] = Header(default=None)):
    """Keputusan dari menu CMD pemilik di laptop ini.

    Loopback plus token master adalah bukti pemilik. Approval token
    dirotasi internal, tidak pernah keluar dari agent.
    """
    if not _loopback_master(request, authorization):
        raise HTTPException(
            status_code=403,
            detail="Keputusan lokal hanya untuk pemilik dari laptop ini.")
    try:
        rotated = TASK_STORE.rotate_approval_token(approval_id)
        result = TASK_STORE.decide_approval(
            approval_id, rotated["approval_token"], req.approved,
            req.decided_by or "Owner", req.pin, decision=req.decision)
    except Exception as exc:
        _task_error(exc)
    audit("task.approval.decide", req.decided_by or "Owner", approval_id,
          _client_ip(request),
          "decision=%s role=%s action_type=%s via=menu" % (
              result.get("decision"), result.get("role"),
              result.get("action_type")),
          result=result["status"])
    return {"ok": True, "approval": result,
            "settings": PERMISSION_STORE.settings()}


class ContextCompactRequest(BaseModel):
    data: dict = Field(default_factory=dict)
    before: Optional[dict] = None
    max_tokens: int = Field(default=800, ge=100, le=8000)


@app.post("/context/compact")
def context_compact(req: ContextCompactRequest,
                    auth: dict = Depends(require_capability("status"))):
    """Token + context optimization: ringkas dan delta untuk agent."""
    return {"ok": True, **avelo_core.compact_response(
        req.data, max_tokens=req.max_tokens, before=req.before)}


@app.get("/agents")
def agents_status(auth: dict = Depends(require_capability("status"))):
    """Nama agent, provider, model, status, tugas yang sedang jalan."""
    rows = []
    by_name = {}
    for client in _read_json_file(CLIENTS_FILE).get("clients") or []:
        if isinstance(client, dict):
            row = {
                "name": client.get("name") or "client",
                "provider": client.get("provider") or "",
                "model": client.get("model") or "",
                "status": "disabled" if client.get("disabled")
                else client.get("status") or "connected",
                "task": client.get("task") or "",
                "role": client.get("role") or "",
                "session_type": client.get("session_type") or "permanent",
            }
            rows.append(row)
            by_name[row["name"].lower()] = row
    active = avelo_core.TRACKER.snapshot()
    for live in active:
        row = by_name.get(str(live.get("name") or "").lower())
        if row is None:
            row = {"name": live.get("name") or "agent", "provider": "",
                   "model": "", "status": "working", "task": "",
                   "role": "", "session_type": ""}
            rows.append(row)
            by_name[row["name"].lower()] = row
        for field in ("provider", "model"):
            if live.get(field) and not row.get(field):
                row[field] = live[field]
        # Tugas dan aktivitas live selalu menang: status dinamis.
        if live.get("task"):
            row["task"] = live["task"]
        row["activity"] = live.get("activity") or ""
        if live.get("status") == "working":
            row["status"] = "working"
    return {"ok": True, "agents": rows, "active": active,
            "ram_mb": avelo_core.process_rss_mb(),
            "ram_process": "agent"}


@app.get("/audit/report")
def audit_report_endpoint(lang: str = "", format: str = "md",
                          auth: dict = Depends(
                              require_capability("audit"))):
    """Laporan audit ringkas. Fitur Pro full_access_audit."""
    _require_license_feature("full_access_audit")
    flush_audit()
    language = lang if lang in ("en", "id") else i18n.language()
    summary = audit_report.summarize(
        audit_report.read_entries(AUDIT_FILE))
    fmt = format if format in ("md", "csv", "pdf") else "md"
    result = {"ok": True, "summary": summary, "format": fmt,
              "markdown": audit_report.render_markdown(summary, language)}
    if fmt == "csv":
        result["csv"] = audit_report.render_csv(summary, language)
    elif fmt == "pdf":
        result["pdf_base64"] = base64.b64encode(
            audit_report.render_pdf(summary, language)).decode()
    return result


@app.get("/audit")
def audit_list(limit: int = 100,
               auth: dict = Depends(require_capability("audit"))):
    flush_audit()
    limit = max(1, min(int(limit or 100), 1000))
    entries = []
    try:
        lines = AUDIT_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines[-limit:]:
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    return {"ok": True, "entries": entries}


@app.post("/approvals/{approval_id}/token")
def approvals_token(approval_id: str, request: Request,
                    authorization: Optional[str] = Header(default=None)):
    client_ip = _client_ip(request)
    supplied = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else None
    if client_ip not in ("127.0.0.1", "::1", "localhost", "testclient") or not supplied \
            or not secrets.compare_digest(supplied, AGENT_TOKEN):
        raise HTTPException(status_code=401, detail="Approval token hanya bisa diambil pemilik dari laptop ini.")
    try:
        return TASK_STORE.rotate_approval_token(approval_id)
    except Exception as exc:
        _task_error(exc)


@app.post("/approval/pin")
def approval_pin(req: ApprovalPinRequest, request: Request,
                 authorization: Optional[str] = Header(default=None)):
    client_ip = _client_ip(request)
    supplied = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else None
    if client_ip not in ("127.0.0.1", "::1", "localhost", "testclient") or not supplied \
            or not secrets.compare_digest(supplied, AGENT_TOKEN):
        raise HTTPException(status_code=401, detail="PIN approval hanya bisa dipasang pemilik dari laptop ini.")
    try:
        return TASK_STORE.set_approval_pin(req.pin)
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/{task_id}/verify")
def tasks_verify(task_id: str, req: VerifyRequest, auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        return {"ok": True, "task": TASK_STORE.verify_task(task_id, req.passed, req.evidence, req.method)}
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/{task_id}/complete")
def tasks_complete(task_id: str, req: TaskFinishRequest, auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        task = TASK_STORE.complete_task(task_id, req.remaining_risk, req.next_step, req.screenshot_after)
    except Exception as exc:
        _task_error(exc)
    return {"ok": True, "task": task, "report": TASK_STORE.report(task_id)["markdown"]}


@app.post("/tasks/{task_id}/fail")
def tasks_fail(task_id: str, req: TaskFinishRequest, auth: dict = Depends(require_capability_scope("task_write", "read"))):
    try:
        task = TASK_STORE.finish_task(task_id, "failed", req.cause, req.remaining_risk,
                                      req.next_step, req.screenshot_after)
    except Exception as exc:
        _task_error(exc)
    return {"ok": True, "task": task, "report": TASK_STORE.report(task_id)["markdown"]}


@app.post("/tasks/{task_id}/stop")
def tasks_stop(task_id: str, req: TaskFinishRequest, auth: dict = Depends(require_capability_scope("admin", "admin"))):
    try:
        task = TASK_STORE.finish_task(task_id, "stopped", req.cause or "Dihentikan pemilik",
                                      req.remaining_risk, req.next_step, req.screenshot_after)
    except Exception as exc:
        _task_error(exc)
    return {"ok": True, "task": task, "report": TASK_STORE.report(task_id)["markdown"]}


@app.get("/tasks/{task_id}/report")
def tasks_report(task_id: str, auth: dict = Depends(require_capability_scope("task_read", "read"))):
    try:
        return {"ok": True, **TASK_STORE.report(task_id)}
    except Exception as exc:
        _task_error(exc)


@app.post("/tasks/watchdog/check")
def tasks_watchdog_check(auth: dict = Depends(require_capability_scope("admin", "admin"))):
    events = TASK_STORE.watchdog_check()
    return {"ok": True, "events": events, "live_status": TASK_STORE.live_status()}


@app.get("/device-rules")
def device_rules(auth: dict = Depends(require_capability_scope("task_read", "read"))):
    return {"ok": True, "rules": TASK_STORE.rules(), "path": str(DEVICE_RULES_FILE)}


@app.get("/tokens")
def tokens_list(auth: dict = Depends(require_capability_scope("tokens", "admin"))):
    clients = _read_json_file(CLIENTS_FILE).get("clients") or []
    safe = []
    for client in clients:
        if isinstance(client, dict):
            item = {k: client.get(k) for k in
                    ("id", "name", "scopes", "disabled", "emergency_stopped", "created_at", "source_ip", "provider", "model", "status", "session_type")}
            try:
                item["role"] = rbac.normalize_role(client.get("role"))
            except ValueError:
                item["role"] = "viewer"
            safe.append(item)
    return {"ok": True, "clients": safe}


@app.post("/tokens/{client_id}/emergency-stop")
def tokens_emergency_stop(client_id: str, request: Request,
                          auth: dict = Depends(require_capability_scope("tokens", "admin"))):
    data = _read_json_file(CLIENTS_FILE)
    clients = data.get("clients") if isinstance(data.get("clients"), list) else []
    stopped = None
    for client in clients:
        if isinstance(client, dict) and client.get("id") == client_id:
            client["disabled"] = True
            client["emergency_stopped"] = True
            client["emergency_stopped_at"] = _now_iso()
            stopped = client
            break
    if not stopped:
        raise HTTPException(status_code=404, detail="Client token tidak ditemukan")
    _write_json_file(CLIENTS_FILE, {"clients": clients})
    global _session_active
    with _session_lock:
        if _session_active and _session_active.get("agent") == stopped.get("name"):
            _log_session("emergency stop", stopped.get("name"), _session_active.get("task"),
                         how="token emergency stop", source=_client_ip(request))
            _session_active = None
    audit("token.emergency_stop", auth.get("name") or "Owner", client_id, _client_ip(request),
          str(stopped.get("name") or ""))
    return {"ok": True, "client_id": client_id, "name": stopped.get("name"), "disabled": True}


@app.websocket("/live")
async def live(ws: WebSocket):
    # Signed HMAC wajib dari tailnet. Bearer hanya loopback pemilik.
    authorization = ws.headers.get("authorization") or ""
    token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ws.query_params.get("token")
    client_ip = ws.client.host if ws.client else "unknown"
    agent_name = (ws.headers.get("x-agent-name") or ws.query_params.get("agent") or "unknown").strip()
    try:
        if ws.headers.get(crypto_hardening.HEADER_SIGNATURE.lower()):
            path = ws.url.path
            if ws.url.query:
                path += "?" + ws.url.query
            record = _verify_signed("GET", path, ws.headers, b"",
                                    client_ip)
        else:
            record = _check_token(token, client_ip)
        if not rbac.role_can(record.get("role"), "gui") or not task_engine.has_scope(record.get("scopes"), "gui"):
            raise HTTPException(status_code=403, detail="Token tidak punya scope gui.")
    except HTTPException:
        await ws.close(code=1008)
        return
    holder = _active_session_holder(agent_name)
    if holder is None:
        await ws.accept()
        await ws.send_text(json.dumps({
            "type": "error",
            "detail": "Live view butuh session aktif. Claim session dulu.",
        }))
        await ws.close(code=1008)
        return
    try:
        fps = max(1, min(15, int(ws.query_params.get("fps", "8"))))
    except ValueError:
        fps = 8
    try:
        quality = max(10, min(95, int(ws.query_params.get("quality", "55"))))
    except ValueError:
        quality = 55
    await ws.accept()
    log.info("Live WebSocket terhubung dari %s fps=%s quality=%s", client_ip, fps, quality)
    audit("live.connect", holder["agent"], holder["task"], client_ip, f"fps={fps} quality={quality}")
    interval = 1.0 / fps
    last_hash = ""
    last_heartbeat = time.monotonic()
    sequence = 0
    try:
        await ws.send_text(json.dumps({
            "type": "hello", "version": VERSION, "fps": fps, "quality": quality,
            "screen": screen_size(), "session_agent": holder["agent"],
        }))
        while True:
            started = time.monotonic()
            if _active_session_holder(agent_name) is None:
                await ws.send_text(json.dumps({"type": "error", "detail": "Session berakhir."}))
                await ws.close(code=1008)
                return
            try:
                frame = capture_jpeg(quality=quality)
                changed, current_hash = frame_changed(last_hash, frame)
                if changed:
                    sequence += 1
                    await ws.send_text(json.dumps({
                        "type": "frame_meta", "sequence": sequence,
                        "hash": current_hash, "bytes": len(frame),
                        "screen": screen_size(), "time": _now_iso(),
                    }))
                    await ws.send_bytes(frame)
                    last_hash = current_hash
            except WebSocketDisconnect:
                raise
            except Exception as exc:
                await ws.send_text(json.dumps({"type": "error", "detail": str(exc)[:500]}))
            now = time.monotonic()
            if now - last_heartbeat >= 5.0:
                await ws.send_text(json.dumps({"type": "heartbeat", "time": _now_iso(),
                                               "sequence": sequence}))
                last_heartbeat = now
            elapsed = time.monotonic() - started
            message = await _websocket_wait(ws, timeout=max(0.01, interval - elapsed))
            if message is not None:
                response = await _handle_live_input(message, client_ip, agent_name, record)
                if response is not None:
                    await ws.send_text(json.dumps(response))
                # Frame berikutnya dikirim segera setelah input agar terasa responsif.
                last_hash = ""
    except WebSocketDisconnect:
        log.info("Live WebSocket terputus")
    finally:
        audit("live.disconnect", holder["agent"], holder["task"], client_ip)


async def _websocket_wait(ws: WebSocket, timeout: float):
    import asyncio

    try:
        return await asyncio.wait_for(ws.receive_text(), timeout=timeout)
    except asyncio.TimeoutError:
        return None


async def _handle_live_input(message: str, client_ip: str, agent_name: str = "unknown", record=None):
    try:
        data = json.loads(message)
    except ValueError:
        return {"type": "error", "detail": "JSON tidak valid"}
    if data.get("type") == "ping":
        return {"type": "pong", "time": _now_iso()}
    holder = _active_session_holder(agent_name)
    if holder is None:
        return {"type": "error", "detail": "Session tidak aktif"}
    try:
        if data.get("type") == "mouse":
            record = record or {}
            enforce_permission({"type": "mouse"}, record, holder["agent"],
                               holder["task"], client_ip)
            result = do_mouse(MouseRequest(**{k: v for k, v in data.items() if k in ("x", "y", "click", "scroll", "drag_x", "drag_y")}))
            audit("live.mouse", holder["agent"], holder["task"], client_ip)
            return {"type": "result", "action": "mouse", "result": result}
        if data.get("type") == "keyboard":
            record = record or {}
            enforce_permission({"type": "keyboard"}, record, holder["agent"],
                               holder["task"], client_ip)
            result = do_keyboard(KeyboardRequest(**{k: v for k, v in data.items() if k in ("text", "keys")}))
            audit("live.keyboard", holder["agent"], holder["task"], client_ip,
                  "text_len=%d" % len(data.get("text") or ""))
            return {"type": "result", "action": "keyboard", "result": result}
        if data.get("type") in {"batch", "actions"}:
            record = record or {}
            enforce_permission({"type": "batch"}, record, holder["agent"],
                               holder["task"], client_ip)
            import asyncio
            result = await asyncio.to_thread(
                execute_batch, list(data.get("actions") or []),
                bool(data.get("stop_on_error", True)),
            )
            audit("live.batch", holder["agent"], holder["task"], client_ip,
                  "count=%d" % len(data.get("actions") or []),
                  result="ok" if result.get("ok") else "error")
            return {"type": "result", "action": "batch", "result": result}
        return {"type": "error", "detail": "type tidak dikenal"}
    except Exception as exc:
        log.warning("Live input gagal: %s", exc)
        return {"type": "error", "detail": str(exc)[:500]}


def write_state() -> None:
    state = {
        "version": VERSION,
        "pid": os.getpid(),
        "hostname": platform.node(),
        "owner_label": CONFIG.get("owner_label") or "",
        "bind_host": HOST,
        "bind_mode": BIND_MODE,
        "port": PORT,
        "tailscale_ip": TAILSCALE_IP,
        "is_admin": is_admin(),
        "started_at": _now_iso(),
    }
    try:
        STATE_FILE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except OSError as exc:
        log.warning("State tidak bisa ditulis: %s", exc)


def main() -> None:
    global _server
    import uvicorn

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if not IS_WINDOWS:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((HOST, PORT))
        sock.listen(128)
    except OSError as exc:
        log.error("Agent gagal bind %s:%s: %s", HOST, PORT, exc)
        raise SystemExit("Agent gagal start: alamat %s:%s tidak bisa dipakai. Lihat startup.log." % (HOST, PORT))
    sockets = [sock]
    # Dashboard dan endpoint pemilik lokal lewat loopback, walaupun
    # bind utama di IP Tailscale. Loopback tidak terekspos publik.
    if HOST not in ("127.0.0.1", "localhost", "::1"):
        loopback = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if not IS_WINDOWS:
            loopback.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            loopback.bind(("127.0.0.1", PORT))
            loopback.listen(128)
            sockets.append(loopback)
        except OSError as exc:
            log.warning("Loopback dashboard tidak bisa bind: %s", exc)
            loopback.close()
    write_state()
    integrity = _integrity_state()
    audit("integrity.check", "Owner", "", "local",
          integrity["detail"],
          result="ok" if integrity["ok"] else "error")
    def _task_watchdog_loop():
        while True:
            time.sleep(15)
            try:
                for event in TASK_STORE.watchdog_check():
                    audit("task.watchdog", "watchdog", event.get("task_id", ""), "local",
                          "%s: %s" % (event.get("event"), event.get("reason")))
            except Exception as exc:
                log.warning("Task watchdog gagal: %s", exc)
    threading.Thread(target=_task_watchdog_loop, daemon=True).start()
    license_client.start_background_validation(version=VERSION)
    safety.start_emergency_hotkey(EMERGENCY_STOP)
    # Popup status agent kecil di atas tengah, bisa dimatikan dari profil.
    try:
        _profile = avelo_core.active_profile()

        def _save_popup_position(x, y, _profile=_profile):
            avelo_core.upsert_profile(
                dict(_profile, popup_x=int(x), popup_y=int(y)))

        _pos = (_profile.get("popup_x"), _profile.get("popup_y"))
        avelo_core.TrackerPopup(
            enabled=_profile.get("popup", True),
            position=_pos if None not in _pos else None,
            on_position=_save_popup_position).start()
    except Exception:
        pass
    def _update_loop():
        while True:
            time.sleep(update_checker.CHECK_INTERVAL_SECONDS)
            try:
                if license_client.has_feature("priority_update"):
                    result = update_checker.check_for_update(VERSION)
                    if result.get("update_available"):
                        audit("update.available", "Avelo", VERSION,
                              "github", result.get("latest_version") or "")
            except Exception as exc:
                log.warning("Cek update berkala gagal: %s", exc)
    threading.Thread(target=_update_loop, daemon=True).start()
    if BIND_MODE == "localhost-fallback":
        log.warning("Tailscale IP tidak terdeteksi. Agent hanya jalan di localhost.")
    if BIND_MODE == "any-bind-refused":
        log.warning("Bind 0.0.0.0 ditolak. Agent hanya jalan di localhost.")
    if not is_admin():
        log.warning("Agent tidak jalan sebagai administrator. Jalankan lewat Start.bat agar UAC muncul.")
    log.info("Avelo %s jalan di %s:%s (%s)", VERSION, HOST, PORT, BIND_MODE)
    config = uvicorn.Config(app, host=HOST, port=PORT, log_level="info")
    _server = uvicorn.Server(config)
    try:
        _server.run(sockets=sockets)
    finally:
        flush_audit()
        if _AUDIT_WRITER is not None:
            _AUDIT_WRITER.close()
        try:
            if PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                PID_FILE.unlink(missing_ok=True)
                STATE_FILE.unlink(missing_ok=True)
        except OSError:
            pass


if __name__ == "__main__":
    main()
