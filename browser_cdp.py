"""Deteksi browser Chrome dan Edge lewat Chrome DevTools Protocol.

Hanya localhost. Avelo tidak membuka port publik dan tidak mengubah
cara user membuka browser. Bila remote debugging belum aktif, modul
ini melaporkannya dan memberi langkah mengaktifkannya.

Elemen halaman dibaca lewat Accessibility tree tab yang sudah
terbuka, bounds-nya dari satu panggilan DOMSnapshot. Klik elemen
web lewat Input.dispatchMouseEvent di koordinat viewport CDP,
terikat ref snapshot live state, bukan klik koordinat layar
tebakan. Audit dan approval tetap jalur agent yang sama.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import subprocess
import tempfile
import struct
import time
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


def free_loopback_port() -> int:
    """Port acak bebas di loopback untuk sesi CDP Avelo."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def launch_cdp_browser(executable: str, url: str = "about:blank",
                       profile_dir: str = "",
                       popen=None) -> dict[str, Any]:
    """Luncurkan browser CDP opt-in milik Avelo.

    Loopback saja, port acak per sesi, profil terisolasi, tanpa
    --remote-allow-origins. Port mati saat proses browser berhenti.
    """
    if not executable:
        raise ValueError("executable browser wajib diisi")
    port = free_loopback_port()
    profile = profile_dir or tempfile.mkdtemp(
        prefix="avelo-cdp-profile-")
    args = [executable,
            "--remote-debugging-address=127.0.0.1",
            "--remote-debugging-port=%d" % port,
            "--user-data-dir=%s" % profile,
            "--no-first-run", url or "about:blank"]
    runner = popen or subprocess.Popen
    process = runner(args, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    return {"ok": True, "pid": getattr(process, "pid", None),
            "port": port, "profile_dir": profile,
            "bind": "127.0.0.1", "args": args,
            "_process": process}


def stop_cdp_browser(session: dict[str, Any]) -> dict[str, Any]:
    process = (session or {}).get("_process")
    if process is not None and hasattr(process, "terminate"):
        process.terminate()
    return {"ok": True, "stopped": True,
            "port": (session or {}).get("port")}


# --- Bounds dan aksi elemen web -------------------------------------
# Accessibility tree tidak membawa bounds sama sekali, itu sebab
# semua elemen CDP dulu bounds nol dan klik ref ditolak no_bounds.
# Bounds diambil satu panggilan DOMSnapshot untuk semua node,
# bukan getBoxModel per elemen yang bisa 100 panggilan per snapshot.

_METRICS_SCRIPT = r"""
(() => ({
  screen_x: window.screenX, screen_y: window.screenY,
  outer_width: window.outerWidth, outer_height: window.outerHeight,
  inner_width: window.innerWidth, inner_height: window.innerHeight,
  device_pixel_ratio: window.devicePixelRatio || 1,
  scroll_x: window.scrollX, scroll_y: window.scrollY,
  url: location.href, title: document.title || ''
}))()
"""


def viewport_metrics(ws) -> dict[str, Any]:
    """Posisi jendela, ukuran viewport, DPR, dan scroll halaman."""
    result = ws.call("Runtime.evaluate", {
        "expression": _METRICS_SCRIPT, "returnByValue": True}) or {}
    value = (result.get("result") or {}).get("value") or {}
    metrics = {}
    for key in ("screen_x", "screen_y", "outer_width", "outer_height",
                "inner_width", "inner_height", "scroll_x", "scroll_y"):
        try:
            metrics[key] = float(value.get(key) or 0)
        except (TypeError, ValueError):
            metrics[key] = 0.0
    try:
        metrics["device_pixel_ratio"] = float(
            value.get("device_pixel_ratio") or 1) or 1.0
    except (TypeError, ValueError):
        metrics["device_pixel_ratio"] = 1.0
    metrics["url"] = str(value.get("url") or "")
    metrics["title"] = str(value.get("title") or "")
    return metrics


def parse_dom_snapshot_bounds(snapshot: Any) -> dict[int, dict]:
    """DOMSnapshot jadi peta backendNodeId ke bounds dokumen.

    Layout bounds DOMSnapshot adalah koordinat dokumen CSS px.
    Node tanpa layout tidak masuk peta, bounds-nya tetap nol jujur.
    Beberapa entri layout untuk node yang sama: ambil yang terbesar.
    """
    out: dict[int, dict] = {}
    documents = (snapshot or {}).get("documents") or []
    for document in documents[:1]:  # dokumen utama, iframe di luar scope
        if not isinstance(document, dict):
            continue
        backend_ids = ((document.get("nodes") or {})
                       .get("backendNodeId") or [])
        layout = document.get("layout") or {}
        node_indexes = layout.get("nodeIndex") or []
        bounds_list = layout.get("bounds") or []
        for position, node_index in enumerate(node_indexes):
            if position >= len(bounds_list):
                break
            try:
                backend_id = int(backend_ids[int(node_index)])
                raw = bounds_list[position]
                rect = {"x": float(raw[0]), "y": float(raw[1]),
                        "w": float(raw[2]), "h": float(raw[3])}
            except (TypeError, ValueError, IndexError):
                continue
            if rect["w"] <= 0 or rect["h"] <= 0:
                continue
            previous = out.get(backend_id)
            if previous is None or \
                    rect["w"] * rect["h"] > previous["w"] * previous["h"]:
                out[backend_id] = rect
    return out


def document_to_viewport(rect: dict, metrics: dict) -> dict:
    """Bounds dokumen jadi bounds viewport, kurangi scroll halaman."""
    return {
        "x": round(float(rect["x"]) - float(metrics.get("scroll_x") or 0)),
        "y": round(float(rect["y"]) - float(metrics.get("scroll_y") or 0)),
        "w": round(float(rect["w"])), "h": round(float(rect["h"])),
    }


def viewport_to_screen(rect: dict, metrics: dict) -> dict:
    """Bounds viewport CSS px jadi bounds layar fisik.

    Posisi jendela dari screenX/screenY, chrome browser dari selisih
    outer dan inner, lalu dikali devicePixelRatio. Klik elemen web
    tidak memakai koordinat ini, klik memakai Input CDP di viewport
    supaya scaling Windows tidak menentukan benar salahnya klik.
    Bounds layar untuk marks, delta, dan pembaca manusia.
    """
    dpr = float(metrics.get("device_pixel_ratio") or 1) or 1.0
    chrome_x = max(0.0, (float(metrics.get("outer_width") or 0)
                         - float(metrics.get("inner_width") or 0)) / 2)
    chrome_y = max(0.0, float(metrics.get("outer_height") or 0)
                   - float(metrics.get("inner_height") or 0) - chrome_x)
    return {
        "x": round((float(metrics.get("screen_x") or 0) + chrome_x
                    + float(rect["x"])) * dpr),
        "y": round((float(metrics.get("screen_y") or 0) + chrome_y
                    + float(rect["y"])) * dpr),
        "w": round(float(rect["w"]) * dpr),
        "h": round(float(rect["h"]) * dpr),
    }


def enrich_ax_bounds(ws, nodes) -> dict[str, Any]:
    """Isi bounds node AX dari DOMSnapshot, satu panggilan saja.

    Gagal mengambil bounds bukan gagal membaca pohon: node tetap
    kembali dengan bounds nol dan alasan jujur di hasil.
    """
    try:
        metrics = viewport_metrics(ws)
        snapshot = ws.call("DOMSnapshot.captureSnapshot", {
            "computedStyles": [], "includeDOMRects": True}) or {}
    except Exception as exc:
        return {"bounds_count": 0, "bounds_error": str(exc)[:200]}
    document_bounds = parse_dom_snapshot_bounds(snapshot)
    filled = 0
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        try:
            backend_id = int(node.get("backendDOMNodeId") or 0)
        except (TypeError, ValueError):
            continue
        rect = document_bounds.get(backend_id)
        if not rect:
            continue
        viewport = document_to_viewport(rect, metrics)
        node["viewport_bounds"] = viewport
        node["bounds"] = viewport_to_screen(viewport, metrics)
        filled += 1
    return {"bounds_count": filled, "viewport": {
        "inner_width": metrics["inner_width"],
        "inner_height": metrics["inner_height"],
        "scroll_x": metrics["scroll_x"],
        "scroll_y": metrics["scroll_y"],
        "device_pixel_ratio": metrics["device_pixel_ratio"],
    }}


def _box_center(box_model: Any) -> Optional[tuple[float, float, dict]]:
    content = ((box_model or {}).get("model") or {}).get("content") or []
    if len(content) < 8:
        return None
    xs = [float(content[i]) for i in (0, 2, 4, 6)]
    ys = [float(content[i]) for i in (1, 3, 5, 7)]
    rect = {"x": round(min(xs)), "y": round(min(ys)),
            "w": round(max(xs) - min(xs)),
            "h": round(max(ys) - min(ys))}
    if rect["w"] <= 0 or rect["h"] <= 0:
        return None
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, rect


def _scroll_y(ws) -> float:
    result = ws.call("Runtime.evaluate", {
        "expression": "window.scrollY", "returnByValue": True}) or {}
    try:
        return float((result.get("result") or {}).get("value") or 0)
    except (TypeError, ValueError):
        return 0.0


def element_action(backend_id, action: str, value=None, url: str = "",
                   ports: tuple[int, ...] = DEFAULT_PORTS,
                   timeout: float = 5.0, ws_factory=None,
                   detected: Optional[dict] = None,
                   sleep=time.sleep) -> dict[str, Any]:
    """Klik, fokus, atau scroll elemen web terikat backend node id.

    Elemen digeser ke viewport dulu, titik tengahnya diverifikasi
    di dalam viewport, baru Input.dispatchMouseEvent. Di luar
    viewport atau tanpa box model berarti tidak diklik buta.
    """
    try:
        backend_id = int(backend_id)
    except (TypeError, ValueError):
        backend_id = 0
    if not backend_id:
        return {"ok": False, "error": "no_bounds",
                "message": "Elemen web tanpa backend node id. "
                           "Tidak diklik buta."}
    detected = detected or detect_cdp(ports)
    if not detected.get("active"):
        return {"ok": False, "error": "cdp_unavailable",
                "message": ENABLE_HINT}
    tabs = [t for t in detected.get("tabs") or []
            if t.get("websocket_url")]
    tab = next((t for t in tabs
                if url and str(t.get("url") or "").split("?")[0]
                .split("#")[0] == str(url).split("?")[0].split("#")[0]),
               tabs[0] if tabs else None)
    if tab is None:
        return {"ok": False, "error": "cdp_unavailable",
                "message": "CDP aktif tapi tidak ada tab halaman."}
    factory = ws_factory or (
        lambda ws_url: CdpWebSocket(ws_url, timeout=timeout))
    ws = factory(tab["websocket_url"])
    try:
        if action == "scroll":
            metrics = viewport_metrics(ws)
            before = _scroll_y(ws)
            try:
                delta = float(value) if value not in (None, "") else 600
            except (TypeError, ValueError):
                delta = 600
            delta = max(-5000.0, min(5000.0, delta)) or 600
            ws.call("Input.dispatchMouseEvent", {
                "type": "mouseWheel",
                "x": metrics["inner_width"] / 2,
                "y": metrics["inner_height"] / 2,
                "deltaX": 0, "deltaY": delta})
            sleep(0.35)
            after = _scroll_y(ws)
            return {"ok": after != before, "path": "cdp",
                    "action": "scroll", "scroll_before": before,
                    "scroll_after": after,
                    "error": None if after != before
                    else "scroll_no_change",
                    "message": "" if after != before else
                    "Posisi scroll tidak berubah, mungkin sudah "
                    "di ujung halaman."}
        ws.call("DOM.scrollIntoViewIfNeeded",
                {"backendNodeId": backend_id})
        sleep(0.15)
        if action == "focus":
            ws.call("DOM.focus", {"backendNodeId": backend_id})
            return {"ok": True, "path": "cdp", "action": "focus"}
        box = _box_center(ws.call(
            "DOM.getBoxModel", {"backendNodeId": backend_id}))
        if box is None:
            return {"ok": False, "error": "no_bounds",
                    "message": "Elemen web tanpa box model nyata. "
                               "Tidak diklik buta."}
        center_x, center_y, rect = box
        metrics = viewport_metrics(ws)
        if not (0 <= center_x <= metrics["inner_width"]
                and 0 <= center_y <= metrics["inner_height"]):
            return {"ok": False, "error": "out_of_viewport",
                    "message": "Titik tengah elemen di luar viewport "
                               "sesudah scrollIntoView. Tidak diklik.",
                    "viewport_bounds": rect}
        if action == "scroll_to":
            return {"ok": True, "path": "cdp", "action": "scroll_to",
                    "viewport_bounds": rect,
                    "scroll_y": metrics["scroll_y"]}
        button = {"click": "left", "right_click": "right",
                  "double_click": "left"}.get(action)
        if button is None:
            return {"ok": False, "error": "unknown_action",
                    "message": "Aksi CDP tidak dikenal: %s" % action}
        click_count = 2 if action == "double_click" else 1
        ws.call("Input.dispatchMouseEvent", {
            "type": "mouseMoved", "x": center_x, "y": center_y})
        for count in range(1, click_count + 1):
            ws.call("Input.dispatchMouseEvent", {
                "type": "mousePressed", "x": center_x, "y": center_y,
                "button": button, "clickCount": count})
            ws.call("Input.dispatchMouseEvent", {
                "type": "mouseReleased", "x": center_x, "y": center_y,
                "button": button, "clickCount": count})
        return {"ok": True, "path": "cdp", "action": action,
                "viewport_bounds": rect,
                "center": {"x": round(center_x), "y": round(center_y)}}
    finally:
        if hasattr(ws, "close"):
            ws.close()


def accessibility_tree(ports: tuple[int, ...] = DEFAULT_PORTS,
                       timeout: float = 5.0,
                       ws_factory=None,
                       detected: Optional[dict] = None) -> dict[str, Any]:
    """Accessibility tree CDP dari tab localhost yang opt-in.

    Mengembalikan node mentah CDP. Konversi ke elemen live state
    dilakukan live_state.cdp_ax_elements. Ref elemen web mati
    saat navigasi karena URL ikut sidik jari elemen.
    """
    detected = detected or detect_cdp(ports)
    if not detected.get("active"):
        return {"ok": False, "active": False, "source": "cdp",
                "nodes": [], "elements": [], "hint": ENABLE_HINT}
    tab = next((t for t in detected.get("tabs") or []
                if t.get("websocket_url")), None)
    if tab is None:
        return {"ok": False, "active": True, "source": "cdp",
                "nodes": [], "elements": [],
                "hint": "CDP aktif tapi tidak ada tab halaman."}
    factory = ws_factory or (
        lambda url: CdpWebSocket(url, timeout=timeout))
    ws = factory(tab["websocket_url"])
    try:
        ws.call("Accessibility.enable", {})
        result = ws.call("Accessibility.getFullAXTree", {}) or {}
        nodes = result.get("nodes") or []
        enriched = enrich_ax_bounds(ws, nodes) if nodes else {}
    finally:
        if hasattr(ws, "close"):
            ws.close()
    return {"ok": bool(nodes), "active": True, "source": "cdp",
            "browser": detected.get("browser") or "",
            "port": detected.get("port"), "tab": tab,
            "url": tab.get("url") or "",
            "title": tab.get("title") or "",
            "nodes": nodes, "count": len(nodes), **enriched}
