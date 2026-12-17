"""Lapisan deteksi Avelo, berurutan atau paralel terbatas.

Urutan presisi tetap CDP browser, UI tree Windows, OCR teks, lalu
screenshot wilayah manual. Mode paralel menjalankan lapisan cepat
bersamaan, tetapi hasil dipilih menurut urutan presisi yang sama.
Kandidat ganda tidak ditebak.
"""
from __future__ import annotations

import concurrent.futures
import time
from typing import Any, Callable, Optional

import performance

LAYERS = ("cdp", "ui_tree", "ocr", "screenshot")


def _attempt(layer: str, ok: bool, detail: str = "",
             count: int = 0) -> dict[str, Any]:
    return {"layer": layer, "ok": bool(ok), "count": int(count),
            "detail": str(detail or "")[:500]}


def _matches_of(result: dict[str, Any]) -> list:
    matches = result.get("matches")
    if matches is None:
        matches = result.get("elements") or result.get("candidates") or []
    return list(matches)


def _evaluate(layer: str, query: str, matches: list,
              occurrence: Optional[int],
              attempts: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Putusan satu lapisan. None berarti lanjut lapisan berikut."""
    if not matches:
        return None
    if occurrence is None and " " not in query.strip() and all(
            isinstance(match, dict) and match.get("embedded")
            for match in matches):
        return {"ok": False, "path": layer, "attempts": attempts,
                "candidates": matches, "ambiguous": True,
                "error": "Teks hanya terbaca di dalam frasa lebih "
                         "panjang di lapisan %s. Pilih occurrence "
                         "atau persempit region." % layer}
    if occurrence is not None:
        if occurrence < 1 or occurrence > len(matches):
            return {"ok": False, "path": layer, "attempts": attempts,
                    "candidates": matches,
                    "error": "occurrence %d di luar jumlah kandidat %d."
                             % (occurrence, len(matches))}
        chosen = matches[occurrence - 1]
    elif len(matches) > 1:
        ranked = sorted(
            matches,
            key=lambda m: m.get("score", 50) if isinstance(m, dict) else 50,
            reverse=True)
        def score(item):
            return item.get("score", 50) if isinstance(item, dict) else 50
        if score(ranked[0]) - score(ranked[1]) >= 20:
            chosen = ranked[0]
        else:
            return {"ok": False, "path": layer, "attempts": attempts,
                    "candidates": matches, "ambiguous": True,
                    "error": "Ditemukan %d kandidat di lapisan %s. "
                             "Pilih occurrence atau persempit region."
                             % (len(matches), layer)}
    else:
        chosen = matches[0]
    center = chosen.get("center") if isinstance(chosen, dict) else None
    return {"ok": True, "path": layer, "attempts": attempts,
            "match": chosen, "candidates": matches, "center": center}


def _provider_result(layer: str, provider) -> tuple[dict, list, str]:
    if provider is None:
        return {}, [], "Provider tidak tersedia."
    try:
        if layer == "ocr":
            result, timed_out = performance.run_with_ocr_timeout(provider)
            if timed_out:
                return {}, [], "ocr_timeout %d ms" % \
                    performance.ocr_timeout_ms()
            result = result or {}
        else:
            result = provider() or {}
    except Exception as exc:
        return {}, [], str(exc)
    if not isinstance(result, dict):
        return {}, [], "Provider mengembalikan bentuk tidak dikenal."
    detail = str(result.get("hint") or result.get("detail") or "")
    if not result.get("active", True) and layer == "cdp":
        return result, [], detail or "CDP tidak aktif."
    return result, _matches_of(result), detail


def layered_find(
    query: str,
    exact: bool = False,
    occurrence: Optional[int] = None,
    layers: Optional[list[str]] = None,
    cdp_provider: Optional[Callable[[], dict[str, Any]]] = None,
    ui_provider: Optional[Callable[[], dict[str, Any]]] = None,
    ocr_provider: Optional[Callable[[], dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Cari elemen atau teks lewat lapisan berurutan."""
    wanted = [layer for layer in (layers or list(LAYERS))
              if layer in LAYERS]
    providers = {"cdp": cdp_provider, "ui_tree": ui_provider,
                 "ocr": ocr_provider}
    attempts: list[dict[str, Any]] = []
    for layer in wanted:
        if layer == "screenshot":
            attempts.append(_attempt(
                layer, False,
                "Jalur terakhir manual: ambil screenshot wilayah "
                "lalu klik koordinat."))
            continue
        _result, matches, detail = _provider_result(
            layer, providers.get(layer))
        attempts.append(_attempt(layer, bool(matches), detail,
                                 len(matches)))
        verdict = _evaluate(layer, query, matches, occurrence, attempts)
        if verdict is not None:
            return verdict
    return {"ok": False, "path": None, "attempts": attempts,
            "candidates": [],
            "error": "Tidak ditemukan di lapisan %s."
                     % ", ".join(wanted)}


def parallel_layered_find(
    query: str,
    exact: bool = False,
    occurrence: Optional[int] = None,
    layers: Optional[list[str]] = None,
    cdp_provider: Optional[Callable[[], dict[str, Any]]] = None,
    ui_provider: Optional[Callable[[], dict[str, Any]]] = None,
    ocr_provider: Optional[Callable[[], dict[str, Any]]] = None,
    timeout_ms: int = 450,
    parallel_layers: tuple[str, ...] = ("cdp", "ui_tree"),
) -> dict[str, Any]:
    """Lapisan cepat paralel, sisanya fallback berurutan.

    OCR tidak ikut balapan bawaan karena capture dan OCR mahal dan
    bisa mengganggu provider lain. Hasil lapisan paralel tetap
    dipilih menurut urutan presisi, bukan siapa selesai duluan.
    Future yang belum mulai dibatalkan. Thread Python yang sudah
    jalan tidak bisa dipaksa berhenti; hasilnya dibuang dan status
    cancelled dilaporkan jujur sebagai cancel_requested.
    """
    wanted = [layer for layer in (layers or list(LAYERS))
              if layer in LAYERS]
    providers = {"cdp": cdp_provider, "ui_tree": ui_provider,
                 "ocr": ocr_provider}
    race = [layer for layer in wanted
            if layer in parallel_layers and layer != "screenshot"]
    rest = [layer for layer in wanted if layer not in race]
    attempts: list[dict[str, Any]] = []
    started = time.monotonic()
    if len(race) > 1:
        timeout = max(0.01, min(int(timeout_ms), 30000) / 1000.0)
        executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=len(race), thread_name_prefix="avelo-detect")
        futures = {
            layer: executor.submit(_provider_result, layer,
                                   providers.get(layer))
            for layer in race
        }
        done, pending = concurrent.futures.wait(
            futures.values(), timeout=timeout)
        results: dict[str, tuple[list, str]] = {}
        cancelled = []
        for layer in race:
            future = futures[layer]
            if future in done:
                try:
                    _result, matches, detail = future.result()
                except Exception as exc:
                    matches, detail = [], str(exc)
                results[layer] = (matches, detail)
            else:
                future.cancel()
                cancelled.append(layer)
                results[layer] = ([], "timeout %d ms" % int(timeout_ms))
        executor.shutdown(wait=False, cancel_futures=True)
        for layer in race:
            matches, detail = results[layer]
            attempts.append(_attempt(layer, bool(matches), detail,
                                     len(matches)))
        # Lapisan presisi lebih tinggi yang timeout tidak boleh
        # dilewati diam-diam oleh lapisan bawah untuk klik. Bila
        # lapisan bawah menemukan kandidat, laporkan timeout dan
        # jangan putuskan; pemanggil bisa fallback berurutan.
        for layer in race:
            matches, _detail = results[layer]
            if layer in cancelled:
                lower = [item for item in race
                         if race.index(item) > race.index(layer)
                         and results[item][0]]
                if lower:
                    return {
                        "ok": False, "path": layer,
                        "attempts": attempts, "candidates": [],
                        "timeout": True, "cancel_requested": cancelled,
                        "elapsed_ms": round(
                            (time.monotonic() - started) * 1000, 1),
                        "error": "Lapisan %s timeout, hasil lapisan "
                                 "bawah tidak dipakai untuk klik."
                                 % layer,
                    }
                continue
            verdict = _evaluate(layer, query, matches, occurrence,
                                attempts)
            if verdict is not None:
                verdict["parallel"] = True
                verdict["cancel_requested"] = cancelled
                verdict["elapsed_ms"] = round(
                    (time.monotonic() - started) * 1000, 1)
                return verdict
        if cancelled and not rest:
            return {"ok": False, "path": None, "attempts": attempts,
                    "candidates": [], "timeout": True,
                    "cancel_requested": cancelled,
                    "elapsed_ms": round(
                        (time.monotonic() - started) * 1000, 1),
                    "error": "Deteksi paralel timeout."}
    else:
        rest = wanted
    fallback = layered_find(
        query, exact=exact, occurrence=occurrence, layers=rest,
        cdp_provider=cdp_provider, ui_provider=ui_provider,
        ocr_provider=ocr_provider)
    fallback["attempts"] = attempts + list(fallback.get("attempts") or [])
    fallback["parallel"] = len(race) > 1
    fallback["elapsed_ms"] = round(
        (time.monotonic() - started) * 1000, 1)
    return fallback
