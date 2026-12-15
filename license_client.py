"""Client lisensi Avelo: aktivasi, validasi, tier Free/Pro/Team.

Server: https://licenseavelo.tamadev.biz.id
Token JWT EdDSA (Ed25519) diverifikasi lokal dengan public key
bawaan. Verifier Ed25519 pure Python (RFC 8032) supaya tidak ada
dependensi baru di runtime. Tanpa key, Avelo jalan sebagai Free.
Key dan token disimpan di folder config pengguna di luar folder
instalasi, jadi tidak tertimpa saat update zip.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import re
import secrets
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import avelo_core
import crypto_hardening

DEFAULT_ENDPOINT = "https://licenseavelo.tamadev.biz.id"
# Public key server lisensi (raw Ed25519, base64). Bukan secret.
PUBLIC_KEY_B64 = "ip4BTjWng7KHCxwucb+mq7KT/WHrr19VxF62MbdcLQA="
ISSUER = "avelo-license"

TIER_FEATURES = {
    "free": ("remote_basic", "pairing_basic", "core_playbook"),
    "pro": ("remote_basic", "pairing_basic", "core_playbook",
            "ocr", "layered_detection", "custom_playbook",
            "dashboard", "priority_update", "full_access_audit"),
    "team": ("remote_basic", "pairing_basic", "core_playbook",
             "ocr", "layered_detection", "custom_playbook",
             "dashboard", "priority_update", "full_access_audit",
             "team_playbooks"),
}
VALIDATE_INTERVAL_SECONDS = 24 * 3600
# Format key server. Pengguna tidak perlu mengetik stripnya.
KEY_EXAMPLE = "AVELO-XXXX-XXXX-XXXX"
KEY_GROUPS = (5, 4, 4, 4)
KEY_COMPACT_LENGTH = sum(KEY_GROUPS)  # 17, tanpa strip
KEY_INPUT_LIMIT = 64


class LicenseError(Exception):
    def __init__(self, code, status=0, message="",
                 actual_length=None, expected_length=None):
        super().__init__(message or code)
        self.code = code
        self.status = status
        self.message = message or code
        self.actual_length = actual_length
        self.expected_length = expected_length


def endpoint():
    return os.environ.get("AVELO_LICENSE_URL", DEFAULT_ENDPOINT).rstrip("/")


def compact_key(value):
    """Ambil karakter key saja: huruf dan angka, selalu kapital.

    Strip, spasi, baris baru, tanda kutip, penanda bracketed
    paste, dan karakter kontrol dibuang. Jadi tempelan dengan
    strip, tanpa strip, ber-spasi, huruf kecil, atau huruf
    besar semuanya jadi bentuk yang sama.
    """
    text = str(value or "")
    text = text.replace("\x1b[200~", "").replace("\x1b[201~", "")
    return "".join(ch for ch in text.upper() if ch.isalnum())


def format_key(value):
    """Susun key jadi kelompok AVELO-XXXX-XXXX-XXXX.

    Strip dibuat otomatis sesudah kelompok pertama 5 karakter,
    lalu tiap 4 karakter. Pengguna tidak mengetik strip manual.
    Karakter berlebih tetap ditampilkan berkelompok supaya
    hitungan panjang yang salah terlihat jelas.
    """
    compact = compact_key(value)
    groups = []
    pos = 0
    for size in KEY_GROUPS:
        if pos >= len(compact):
            break
        groups.append(compact[pos:pos + size])
        pos += size
    while pos < len(compact):
        groups.append(compact[pos:pos + 4])
        pos += 4
    return "-".join(groups)


def normalize_key(value):
    """Bentuk kanonis licence key yang dikirim ke server."""
    return format_key(value)


def masked_key(value):
    """Tampilan aman key: satu bintang per karakter, strip otomatis."""
    return "".join(
        ch if ch == "-" else "*" for ch in format_key(value))


def key_length_error(value):
    """LicenseError bila panjang atau awalan key salah, else None."""
    compact = compact_key(value)
    if len(compact) == KEY_COMPACT_LENGTH and \
            compact.startswith("AVELO"):
        return None
    return LicenseError(
        "invalid_format", status=400,
        message="expected %d characters without strips like %s, "
                "got %d" % (KEY_COMPACT_LENGTH, KEY_EXAMPLE,
                            len(compact)),
        actual_length=len(compact),
        expected_length=KEY_COMPACT_LENGTH)


def _clipboard_text():
    """Teks clipboard Windows, atau kosong bila tidak bisa dibaca."""
    if os.name != "nt":
        return ""
    try:
        import ctypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        # Handle dan pointer 64-bit wajib dinyatakan, kalau tidak
        # ctypes memotongnya jadi int 32-bit dan clipboard gagal.
        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.GetClipboardData.argtypes = [ctypes.c_uint]
        user32.GetClipboardData.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        if not user32.OpenClipboard(None):
            return ""
        try:
            handle = user32.GetClipboardData(13)  # CF_UNICODETEXT
            if not handle:
                return ""
            locked = kernel32.GlobalLock(handle)
            if not locked:
                return ""
            try:
                return ctypes.wstring_at(locked)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()
    except Exception:
        return ""


def read_secret(prompt, getwch_fn=None, clipboard_fn=None, out=None):
    """Baca key termasking, strip kelompok muncul otomatis.

    getpass bawaan Windows membaca msvcrt.getwch tanpa echo dan
    tanpa dukungan tempel: di console lama Ctrl+V masuk sebagai
    satu karakter kontrol, pengguna tidak melihat apa pun, lalu
    Enter mengirim key nyaris kosong ke server. Pembaca ini
    menangani Ctrl+V dari clipboard, menampilkan satu bintang
    per karakter dalam kelompok AVELO-XXXX-XXXX-XXXX plus
    hitungan (masuk/17), dan membuang karakter kontrol lain.
    Strip dan spasi yang diketik manual diabaikan, Backspace
    menghapus karakter terakhir dan strip kelompok ikut hilang
    atau muncul mengikuti posisi, jadi tidak ada strip yatim.
    """
    import sys
    out = out if out is not None else sys.stdout
    if getwch_fn is None and os.name != "nt":
        import getpass
        value = normalize_key(getpass.getpass(prompt))
        out.write("%s%s (%d/%d)\n" % (
            prompt, masked_key(value), len(compact_key(value)),
            KEY_COMPACT_LENGTH))
        out.flush()
        return value
    if getwch_fn is None:
        import msvcrt
        getwch_fn = msvcrt.getwch
    clipboard_fn = clipboard_fn or _clipboard_text
    chars = []
    drawn = [0]

    def draw():
        # Gambar ulang satu baris: prompt, bintang berkelompok,
        # hitungan. Sisa tampilan lama sesudah Backspace atau
        # Ctrl+U ditimpa spasi, tanpa ANSI, aman di console lama.
        line = "%s%s (%d/%d)" % (
            prompt, masked_key("".join(chars)), len(chars),
            KEY_COMPACT_LENGTH)
        pad = max(0, drawn[0] - len(line))
        out.write("\r" + line + " " * pad)
        if pad:
            out.write("\r" + line)
        drawn[0] = len(line)
        out.flush()

    def add(text):
        for ch in compact_key(text):
            if len(chars) >= KEY_INPUT_LIMIT:
                break
            chars.append(ch)
        draw()

    draw()
    while True:
        ch = getwch_fn()
        if ch in ("\r", "\n"):
            draw()
            out.write("\n")
            out.flush()
            return format_key("".join(chars))
        if ch == "\x03":
            out.write("\n")
            out.flush()
            raise KeyboardInterrupt
        if ch == "\x16":  # Ctrl+V: tempel dari clipboard
            add(clipboard_fn())
            continue
        if ch in ("\x08", "\x7f"):  # Backspace, lompat kelompok rapi
            if chars:
                chars.pop()
            draw()
            continue
        if ch == "\x15":  # Ctrl+U: hapus semua
            chars.clear()
            draw()
            continue
        if ch in ("\x00", "\xe0"):  # tombol fungsi, lewati kodenya
            getwch_fn()
            continue
        if ch.isalnum():
            add(ch)
        # Strip, spasi, dan tanda lain sengaja diabaikan: strip
        # kelompok dibuat otomatis, bukan diketik manual.


def config_dir():
    override = os.environ.get("AVELO_LICENSE_CONFIG", "").strip()
    if override:
        return Path(override).expanduser().parent
    local = os.environ.get("LOCALAPPDATA", "").strip()
    if local:
        return Path(local) / "Avelo"
    return Path.home() / ".avelo"


def license_path():
    override = os.environ.get("AVELO_LICENSE_CONFIG", "").strip()
    if override:
        return Path(override).expanduser()
    return config_dir() / "license.json"


def _restrict(path):
    if os.name != "nt":
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return
    user = os.environ.get("USERNAME", "")
    if not user or not path.exists():
        return
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r",
             "%s:(R,W)" % user, "Administrators:(F)", "SYSTEM:(F)"],
            capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        pass


def load_store():
    # File lama teks asli dimigrasi ke DPAPI di Windows. Envelope
    # rusak gagal jujur sebagai store kosong plus status Doctor,
    # lisensi tidak diam-diam dianggap sah.
    try:
        return crypto_hardening.read_secret_json(
            license_path(), restrict=_restrict)
    except (OSError, ValueError, crypto_hardening.CryptoError):
        return {}


def save_store(data):
    crypto_hardening.write_secret_json(
        license_path(), data, restrict=_restrict)
    return data


# --- Identitas laptop -------------------------------------------------

def _machine_guid():
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(
                    winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\Microsoft\Cryptography") as key:
                return str(winreg.QueryValueEx(key, "MachineGuid")[0])
        except Exception:
            pass
    return ""


def _board_id():
    if os.name == "nt":
        for query in (
                "(Get-CimInstance Win32_ComputerSystemProduct).UUID",
                "(Get-CimInstance Win32_BaseBoard).SerialNumber"):
            try:
                out = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", query],
                    capture_output=True, text=True, timeout=10,
                    creationflags=getattr(
                        subprocess, "CREATE_NO_WINDOW", 0))
                value = out.stdout.strip()
                if value and value.lower() not in (
                        "to be filled by o.e.m.", "none", "default string"):
                    return value
            except (OSError, subprocess.TimeoutExpired):
                pass
    return ""


def _salt():
    path = config_dir() / "license-salt.txt"
    try:
        value = crypto_hardening.read_secret_text(
            path, restrict=_restrict).strip()
        if value:
            return value
    except (OSError, crypto_hardening.CryptoError):
        pass
    value = secrets.token_hex(32)
    try:
        crypto_hardening.write_secret_text(
            path, value, restrict=_restrict)
    except OSError:
        pass
    return value


def device_hash(machine_guid=None, board_id=None, salt=None):
    """Hash identitas laptop. Data mesin mentah tidak pernah dikirim."""
    guid = _machine_guid() if machine_guid is None else machine_guid
    board = _board_id() if board_id is None else board_id
    if not guid and not board:
        guid = "%s|%s" % (platform.node(), uuid.getnode())
    inner = hashlib.sha256(
        ("%s|%s" % (guid, board)).encode("utf-8")).hexdigest()
    return hashlib.sha256(
        ("%s|%s" % (salt or _salt(), inner)).encode("utf-8")).hexdigest()


# --- Ed25519 verify, pure Python RFC 8032 -----------------------------

_P = 2 ** 255 - 19
_Q = 2 ** 252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P != 0:
        x = (x * _I) % _P
    if x % 2 != 0:
        x = _P - x
    return x


_BY = (4 * pow(5, _P - 2, _P)) % _P
_B = (_xrecover(_BY), _BY)


def _edwards(p, q):
    x1, y1 = p
    x2, y2 = q
    denom = pow(1 + _D * x1 * x2 * y1 * y2, _P - 2, _P)
    x3 = (x1 * y2 + x2 * y1) * denom % _P
    denom = pow(1 - _D * x1 * x2 * y1 * y2, _P - 2, _P)
    y3 = (y1 * y2 + x1 * x2) * denom % _P
    return x3, y3


def _scalarmult(p, e):
    if e == 0:
        return (0, 1)
    q = _scalarmult(p, e // 2)
    q = _edwards(q, q)
    if e & 1:
        q = _edwards(q, p)
    return q


def _decode_point(data):
    if len(data) != 32:
        raise LicenseError("invalid_token")
    bits = int.from_bytes(data, "little")
    y = bits & ((1 << 255) - 1)
    sign = (bits >> 255) & 1
    if y >= _P:
        raise LicenseError("invalid_token")
    x = _xrecover(y)
    if x & 1 != sign:
        x = _P - x
    return (x, y)


def ed25519_verify(public_key, message, signature):
    """True bila signature Ed25519 valid untuk message."""
    if len(public_key) != 32 or len(signature) != 64:
        return False
    try:
        point_a = _decode_point(public_key)
        point_r = _decode_point(signature[:32])
    except LicenseError:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _Q:
        return False
    h = int.from_bytes(
        hashlib.sha512(signature[:32] + public_key + message).digest(),
        "little") % _Q
    # [S]B == R + [H]A
    return _scalarmult(_B, s) == _edwards(point_r, _scalarmult(point_a, h))


def ed25519_sign(seed, message):
    """Tanda tangan Ed25519 dari seed 32 byte. Untuk tes lokal."""
    digest = hashlib.sha512(seed).digest()
    a = int.from_bytes(digest[:32], "little")
    a &= (1 << 254) - 8
    a |= (1 << 254)
    public = _encode_point(_scalarmult(_B, a))
    r = int.from_bytes(
        hashlib.sha512(digest[32:] + message).digest(), "little") % _Q
    point_r = _encode_point(_scalarmult(_B, r))
    h = int.from_bytes(
        hashlib.sha512(point_r + public + message).digest(),
        "little") % _Q
    s = (r + h * a) % _Q
    return point_r + s.to_bytes(32, "little"), public


def _encode_point(point):
    x, y = point
    bits = y | ((x & 1) << 255)
    return bits.to_bytes(32, "little")


# --- JWT ---------------------------------------------------------------

def _b64url_decode(text):
    text = text.strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def verify_token(token, expected_device_hash=None, now=None,
                 public_key_b64=None):
    """Verifikasi JWT EdDSA. Kembalikan claims atau LicenseError.

    Tolak signature salah, kedaluwarsa, tier tidak dikenal, issuer
    salah, dan device_hash tidak cocok.
    """
    now = time.time() if now is None else now
    parts = str(token or "").split(".")
    if len(parts) != 3:
        raise LicenseError("invalid_token")
    try:
        header = json.loads(_b64url_decode(parts[0]))
        claims = json.loads(_b64url_decode(parts[1]))
        signature = _b64url_decode(parts[2])
    except Exception:
        raise LicenseError("invalid_token")
    if header.get("alg") != "EdDSA":
        raise LicenseError("invalid_token")
    public_key = base64.b64decode(public_key_b64 or PUBLIC_KEY_B64)
    message = ("%s.%s" % (parts[0], parts[1])).encode("ascii")
    if not ed25519_verify(public_key, message, signature):
        raise LicenseError("invalid_signature")
    if claims.get("iss") != ISSUER:
        raise LicenseError("invalid_issuer")
    if claims.get("tier") not in TIER_FEATURES:
        raise LicenseError("unknown_tier")
    def _norm_device(value):
        text = str(value or "")
        return text[len("sha256:"):] if text.startswith("sha256:") else text
    if expected_device_hash and \
            _norm_device(claims.get("device_hash")) != \
            _norm_device(expected_device_hash):
        raise LicenseError("device_mismatch")
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or now >= exp:
        raise LicenseError("token_expired")
    return claims


# --- HTTP ke server lisensi -------------------------------------------

def _request(method, path, payload=None, opener=None, timeout=15):
    url = endpoint() + path
    data = None
    headers = {"Accept": "application/json",
               "User-Agent": "Avelo license client"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url, data=data, headers=headers, method=method)
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
            return response.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(body) if body else {}
        except ValueError:
            parsed = {}
        code = str(parsed.get("error") or parsed.get("code")
                   or "http_%d" % exc.code)
        raise LicenseError(code, status=exc.code,
                           message=str(parsed.get("message") or code))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise LicenseError("network_error", message=str(exc))


def health(opener=None):
    _status, data = _request("GET", "/healthz", opener=opener)
    return data


def remote_public_key(opener=None):
    _status, data = _request("GET", "/v1/public-key", opener=opener)
    return data


OWNER_NAME_KEYS = ("owner_name", "display_name", "name",
                   "customer_name", "licensee_name", "account_name")


def _owner_name(data, claims):
    """Nama pemilik dari server atau token, dibersihkan. Boleh kosong."""
    for source in (data or {}, claims or {}):
        for key in OWNER_NAME_KEYS:
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                clean = " ".join(value.split())
                clean = "".join(ch for ch in clean
                                if ch.isprintable() and ch not in "<>\x1b")
                return clean[:60].strip()
    return ""


TEAM_NAME_KEYS = ("team_name", "team", "organization", "org_name")
MEMBER_NAME_KEYS = ("member_name", "member", "seat_name")


def _clean_text(value, limit=80):
    if not isinstance(value, str):
        return ""
    clean = " ".join(value.split())
    clean = "".join(ch for ch in clean
                    if ch.isprintable() and ch not in "<>\x1b")
    return clean[:limit].strip()


def _clean_int(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if 0 <= number <= 100000 else None


def _team_info(data, claims):
    """Info Team satu key per anggota dari server atau token.

    Client siap menerima team_name, member_name, seat_id,
    seats_used, dan seats_total bila server mengirimnya.
    Semua opsional: server lama tanpa field ini tetap jalan,
    dan tidak ada nama atau seat palsu yang ditampilkan.
    """
    info = {}
    for source in (data or {}, claims or {}):
        if not info.get("team_name"):
            for key in TEAM_NAME_KEYS:
                value = _clean_text(source.get(key))
                if value:
                    info["team_name"] = value
                    break
        if not info.get("member_name"):
            for key in MEMBER_NAME_KEYS:
                value = _clean_text(source.get(key), 60)
                if value:
                    info["member_name"] = value
                    break
        if not info.get("seat_id"):
            value = _clean_text(source.get("seat_id"), 40)
            if value:
                info["seat_id"] = value
        for key in ("seats_used", "seats_total"):
            if info.get(key) is None:
                info[key] = _clean_int(
                    source.get(key) if source.get(key) is not None
                    else source.get(
                        "seat_count" if key == "seats_total" else key))
    return {key: value for key, value in info.items()
            if value not in (None, "")}


def _store_response(key, dev_hash, data, now=None):
    now = time.time() if now is None else now
    token = str(data.get("token") or "")
    claims = verify_token(token, expected_device_hash=dev_hash, now=now)
    tier = claims["tier"]
    features = [f for f in (data.get("features") or claims.get("features")
                            or TIER_FEATURES[tier])
                if f in TIER_FEATURES[tier]]
    store = {
        "license_key": key,
        "token": token,
        "tier": tier,
        "features": features or list(TIER_FEATURES[tier]),
        "expires_at": data.get("expires_at"),
        "offline_until": data.get("offline_until") or claims.get("exp"),
        "device_hash": dev_hash,
        "last_validated": now,
        # Penanda waktu terbesar yang pernah dilihat dari server.
        # Jam laptop dimundurkan jauh berarti validasi online lagi.
        "last_seen_at": max(now, float(claims.get("iat") or 0)),
        "reason": "",
        "owner_name": _owner_name(data, claims)
        or _team_info(data, claims).get("member_name", ""),
        "team": _team_info(data, claims) if tier == "team" else {},
    }
    save_store(store)
    return status(now=now, include_owner=True)


def activate(key, version="", opener=None, dev_hash=None, now=None):
    error = key_length_error(key)
    if error is not None:
        # Jangan kirim key kosong, sisa karakter kontrol, atau
        # panjang salah ke server. Ini kegagalan input lokal,
        # bukan key ditolak. Pesan membawa hitungan masuknya.
        raise error
    key = normalize_key(key)
    dev_hash = dev_hash or device_hash()
    _status, data = _request("POST", "/v1/activate", {
        "license_key": key,
        "device_hash": dev_hash,
        "avelo_version": version,
        "hostname_label": platform.node(),
    }, opener=opener)
    return _store_response(key, dev_hash, data, now=now)


def request_trial(email, version="", opener=None, dev_hash=None,
                  now=None):
    """Minta Trial Pro dari server lisensi, terikat laptop ini.

    Server yang memutuskan: satu trial per device dan email.
    Client tidak membuat timer lokal. Bila server belum
    menyediakan trial, error trial_unavailable jujur.
    Respons sukses bentuknya sama dengan activate: token,
    tier, features, expires_at, offline_until. Key bila
    dikirim server disimpan lokal, tidak pernah ditampilkan.
    """
    email = str(email or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise LicenseError("invalid_email")
    dev_hash = dev_hash or device_hash()
    try:
        _status, data = _request("POST", "/v1/trial", {
            "email": email,
            # Hash email membantu server menolak trial berulang
            # tanpa client membuat timer atau grant lokal apa pun.
            "email_hash": hashlib.sha256(email.encode()).hexdigest(),
            "device_hash": dev_hash,
            "avelo_version": version,
            "hostname_label": platform.node(),
        }, opener=opener)
    except LicenseError as exc:
        if exc.status in (404, 501) or exc.code in (
                "http_404", "http_501", "not_found"):
            raise LicenseError("trial_unavailable",
                               status=exc.status)
        raise
    key = normalize_key(data.get("license_key") or data.get("key"))
    return _store_response(key, dev_hash, data, now=now)


def validate(version="", opener=None, dev_hash=None, now=None):
    store = load_store()
    key = normalize_key(store.get("license_key"))
    if len(compact_key(key)) < 4:
        return status(now=now)
    dev_hash = dev_hash or device_hash()
    try:
        _status, data = _request("POST", "/v1/validate", {
            "license_key": key,
            "device_hash": dev_hash,
            "avelo_version": version,
        }, opener=opener)
    except LicenseError as exc:
        if exc.code in ("license_revoked", "license_expired") or \
                exc.status == 403:
            # Turun ke Free, data dan pairing tidak dihapus.
            store.pop("token", None)
            store["tier"] = "free"
            store["features"] = list(TIER_FEATURES["free"])
            store["reason"] = exc.code
            store["last_validated"] = time.time() if now is None else now
            save_store(store)
            return status(now=now)
        raise
    return _store_response(key, dev_hash, data, now=now)


def deactivate(opener=None, dev_hash=None):
    store = load_store()
    key = normalize_key(store.get("license_key"))
    if len(compact_key(key)) < 4:
        return status()
    dev_hash = dev_hash or device_hash()
    _request("POST", "/v1/deactivate", {
        "license_key": key, "device_hash": dev_hash}, opener=opener)
    save_store({"reason": "deactivated"})
    return status()


def _parse_time(value):
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and value:
        text = value.replace("Z", "+00:00")
        try:
            from datetime import datetime
            return datetime.fromisoformat(text).timestamp()
        except ValueError:
            return None
    return None


def status(now=None, dev_hash=None, include_owner=False):
    """Status lisensi lokal tanpa menampilkan key atau token."""
    now = time.time() if now is None else now
    store = load_store()
    result = {
        "tier": "free",
        "plan": avelo_core.plan_label("free"),
        "expires_label": avelo_core.format_license_date(
            store.get("expires_at")),
        "offline_label": avelo_core.format_license_date(
            store.get("offline_until")),
        "features": list(TIER_FEATURES["free"]),
        "expires_at": store.get("expires_at"),
        "offline_until": store.get("offline_until"),
        "device_bound": bool(store.get("device_hash")),
        "device_hash_short": str(store.get("device_hash") or "")[:12],
        "has_key": bool(store.get("license_key")),
        "reason": str(store.get("reason") or ""),
        "last_validated": store.get("last_validated"),
        "endpoint": endpoint(),
        "owner_name": "",
        "team": {},
    }
    # Anti clock rollback: jam dimundurkan lebih dari 5 menit dari
    # waktu server terakhir berarti turun ke Free sampai validasi
    # online berhasil lagi. Mengubah tanggal tidak memperpanjang.
    last_seen = float(store.get("last_seen_at")
                      or store.get("last_validated") or 0)
    if last_seen and now < last_seen - 300:
        result["reason"] = "clock_rollback"
        return result
    token = str(store.get("token") or "")
    if not token:
        result["reason"] = result["reason"] or "no_key"
        return result
    try:
        claims = verify_token(
            token,
            expected_device_hash=dev_hash or store.get("device_hash"),
            now=now)
    except LicenseError as exc:
        result["reason"] = exc.code
        return result
    offline_until = _parse_time(store.get("offline_until")) \
        or claims.get("exp")
    if offline_until and now >= offline_until:
        result["reason"] = "offline_expired"
        return result
    result["tier"] = claims["tier"]
    result["plan"] = avelo_core.plan_label(claims["tier"])
    result["features"] = list(TIER_FEATURES[claims["tier"]])
    result["reason"] = ""
    if claims["tier"] == "team":
        team = store.get("team")
        result["team"] = team if isinstance(team, dict) and team \
            else _team_info({}, claims)
    if include_owner and claims["tier"] in ("pro", "team"):
        result["owner_name"] = _owner_name(
            {"owner_name": store.get("owner_name")}, claims) \
            or result["team"].get("member_name", "")
    return result


def has_feature(feature, now=None):
    return feature in status(now=now)["features"]


def refresh_if_due(version="", opener=None, now=None, force=False):
    """Validasi online saat start dan berkala. Offline tetap jalan
    sampai offline_until. Kegagalan jaringan tidak menurunkan tier."""
    now = time.time() if now is None else now
    store = load_store()
    if not store.get("license_key"):
        return status(now=now)
    last = store.get("last_validated") or 0
    if not force and now - float(last) < VALIDATE_INTERVAL_SECONDS:
        return status(now=now)
    try:
        return validate(version=version, opener=opener, now=now)
    except LicenseError as exc:
        if exc.code == "network_error":
            return status(now=now)
        raise


def start_background_validation(version=""):
    """Validasi saat start tanpa memblokir, lalu berkala tiap 6 jam."""
    def worker():
        while True:
            try:
                refresh_if_due(version=version, force=True)
            except Exception:
                pass
            time.sleep(6 * 3600)
    thread = threading.Thread(target=worker, daemon=True,
                              name="avelo-license-validate")
    thread.start()
    return thread
