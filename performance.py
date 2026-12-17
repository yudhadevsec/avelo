"""Optimasi latensi Avelo 1.9.7 yang tetap menjaga invariant.

Cache ref hanya mempercepat revalidasi. Cache tidak pernah menjadi
izin klik: fingerprint, bounds, jendela, elevated, occluded, dan
settle tetap dicek pada data segar sebelum executor jalan.
"""
from __future__ import annotations

import copy
import json
import os
import queue
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional


def flag(name: str, default: bool = True) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return bool(default)
    return raw.strip().lower() not in ("0", "false", "no", "off", "")


def flags() -> dict[str, bool]:
    return {
        "optimistic": flag("AVELO_OPTIMISTIC", True),
        "adaptive_settle": flag("AVELO_ADAPTIVE_SETTLE", True),
        "parallel_detect": flag("AVELO_PARALLEL_DETECT", True),
        "tree_cache": flag("AVELO_TREE_CACHE", True),
        "async_audit": flag("AVELO_ASYNC_AUDIT", True),
    }


class LatencyMetrics:
    """Ring buffer latensi per tahap, aman dari banyak thread."""

    def __init__(self, keep: int = 200):
        self.keep = max(10, int(keep))
        self._lock = threading.Lock()
        self._values: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=self.keep))

    def record(self, stage: str, elapsed_ms: float) -> None:
        try:
            value = max(0.0, float(elapsed_ms))
        except (TypeError, ValueError):
            return
        with self._lock:
            self._values[str(stage)[:40]].append(value)

    def summary(self) -> dict[str, dict[str, float | int]]:
        with self._lock:
            snapshot = {k: sorted(v) for k, v in self._values.items()}
        out = {}
        for stage, values in snapshot.items():
            if not values:
                continue
            def pct(p: float) -> float:
                index = min(len(values) - 1,
                            max(0, int(round((len(values) - 1) * p))))
                return round(values[index], 3)
            out[stage] = {
                "count": len(values),
                "avg_ms": round(sum(values) / len(values), 3),
                "median_ms": pct(0.50),
                "p50_ms": pct(0.50),
                "p95_ms": pct(0.95),
                "max_ms": round(values[-1], 3),
                "last_ms": round(values[-1] if False else 0, 3),
            }
            # last harus urutan waktu, bukan nilai terbesar.
        with self._lock:
            for stage, values in self._values.items():
                if stage in out and values:
                    out[stage]["last_ms"] = round(values[-1], 3)
        return out

    def clear(self) -> None:
        with self._lock:
            self._values.clear()


METRICS = LatencyMetrics()


class DetectionCounters:
    """Counter jalur deteksi, aman dari banyak thread."""

    KEYS = ("targeted_revalidate_success", "targeted_revalidate_failed",
            "full_detect", "cache_hit", "cache_miss",
            "ocr_timeout", "ocr_completed")

    def __init__(self):
        self._lock = threading.Lock()
        self._values = {key: 0 for key in self.KEYS}

    def inc(self, key: str, amount: int = 1) -> None:
        if key not in self._values:
            return
        with self._lock:
            self._values[key] += int(amount)

    def summary(self) -> dict[str, int]:
        with self._lock:
            return dict(self._values)

    def clear(self) -> None:
        with self._lock:
            for key in self._values:
                self._values[key] = 0


COUNTERS = DetectionCounters()


def ocr_timeout_ms() -> int:
    """Timeout OCR fallback, default 6000 ms.

    OCR region pernah terukur 12,7 detik di 1.9.6, terlalu lama
    menahan aksi. Batas 6 detik memotong fallback yang macet,
    masih jauh di atas OCR region normal. Mesin lambat bisa naik
    lewat AVELO_OCR_TIMEOUT_MS sampai 30000. Nilai 0 mematikan
    timeout. Minimum 1000 supaya tidak memutus OCR yang sah.
    """
    raw = os.environ.get("AVELO_OCR_TIMEOUT_MS")
    if raw is None:
        return 6000
    try:
        value = int(str(raw).strip())
    except ValueError:
        return 6000
    if value == 0:
        return 0
    return max(1000, min(value, 30000))


def run_with_ocr_timeout(fn, timeout_ms: int | None = None):
    """Jalankan OCR fallback dengan batas waktu.

    Timeout mengembalikan (None, True). Thread OCR yang sudah
    jalan tidak bisa dipaksa berhenti, hasilnya dibuang.
    """
    limit = ocr_timeout_ms() if timeout_ms is None else int(timeout_ms)
    if limit <= 0:
        result = fn()
        COUNTERS.inc("ocr_completed")
        return result, False
    box: dict[str, Any] = {}

    def run():
        try:
            box["result"] = fn()
        except BaseException as exc:  # diteruskan ke pemanggil
            box["error"] = exc

    thread = threading.Thread(
        target=run, name="avelo-ocr-fallback", daemon=True)
    thread.start()
    thread.join(timeout=limit / 1000.0)
    if thread.is_alive():
        COUNTERS.inc("ocr_timeout")
        return None, True
    if "error" in box:
        raise box["error"]
    COUNTERS.inc("ocr_completed")
    return box.get("result"), False


@dataclass
class CachedRef:
    fingerprint: str
    bounds: dict[str, int]
    role: str
    name: str
    source: str
    window_title: str
    validated_at: float
    snapshot_id: int = 0
    element: dict[str, Any] = field(default_factory=dict)


class RefCache:
    """Cache kandidat ref berumur pendek, bukan izin klik."""

    def __init__(self, ttl: float = 3.0, clock=time.monotonic):
        self.ttl = max(0.1, float(ttl))
        self.clock = clock
        self._lock = threading.Lock()
        self._items: dict[str, CachedRef] = {}
        self.hits = 0
        self.misses = 0
        self.invalidations = 0

    @staticmethod
    def key(element: dict[str, Any], window_title: str = "") -> str:
        return "|".join((
            str(element.get("fingerprint") or ""),
            str(element.get("source") or ""),
            str(window_title or element.get("window_title") or ""),
        ))

    def put(self, element: dict[str, Any], window_title: str = "",
            snapshot_id: int = 0) -> CachedRef:
        item = CachedRef(
            fingerprint=str(element.get("fingerprint") or ""),
            bounds=copy.deepcopy(element.get("bounds") or {}),
            role=str(element.get("role") or ""),
            name=str(element.get("name") or ""),
            source=str(element.get("source") or ""),
            window_title=str(window_title
                             or element.get("window_title") or ""),
            validated_at=self.clock(),
            snapshot_id=int(snapshot_id or 0),
            element=copy.deepcopy(element),
        )
        with self._lock:
            self._items[self.key(element, window_title)] = item
        return item

    def get(self, element: dict[str, Any],
            window_title: str = "") -> Optional[CachedRef]:
        key = self.key(element, window_title)
        now = self.clock()
        with self._lock:
            item = self._items.get(key)
            if item is None or now - item.validated_at > self.ttl:
                if item is not None:
                    self._items.pop(key, None)
                self.misses += 1
                return None
            self.hits += 1
            return copy.deepcopy(item)

    def invalidate(self, element: Optional[dict[str, Any]] = None,
                   window_title: str = "") -> None:
        with self._lock:
            if element is None:
                self.invalidations += len(self._items)
                self._items.clear()
            elif self._items.pop(
                    self.key(element, window_title), None) is not None:
                self.invalidations += 1

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {"size": len(self._items), "ttl_s": self.ttl,
                    "hits": self.hits, "misses": self.misses,
                    "invalidations": self.invalidations}


class TreeCache:
    """Cache hasil provider mentah per kunci, invalidasi eksplisit."""

    def __init__(self, ttl: float = 2.5, clock=time.monotonic):
        self.ttl = max(0.1, float(ttl))
        self.clock = clock
        self._lock = threading.Lock()
        self._items: dict[Any, tuple[float, Any]] = {}
        self.hits = 0
        self.misses = 0
        self.invalidations = 0

    def get(self, key: Any):
        now = self.clock()
        with self._lock:
            item = self._items.get(key)
            if item is None or now - item[0] > self.ttl:
                if item is not None:
                    self._items.pop(key, None)
                self.misses += 1
                return None
            self.hits += 1
            return copy.deepcopy(item[1])

    def put(self, key: Any, value: Any) -> None:
        with self._lock:
            self._items[key] = (self.clock(), copy.deepcopy(value))

    def invalidate(self, key: Any = None) -> None:
        with self._lock:
            if key is None:
                self.invalidations += len(self._items)
                self._items.clear()
            elif self._items.pop(key, None) is not None:
                self.invalidations += 1

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {"size": len(self._items), "ttl_s": self.ttl,
                    "hits": self.hits, "misses": self.misses,
                    "invalidations": self.invalidations}


def adaptive_settle(frame_provider: Callable[[], Any],
                    differ: Any = None,
                    timeout_ms: int = 5000,
                    min_wait_ms: int = 50,
                    poll_ms: int = 40,
                    stable_frames: int = 2,
                    sleep=time.sleep,
                    clock=time.monotonic) -> dict[str, Any]:
    """Settle adaptif: dua frame stabil, bukan jeda tetap panjang.

    differ harus punya diff(frame) seperti live_state.FrameDiffer.
    Tanpa differ, hash repr frame dipakai untuk logika murni.
    """
    timeout = max(0, min(int(timeout_ms), 120000)) / 1000.0
    min_wait = max(0, int(min_wait_ms)) / 1000.0
    poll = max(5, min(int(poll_ms), 1000)) / 1000.0
    needed = max(1, int(stable_frames))
    started = clock()
    attempts = 0
    stable = 0
    previous_hash = None
    last: dict[str, Any] = {"changed_regions": [],
                            "changed_ratio": 0.0, "settled": False}
    while True:
        attempts += 1
        frame = frame_provider()
        if differ is not None:
            last = differ.diff(frame)
            settled = bool(last.get("settled"))
        else:
            import hashlib
            raw = frame if isinstance(frame, (bytes, bytearray)) \
                else repr(frame).encode("utf-8", "replace")
            current_hash = hashlib.sha256(bytes(raw)).hexdigest()
            settled = previous_hash is None \
                or previous_hash == current_hash
            previous_hash = current_hash
            last = {"changed_regions": [],
                    "changed_ratio": 0.0 if settled else 1.0,
                    "settled": settled}
        stable = stable + 1 if settled else 0
        elapsed = clock() - started
        if stable >= needed and elapsed >= min_wait:
            return {"ok": True, "settled": True,
                    "attempts": attempts,
                    "elapsed_ms": round(elapsed * 1000, 1),
                    "changed_regions": last.get(
                        "changed_regions", []),
                    "changed_ratio": last.get("changed_ratio", 0.0),
                    "adaptive": True}
        if elapsed >= timeout:
            return {"ok": False, "settled": False, "timeout": True,
                    "attempts": attempts,
                    "elapsed_ms": round(elapsed * 1000, 1),
                    "changed_regions": last.get(
                        "changed_regions", []),
                    "changed_ratio": last.get("changed_ratio", 0.0),
                    "error": "not_settled", "adaptive": True}
        sleep(min(poll, max(0.001, timeout - elapsed))
              if timeout else poll)


class AsyncAuditWriter:
    """Penulis audit antrean latar. Tidak membuang entri diam-diam.

    Queue penuh berarti tulis sinkron di thread pemanggil. Error
    tulis dicatat dan diteruskan ke on_error. flush menunggu semua
    entri yang sudah diterima selesai ditulis.
    """

    _STOP = object()

    def __init__(self, path: str | Path, max_queue: int = 1000,
                 on_error: Optional[Callable[[Exception], None]] = None,
                 writer: Optional[Callable[[dict[str, Any]], None]] = None):
        self.path = Path(path)
        self.on_error = on_error
        self.writer = writer
        self.queue: queue.Queue = queue.Queue(
            maxsize=max(1, int(max_queue)))
        self._lock = threading.Lock()
        self._closed = False
        self.written = 0
        self.sync_fallbacks = 0
        self.errors = 0
        self._thread = threading.Thread(
            target=self._run, name="avelo-audit-writer", daemon=True)
        self._thread.start()

    def _write_one(self, entry: dict[str, Any]) -> None:
        if self.writer is not None:
            self.writer(entry)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False)
                             + "\n")
        with self._lock:
            self.written += 1

    def _report_error(self, exc: Exception) -> None:
        with self._lock:
            self.errors += 1
        if self.on_error is not None:
            try:
                self.on_error(exc)
            except Exception:
                pass

    def _run(self) -> None:
        while True:
            item = self.queue.get()
            try:
                if item is self._STOP:
                    return
                try:
                    self._write_one(item)
                except Exception as exc:
                    self._report_error(exc)
            finally:
                self.queue.task_done()

    def write(self, entry: dict[str, Any]) -> bool:
        """Terima entri. True bila antre, False bila fallback sinkron."""
        with self._lock:
            closed = self._closed
        if closed:
            self._write_one(entry)
            with self._lock:
                self.sync_fallbacks += 1
            return False
        try:
            # Tunggu ruang sebentar supaya urutan audit tidak
            # dilompati fallback sinkron. Queue macet lebih dari
            # batas ini baru fallback sinkron, entri tidak dibuang.
            self.queue.put(copy.deepcopy(entry), timeout=5.0)
            return True
        except queue.Full:
            with self._lock:
                self.sync_fallbacks += 1
            self._write_one(entry)
            return False

    def flush(self, timeout: Optional[float] = 10.0) -> bool:
        """Tunggu antrean kosong. False berarti timeout, bukan hilang."""
        deadline = None if timeout is None \
            else time.monotonic() + max(0.0, float(timeout))
        while self.queue.unfinished_tasks:
            if deadline is not None and time.monotonic() >= deadline:
                return False
            time.sleep(0.005)
        return True

    def close(self, timeout: Optional[float] = 10.0) -> bool:
        flushed = self.flush(timeout=timeout)
        with self._lock:
            if self._closed:
                return flushed
            self._closed = True
        self.queue.put(self._STOP)
        self._thread.join(timeout=2.0)
        return flushed

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {"queued": self.queue.qsize(),
                    "written": self.written,
                    "sync_fallbacks": self.sync_fallbacks,
                    "errors": self.errors,
                    "closed": self._closed}
