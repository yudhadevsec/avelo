"""Hardening kripto Avelo 1.9.6, stdlib saja.

Tiga hal, jujur soal batasnya:
1. Request signing HMAC-SHA256. Token tidak dikirim di kabel oleh
   client resmi, yang dikirim tanda tangan atas method, path,
   timestamp, nonce, dan hash body. Anti sadap token dan anti replay
   di dalam tailnet. Isi request tetap mengandalkan WireGuard
   Tailscale untuk kerahasiaan, signing bukan enkripsi payload.
2. Enkripsi at-rest Windows DPAPI terikat akun pemilik untuk file
   lisensi dan token master lokal. Di luar Windows tidak ada DPAPI:
   fallback dilaporkan, bukan diam-diam diklaim terenkripsi.
3. Status integritas file inti dari manifest SHA256 paket.

Bukan anti reverse-engineer. Source Python tetap terbaca, pertahanan
Pro ada di server lisensi.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

SIGN_WINDOW_SECONDS = 120
HEADER_KEY_ID = "X-Avelo-Key-Id"
HEADER_TIMESTAMP = "X-Avelo-Timestamp"
HEADER_NONCE = "X-Avelo-Nonce"
HEADER_SIGNATURE = "X-Avelo-Signature"
ENVELOPE_PREFIX = "AVELO-DPAPI-1:"


# ---------------------------------------------------------- Signing
def signing_key(token: str) -> bytes:
    """Kunci HMAC dari token. Token sendiri tidak pernah dikirim."""
    return hashlib.sha256(str(token or "").encode("utf-8")).digest()


def key_id(token: str) -> str:
    """Penanda kunci publik untuk mencari record client di server."""
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()[:16]


def canonical(method: str, path: str, timestamp: str, nonce: str,
              body: bytes) -> bytes:
    body_hash = hashlib.sha256(body or b"").hexdigest()
    return "\n".join((str(method or "").upper(), str(path or ""),
                      str(timestamp), str(nonce),
                      body_hash)).encode("utf-8")


def signature_for_key(key: bytes, method: str, path: str,
                      timestamp: str, nonce: str, body: bytes) -> str:
    return hmac.new(key, canonical(method, path, timestamp, nonce, body),
                    hashlib.sha256).hexdigest()


def sign_headers(token: str, method: str, path: str,
                 body: bytes = b"", timestamp=None, nonce=None) -> dict:
    """Header tanda tangan client resmi. Tanpa Authorization Bearer."""
    ts = str(int(time.time()) if timestamp is None else int(timestamp))
    nc = nonce or secrets.token_hex(16)
    return {
        HEADER_KEY_ID: key_id(token),
        HEADER_TIMESTAMP: ts,
        HEADER_NONCE: nc,
        HEADER_SIGNATURE: signature_for_key(
            signing_key(token), method, path, ts, nc, body or b""),
    }


class NonceCache:
    """Cache nonce anti-replay terbatas, kedaluwarsa ikut jendela."""

    def __init__(self, max_entries: int = 10000,
                 window: int = SIGN_WINDOW_SECONDS):
        self.max_entries = max(100, int(max_entries))
        self.window = int(window)
        self._seen: dict = {}

    def check_and_add(self, key: str, nonce: str,
                      now: float = None) -> bool:
        """True bila nonce baru. False berarti replay."""
        now = time.time() if now is None else now
        expired = [item for item, until in self._seen.items()
                   if until <= now]
        for item in expired:
            del self._seen[item]
        marker = "%s:%s" % (key, nonce)
        if marker in self._seen:
            return False
        if len(self._seen) >= self.max_entries:
            # Buang yang paling cepat kedaluwarsa, cache tetap terbatas.
            oldest = min(self._seen, key=self._seen.get)
            del self._seen[oldest]
        self._seen[marker] = now + self.window * 2
        return True


def verify_signature(key: bytes, method: str, path: str, timestamp,
                     nonce: str, signature: str, body: bytes,
                     now: float = None,
                     window: int = SIGN_WINDOW_SECONDS) -> str:
    """Kosong bila sah, selain itu sebab singkat tanpa nilai rahasia."""
    try:
        ts = int(str(timestamp).strip())
    except (TypeError, ValueError):
        return "bad_timestamp"
    now = time.time() if now is None else now
    if abs(now - ts) > window:
        return "stale_timestamp"
    if not nonce or len(str(nonce)) > 128:
        return "bad_nonce"
    expected = signature_for_key(key, method, path, str(ts),
                                 str(nonce), body or b"")
    if not signature or not secrets.compare_digest(
            expected, str(signature).strip().lower()):
        return "bad_signature"
    return ""


# ------------------------------------------------------------- DPAPI
class CryptoError(RuntimeError):
    pass


_backend = None  # injeksi tes: objek dengan protect/unprotect bytes


def set_backend(backend) -> None:
    """Hanya untuk tes. Produksi memakai DPAPI Windows."""
    global _backend
    _backend = backend


def dpapi_available() -> bool:
    return _backend is not None or os.name == "nt"


def dpapi_status() -> dict:
    if _backend is not None:
        return {"available": True, "detail": "test backend"}
    if os.name == "nt":
        return {"available": True, "detail": "Windows DPAPI, akun pemilik"}
    return {"available": False,
            "detail": "DPAPI hanya Windows, fallback file terbatasi izin"}


def _dpapi_call(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = DataBlob(len(data), buffer)
    blob_out = DataBlob()
    func = crypt32.CryptProtectData if protect else \
        crypt32.CryptUnprotectData
    # UI dilarang: agent tidak boleh memunculkan dialog kripto.
    flags = 0x1  # CRYPTPROTECT_UI_FORBIDDEN
    ok = func(ctypes.byref(blob_in), None, None, None, None, flags,
              ctypes.byref(blob_out))
    if not ok:
        raise CryptoError("DPAPI gagal, kode %s"
                          % ctypes.get_last_error())
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def protect_bytes(data: bytes) -> bytes:
    if _backend is not None:
        return _backend.protect(data)
    if os.name != "nt":
        raise CryptoError("DPAPI tidak tersedia di luar Windows")
    return _dpapi_call(data, True)


def unprotect_bytes(data: bytes) -> bytes:
    if _backend is not None:
        return _backend.unprotect(data)
    if os.name != "nt":
        raise CryptoError("DPAPI tidak tersedia di luar Windows")
    return _dpapi_call(data, False)


def encrypt_envelope(data: bytes) -> str:
    return ENVELOPE_PREFIX + base64.b64encode(
        protect_bytes(data)).decode("ascii")


def is_envelope(text: str) -> bool:
    return str(text or "").strip().startswith(ENVELOPE_PREFIX)


def decrypt_envelope(text: str) -> bytes:
    raw = str(text or "").strip()[len(ENVELOPE_PREFIX):]
    try:
        blob = base64.b64decode(raw.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError) as exc:
        raise CryptoError("Envelope kripto rusak") from exc
    return unprotect_bytes(blob)


def write_secret_text(path, text: str, restrict=None) -> dict:
    """Tulis rahasia terenkripsi DPAPI bila bisa.

    Fallback non-Windows: file teks dengan izin terbatasi, dan hasil
    menulis jujur encrypted False supaya Doctor bisa melaporkannya.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    encrypted = False
    payload = text
    if dpapi_available():
        payload = encrypt_envelope(text.encode("utf-8")) + "\n"
        encrypted = True
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    if restrict:
        restrict(tmp)
    tmp.replace(path)
    if restrict:
        restrict(path)
    return {"encrypted": encrypted, "path": str(path)}


def read_secret_text(path, restrict=None, migrate: bool = True) -> str:
    """Baca rahasia. File lama teks asli dimigrasi ke DPAPI.

    File envelope yang rusak atau tidak bisa dibuka gagal jujur
    dengan CryptoError, tidak diam-diam dianggap kosong.
    """
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if is_envelope(text):
        return decrypt_envelope(text).decode("utf-8")
    value = text.strip()
    if migrate and value and dpapi_available():
        write_secret_text(path, value, restrict=restrict)
    return value


def write_secret_json(path, data: dict, restrict=None) -> dict:
    return write_secret_text(
        path, json.dumps(data, indent=2), restrict=restrict)


def read_secret_json(path, restrict=None) -> dict:
    text = read_secret_text(path, restrict=restrict)
    data = json.loads(text)
    if not isinstance(data, dict):
        raise CryptoError("Isi file rahasia bukan objek JSON")
    return data


# ---------------------------------------------------------- Integritas
CORE_FILES = ("agent.py", "menu.py", "agentctl.py", "license_client.py",
              "avelo_core.py", "update_checker.py", "dashboard.py",
              "safety.py", "live_state.py", "performance.py",
              "detection.py", "crypto_hardening.py",
              "connor_client.py", "avelo_mcp.py")


def integrity_status(root=None) -> dict:
    """Verifikasi manifest paket. Tanpa manifest berarti dev build.

    Dev build dari source repo tidak punya integrity.json dan tidak
    dikunci. Paket rilis selalu membawa manifest, file inti berubah
    berarti modified True.
    """
    root = Path(root or Path(__file__).resolve().parent)
    manifest_path = root / "integrity.json"
    if not manifest_path.exists():
        return {"ok": True, "modified": False, "checked": 0,
                "changed": [], "detail": "dev build, tanpa manifest"}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ok": False, "modified": True, "checked": 0,
                "changed": ["integrity.json"],
                "detail": "manifest rusak"}
    changed = []
    for name, digest in (manifest or {}).items():
        target = root / name
        try:
            current = hashlib.sha256(target.read_bytes()).hexdigest()
        except OSError:
            current = ""
        if current != digest:
            changed.append(name)
    return {"ok": not changed, "modified": bool(changed),
            "checked": len(manifest or {}), "changed": changed,
            "detail": ("file inti berubah: " + ", ".join(changed)
                       if changed else "manifest cocok")}
