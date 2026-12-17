"""Benchmark logika murni optimasi performa Avelo 1.9.7.

Jalan di Linux tanpa Windows, provider asli, atau jaringan.
Empat hal diukur, semua angka waktu dalam milidetik (ms):

1. adaptive_settle: frame statis lawan frame yang terus berubah.
2. RefCache: waktu get yang hit.
3. Deteksi: parallel_layered_find lawan layered_find berurutan,
   dengan provider yang tidur tetap. Lapisan paralel bawaan adalah
   cdp dan ui_tree; ocr tetap fallback berurutan, jadi angka
   paralel yang jujur adalah satu tidur balapan + satu tidur ocr.
4. AsyncAuditWriter: waktu antre write, lalu waktu flush sampai
   semua entri benar-benar tertulis ke berkas sementara.

Keluarannya satu dokumen JSON di stdout. Kode keluar 0 bila semua
pemeriksaan kebenaran lolos, 1 bila ada yang gagal.

Pakai:
    python3 benchmark_performance.py [--quick]
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))

import detection
import performance


def _ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000.0


def _stats(runs_ms: list[float]) -> dict[str, Any]:
    return {
        "runs_ms": [round(v, 3) for v in runs_ms],
        "median_ms": round(statistics.median(runs_ms), 3),
        "mean_ms": round(statistics.fmean(runs_ms), 3),
        "min_ms": round(min(runs_ms), 3),
        "max_ms": round(max(runs_ms), 3),
    }


# ------------------------------------------------------- adaptive settle
def bench_adaptive_settle(static_rounds: int,
                          changing_rounds: int) -> dict[str, Any]:
    frame_size = 256 * 144
    static_frame = bytes([7]) * frame_size
    timeout_ms = 400
    kwargs = {"timeout_ms": timeout_ms, "min_wait_ms": 30,
              "poll_ms": 10, "stable_frames": 2}

    def run(provider: Callable[[], bytes]):
        started = time.perf_counter()
        result = performance.adaptive_settle(provider, **kwargs)
        return _ms(started), result

    static_runs, static_results, static_calls = [], [], []
    for _ in range(static_rounds):
        calls = [0]

        def static_provider(calls=calls):
            calls[0] += 1
            return static_frame

        elapsed, result = run(static_provider)
        static_runs.append(elapsed)
        static_results.append(result)
        static_calls.append(calls[0])

    changing_runs, changing_results, changing_calls = [], [], []
    for _ in range(changing_rounds):
        calls = [0]

        def changing_provider(calls=calls):
            calls[0] += 1
            # Seluruh frame berubah tiap panggilan, tidak pernah tenang.
            return bytes([calls[0] % 250 + 1]) * frame_size

        elapsed, result = run(changing_provider)
        changing_runs.append(elapsed)
        changing_results.append(result)
        changing_calls.append(calls[0])

    return {
        "config": {**kwargs, "frame_bytes": frame_size,
                   "differ": None,
                   "note": "Tanpa differ, hash frame yang dibandingkan."},
        "static": {
            **_stats(static_runs),
            "settled_all": all(r.get("settled") for r in static_results),
            "attempts_last": static_results[-1].get("attempts"),
            "provider_calls_last": static_calls[-1],
        },
        "changing": {
            **_stats(changing_runs),
            "settled_any": any(r.get("settled") for r in changing_results),
            "timeout_all": all(r.get("timeout") for r in changing_results),
            "attempts_last": changing_results[-1].get("attempts"),
            "provider_calls_last": changing_calls[-1],
        },
    }


# ------------------------------------------------------------- RefCache
def bench_ref_cache_hit(entries: int, hits: int) -> dict[str, Any]:
    # TTL panjang supaya entri tidak kedaluwarsa di tengah pengukuran;
    # yang diukur jalur hit, bukan kedaluwarsa.
    cache = performance.RefCache(ttl=60.0)
    elements = [{
        "ref": "e%d" % (i + 1),
        "fingerprint": "fp-%04d" % i,
        "source": "uia",
        "window_title": "Benchmark",
        "role": "button",
        "name": "Item %d" % i,
        "bounds": {"x": i, "y": i, "w": 80, "h": 24},
        "patterns": ["click"],
    } for i in range(entries)]
    for element in elements:
        cache.put(element, window_title="Benchmark", snapshot_id=1)

    for element in elements:  # pemanasan, tidak diukur
        cache.get(element, window_title="Benchmark")
    hits_before = cache.stats()["hits"]

    verified = 0
    started = time.perf_counter()
    for i in range(hits):
        element = elements[i % entries]
        cached = cache.get(element, window_title="Benchmark")
        if cached is not None \
                and cached.fingerprint == element["fingerprint"]:
            verified += 1
    total_ms = _ms(started)

    stats = cache.stats()
    return {
        "entries": entries,
        "hits_requested": hits,
        "hits_verified": verified,
        "hits_counted_by_cache": stats["hits"] - hits_before,
        "misses_counted_by_cache": stats["misses"],
        "ttl_s": stats["ttl_s"],
        "total_ms": round(total_ms, 3),
        "per_1000_hits_ms": round(total_ms / hits * 1000.0, 3),
        "avg_hit_ms": round(total_ms / hits, 6),
    }


# ------------------------------------------------------------- deteksi
def bench_detection(rounds: int, sleep_ms: int) -> dict[str, Any]:
    sleep_s = sleep_ms / 1000.0
    match = {"name": "Benchmark", "score": 100,
             "center": {"x": 10, "y": 10}}

    def providers():
        def miss():
            time.sleep(sleep_s)
            return {"matches": []}

        def hit():
            time.sleep(sleep_s)
            return {"matches": [dict(match)]}

        return {"cdp_provider": miss, "ui_provider": miss,
                "ocr_provider": hit}

    layers = ["cdp", "ui_tree", "ocr"]
    sequential_runs, sequential_results = [], []
    for _ in range(rounds):
        started = time.perf_counter()
        result = detection.layered_find(
            "Benchmark", layers=layers, **providers())
        sequential_runs.append(_ms(started))
        sequential_results.append(result)

    parallel_runs, parallel_results = [], []
    for _ in range(rounds):
        started = time.perf_counter()
        result = detection.parallel_layered_find(
            "Benchmark", layers=layers,
            timeout_ms=max(1000, sleep_ms * 5), **providers())
        parallel_runs.append(_ms(started))
        parallel_results.append(result)

    sequential = _stats(sequential_runs)
    parallel = _stats(parallel_runs)
    return {
        "provider_sleep_ms": sleep_ms,
        "layers": layers,
        "note": ("cdp dan ui_tree kosong, ocr menemukan. Paralel "
                 "bawaan membalap cdp+ui_tree lalu ocr berurutan, "
                 "jadi harapannya sekitar 2x tidur lawan 3x tidur."),
        "sequential": {
            **sequential,
            "ok_all": all(r.get("ok") for r in sequential_results),
            "path_last": sequential_results[-1].get("path"),
        },
        "parallel": {
            **parallel,
            "ok_all": all(r.get("ok") for r in parallel_results),
            "path_last": parallel_results[-1].get("path"),
        },
        "speedup_median": round(
            sequential["median_ms"] / parallel["median_ms"], 3)
        if parallel["median_ms"] else None,
        "saved_median_ms": round(
            sequential["median_ms"] - parallel["median_ms"], 3),
    }


# ---------------------------------------------------------- audit async
def bench_async_audit(records: int) -> dict[str, Any]:
    # Antrean cukup besar supaya tidak ada fallback sinkron yang
    # mengotori angka antre; ukurannya dilaporkan apa adanya.
    max_queue = records * 2
    with tempfile.TemporaryDirectory(prefix="avelo-bench-audit-") as tmp:
        path = Path(tmp) / "audit.jsonl"
        writer = performance.AsyncAuditWriter(path, max_queue=max_queue)
        queued = 0
        started = time.perf_counter()
        for i in range(records):
            if writer.write({"event": "benchmark", "seq": i,
                             "stage": "audit", "ok": True}):
                queued += 1
        write_ms = _ms(started)

        started = time.perf_counter()
        flushed = writer.flush(timeout=30.0)
        flush_ms = _ms(started)
        stats = writer.stats()

        started = time.perf_counter()
        closed = writer.close(timeout=30.0)
        close_ms = _ms(started)

        lines = path.read_text(encoding="utf-8").splitlines() \
            if path.exists() else []
        last_seq = None
        if lines:
            try:
                last_seq = json.loads(lines[-1]).get("seq")
            except ValueError:
                last_seq = None

    return {
        "records": records,
        "max_queue": max_queue,
        "queued": queued,
        "sync_fallbacks": stats["sync_fallbacks"],
        "errors": stats["errors"],
        "written": stats["written"],
        "write_enqueue_ms": round(write_ms, 3),
        "flush_ms": round(flush_ms, 3),
        "write_plus_flush_ms": round(write_ms + flush_ms, 3),
        "close_ms": round(close_ms, 3),
        "per_1000_records_flush_ms": round(
            flush_ms / records * 1000.0, 3),
        "flush_ok": bool(flushed),
        "close_ok": bool(closed),
        "lines_in_file": len(lines),
        "last_seq_in_file": last_seq,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark logika murni performa Avelo 1.9.7, "
                    "keluaran JSON dalam ms.")
    parser.add_argument("--quick", action="store_true",
                        help="putaran lebih sedikit, angka lebih kasar")
    args = parser.parse_args(argv)
    quick = args.quick

    settle = bench_adaptive_settle(
        static_rounds=3 if quick else 7,
        changing_rounds=1 if quick else 3)
    cache = bench_ref_cache_hit(
        entries=128 if quick else 256,
        hits=2000 if quick else 10000)
    detect = bench_detection(
        rounds=2 if quick else 5,
        sleep_ms=60 if quick else 100)
    audit = bench_async_audit(records=500 if quick else 2000)

    checks = {
        "static_settled": settle["static"]["settled_all"],
        "changing_never_settles": (
            not settle["changing"]["settled_any"]
            and settle["changing"]["timeout_all"]),
        "static_faster_than_changing": (
            settle["static"]["median_ms"]
            < settle["changing"]["median_ms"]),
        "ref_cache_all_hits": (
            cache["hits_verified"] == cache["hits_requested"]
            and cache["hits_counted_by_cache"]
            == cache["hits_requested"]),
        "detection_both_find_via_ocr": (
            detect["sequential"]["ok_all"]
            and detect["parallel"]["ok_all"]
            and detect["sequential"]["path_last"] == "ocr"
            and detect["parallel"]["path_last"] == "ocr"),
        "parallel_faster_than_sequential": (
            detect["parallel"]["median_ms"]
            < detect["sequential"]["median_ms"]),
        "audit_flush_writes_everything": (
            audit["flush_ok"] and audit["close_ok"]
            and audit["lines_in_file"] == audit["records"]
            and audit["written"] == audit["records"]
            and audit["errors"] == 0
            and audit["last_seq_in_file"] == audit["records"] - 1),
    }

    report = {
        "schema": "avelo.benchmark_performance/1",
        "unit": "ms",
        "generated_at": datetime.now(timezone.utc)
        .isoformat().replace("+00:00", "Z"),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.system(),
            "machine": platform.machine(),
        },
        "adaptive_settle": settle,
        "ref_cache_hit": cache,
        "detection": detect,
        "async_audit": audit,
        "checks": checks,
        "ok": all(checks.values()),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
