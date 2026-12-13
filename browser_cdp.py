"""Deteksi browser Chrome dan Edge lewat Chrome DevTools Protocol.

Hanya localhost. Avelo tidak membuka port publik dan tidak mengubah
cara user membuka browser. Bila remote debugging belum aktif, modul
ini melaporkannya dan memberi langkah mengaktifkannya.

Elemen halaman dibaca lewat Runtime.evaluate pada tab yang sudah
terbuka. Tidak ada klik lewat CDP di versi ini, klik tetap lewat
mouse agent supaya audit dan approval sama.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import urllib.error
import urllib.request
from typing import Any, Callable, Optional
from urllib.parse import urlparse

DEFAULT_PORTS = (9222, 9223, 9229, 9515)
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}

ENABLE_HINT = (
    "CDP belum aktif. Tutup browser, lalu buka lagi dari shortcut "
    "dengan tambahan --remote-debugging-port=9222 "
    "--remote-debugging-address=127.0.0.1. Port hanya di localhost. "
    "Jangan expose port ini ke jaringan."
)


def _http_json(url: str, timeout: float = 1.5) -> Any:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", "replace"))


def parse_tabs(data: Any, port: int) -> list[dict[str, Any]]:
    tabs = []
    if not isinstance(data, list):
        return tabs
    for item in data:
        if not isinstance(item, dict):
            continue
        if str(item.get("type") or "page") != "page":
            continue
        ws_url = str(item.get("webSocketDebuggerUrl") or "")
        tabs.append({
            "id": str(item.get("id") or ""),
            "title": str(item.get("title") or ""),
            "url": str(item.get("url") or ""),
            "type": "page",
            "port": int(port),
            "websocket_url": ws_url if _is_local_ws(ws_url) else "",
        })
    return tabs


def _is_local_ws(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in ("ws", "wss") and (parsed.hostname or "") in LOCAL_HOSTS


def detect_cdp(ports: tuple[int, ...] = DEFAULT_PORTS,
               fetcher: Optional[Callable[[str], Any]] = None) -> dict[str, Any]:
    """Cari CDP di port localhost yang umum. Tidak membuka port apa pun."""
    fetch = fetcher or _http_json
    checked = []
    for port in ports:
        checked.append(int(port))
        try:
            version = fetch("http://127.0.0.1:%d/json/version" % int(port))
            tabs_data = fetch("http://127.0.0.1:%d/json/list" % int(port))
        except Exception:
            continue
        browser = ""
        if isinstance(version, dict):
            browser = str(version.get("Browser") or "")
        return {
            "active": True,
            "port": int(port),
            "browser": browser,
            "tabs": parse_tabs(tabs_data, int(port)),
            "checked_ports": checked,
            "source": "cdp",
        }
    return {
        "active": False,
        "port": None,
        "browser": "",
        "tabs": [],
        "checked_ports": checked,
        "source": "cdp",
        "hint": ENABLE_HINT,
    }


# --- WebSocket client minimal, stdlib saja, hanya localhost ---

def encode_frame(payload: bytes, opcode: int = 0x1,
                 mask_key: Optional[bytes] = None) -> bytes:
    mask_key = mask_key or os.urandom(4)
    length = len(payload)
    header = bytearray([0x80 | opcode])
    if length < 126:
        header.append(0x80 | length)
    elif length <= 0xFFFF:
        header.append(0x80 | 126)
        header += struct.pack("!H", length)
    else:
        header.append(0x80 | 127)
        header += struct.pack("!Q", length)
    header += mask_key
    masked = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    return bytes(header) + masked


def decode_frame(buffer: bytes) -> Optional[tuple[int, bytes, int]]:
    """Baca satu frame server. Kembalikan opcode, payload, bytes terpakai."""
    if len(buffer) < 2:
        return None
    opcode = buffer[0] & 0x0F
    masked = bool(buffer[1] & 0x80)
    length = buffer[1] & 0x7F
    offset = 2
    if length == 126:
        if len(buffer) < offset + 2:
            return None
        length = struct.unpack("!H", buffer[offset:offset + 2])[0]
        offset += 2
    elif length == 127:
        if len(buffer) < offset + 8:
            return None
        length = struct.unpack("!Q", buffer[offset:offset + 8])[0]
        offset += 8
    mask_key = b""
    if masked:
        if len(buffer) < offset + 4:
            return None
        mask_key = buffer[offset:offset + 4]
        offset += 4
    if len(buffer) < offset + length:
        return None
    payload = buffer[offset:offset + length]
    if masked:
        payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    return opcode, payload, offset + length


class CdpWebSocket:
    def __init__(self, url: str, timeout: float = 5.0):
        if not _is_local_ws(url):
            raise ValueError("CDP hanya boleh ke localhost.")
        parsed = urlparse(url)
        self.host = parsed.hostname or "127.0.0.1"
        self.port = int(parsed.port or 9222)
        self.path = parsed.path or "/"
        if parsed.query:
            self.path += "?" + parsed.query
        self.timeout = timeout
        self.sock: Optional[socket.socket] = None
        self._buffer = b""
        self._next_id = 1

    def connect(self) -> None:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.sock.settimeout(self.timeout)
        request = (
            "GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\n"
            "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
            % (self.path, self.host, self.port, key))
        self.sock.sendall(request.encode("ascii"))
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("CDP menutup koneksi saat handshake.")
            response += chunk
            if len(response) > 65536:
                raise ConnectionError("Respons handshake CDP terlalu besar.")
        head, _, rest = response.partition(b"\r\n\r\n")
        if b" 101" not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("Handshake CDP gagal: %s"
                                  % head.split(b"\r\n", 1)[0].decode("utf-8", "replace"))
        self._buffer = rest

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.sendall(encode_frame(b"", opcode=0x8))
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def _recv_message(self) -> str:
        fragments: list[bytes] = []
        while True:
            frame = decode_frame(self._buffer)
            if frame is None:
                assert self.sock is not None
                chunk = self.sock.recv(65536)
                if not chunk:
                    raise ConnectionError("CDP menutup koneksi.")
                self._buffer += chunk
                continue
            opcode, payload, used = frame
            self._buffer = self._buffer[used:]
            if opcode == 0x9:  # ping, balas pong
                assert self.sock is not None
                self.sock.sendall(encode_frame(payload, opcode=0xA))
                continue
            if opcode == 0x8:
                raise ConnectionError("CDP menutup koneksi.")
            if opcode in (0x1, 0x2, 0x0):
                fragments.append(payload)
                # Frame tunggal dari CDP selalu FIN. Fragmentasi ditangani
                # sederhana: gabung sampai payload bisa di-parse JSON.
                joined = b"".join(fragments)
                try:
                    json.loads(joined.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue
                return joined.decode("utf-8")

    def call(self, method: str, params: Optional[dict] = None) -> Any:
        if self.sock is None:
            self.connect()
        message_id = self._next_id
        self._next_id += 1
        payload = json.dumps(
            {"id": message_id, "method": method, "params": params or {}}).encode("utf-8")
        assert self.sock is not None
        self.sock.sendall(encode_frame(payload))
        while True:
            data = json.loads(self._recv_message())
            if data.get("id") != message_id:
                continue
            if "error" in data:
                raise RuntimeError("CDP error: %s" % data["error"])
            return data.get("result")


_ELEMENT_SCRIPT = r"""
(() => {
  const wanted = __QUERY__;
  const exact = __EXACT__;
  const selector = 'a,button,input,select,textarea,label,[role="button"],' +
    '[role="link"],[role="checkbox"],[role="radio"],[role="tab"],' +
    '[role="menuitem"],h1,h2,h3,[onclick]';
  const out = [];
  const nodes = document.querySelectorAll(selector);
  for (const el of nodes) {
    const rect = el.getBoundingClientRect();
    if (!rect.width || !rect.height) continue;
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    const name = (el.innerText || el.value || el.getAttribute('aria-label') ||
      el.getAttribute('placeholder') || el.title || '').trim().replace(/\s+/g, ' ');
    if (!name) continue;
    const lower = name.toLowerCase();
    if (wanted && (exact ? lower !== wanted : !lower.includes(wanted))) continue;
    out.push({
      name: name.slice(0, 300),
      role: (el.getAttribute('role') || el.tagName || '').toLowerCase(),
      tag: (el.tagName || '').toLowerCase(),
      automation_id: el.id || '',
      rect: {
        left: Math.round(rect.left + window.screenX),
        top: Math.round(rect.top + window.screenY),
        right: Math.round(rect.right + window.screenX),
        bottom: Math.round(rect.bottom + window.screenY)
      },
      viewport_rect: {
        left: Math.round(rect.left), top: Math.round(rect.top),
        width: Math.round(rect.width), height: Math.round(rect.height)
      },
      enabled: !el.disabled,
      visible: true,
      window_title: document.title || '',
      url: location.href
    });
    if (out.length >= 100) break;
  }
  return out;
})()
"""


def normalize_cdp_elements(data: Any) -> list[dict[str, Any]]:
    elements = []
    if not isinstance(data, list):
        return elements
    for index, raw in enumerate(data):
        if not isinstance(raw, dict):
            continue
        rect = raw.get("rect") or {}
        left = int(rect.get("left") or 0)
        top = int(rect.get("top") or 0)
        right = int(rect.get("right") or left)
        bottom = int(rect.get("bottom") or top)
        width = max(0, right - left)
        height = max(0, bottom - top)
        seed = "%s|%s|%d|%d" % (raw.get("url"), raw.get("name"), left, top)
        elements.append({
            "id": "cdp-%d-%s" % (index, hashlib.sha256(seed.encode()).hexdigest()[:12]),
            "name": str(raw.get("name") or ""),
            "role": str(raw.get("role") or ""),
            "class_name": str(raw.get("tag") or ""),
            "automation_id": str(raw.get("automation_id") or ""),
            "rect": {"left": left, "top": top, "right": right, "bottom": bottom,
                     "width": width, "height": height},
            "center": {"x": left + width // 2, "y": top + height // 2},
            "enabled": bool(raw.get("enabled", True)),
            "visible": bool(raw.get("visible", True)),
            "value": None,
            "depth": 0,
            "window_title": str(raw.get("window_title") or ""),
            "url": str(raw.get("url") or ""),
            "source": "cdp",
            "confidence": None,
        })
    return elements


def cdp_elements(query: str = "", exact: bool = False,
                 ports: tuple[int, ...] = DEFAULT_PORTS,
                 timeout: float = 5.0) -> dict[str, Any]:
    """Baca elemen halaman dari tab CDP pertama yang punya websocket."""
    detected = detect_cdp(ports)
    if not detected["active"]:
        return {"ok": False, "active": False, "source": "cdp",
                "elements": [], "tabs": [], "hint": ENABLE_HINT,
                "checked_ports": detected["checked_ports"]}
    tab = next((t for t in detected["tabs"] if t.get("websocket_url")), None)
    if tab is None:
        return {"ok": False, "active": True, "source": "cdp",
                "elements": [], "tabs": detected["tabs"],
                "hint": "CDP aktif tapi tidak ada tab halaman."}
    script = (_ELEMENT_SCRIPT
              .replace("__QUERY__", json.dumps(str(query or "").strip().lower()))
              .replace("__EXACT__", "true" if exact else "false"))
    ws = CdpWebSocket(tab["websocket_url"], timeout=timeout)
    try:
        result = ws.call("Runtime.evaluate", {
            "expression": script, "returnByValue": True, "awaitPromise": False})
    finally:
        ws.close()
    value = ((result or {}).get("result") or {}).get("value")
    elements = normalize_cdp_elements(value)
    return {"ok": bool(elements), "active": True, "source": "cdp",
            "browser": detected.get("browser") or "",
            "port": detected.get("port"), "tab": tab,
            "elements": elements, "count": len(elements)}
