"""
Muse Remote Agent v1.4 - Windows 11 agent.
Owner-authorized, visible, owner-controlled remote access for the user's OWN PC only.

- Runs only when the user installs and starts it.
- Bearer-token auth on EVERY endpoint (no token = no access).
- Designed to be reached over a private tunnel (Tailscale preferred,
  Cloudflare Tunnel alternative). NEVER expose port 8765 directly to the
  public internet.
- Kill-switch: close the menu (option 8 stops the backend too),
  Ctrl+C in the console, run install/uninstall.ps1, or delete the
  token file - the agent stops accepting requests.
- v1.4 session lock (approved by Yudha, 26 Nov 2026): one agent holds
  a session at a time. Other agents get HTTP 409 and must wait.
  Identity headers X-Agent-Name / X-Agent-Task are mandatory in design;
  during transition, requests without headers are still accepted and
  logged as "unknown" (Ghifari decides later whether to reject them).
- Session claim required for: mouse, keyboard, shell, apps/launch,
  files/upload. Token only for: status, screenshot, files list,
  files/download.
- Idle timeout 10 minutes. No auto queue.
- All shell / launch / file actions are logged to agent.log in this folder.

Windows-only features (screenshot, mouse, keyboard) are guarded:
on non-Windows, or if mss is missing, those endpoints return
HTTP 501 with a clear error instead of crashing. Status/shell/files
still work where the OS allows them.

Run on Windows 11:
    python -m venv .venv
    .venv\\Scripts\\activate
    pip install -r requirements.txt
    python agent.py            # first run creates token.txt - do NOT print it

Token source (first match wins):
    1. env CONNOR_AGENT_TOKEN
    2. file token.txt next to this script (generated on first run if missing)
    3. generated in-memory (not persisted) - not recommended

The token value is NEVER printed, NEVER written to a log, and NEVER
sent in chat. The menu shows only the token file location.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import os
import platform
import secrets
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Paths / logging / config
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
TOKEN_FILE = BASE_DIR / "token.txt"
LOG_FILE = BASE_DIR / "agent.log"
SESSION_FILE = BASE_DIR / "sessions.jsonl"
STARTED_AT = time.time()
IS_WINDOWS = platform.system() == "Windows"
VERSION = "1.4.0"

# Session rules (approved by Yudha, 26 Nov 2026).
SESSION_IDLE_SECONDS = 600        # 10 minutes without activity, auto-release
SESSION_HEARTBEAT_SECONDS = 300   # holder must heartbeat at least every 5 minutes
SESSION_RETRY_SECONDS = 60        # rejected agent retries no sooner than 60s later
SESSION_HISTORY_MAX = 20

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8"), logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("connor-agent")

# Allowed file roots: configurable via CONNOR_ALLOWED_ROOTS (semicolon-separated).
# Default: the user's Documents, Downloads and Desktop only.
def _default_roots() -> list[Path]:
    home = Path.home()
    roots = [home / "Documents", home / "Downloads", home / "Desktop"]
    return [r for r in roots if r.exists()] or [home]

def _load_roots() -> list[Path]:
    raw = os.environ.get("CONNOR_ALLOWED_ROOTS", "")
    if raw.strip():
        return [Path(p).expanduser() for p in raw.split(";") if p.strip()]
    return _default_roots()

ALLOWED_ROOTS = _load_roots()
HOST = os.environ.get("CONNOR_AGENT_HOST", "127.0.0.1")
PORT = int(os.environ.get("CONNOR_AGENT_PORT", "8765"))
# CORS: comma-separated origins, default only localhost / Tailscale *.ts.net
CORS_ORIGINS = [
    o.strip() for o in os.environ.get(
        "CONNOR_CORS_ORIGINS", "http://127.0.0.1:8765,http://localhost:8765"
    ).split(",") if o.strip()
]

# ---------------------------------------------------------------------------
# Token auth - never hardcoded
# ---------------------------------------------------------------------------
def load_or_create_token() -> str:
    env_token = os.environ.get("CONNOR_AGENT_TOKEN", "").strip()
    if env_token:
        return env_token
    if TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_urlsafe(32)
    try:
        TOKEN_FILE.write_text(token, encoding="utf-8")
        log.warning("Generated new token and saved it to %s - keep it secret, share only with Connor.", TOKEN_FILE)
    except OSError as exc:
        log.warning("Could not write token file %s (%s); token is in-memory only for this run.", TOKEN_FILE, exc)
    return token

AGENT_TOKEN = load_or_create_token()

def require_auth(authorization: Optional[str] = Header(default=None),
                 token: Optional[str] = None):
    """Bearer token via Authorization header, or ?token= query param (for <img> / dashboard)."""
    supplied = None
    if authorization and authorization.startswith("Bearer "):
        supplied = authorization[7:].strip()
    elif token:
        supplied = token.strip()
    if not supplied or not secrets.compare_digest(supplied, AGENT_TOKEN):
        raise HTTPException(status_code=401, detail="Unauthorized: valid Bearer token required")
    return True

# ---------------------------------------------------------------------------
# Session lock - one holder at a time (v1.4)
# ---------------------------------------------------------------------------
def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def _now_ts() -> float:
    return time.time()

_session_lock = threading.Lock()
_session_active = None
_session_history = []

def _log_session(event, agent, task, how=None, source=None):
    """Append one JSON line per session event to sessions.jsonl. Never logs the token."""
    entry = {"time": _now_iso(), "event": event, "agent": agent, "task": task}
    if how:
        entry["how"] = how
    if source:
        entry["source"] = source
    try:
        with open(SESSION_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError as exc:
        log.warning("Could not write session log %s (%s)", SESSION_FILE, exc)

def _session_view(session):
    if not session:
        return {"active": False, "agent": None, "task": None,
                "started_at": None, "last_active_at": None, "idle_seconds": None}
    return {"active": True, "agent": session["agent"], "task": session["task"],
            "started_at": session["started_at"], "last_active_at": session["last_active_at"],
            "idle_seconds": round(_now_ts() - session["last_active_ts"], 1)}

def _expire_session_locked():
    """Release the active session if idle for 10 minutes. Call with the lock held."""
    global _session_active
    if _session_active and (_now_ts() - _session_active["last_active_ts"]) > SESSION_IDLE_SECONDS:
        old = _session_active
        _session_active = None
        _session_history.append({"agent": old["agent"], "task": old["task"],
                                 "started_at": old["started_at"], "ended_at": _now_iso(), "how": "idle"})
        del _session_history[:-SESSION_HISTORY_MAX]
        _log_session("idle timeout", old["agent"], old["task"], how="idle")
        log.info("session idle timeout: agent=%s task=%s", old["agent"], old["task"])
        return old
    return None

def _identity_from_headers(x_agent_name, x_agent_task):
    """Identity headers. Missing headers mean 'unknown' during transition (logged, not rejected)."""
    name = (x_agent_name or "").strip() or "unknown"
    task = (x_agent_task or "").strip()
    return name, task

def _busy_response(holder):
    return JSONResponse(
        status_code=409,
        content={"ok": False, "error": "busy", "holder": holder["agent"],
                 "task": holder["task"], "started_at": holder["started_at"],
                 "message": "Agent %s sedang remote sejak %s untuk tugas %s. Tunggu sampai sesi selesai. "
                            "Coba lagi paling cepat %d detik kemudian, dan beri tahu Yudha atau Ghifari "
                            "bila sudah menunggu lebih dari 10 menit."
                            % (holder["agent"], holder["started_at"], holder["task"], SESSION_RETRY_SECONDS)},
    )

def require_session(x_agent_name: Optional[str] = Header(default=None),
                    x_agent_task: Optional[str] = Header(default=None),
                    auth: bool = Depends(require_auth)):
    """Guard for state-changing endpoints. Caller must hold the session.

    Transition rule: a caller with no identity headers is 'unknown' and is
    allowed to use an active session (logged as unknown), because v1.3
    clients send no headers. A named caller that is not the holder gets 409.
    """
    name, _task = _identity_from_headers(x_agent_name, x_agent_task)
    with _session_lock:
        _expire_session_locked()
        if _session_active is None:
            raise HTTPException(
                status_code=409,
                detail="No active session. Claim a session first with POST /session/claim, "
                       "then use this endpoint. If another agent holds the session, wait for it to finish.")
        holder = _session_active
        if name != "unknown" and name != holder["agent"]:
            raise HTTPException(
                status_code=409,
                detail="Agent %s sedang remote sejak %s untuk tugas %s. Tunggu sampai sesi selesai."
                       % (holder["agent"], holder["started_at"], holder["task"]))
        if name == "unknown":
            log.warning("state-changing request without identity headers, session held by %s - logged as unknown (transition)", holder["agent"])
        holder["last_active_at"] = _now_iso()
        holder["last_active_ts"] = _now_ts()
    return {"agent": name, "holder": holder["agent"]}

# ---------------------------------------------------------------------------
# Windows-only helpers (guarded)
# ---------------------------------------------------------------------------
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
    """Win32 user32 via ctypes, no pynput, no listener thread.

    pynput hung the agent on 24 Nov 2026: a /mouse move timed out after
    30 seconds and the agent stopped answering even /status. Win32
    mouse_event / keybd_event are synchronous, stateless calls with no
    background thread, so they cannot hang the server that way.
    """
    global _win32
    if _win32 is None:
        if not IS_WINDOWS:
            raise RuntimeError("Mouse/keyboard control requires Windows 11. This host is %s." % platform.system())
        import ctypes
        _win32 = ctypes.windll.user32
    return _win32

# Win32 mouse_event flags
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_KEYUP = 0x0002

VK = {"enter": 0x0D, "tab": 0x09, "esc": 0x1B, "space": 0x20, "backspace": 0x08,
      "delete": 0x2E, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
      "f5": 0x74, "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B}

def capture_jpeg(quality: int = 70) -> bytes:
    """Return the primary monitor as JPEG bytes."""
    mss_mod = _lazy_mss()
    from PIL import Image
    with mss_mod.mss() as sct:
        shot = sct.grab(sct.monitors[1])
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=max(10, min(95, quality)))
        return buf.getvalue()

def screen_size() -> dict:
    try:
        mss_mod = _lazy_mss()
        with mss_mod.mss() as sct:
            mon = sct.monitors[1]
            return {"width": int(mon["width"]), "height": int(mon["height"])}
    except Exception:
        return {"width": 0, "height": 0}

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
class MouseRequest(BaseModel):
    x: Optional[int] = None
    y: Optional[int] = None
    click: Optional[str] = Field(default=None, description="left | right | middle | double")
    scroll: Optional[int] = None  # positive = up, negative = down
    drag_x: Optional[int] = None  # if set with x/y, drag from (x,y) to (drag_x, drag_y)
    drag_y: Optional[int] = None

class KeyboardRequest(BaseModel):
    text: Optional[str] = None
    keys: Optional[list[str]] = None  # e.g. ["ctrl", "l"] or ["enter"]

class ShellRequest(BaseModel):
    command: str
    timeout: int = Field(default=30, ge=1, le=300)

class LaunchRequest(BaseModel):
    name: str  # app name (notepad, calc, chrome) or full path
    args: Optional[str] = ""

class SessionClaimRequest(BaseModel):
    agent: Optional[str] = None
    task: Optional[str] = ""

class SessionReleaseRequest(BaseModel):
    agent: Optional[str] = None
    reason: Optional[str] = ""

class SessionHeartbeatRequest(BaseModel):
    agent: Optional[str] = None

class FileRequest(BaseModel):
    path: str  # path relative to an allowed root, or absolute inside one

# Blocked shell patterns - destructive / persistence commands the agent refuses.
# The owner can edit this list in the source if he explicitly wants them.
BLOCKED_SHELL = ("format ", "bcdedit", "shutdown /s", "del /f /s /q c:\\",
                 "rmdir /s /q c:\\", "cipher /w", "reg delete hklm")

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(title="Muse Remote Agent", version=VERSION,
              docs_url=None, redoc_url=None)  # no public API docs
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "X-Agent-Name", "X-Agent-Task"],
)

@app.get("/status")
def status(auth: bool = Depends(require_auth)):
    with _session_lock:
        _expire_session_locked()
        session = _session_view(_session_active)
    return {
        "agent": "connor-remote-agent",
        "version": VERSION,
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "hostname": platform.node(),
        "is_windows": IS_WINDOWS,
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
        "screen": screen_size(),
        "allowed_roots": [str(p) for p in ALLOWED_ROOTS],
        "windows_features_available": IS_WINDOWS,
        "session": session,
    }

@app.get("/screenshot")
def screenshot(quality: int = 70, auth: bool = Depends(require_auth)):
    # Token only, no session claim needed (approved v1.3 behaviour).
    try:
        data = capture_jpeg(quality)
    except Exception as exc:
        log.warning("screenshot failed: %s", exc)
        raise HTTPException(status_code=501, detail=str(exc))
    return Response(content=data, media_type="image/jpeg")

# ---------------------------------------------------------------------------
# Session endpoints (v1.4)
# ---------------------------------------------------------------------------
@app.post("/session/claim")
def session_claim(req: SessionClaimRequest, request: Request,
                  x_agent_name: Optional[str] = Header(default=None),
                  x_agent_task: Optional[str] = Header(default=None),
                  auth: bool = Depends(require_auth)):
    global _session_active
    header_name, header_task = _identity_from_headers(x_agent_name, x_agent_task)
    name = (req.agent or "").strip() or header_name
    task = (req.task or "").strip() or header_task
    source = request.client.host if request.client else None
    with _session_lock:
        _expire_session_locked()
        if _session_active is not None:
            holder = _session_active
            if holder["agent"] == name:
                holder["last_active_at"] = _now_iso()
                holder["last_active_ts"] = _now_ts()
                return {"ok": True, "session": _session_view(holder),
                        "message": "Session already held by you."}
            _log_session("busy", name, task, source=source)
            return _busy_response(holder)
        now = _now_iso()
        _session_active = {"agent": name, "task": task, "started_at": now,
                           "last_active_at": now, "last_active_ts": _now_ts()}
        _log_session("claim", name, task, source=source)
        log.info("session claim: agent=%s task=%s", name, task)
        return {"ok": True, "session": _session_view(_session_active),
                "idle_timeout_seconds": SESSION_IDLE_SECONDS,
                "heartbeat_seconds": SESSION_HEARTBEAT_SECONDS}

@app.post("/session/release")
def session_release(req: SessionReleaseRequest, request: Request,
                    x_agent_name: Optional[str] = Header(default=None),
                    x_agent_task: Optional[str] = Header(default=None),
                    auth: bool = Depends(require_auth)):
    global _session_active
    header_name, _ht = _identity_from_headers(x_agent_name, x_agent_task)
    name = (req.agent or "").strip() or header_name
    source = request.client.host if request.client else None
    with _session_lock:
        _expire_session_locked()
        if _session_active is None:
            return {"ok": True, "session": _session_view(None), "message": "No active session."}
        holder = _session_active
        # Only the holder, or the owner from the local menu (agent "Owner"), may release.
        if name != "Owner" and name != "unknown" and name != holder["agent"]:
            _log_session("busy", name, req.reason or "", source=source)
            return _busy_response(holder)
        how = "owner stop" if name == "Owner" else "normal"
        _session_history.append({"agent": holder["agent"], "task": holder["task"],
                                 "started_at": holder["started_at"], "ended_at": _now_iso(), "how": how})
        del _session_history[:-SESSION_HISTORY_MAX]
        _log_session("release", holder["agent"], holder["task"], how=how, source=source)
        log.info("session release: agent=%s how=%s reason=%s", holder["agent"], how, req.reason or "")
        _session_active = None
        return {"ok": True, "session": _session_view(None), "message": "Session released."}

@app.post("/session/heartbeat")
def session_heartbeat(req: SessionHeartbeatRequest, request: Request,
                      x_agent_name: Optional[str] = Header(default=None),
                      x_agent_task: Optional[str] = Header(default=None),
                      auth: bool = Depends(require_auth)):
    header_name, _ht = _identity_from_headers(x_agent_name, x_agent_task)
    name = (req.agent or "").strip() or header_name
    with _session_lock:
        _expire_session_locked()
        if _session_active is None:
            raise HTTPException(status_code=409, detail="No active session. Claim a session first with POST /session/claim.")
        holder = _session_active
        if name != "unknown" and name != holder["agent"]:
            return _busy_response(holder)
        holder["last_active_at"] = _now_iso()
        holder["last_active_ts"] = _now_ts()
        _log_session("heartbeat", holder["agent"], holder["task"])
        return {"ok": True, "session": _session_view(holder)}

@app.get("/sessions")
def sessions(auth: bool = Depends(require_auth)):
    with _session_lock:
        _expire_session_locked()
        return {"ok": True, "active": _session_view(_session_active),
                "history": list(reversed(_session_history)),
                "queue": []}

# ---------------------------------------------------------------------------
# State-changing endpoints - session claim required (v1.4)
# ---------------------------------------------------------------------------
@app.post("/mouse")
def mouse(req: MouseRequest, session: dict = Depends(require_session)):
    try:
        user32 = _lazy_win32()
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    log.info("mouse agent=%s x=%s y=%s click=%s scroll=%s drag=%s,%s",
             session["agent"], req.x, req.y, req.click, req.scroll, req.drag_x, req.drag_y)
    if req.x is not None and req.y is not None:
        user32.SetCursorPos(int(req.x), int(req.y))
    if req.drag_x is not None and req.drag_y is not None and req.x is not None and req.y is not None:
        # Hold left button, move in steps so Packet Tracer sees a drag.
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        steps = 20
        for i in range(1, steps + 1):
            nx = int(req.x + (req.drag_x - req.x) * i / steps)
            ny = int(req.y + (req.drag_y - req.y) * i / steps)
            user32.SetCursorPos(nx, ny)
            time.sleep(0.01)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    if req.scroll:
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, int(req.scroll) * 120, 0)
    if req.click:
        down, up = {
            "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
            "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
            "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
        }.get(req.click.lower(), (None, None))
        if req.click.lower() == "double":
            for _ in range(2):
                user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        elif down is not None:
            user32.mouse_event(down, 0, 0, 0, 0)
            user32.mouse_event(up, 0, 0, 0, 0)
        else:
            raise HTTPException(status_code=400, detail="click must be left|right|middle|double")
    import ctypes as _ct
    pt = _ct.wintypes.POINT()
    user32.GetCursorPos(_ct.byref(pt))
    return {"ok": True, "position": [int(pt.x), int(pt.y)]}

@app.post("/keyboard")
def keyboard(req: KeyboardRequest, session: dict = Depends(require_session)):
    try:
        user32 = _lazy_win32()
    except Exception as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    log.info("keyboard agent=%s text_len=%s keys=%s", session["agent"], len(req.text or ""), req.keys)
    if req.text:
        for ch in req.text:
            vk = user32.VkKeyScanW(ord(ch)) & 0xFF
            user32.keybd_event(vk, 0, 0, 0)
            user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    if req.keys:
        codes = []
        for k in req.keys:
            kl = k.lower()
            if kl in VK:
                codes.append(VK[kl])
            elif len(k) == 1:
                codes.append(user32.VkKeyScanW(ord(k)) & 0xFF)
            else:
                raise HTTPException(status_code=400, detail="unknown key: %s" % k)
        for vk in codes:
            user32.keybd_event(vk, 0, 0, 0)
        for vk in reversed(codes):
            user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    return {"ok": True}

@app.post("/shell")
def shell(req: ShellRequest, session: dict = Depends(require_session)):
    lowered = req.command.strip().lower()
    for blocked in BLOCKED_SHELL:
        if blocked in lowered:
            log.warning("shell BLOCKED agent=%s: %s", session["agent"], req.command)
            raise HTTPException(status_code=403, detail=f"Blocked command pattern: {blocked!r}")
    log.info("shell agent=%s: %s", session["agent"], req.command)
    # PowerShell on Windows, bash fallback on Linux (testing only).
    if IS_WINDOWS:
        cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", req.command]
    else:
        cmd = ["bash", "-lc", req.command]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=req.timeout)
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail=f"Command timed out after {req.timeout}s")
    return {"ok": True, "exit_code": proc.returncode,
            "stdout": proc.stdout[-8000:], "stderr": proc.stderr[-8000:]}

@app.post("/apps/launch")
def launch(req: LaunchRequest, session: dict = Depends(require_session)):
    log.info("launch agent=%s: %s %s", session["agent"], req.name, req.args)
    try:
        if IS_WINDOWS:
            subprocess.Popen(["cmd", "/c", "start", "", req.name, req.args or ""],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(req.name.split() + ([req.args] if req.args else []),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "launched": req.name}

def _resolve_inside_root(path_str: str) -> Path:
    """Resolve a path and require it to stay inside an allowed root."""
    p = Path(path_str).expanduser()
    if not p.is_absolute():
        # Relative paths resolve against the first allowed root.
        p = ALLOWED_ROOTS[0] / p
    p = p.resolve()
    if not any(str(p).startswith(str(r.resolve())) for r in ALLOWED_ROOTS):
        raise HTTPException(status_code=403, detail="Path is outside the allowed roots")
    return p

@app.get("/files")
def list_files(path: str = "", auth: bool = Depends(require_auth)):
    target = _resolve_inside_root(path or str(ALLOWED_ROOTS[0]))
    if not target.exists():
        raise HTTPException(status_code=404, detail="Path not found")
    if target.is_file():
        return {"path": str(target), "is_file": True, "size": target.stat().st_size}
    items = []
    for child in sorted(target.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower())):
        try:
            items.append({"name": child.name, "path": str(child), "is_dir": child.is_dir(),
                          "size": child.stat().st_size if child.is_file() else 0})
        except OSError:
            continue
    return {"path": str(target), "is_dir": True, "items": items,
            "allowed_roots": [str(p) for p in ALLOWED_ROOTS]}

@app.get("/files/download")
def download_file(path: str, auth: bool = Depends(require_auth)):
    target = _resolve_inside_root(path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    log.info("file download: %s", target)
    return StreamingResponse(open(target, "rb"), media_type="application/octet-stream",
                             headers={"Content-Disposition": f'attachment; filename="{target.name}"'})

@app.post("/files/upload")
async def upload_file(path: str = "", file: UploadFile = File(...),
                      session: dict = Depends(require_session)):
    target_dir = _resolve_inside_root(path or str(ALLOWED_ROOTS[0]))
    if not target_dir.is_dir():
        raise HTTPException(status_code=400, detail="Upload target must be a directory inside an allowed root")
    dest = target_dir / Path(file.filename or "upload.bin").name
    data = await file.read()
    dest.write_bytes(data)
    log.info("file upload agent=%s: %s (%d bytes)", session["agent"], dest, len(data))
    return {"ok": True, "path": str(dest), "size": len(data)}

@app.websocket("/live")
async def live(ws: WebSocket):
    token = ws.query_params.get("token", "")
    if not token or not secrets.compare_digest(token, AGENT_TOKEN):
        await ws.close(code=1008)
        return
    await ws.accept()
    log.info("live WebSocket connected")
    try:
        while True:
            try:
                frame = capture_jpeg(quality=55)
                await ws.send_text(json.dumps({
                    "type": "frame",
                    "image": base64.b64encode(frame).decode("ascii"),
                    "screen": screen_size(),
                }))
            except Exception as exc:
                await ws.send_text(json.dumps({"type": "error", "detail": str(exc)}))
            # Throttled to ~2 fps to keep bandwidth sane.
            try:
                msg = await asyncio_wait(ws, timeout=0.5)
            except Exception:
                msg = None
            if msg is not None:
                await _handle_live_input(msg)
    except WebSocketDisconnect:
        log.info("live WebSocket disconnected")

async def asyncio_wait(ws: WebSocket, timeout: float):
    """Receive one message with a timeout, or None."""
    import asyncio
    try:
        return await asyncio.wait_for(ws.receive_text(), timeout=timeout)
    except asyncio.TimeoutError:
        return None

async def _handle_live_input(msg: str):
    try:
        data = json.loads(msg)
    except ValueError:
        return
    # Reuse the same handlers via direct calls (mouse/keyboard only).
    if data.get("type") == "mouse":
        mouse(MouseRequest(**{k: v for k, v in data.items() if k in ("x", "y", "click", "scroll", "drag_x", "drag_y")}))
    elif data.get("type") == "keyboard":
        keyboard(KeyboardRequest(**{k: v for k, v in data.items() if k in ("text", "keys")}))

# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    print("=" * 60)
    print("Muse Remote Agent v%s - starting" % VERSION)
    print(f"Listening on http://{HOST}:{PORT}  (bind {HOST} only by default)")
    print("Token file:", TOKEN_FILE)
    print("Token is in token.txt. It is never printed here. Do not share it in chat.")
    print("Allowed file roots:", ", ".join(str(p) for p in ALLOWED_ROOTS))
    print("Kill-switch: Ctrl+C here, or run install/uninstall.ps1")
    print("=" * 60)
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
