"""Live state Avelo 1.9.6: struktur layar, bukan screenshot per langkah.

Modul ini murni logika dan provider bisa diganti. Provider Windows
asli disambungkan agent.py dari UI Automation, CDP, OCR, dan capture
yang sudah ada. Di Linux, logika snapshot, delta, ref, frame diff,
dan aksi tetap teruji penuh dengan provider palsu.

Tidak ada dependensi baru. Isi layar tidak disimpan ke disk.
Nilai kolom password tidak pernah masuk snapshot.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import avelo_core
import performance
import safety

SCHEMA = "avelo.live_state/1"
AGENT_STATES = ("connecting", "idle", "working", "waiting_approval",
                "done", "failed")
ACTIONS = ("click", "right_click", "double_click", "set_text",
           "select", "toggle", "scroll_to", "scroll", "focus")
MAX_ELEMENTS = 100
MAX_DEPTH = 12
MAX_TEXT = 120
MAX_OCR_ELEMENTS = 60
MAX_OCR_REGIONS = 4
HISTORY = 20


def _now_iso(now=None):
    moment = datetime.fromtimestamp(
        time.time() if now is None else now, timezone.utc)
    return moment.isoformat().replace("+00:00", "Z")


def _clean_text(value, limit=MAX_TEXT):
    text = avelo_core.redact(str(value or "")).strip()
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[:limit] + "…(+%d chars)" % (len(text) - limit)
    return text


def value_matches(read_back, value):
    """Baca balik set_text sama persis dengan nilai yang diminta.

    Verifikasi internal memakai nilai penuh. Bentuk terpotong
    untuk payload, misalnya "abc…(+12 chars)", bukan bukti dan
    tidak pernah diterima di sini. Satu newline penutup dari
    editor teks seperti Notepad ditoleransi, isi lain harus sama.
    """
    if read_back is None:
        return False
    # Editor teks menambah akhiran wajar: beberapa newline
    # penutup dan spasi akhir, juga mengubah CRLF jadi LF.
    # Itu ditoleransi. Isi tengah beda tetap gagal.
    def norm(text):
        text = str(text).replace("\r\n", "\n").replace("\r", "\n")
        return text.rstrip(" \t\n")
    return norm(read_back) == norm(value or "")


def verify_diagnosis(read_back, value, is_password=False):
    """Diagnosis aman kegagalan verifikasi set_text.

    Agent pemilik tahu baca balik ketemu atau tidak dan panjang
    nilainya, tanpa nilai password pernah keluar. Nilai
    non-password yang diminta agent sendiri boleh terpotong.
    """
    found = read_back is not None
    diag = {
        "read_back_found": found,
        "want_len": len(str(value or "")),
        "read_len": len(str(read_back)) if found else None,
    }
    if found and not is_password:
        diag["read_back"] = _clean_text(read_back, 80)
    return diag


def _public_result(result):
    """Hasil aksi keluar: nilai penuh internal tidak ikut payload.

    Executor menyerahkan nilai penuh di _value_full untuk
    verifikasi. Payload hanya membawa value terpotong ringkas.
    """
    out = dict(result)
    full = out.pop("_value_full", None)
    if full is not None and not out.get("is_password"):
        out["value"] = _clean_text(full, 80)
    elif isinstance(out.get("value"), str):
        out["value"] = _clean_text(out["value"], 80)
    return out


def _bounds(raw):
    raw = raw if isinstance(raw, dict) else {}
    if "x" in raw or ("width" in raw and "left" not in raw):
        x = int(raw.get("x") or 0)
        y = int(raw.get("y") or 0)
        w = max(0, int(raw.get("w", raw.get("width")) or 0))
        h = max(0, int(raw.get("h", raw.get("height")) or 0))
        return {"x": x, "y": y, "w": w, "h": h}
    left = int(raw.get("left") or 0)
    top = int(raw.get("top") or 0)
    right = int(raw.get("right") or left)
    bottom = int(raw.get("bottom") or top)
    return {"x": left, "y": top,
            "w": max(0, right - left), "h": max(0, bottom - top)}


def _patterns(raw, role):
    given = raw.get("patterns") or raw.get("actions") or []
    out = []
    for item in given:
        name = str(item).strip().lower().replace("pattern", "")
        name = {"invoke": "click", "value": "set_text",
                "selectionitem": "select", "toggle": "toggle",
                "expandcollapse": "expand", "scroll": "scroll_to",
                "scrollitem": "scroll_to"}.get(name, name)
        if name and name not in out:
            out.append(name)
    role_l = str(role or "").lower()
    inferred = []
    if any(k in role_l for k in ("button", "link", "hyperlink",
                                 "menuitem", "tab")):
        inferred += ["click", "focus"]
    if any(k in role_l for k in ("edit", "textbox", "text field",
                                 "combobox", "search")):
        inferred += ["set_text", "focus"]
    if "checkbox" in role_l or "radio" in role_l:
        inferred += ["toggle", "select", "click", "focus"]
    if "listitem" in role_l or "treeitem" in role_l:
        inferred += ["select", "click", "focus"]
    if raw.get("source") in ("ocr", "mark", "screenshot"):
        inferred += ["click"]
    if raw.get("source") == "cdp":
        inferred += ["scroll_to", "scroll"]
    for name in inferred:
        if name not in out:
            out.append(name)
    return out[:8]


def fingerprint(element):
    """Sidik jari stabil antar snapshot untuk elemen yang sama."""
    bounds = element.get("bounds") or {}
    seed = "|".join(str(x) for x in (
        element.get("source") or "",
        element.get("automation_id") or "",
        element.get("runtime_id") or "",
        element.get("role") or "",
        element.get("name") or "",
        element.get("window_title") or "",
        element.get("url") or "",
        bounds.get("x"), bounds.get("y"),
        bounds.get("w"), bounds.get("h"),
    ))
    return hashlib.sha256(seed.encode("utf-8", "replace")).hexdigest()[:16]


def normalize_element(raw, index=0, source="uia"):
    """Satu elemen ringkas. Field kosong dibuang, rahasia diredaksi."""
    raw = raw if isinstance(raw, dict) else {}
    bounds = _bounds(raw.get("bounds") or raw.get("rect") or raw)
    role = _clean_text(raw.get("role") or raw.get("control_type")
                       or raw.get("class_name"), 80)
    if role.lower().startswith("controltype."):
        role = role.split(".", 1)[1]
    name = _clean_text(raw.get("name") or raw.get("text")
                       or raw.get("label"), 100)
    is_password = bool(raw.get("is_password") or raw.get("password"))
    element = {
        "ref": "e%d" % (index + 1),
        "role": role,
        "name": name,
        "bounds": bounds,
        "enabled": bool(raw.get("enabled", True)),
        "visible": bool(raw.get("visible",
                                 bounds["w"] > 0 and bounds["h"] > 0)),
        "source": str(raw.get("source") or source)[:40],
    }
    automation_id = _clean_text(raw.get("automation_id"), 120)
    if automation_id:
        element["automation_id"] = automation_id
    runtime_id = _clean_text(raw.get("runtime_id"), 120)
    if runtime_id:
        element["runtime_id"] = runtime_id
    window_title = _clean_text(raw.get("window_title"), 160)
    if window_title:
        element["window_title"] = window_title
    depth = int(raw.get("depth") or 0)
    if depth:
        element["depth"] = depth
    patterns = _patterns({**raw, "source": element["source"]}, role)
    if patterns:
        element["patterns"] = patterns
    if raw.get("focused") or raw.get("has_focus"):
        element["focused"] = True
    if raw.get("cdp_viewport"):
        # Internal untuk executor CDP, tidak masuk payload publik.
        element["cdp_viewport"] = _bounds(raw["cdp_viewport"])
    if is_password:
        element["is_password"] = True
        # Nilai password tidak pernah dibaca, apa pun kata provider.
    elif raw.get("value") not in (None, ""):
        element["value"] = _clean_text(raw.get("value"), 80)
    if raw.get("checked") is not None:
        element["checked"] = bool(raw.get("checked"))
    if raw.get("selected") is not None:
        element["selected"] = bool(raw.get("selected"))
    if raw.get("elevated"):
        element["elevated"] = True
    if raw.get("occluded"):
        element["occluded"] = True
    if raw.get("url"):
        # URL tanpa query, query bisa membawa token.
        element["url"] = _clean_text(
            str(raw.get("url")).split("?")[0].split("#")[0], 200)
    element["fingerprint"] = fingerprint(element)
    return element


def _window_of(raw_window, elements):
    raw = raw_window if isinstance(raw_window, dict) else {}
    title = _clean_text(raw.get("title") or raw.get("name"), 200)
    if not title and elements:
        title = str(elements[0].get("window_title") or "")
    window = {"title": title}
    process = _clean_text(raw.get("process") or raw.get("process_name"), 80)
    if process:
        window["process"] = process
    if raw.get("bounds") or raw.get("rect"):
        window["bounds"] = _bounds(raw.get("bounds") or raw.get("rect"))
    if raw.get("elevated"):
        window["elevated"] = True
    return window


def _intersects(a, b):
    return not (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"]
                or a["y"] + a["h"] <= b["y"]
                or b["y"] + b["h"] <= a["y"])


# ------------------------------------------------------------ Frame diff
def _frame_bytes(frame):
    """Terima (w, h, bytes), dict, baris list, atau PIL Image."""
    if frame is None:
        return None
    if isinstance(frame, dict):
        width = int(frame.get("width") or 0)
        height = int(frame.get("height") or 0)
        data = frame.get("data") or frame.get("pixels") or b""
        return width, height, bytes(data)
    if isinstance(frame, (tuple, list)) and len(frame) == 3 \
            and isinstance(frame[2], (bytes, bytearray)):
        return int(frame[0]), int(frame[1]), bytes(frame[2])
    if hasattr(frame, "convert") and hasattr(frame, "tobytes"):
        image = frame.convert("L")
        return image.width, image.height, image.tobytes()
    if isinstance(frame, (list, tuple)) and frame \
            and isinstance(frame[0], (list, tuple)):
        height = len(frame)
        width = len(frame[0])
        data = bytes(int(v) & 0xFF for row in frame for v in row)
        return width, height, data
    return None


class FrameDiffer:
    """Tile hash frame grayscale. Sederhana dan jujur.

    Tile yang berubah terus menerus dianggap animasi dan disaring
    sesudah ambang, daerah mask (kursor, jam) disaring dari awal.
    """

    def __init__(self, tile=64, noise=2, animated_after=5,
                 mask_regions=None):
        self.tile = max(8, int(tile))
        self.noise = max(0, int(noise))
        self.animated_after = max(2, int(animated_after))
        self.mask_regions = [_bounds(r) for r in (mask_regions or [])]
        self._previous = None
        self._streak = {}
        self._small_key = None
        self._small_streak = 0

    def set_mask_regions(self, regions):
        self.mask_regions = [_bounds(r) for r in (regions or [])]

    def _tiles(self, width, height, data):
        tiles = {}
        for ty in range(0, height, self.tile):
            for tx in range(0, width, self.tile):
                rows = []
                for y in range(ty, min(height, ty + self.tile)):
                    start = y * width + tx
                    rows.append(data[start:start + min(
                        self.tile, width - tx)])
                tiles[(tx, ty)] = b"".join(rows)
        return tiles

    def diff(self, frame):
        parsed = _frame_bytes(frame)
        if not parsed or parsed[0] <= 0 or parsed[1] <= 0:
            return {"changed_regions": [], "changed_ratio": 0.0,
                    "settled": True, "available": False}
        width, height, data = parsed
        if len(data) < width * height:
            data = data + bytes(width * height - len(data))
        tiles = self._tiles(width, height, data)
        if self._previous is None or self._previous[0] != (width, height):
            self._previous = ((width, height), tiles)
            self._streak = {}
            self._small_key = None
            self._small_streak = 0
            return {"changed_regions": [], "changed_ratio": 0.0,
                    "settled": True, "available": True,
                    "baseline": True}
        previous = self._previous[1]
        changed = []
        animated = 0
        for key, blob in tiles.items():
            old = previous.get(key, b"")
            if blob == old:
                self._streak[key] = 0
                continue
            if len(blob) == len(old) and blob:
                mean = sum(abs(a - b) for a, b in zip(blob, old)) \
                    / len(blob)
                if mean <= self.noise:
                    self._streak[key] = 0
                    continue
            rect = {"x": key[0], "y": key[1],
                    "w": min(self.tile, width - key[0]),
                    "h": min(self.tile, height - key[1])}
            if any(_intersects(rect, mask)
                   for mask in self.mask_regions):
                continue
            streak = self._streak.get(key, 0) + 1
            self._streak[key] = streak
            if streak >= self.animated_after:
                animated += 1
                continue
            changed.append(rect)
        self._previous = ((width, height), tiles)
        regions = _merge_regions(changed)
        area = sum(r["w"] * r["h"] for r in regions)
        ratio = round(area / float(width * height), 6) \
            if width and height else 0.0
        # Perubahan sangat kecil di tile yang sama berulang
        # (jam, indikator) tidak memblokir settle tanpa batas.
        settled = not regions
        if regions and ratio <= 0.003:
            key = tuple((r["x"], r["y"], r["w"], r["h"])
                        for r in regions)
            self._small_streak = self._small_streak + 1 \
                if key == self._small_key else 1
            self._small_key = key
            settled = self._small_streak >= 3
        else:
            self._small_key = None
            self._small_streak = 0
        return {"changed_regions": regions, "changed_ratio": ratio,
                "settled": settled, "available": True,
                "animated_tiles": animated}

    def reset(self):
        self._previous = None
        self._streak = {}
        self._small_key = None
        self._small_streak = 0


def _merge_regions(regions):
    """Gabung rect sebaris yang bersebelahan. Cukup, tidak rumit."""
    if not regions:
        return []
    ordered = sorted(regions, key=lambda r: (r["y"], r["x"]))
    merged = [dict(ordered[0])]
    for rect in ordered[1:]:
        last = merged[-1]
        if rect["y"] == last["y"] and rect["h"] == last["h"] \
                and rect["x"] <= last["x"] + last["w"]:
            last["w"] = max(last["x"] + last["w"],
                            rect["x"] + rect["w"]) - last["x"]
        else:
            merged.append(dict(rect))
    return merged[:64]


def wait_settle(frame_provider, quiet_ms=250, timeout_ms=5000,
                poll_ms=50, differ=None, sleep=time.sleep,
                clock=time.monotonic, adaptive=None):
    """Tunggu layar tenang. Timeout dilaporkan apa adanya."""
    differ = differ or FrameDiffer()
    if adaptive is None:
        adaptive = performance.flag("AVELO_ADAPTIVE_SETTLE", True)
    if adaptive:
        return performance.adaptive_settle(
            frame_provider, differ=differ, timeout_ms=timeout_ms,
            min_wait_ms=min(int(quiet_ms), 50),
            poll_ms=min(int(poll_ms), 40), stable_frames=2,
            sleep=sleep, clock=clock)
    quiet = max(0, int(quiet_ms)) / 1000.0
    timeout = max(0, min(int(timeout_ms), 120000)) / 1000.0
    poll = max(10, min(int(poll_ms), 5000)) / 1000.0
    started = clock()
    quiet_since = None
    attempts = 0
    last = {"changed_regions": [], "changed_ratio": 0.0,
            "settled": False}
    while True:
        attempts += 1
        last = differ.diff(frame_provider())
        now = clock()
        if last.get("settled"):
            if quiet_since is None:
                quiet_since = now
            if now - quiet_since >= quiet:
                return {"ok": True, "settled": True,
                        "attempts": attempts,
                        "elapsed_ms": round((now - started) * 1000, 1),
                        "changed_regions": last["changed_regions"],
                        "changed_ratio": last["changed_ratio"]}
        else:
            quiet_since = None
        if now - started >= timeout:
            return {"ok": False, "settled": False, "timeout": True,
                    "attempts": attempts,
                    "elapsed_ms": round((now - started) * 1000, 1),
                    "changed_regions": last["changed_regions"],
                    "changed_ratio": last["changed_ratio"],
                    "error": "not_settled"}
        sleep(poll)


# ------------------------------------------------------------ Agent state
class AgentState:
    """Satu status agent untuk popup, dashboard, API, dan MCP."""

    def __init__(self, clock=time.time):
        self._lock = threading.Lock()
        self._clock = clock
        self._state = "idle"
        self._detail = ""
        self._agent = ""
        self._task = ""
        self._updated_at = clock()
        self._history = []

    def set(self, state, detail="", agent="", task=""):
        state = str(state or "idle").lower()
        if state not in AGENT_STATES:
            state = "working"
        with self._lock:
            self._state = state
            if detail:
                self._detail = _clean_text(detail, 120)
            elif state in ("idle", "done", "failed"):
                self._detail = _clean_text(detail, 120)
            if agent:
                self._agent = _clean_text(agent, 80)
            if task:
                self._task = _clean_text(task, 160)
            self._updated_at = self._clock()
            self._history.append(
                {"state": state, "at": _now_iso(self._updated_at)})
            del self._history[:-20]
            return self._view_locked()

    def _view_locked(self):
        return {"state": self._state, "detail": self._detail,
                "agent": self._agent, "task": self._task,
                "updated_at": _now_iso(self._updated_at)}

    def view(self):
        with self._lock:
            return self._view_locked()

    def history(self):
        with self._lock:
            return list(self._history)


# ------------------------------------------------------------ OCR dan CDP
def ocr_elements(parsed, regions=None):
    """Hasil OCR jadi elemen teks berbatas, sumber ocr.

    Baris dipakai, bukan kata, supaya daftar ringkas. Daerah
    membatasi elemen hanya di region berubah atau kandidat.
    """
    parsed = parsed if isinstance(parsed, dict) else {}
    out = []
    for line in parsed.get("lines") or []:
        if not isinstance(line, dict):
            continue
        text = str(line.get("text") or "").strip()
        if not text:
            continue
        bounds = _bounds(line.get("rect") or line.get("bounds") or {})
        if regions and not any(_intersects(bounds, _bounds(r))
                               for r in regions):
            continue
        out.append({"name": text, "role": "text", "bounds": bounds,
                    "source": "ocr", "enabled": True, "visible": True})
    return out


def cdp_ax_elements(nodes, url=""):
    """Pohon Accessibility CDP jadi elemen ringkas, sumber cdp.

    Node CDP: nodeId, backendDOMNodeId, role {value}, name {value},
    properties, childIds, ignored. AX tree tidak membawa bounds,
    bounds layar dan viewport diisi browser_cdp dari DOMSnapshot.
    Node tanpa layout tetap bounds nol jujur, bukan tebakan.
    """
    out = []
    for node in nodes or []:
        if not isinstance(node, dict) or node.get("ignored"):
            continue
        role = node.get("role")
        role = role.get("value") if isinstance(role, dict) else role
        name = node.get("name")
        name = name.get("value") if isinstance(name, dict) else name
        role = str(role or "").strip()
        name = str(name or "").strip()
        if not role and not name:
            continue
        if role in ("none", "generic", "InlineTextBox") and not name:
            continue
        props = {}
        for prop in node.get("properties") or []:
            if isinstance(prop, dict):
                value = prop.get("value")
                props[str(prop.get("name") or "")] = \
                    value.get("value") if isinstance(value, dict) else value
        element = {
            "name": name, "role": role, "source": "cdp",
            "automation_id": str(node.get("backendDOMNodeId") or ""),
            "runtime_id": str(node.get("nodeId") or ""),
            "bounds": _bounds(node.get("bounds") or {}),
            "cdp_viewport": _bounds(node.get("viewport_bounds") or {}),
            "enabled": not bool(props.get("disabled")),
            "visible": True, "url": url,
        }
        if props.get("focused"):
            element["focused"] = True
        if props.get("checked") is not None:
            element["checked"] = props.get("checked") in (
                True, "true", "mixed")
        if props.get("selected") is not None:
            element["selected"] = bool(props.get("selected"))
        if role in ("textbox", "searchbox") and \
                str(props.get("autocomplete") or "") == "current-password":
            element["is_password"] = True
        out.append(element)
    return out


def set_of_marks(elements, limit=60):
    """Nomor pada elemen terstruktur yang bounds-nya diketahui."""
    limit = max(1, min(int(limit), 100))
    marks = []
    for element in elements or []:
        if len(marks) >= limit:
            break
        bounds = element.get("bounds") or {}
        if not bounds.get("w") or not bounds.get("h"):
            continue
        if not element.get("visible", True):
            continue
        marks.append({
            "mark": len(marks) + 1,
            "ref": element.get("ref") or "",
            "label": _clean_text(element.get("name"), 120),
            "role": _clean_text(element.get("role"), 60),
            "bounds": bounds,
            "center": {"x": bounds["x"] + bounds["w"] // 2,
                       "y": bounds["y"] + bounds["h"] // 2},
            "source": element.get("source") or "uia",
        })
    return marks


JUNK_WINDOW_NAMES = {
    "syn zoom window", "program manager", "default ime",
    "msctfime ui", "windows input experience",
}
JUNK_CLASS_NAMES = {
    "tooltips_class32", "ime", "msctfime ui", "synzoomwindow",
}


def _is_junk_element(raw, element):
    name = element["name"].strip().lower()
    klass = str((raw or {}).get("class_name") or "").strip().lower()
    if name in JUNK_WINDOW_NAMES or klass in JUNK_CLASS_NAMES:
        return True
    if not element["visible"] and not element.get("focused"):
        return True
    bounds = element["bounds"]
    if element["source"] != "cdp" and \
            (not bounds["w"] or not bounds["h"]) and \
            not element.get("focused"):
        return True
    if not element["name"] and not element.get("automation_id") \
            and not element.get("patterns"):
        return True
    return False


def _element_priority(element):
    if element.get("focused"):
        return 0
    patterns = set(element.get("patterns") or [])
    if patterns & {"click", "set_text", "select", "toggle",
                   "expand"} and element["name"]:
        return 1
    if element["name"]:
        return 2
    if patterns:
        return 3
    return 4


def _public_element(element):
    """Elemen keluar ringkas.

    Tanpa sidik jari dan runtime_id internal, sumber uia adalah
    bawaan jadi tidak diulang, pola aksi satu string koma.
    """
    out = {}
    for key, value in element.items():
        if key in ("fingerprint", "depth", "runtime_id",
                   "cdp_viewport"):
            continue
        if key in ("enabled", "visible") and value is True:
            continue
        if key == "source" and value == "uia":
            continue
        if key == "patterns":
            value = ",".join(value)
        out[key] = value
    return out


def _public_snapshot(snap):
    out = dict(snap)
    out["elements"] = [_public_element(e) for e in snap["elements"]]
    return out


# ------------------------------------------------------------ Mesin utama
class LiveStateEngine:
    """Snapshot, delta, revalidasi ref, aksi, dan wait.

    Provider semua opsional dan bisa diganti di tes:
    uia_provider(max_depth, max_elements) -> dict/list elemen
    cdp_provider() -> dict/list elemen web
    ocr_provider(regions) -> list elemen ocr
    frame_provider() -> frame grayscale untuk diff
    executor(element, action, value) -> dict hasil aksi
    """

    def __init__(self, uia_provider=None, cdp_provider=None,
                 ocr_provider=None, frame_provider=None,
                 executor=None, security_mode="balanced",
                 mask_provider=None,
                 clock=time.time, sleep=time.sleep,
                 monotonic=time.monotonic,
                 targeted_revalidator=None, async_verify=None,
                 metrics=None):
        self.uia_provider = uia_provider
        self.cdp_provider = cdp_provider
        self.ocr_provider = ocr_provider
        self.frame_provider = frame_provider
        self.executor = executor
        self.security_mode = security_mode
        self.mask_provider = mask_provider
        self.clock = clock
        self.sleep = sleep
        self.monotonic = monotonic
        self.targeted_revalidator = targeted_revalidator
        self.async_verify = async_verify
        self.metrics = metrics or performance.METRICS
        self.ref_cache = performance.RefCache(ttl=3.0, clock=monotonic)
        self.tree_cache = performance.TreeCache(ttl=2.5, clock=monotonic)
        self.last_async_verify = None
        self._async_threads = []
        self.differ = FrameDiffer()
        self.agent_state = AgentState(clock=clock)
        self._lock = threading.Lock()
        self._next_id = 0
        self._snapshots = {}
        self._order = []
        self._ocr_cache = []

    def performance_stats(self):
        return {
            "flags": performance.flags(),
            "ref_cache": self.ref_cache.stats(),
            "tree_cache": self.tree_cache.stats(),
            "latency": self.metrics.summary(),
            "counters": performance.COUNTERS.summary(),
            "ocr_timeout_ms": performance.ocr_timeout_ms(),
            "last_async_verify": self.last_async_verify,
        }

    def flush_async_verify(self, timeout=5.0):
        deadline = self.monotonic() + max(0.0, float(timeout))
        for thread in list(self._async_threads):
            thread.join(timeout=max(0.0, deadline - self.monotonic()))
        self._async_threads = [t for t in self._async_threads
                               if t.is_alive()]
        return not self._async_threads

    def _mask_regions(self):
        regions = []
        if self.mask_provider is not None:
            try:
                given = self.mask_provider()
                if isinstance(given, dict):
                    given = [given]
                regions = [_bounds(r) for r in (given or [])]
            except Exception:
                regions = []
        self.differ.set_mask_regions(regions)
        return regions

    def _mode(self):
        mode = self.security_mode() if callable(self.security_mode) \
            else self.security_mode
        mode = str(mode or "balanced").lower()
        return mode if mode in ("strict", "balanced", "free") \
            else "balanced"

    def _collect(self, sources, max_depth, max_elements,
                 changed_regions, mask_regions=(),
                 cache_allowed=False):
        raw_elements = []
        window = {}
        errors = []
        wanted = set(sources or ("uia", "cdp"))
        cache_ok = bool(cache_allowed
                        and performance.flag("AVELO_TREE_CACHE", True))
        if "uia" in wanted and self.uia_provider is not None:
            key = ("uia", int(max_depth), int(max_elements))
            cached = self.tree_cache.get(key) if cache_ok else None
            if cached is not None:
                window = cached.get("window") or {}
                raw_elements += list(cached.get("elements") or [])
            else:
                try:
                    result = self.uia_provider(max_depth, max_elements)
                    if isinstance(result, dict):
                        window = result.get("window") or {}
                        found = list(result.get("elements") or [])
                    elif isinstance(result, list):
                        found = result
                    else:
                        found = []
                    raw_elements += found
                    self.tree_cache.put(
                        key, {"window": window, "elements": found})
                except Exception as exc:
                    errors.append({"source": "uia",
                                   "error": _clean_text(exc, 200)})
        if "cdp" in wanted and self.cdp_provider is not None:
            key = ("cdp",)
            cached = self.tree_cache.get(key) if cache_ok else None
            if cached is not None:
                if cached.get("window"):
                    window = window or cached["window"]
                raw_elements += list(cached.get("elements") or [])
            else:
                try:
                    result = self.cdp_provider()
                    if isinstance(result, dict):
                        if result.get("window"):
                            window = window or result["window"]
                        found = list(result.get("elements") or [])
                        if result.get("error"):
                            errors.append({"source": "cdp",
                                           "error": _clean_text(
                                               result["error"], 200)})
                        else:
                            self.tree_cache.put(
                                key, {"window": result.get("window") or {},
                                      "elements": found})
                    elif isinstance(result, list):
                        found = result
                        self.tree_cache.put(
                            key, {"window": {}, "elements": found})
                    else:
                        found = []
                    raw_elements += found
                except Exception as exc:
                    errors.append({"source": "cdp",
                                   "error": _clean_text(exc, 200)})
        ocr_info = None
        if "ocr" in wanted and self.ocr_provider is not None:
            # OCR hanya daerah berubah sesudah mask popup. Daerah
            # kosong berarti tidak OCR jendela penuh diam-diam,
            # cache lama dipakai dan alasannya jelas di respons.
            candidate = [_bounds(r) for r in (changed_regions or [])
                         if _bounds(r)["w"] and _bounds(r)["h"]]
            candidate.sort(key=lambda r: r["w"] * r["h"],
                           reverse=True)
            truncated = len(candidate) > MAX_OCR_REGIONS
            candidate = candidate[:MAX_OCR_REGIONS]
            ocr_info = {"regions": candidate,
                        "max_elements": MAX_OCR_ELEMENTS}
            if truncated:
                ocr_info["regions_truncated"] = True
            kept = []
            for item in self._ocr_cache:
                bounds = _bounds(item.get("bounds") or {})
                if any(_intersects(bounds, m) for m in mask_regions):
                    continue
                if candidate and any(_intersects(bounds, r)
                                     for r in candidate):
                    continue
                kept.append(item)
            if not candidate:
                ocr_info["note"] = "no_changed_region"
                self._ocr_cache = kept[:MAX_OCR_ELEMENTS]
                raw_elements += list(self._ocr_cache)
            else:
                try:
                    fresh, ocr_timed_out = \
                        performance.run_with_ocr_timeout(
                            lambda: self.ocr_provider(candidate))
                    if ocr_timed_out:
                        ocr_info["timeout"] = True
                        ocr_info["timeout_ms"] = \
                            performance.ocr_timeout_ms()
                        errors.append({
                            "source": "ocr",
                            "error": "ocr_timeout %d ms"
                                     % performance.ocr_timeout_ms()})
                        fresh = []
                    fresh = fresh or []
                    # Teks popup sendiri tidak pernah jadi elemen.
                    fresh = [item for item in fresh
                             if not any(_intersects(
                                 _bounds(item.get("bounds") or {}), m)
                                 for m in mask_regions)]
                    if len(fresh) > MAX_OCR_ELEMENTS:
                        ocr_info["elements_truncated"] = True
                    fresh = list(fresh)[:MAX_OCR_ELEMENTS]
                    self._ocr_cache = (kept + fresh)[
                        :MAX_OCR_ELEMENTS]
                    raw_elements += list(self._ocr_cache)
                except Exception as exc:
                    errors.append({"source": "ocr",
                                   "error": _clean_text(exc, 200)})
        return raw_elements, window, errors, ocr_info

    def snapshot(self, sources=("uia", "cdp"), max_depth=8,
                 max_elements=MAX_ELEMENTS, include_marks=False,
                 mark_limit=60, _internal=False, refresh=False):
        started = self.monotonic()
        max_depth = max(1, min(int(max_depth), MAX_DEPTH))
        max_elements = max(1, min(int(max_elements), 2000))
        if refresh:
            self.tree_cache.invalidate()
            self.ref_cache.invalidate()
        mask_regions = self._mask_regions()
        diff = {"changed_regions": [], "changed_ratio": 0.0,
                "settled": True, "available": False}
        if self.frame_provider is not None:
            try:
                diff = self.differ.diff(self.frame_provider())
                if diff.get("available") and not diff["settled"]:
                    # Satu diff lawan snapshot lama hanya bilang
                    # layar berubah sejak itu, bukan masih bergerak.
                    # Frame kedua sesaat sesudahnya yang memutuskan
                    # settle. Itu sebab Settings dan Notepad tenang
                    # dilaporkan settled false di benchmark.
                    self.sleep(0.04 if performance.flag(
                        "AVELO_ADAPTIVE_SETTLE", True) else 0.15)
                    second = self.differ.diff(self.frame_provider())
                    regions = _merge_regions(
                        list(diff["changed_regions"])
                        + list(second["changed_regions"]))
                    diff = {
                        "changed_regions": regions,
                        "changed_ratio": max(
                            diff["changed_ratio"],
                            second["changed_ratio"]),
                        "settled": bool(second["settled"]),
                        "available": True,
                    }
            except Exception:
                diff = {"changed_regions": [], "changed_ratio": 0.0,
                        "settled": True, "available": False}
        cache_allowed = bool(
            not refresh and diff.get("available")
            and diff.get("settled")
            and float(diff.get("changed_ratio") or 0) <= 0.003)
        if diff.get("available") and not cache_allowed:
            self.tree_cache.invalidate()
        collect_started = self.monotonic()
        raw, window_raw, errors, ocr_info = self._collect(
            sources, max_depth, max_elements,
            diff["changed_regions"], mask_regions,
            cache_allowed=cache_allowed)
        self.metrics.record(
            "detection", (self.monotonic() - collect_started) * 1000)
        window = _window_of(window_raw, [])
        ranked = []
        seen = set()
        for index, item in enumerate(raw):
            if int((item or {}).get("depth") or 0) > max_depth \
                    and (item or {}).get("source", "uia") == "uia":
                continue
            element = normalize_element(
                item, 0,
                source=str((item or {}).get("source") or "uia"))
            if _is_junk_element(item, element):
                continue
            if element["fingerprint"] in seen:
                continue
            seen.add(element["fingerprint"])
            # Judul jendela cukup sekali di window, bukan tiap elemen.
            if element.get("window_title") == window.get("title"):
                element.pop("window_title", None)
            ranked.append((_element_priority(element), index, element))
        ranked.sort(key=lambda row: (row[0], row[1]))
        elements = []
        for _priority, _index, element in ranked[:max_elements]:
            element["ref"] = "e%d" % (len(elements) + 1)
            elements.append(element)
        with self._lock:
            self._next_id += 1
            snapshot_id = self._next_id
        if not window.get("title"):
            window = _window_of(window_raw, elements)
        focused = next((e["ref"] for e in elements
                        if e.get("focused")), None)
        invalidated = [e["ref"] for e in elements
                       if diff["changed_regions"] and any(
                           _intersects(e["bounds"], r)
                           for r in diff["changed_regions"])]
        text = " ".join(e["name"] for e in elements if e["name"])
        snap = {
            "ok": True,
            "schema": SCHEMA,
            "snapshot_id": snapshot_id,
            "taken_at": _now_iso(self.clock()),
            "window": window,
            "elements": elements,
            "count": len(elements),
            "focused_ref": focused,
            "changed_regions": diff["changed_regions"],
            "changed_ratio": diff["changed_ratio"],
            "settled": bool(diff["settled"]),
            "invalidated_refs": invalidated,
            "agent_state": self.agent_state.view(),
            "untrusted_content": safety.scan_untrusted(
                text, source="live_state", mode=self._mode()),
        }
        if errors:
            snap["errors"] = errors
        if ocr_info is not None:
            snap["ocr"] = ocr_info
        if include_marks:
            snap["marks"] = set_of_marks(elements, mark_limit)
        with self._lock:
            self._snapshots[snapshot_id] = snap
            self._order.append(snapshot_id)
            while len(self._order) > HISTORY:
                self._snapshots.pop(self._order.pop(0), None)
        if performance.flag("AVELO_OPTIMISTIC", True):
            for element in elements:
                self.ref_cache.put(element, window.get("title") or "",
                                   snapshot_id=snapshot_id)
        self.metrics.record(
            "snapshot", (self.monotonic() - started) * 1000)
        return snap if _internal else _public_snapshot(snap)

    def get_snapshot(self, snapshot_id):
        with self._lock:
            return self._snapshots.get(int(snapshot_id))

    def delta(self, since_id, **kwargs):
        """Delta sejak snapshot lama. Tidak dikenal berarti penuh."""
        current = self.snapshot(_internal=True, **kwargs)
        try:
            previous = self.get_snapshot(int(since_id))
        except (TypeError, ValueError):
            previous = None
        if previous is None or previous["snapshot_id"] == \
                current["snapshot_id"]:
            return {"ok": True, "schema": SCHEMA, "delta": False,
                    "snapshot": _public_snapshot(current)}
        before = {e["fingerprint"]: e for e in previous["elements"]}
        after = {e["fingerprint"]: e for e in current["elements"]}
        added = [_public_element(after[k])
                 for k in after if k not in before]
        removed = [{"ref": before[k]["ref"],
                    "fingerprint": k,
                    "name": before[k]["name"],
                    "role": before[k]["role"]}
                   for k in before if k not in after]
        changed = []
        compare = ("name", "role", "bounds", "enabled", "visible",
                   "value", "checked", "selected", "focused")
        for key in before.keys() & after.keys():
            fields = {f: after[key].get(f) for f in compare
                      if before[key].get(f) != after[key].get(f)}
            if fields:
                changed.append({"ref": after[key]["ref"],
                                "fingerprint": key, **fields})
        return {
            "ok": True, "schema": SCHEMA, "delta": True,
            "from_snapshot_id": previous["snapshot_id"],
            "snapshot_id": current["snapshot_id"],
            "taken_at": current["taken_at"],
            "window": current["window"],
            "window_changed": previous["window"] != current["window"],
            "focused_ref": current["focused_ref"],
            "focus_changed": previous["focused_ref"]
            != current["focused_ref"],
            "added": added, "removed": removed, "changed": changed,
            "changed_regions": current["changed_regions"],
            "changed_ratio": current["changed_ratio"],
            "settled": current["settled"],
            "agent_state": current["agent_state"],
            "untrusted_content": current["untrusted_content"],
        }

    def _error(self, code, message, **extra):
        return {"ok": False, "error": code, "message": message,
                **extra}

    def act(self, snapshot_id, ref, action, value=None,
            require_settled=True, verify=None, sources=None):
        """Aksi pada ref dengan revalidasi. Gagal berarti tidak klik.

        Ref efemeral hanya sah di snapshot terakhir yang
        diterbitkan. Snapshot lama, tidak dikenal, atau ref tidak
        ada berarti stale_ref dan tidak ada klik. Ref lama tidak
        pernah ditafsirkan sebagai posisi ref di snapshot baru.
        Bug benchmark 15 Des 2026: snapshot lama mengklik elemen
        lain karena masih ada di history.
        """
        action = str(action or "").strip().lower()
        if action not in ACTIONS:
            return self._error("unknown_action",
                               "Aksi tidak dikenal: %s" % action)
        try:
            wanted_id = int(snapshot_id)
        except (TypeError, ValueError):
            wanted_id = None
        with self._lock:
            latest_id = self._next_id
        if wanted_id is None or wanted_id != latest_id:
            return self._error(
                "stale_ref",
                "Snapshot bukan yang terakhir diterbitkan. "
                "Ambil snapshot baru lalu pakai ref dari situ.",
                snapshot_id=latest_id or None)
        previous = self.get_snapshot(wanted_id)
        if previous is None:
            return self._error(
                "stale_ref",
                "Snapshot tidak dikenal atau sudah kedaluwarsa. "
                "Ambil snapshot baru.")
        target = next((e for e in previous["elements"]
                       if e["ref"] == str(ref)), None)
        if target is None:
            return self._error("stale_ref",
                               "Ref tidak ada di snapshot itu.")
        return self._act_target(
            previous, target, action, value=value,
            require_settled=require_settled, verify=verify,
            sources=sources)

    def _targeted_fresh(self, previous, target):
        """Revalidasi terarah. None berarti fallback snapshot penuh."""
        if self.targeted_revalidator is None:
            return None
        try:
            result = self.targeted_revalidator(dict(
                target,
                _window_title=previous["window"].get("title") or ""))
        except Exception:
            return None
        if not isinstance(result, dict):
            return None
        raw = result.get("elements")
        if raw is None and isinstance(result.get("element"), dict):
            raw = [result["element"]]
        if not isinstance(raw, list):
            return None
        elements = []
        for index, item in enumerate(raw):
            element = normalize_element(
                item, index,
                source=str((item or {}).get("source")
                           or target.get("source") or "uia"))
            element["ref"] = "e%d" % (index + 1)
            elements.append(element)
        return {
            "snapshot_id": previous["snapshot_id"],
            "window": _window_of(result.get("window") or {}, elements),
            "elements": elements,
            "settled": bool(result.get("settled", True)),
            "changed_regions": result.get("changed_regions") or [],
            "changed_ratio": result.get("changed_ratio") or 0.0,
        }

    def _start_async_verify(self, element, result, target,
                            window_title):
        if self.async_verify is None:
            return False
        def run():
            started = self.monotonic()
            try:
                verdict = self.async_verify(
                    dict(element), dict(result))
                passed = bool(verdict.get("passed", verdict)
                              if isinstance(verdict, dict) else verdict)
                detail = "" if passed else "async verify failed"
            except Exception as exc:
                passed = False
                detail = _clean_text(exc, 200)
            self.metrics.record(
                "verify", (self.monotonic() - started) * 1000)
            self.last_async_verify = {
                "passed": passed, "detail": detail,
                "at": _now_iso(self.clock())}
            if passed:
                self.ref_cache.put(target, window_title)
            else:
                self.ref_cache.invalidate(target, window_title)
                self.tree_cache.invalidate()
        thread = threading.Thread(
            target=run, name="avelo-async-verify", daemon=True)
        self._async_threads.append(thread)
        thread.start()
        return True

    def _act_target(self, previous, target, action, value=None,
                    require_settled=True, verify=None, sources=None):
        """Revalidasi sidik jari asal ke data segar, lalu aksi.

        Jalur optimistic 1.9.7 hanya memakai cache untuk memilih
        revalidasi terarah yang lebih murah. Klik tetap menunggu
        fingerprint, bounds, jendela, dan settle cocok pada data
        segar. Cache sendiri tidak pernah mengklik.
        """
        act_started = self.monotonic()
        optimistic = performance.flag("AVELO_OPTIMISTIC", True)
        cached = self.ref_cache.get(
            target, previous["window"].get("title") or "") \
            if optimistic else None
        cache_hit = bool(cached and cached.bounds == target["bounds"]
                         and cached.fingerprint
                         == target["fingerprint"])
        if optimistic:
            performance.COUNTERS.inc(
                "cache_hit" if cache_hit else "cache_miss")
        if target.get("elevated") or \
                previous["window"].get("elevated"):
            return self._error(
                "blocked_elevated",
                "Target jendela admin. Agent biasa tidak bisa "
                "menyentuhnya dan tidak melewati UAC.")
        # Revalidasi cukup sumber target. OCR dan CDP tidak
        # dijalankan ulang kalau target elemen UIA, itu kerja
        # berulang yang membuat klik ref lambat.
        fresh_sources = sources or (
            (target["source"],)
            if target.get("source") in ("uia", "cdp", "ocr")
            else ("uia",))
        revalidate_started = self.monotonic()
        fresh = self._targeted_fresh(previous, target) \
            if cache_hit and sources is None else None
        targeted = fresh is not None
        if cache_hit and not targeted:
            performance.COUNTERS.inc("targeted_revalidate_failed")
        if fresh is None:
            performance.COUNTERS.inc("full_detect")
            fresh = self.snapshot(sources=fresh_sources,
                                  _internal=True)
        self.metrics.record(
            "revalidate",
            (self.monotonic() - revalidate_started) * 1000)
        if fresh["window"].get("elevated"):
            performance.COUNTERS.inc("targeted_revalidate_failed") if targeted else None
            return self._error(
                "blocked_elevated",
                "Jendela aktif sekarang jendela admin.",
                snapshot_id=fresh["snapshot_id"])
        candidates = [e for e in fresh["elements"]
                      if e["fingerprint"] == target["fingerprint"]]
        if targeted and len(candidates) != 1:
            # Uji Windows 17 Des 2026: jalur targeted dan snapshot
            # bisa memberi runtime_id atau window_title berbeda
            # untuk elemen yang sama, fingerprint jadi beda dan
            # klik sah ditolak stale_ref. Targeted yang tidak
            # menemukan tepat satu kandidat bukan bukti elemen
            # hilang. Jatuh ke snapshot penuh, keputusan stale,
            # ambiguous, dan klik tetap dari data segar penuh.
            performance.COUNTERS.inc("targeted_revalidate_failed")
            performance.COUNTERS.inc("full_detect")
            targeted = False
            fresh = self.snapshot(sources=fresh_sources,
                                  _internal=True)
            self.metrics.record(
                "revalidate",
                (self.monotonic() - revalidate_started) * 1000)
            if fresh["window"].get("elevated"):
                return self._error(
                    "blocked_elevated",
                    "Jendela aktif sekarang jendela admin.",
                    snapshot_id=fresh["snapshot_id"])
            candidates = [e for e in fresh["elements"]
                          if e["fingerprint"]
                          == target["fingerprint"]]
        if not candidates:
            # Nama dan peran sama di tempat lain bukan elemen yang sama.
            same_name = [e for e in fresh["elements"]
                         if e["name"] == target["name"]
                         and e["role"] == target["role"]
                         and e["source"] == target["source"]]
            if len(same_name) > 1:
                performance.COUNTERS.inc("targeted_revalidate_failed") if targeted else None
                return self._error(
                    "ambiguous",
                    "Elemen berubah dan kandidat pengganti lebih "
                    "dari satu. Tidak ditebak.",
                    candidates=[e["ref"] for e in same_name],
                    snapshot_id=fresh["snapshot_id"])
            performance.COUNTERS.inc("targeted_revalidate_failed") if targeted else None
            return self._error(
                "stale_ref",
                "Elemen sudah berubah atau hilang sejak snapshot.",
                snapshot_id=fresh["snapshot_id"])
        if len(candidates) > 1:
            performance.COUNTERS.inc("targeted_revalidate_failed") if targeted else None
            return self._error(
                "ambiguous",
                "Kandidat elemen lebih dari satu. Tidak ditebak.",
                candidates=[e["ref"] for e in candidates],
                snapshot_id=fresh["snapshot_id"])
        element = candidates[0]
        if element["bounds"] != target["bounds"]:
            self.ref_cache.invalidate(
                target, previous["window"].get("title") or "")
            performance.COUNTERS.inc("targeted_revalidate_failed") if targeted else None
            return self._error(
                "stale_ref", "Bounds elemen sudah berubah.",
                snapshot_id=fresh["snapshot_id"])
        if element.get("occluded"):
            performance.COUNTERS.inc("targeted_revalidate_failed") if targeted else None
            return self._error(
                "stale_ref", "Elemen tertutup jendela lain.",
                snapshot_id=fresh["snapshot_id"])
        if element.get("elevated"):
            performance.COUNTERS.inc("targeted_revalidate_failed") if targeted else None
            return self._error(
                "blocked_elevated", "Target jendela admin.",
                snapshot_id=fresh["snapshot_id"])
        if previous["window"].get("title") and \
                fresh["window"].get("title") and \
                previous["window"]["title"] != fresh["window"]["title"] \
                and element["source"] != "cdp":
            return self._error(
                "stale_ref", "Jendela aktif sudah berganti.",
                snapshot_id=fresh["snapshot_id"])
        # Urutan error: stale/ambiguous/elevated sudah diputus di
        # atas. not_settled hanya bila daerah target sendiri
        # bergerak, bukan popup atau sudut layar lain.
        if require_settled and not fresh["settled"]:
            bounds = element["bounds"]
            pad = 4
            target_area = {"x": bounds["x"] - pad,
                           "y": bounds["y"] - pad,
                           "w": bounds["w"] + pad * 2,
                           "h": bounds["h"] + pad * 2}
            if bounds["w"] and bounds["h"] and any(
                    _intersects(target_area, r)
                    for r in fresh["changed_regions"]):
                performance.COUNTERS.inc("targeted_revalidate_failed") if targeted else None
                return self._error(
                    "not_settled",
                    "Daerah elemen masih bergerak. "
                    "Tunggu settle lalu coba lagi.",
                    snapshot_id=fresh["snapshot_id"])
        if targeted:
            performance.COUNTERS.inc("targeted_revalidate_success")
        if self.executor is None:
            return self._error(
                "not_available",
                "Executor aksi belum disambungkan di host ini.")
        self.agent_state.set("working", detail=action)
        action_started = self.monotonic()
        try:
            result = self.executor(element, action, value)
        except Exception as exc:
            self.agent_state.set("failed", detail=str(exc)[:120])
            return self._error("action_failed",
                               _clean_text(exc, 300),
                               snapshot_id=fresh["snapshot_id"])
        self.metrics.record(
            "action", (self.monotonic() - action_started) * 1000)
        if not isinstance(result, dict):
            result = {"ok": bool(result)}
        if result.get("ok") is False:
            self.agent_state.set(
                "failed", detail=str(result.get("error") or action))
            out = {"ok": False,
                   "error": result.get("error") or "action_failed",
                   "message": _clean_text(
                       result.get("message") or "Aksi gagal.", 300),
                   "snapshot_id": fresh["snapshot_id"],
                   "element": _public_element(element)}
            if isinstance(result.get("diagnosis"), dict):
                out["diagnosis"] = result["diagnosis"]
            return out
        verdict = safety.verify_step(result, verify)
        if action == "set_text" and not element.get("is_password"):
            # Baca balik wajib ada dan sama persis, memakai nilai
            # penuh internal _value_full. Bentuk terpotong untuk
            # payload bukan bukti. Bug uji ulang Windows 15 Des
            # 2026: isi Notepad sama persis tapi verify_failed
            # palsu karena yang dibandingkan nilai terpotong.
            read_back = result.get("_value_full", result.get("value"))
            if not value_matches(read_back, value):
                verdict = {"passed": False,
                           "problems": ["value read back differs"]}
                result["diagnosis"] = verify_diagnosis(
                    read_back, value,
                    is_password=bool(element.get("is_password")))
        result = _public_result(result)
        element = _public_element(element)
        if not verdict["passed"]:
            self.agent_state.set("failed", detail="verifier")
            out = {"ok": False, "error": "verify_failed",
                   "message": "; ".join(verdict["problems"]),
                   "snapshot_id": fresh["snapshot_id"],
                   "element": element, "result": result}
            if isinstance(result.get("diagnosis"), dict):
                out["diagnosis"] = result["diagnosis"]
            return out
        # Verifikasi sinkron di atas tetap menentukan ok. Async
        # verify hanya pemeriksaan hasil tambahan; gagalnya
        # membatalkan cache dan tercatat, bukan mengklik ulang.
        async_started = False
        if verify is None and action != "set_text":
            async_started = self._start_async_verify(
                element, result, target,
                previous["window"].get("title") or "")
        if optimistic and not async_started:
            self.ref_cache.put(
                target, previous["window"].get("title") or "",
                snapshot_id=fresh["snapshot_id"])
        total_ms = (self.monotonic() - act_started) * 1000
        self.metrics.record("total", total_ms)
        return {"ok": True, "action": action, "element": element,
                "snapshot_id": fresh["snapshot_id"],
                "result": result, "verifier": verdict,
                "performance": {
                    "cache_hit": cache_hit,
                    "targeted_revalidate": targeted,
                    "revalidated": True,
                    "verify_mode": "async" if async_started else "sync",
                    "total_ms": round(total_ms, 1),
                }}

    def act_batch(self, snapshot_id, actions, stop_on_error=True):
        """Batch aksi ref dengan verifikasi tiap langkah.

        Semua ref terikat snapshot asal batch. Tiap langkah
        direvalidasi dari sidik jari asal, bukan posisi ref di
        snapshot segar yang penomorannya bisa bergeser.
        """
        try:
            wanted_id = int(snapshot_id)
        except (TypeError, ValueError):
            wanted_id = None
        with self._lock:
            latest_id = self._next_id
        previous = self.get_snapshot(wanted_id) \
            if wanted_id is not None else None
        results = []
        for index, item in enumerate(actions or []):
            item = item if isinstance(item, dict) else {}
            action = str(item.get("action") or item.get("type")
                         or "").strip().lower()
            if previous is None or wanted_id != latest_id:
                result = self._error(
                    "stale_ref",
                    "Snapshot batch bukan yang terakhir "
                    "diterbitkan. Ambil snapshot baru.")
            elif action not in ACTIONS:
                result = self._error(
                    "unknown_action",
                    "Aksi tidak dikenal: %s" % action)
            else:
                target = next(
                    (e for e in previous["elements"]
                     if e["ref"] == str(item.get("ref"))), None)
                if target is None:
                    result = self._error(
                        "stale_ref",
                        "Ref tidak ada di snapshot itu.")
                else:
                    result = self._act_target(
                        previous, target, action,
                        value=item.get("value", item.get("text")),
                        require_settled=bool(
                            item.get("require_settled", True)),
                        verify=item.get("verify"))
            results.append({"index": index, **result})
            if stop_on_error and not result.get("ok"):
                break
        return {"ok": all(r["ok"] for r in results)
                and len(results) == len(actions or []),
                "results": results, "completed": len(results),
                "total": len(actions or [])}

    def wait(self, condition, timeout_ms=10000, poll_ms=250,
             sources=("uia", "cdp")):
        """Tunggu elemen, teks, jendela, atau settle."""
        condition = condition if isinstance(condition, dict) else {}
        timeout = max(0, min(int(timeout_ms), 120000)) / 1000.0
        poll = max(10, min(int(poll_ms), 5000)) / 1000.0
        started = self.monotonic()
        attempts = 0
        while True:
            attempts += 1
            if condition.get("settle"):
                if self.frame_provider is None:
                    return {"ok": False, "error": "not_available",
                            "message": "Frame provider belum ada."}
                self._mask_regions()
                # attempts dan elapsed dari wait_settle apa adanya,
                # bukan ditimpa hitungan luar yang selalu 1.
                settled = wait_settle(
                    self.frame_provider,
                    quiet_ms=int(condition.get("quiet_ms") or 250),
                    timeout_ms=int(timeout * 1000),
                    poll_ms=int(poll * 1000), differ=self.differ,
                    sleep=self.sleep, clock=self.monotonic,
                    adaptive=condition.get("adaptive"))
                self.metrics.record(
                    "settle", settled.get("elapsed_ms") or 0)
                return settled
            snap = self.snapshot(sources=sources)
            matched = self._match_condition(snap, condition)
            if matched is not None:
                return {"ok": True, "attempts": attempts,
                        "snapshot_id": snap["snapshot_id"],
                        "matches": matched,
                        "elapsed_ms": round(
                            (self.monotonic() - started) * 1000, 1)}
            if self.monotonic() - started >= timeout:
                return {"ok": False, "timeout": True,
                        "attempts": attempts,
                        "snapshot_id": snap["snapshot_id"],
                        "error": "timeout",
                        "elapsed_ms": round(
                            (self.monotonic() - started) * 1000, 1)}
            self.sleep(poll)

    def _match_condition(self, snap, condition):
        elements = snap["elements"]
        if condition.get("window_title_contains"):
            needle = str(condition["window_title_contains"]).lower()
            if needle not in snap["window"].get("title", "").lower():
                return None
            if not any(condition.get(k) for k in
                       ("name_contains", "text_contains",
                        "automation_id", "role")):
                return []
        matched = elements
        if condition.get("name_contains") or \
                condition.get("text_contains"):
            needle = str(condition.get("name_contains")
                         or condition.get("text_contains")).lower()
            matched = [e for e in matched
                       if needle in e["name"].lower()]
        if condition.get("automation_id"):
            matched = [e for e in matched
                       if e.get("automation_id")
                       == str(condition["automation_id"])]
        if condition.get("role"):
            needle = str(condition["role"]).lower()
            matched = [e for e in matched
                       if needle in e["role"].lower()]
        if condition.get("gone"):
            return [] if not matched else None
        return matched[:5] if matched else None

    def marks(self, limit=60, **kwargs):
        snap = self.snapshot(include_marks=True, mark_limit=limit,
                             _internal=True, **kwargs)
        return {"ok": True, "snapshot_id": snap["snapshot_id"],
                "marks": snap["marks"], "count": len(snap["marks"]),
                "untrusted_content": snap["untrusted_content"]}

    def payload_bytes(self, payload):
        return len(json.dumps(payload, ensure_ascii=False,
                              default=str).encode("utf-8"))
