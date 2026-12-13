"""Lapisan deteksi berurutan Avelo.

Urutan presisi: CDP browser, UI tree Windows, OCR teks, lalu
screenshot wilayah dan koordinat sebagai jalur terakhir manual.
Setiap hasil melaporkan jalur yang dipakai dan percobaan tiap
lapisan, supaya bukti jelas dan tidak ada tebakan diam-diam.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

LAYERS = ("cdp", "ui_tree", "ocr", "screenshot")


def _attempt(layer: str, ok: bool, detail: str = "", count: int = 0) -> dict[str, Any]:
    return {"layer": layer, "ok": bool(ok), "count": int(count),
            "detail": str(detail or "")[:500]}


def layered_find(
    query: str,
    exact: bool = False,
    occurrence: Optional[int] = None,
    layers: Optional[list[str]] = None,
    cdp_provider: Optional[Callable[[], dict[str, Any]]] = None,
    ui_provider: Optional[Callable[[], dict[str, Any]]] = None,
    ocr_provider: Optional[Callable[[], dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Cari elemen atau teks lewat lapisan berurutan.

    Provider mengembalikan dict dengan matches atau elements.
    Kandidat ganda di satu lapisan berhenti di lapisan itu dan
    dilaporkan, kecuali occurrence dipilih. Agent tidak menebak.
    """
    wanted = [layer for layer in (layers or list(LAYERS)) if layer in LAYERS]
    providers = {"cdp": cdp_provider, "ui_tree": ui_provider, "ocr": ocr_provider}
    attempts: list[dict[str, Any]] = []
    for layer in wanted:
        if layer == "screenshot":
            attempts.append(_attempt(
                layer, False,
                "Jalur terakhir manual: ambil screenshot wilayah lalu klik koordinat."))
            continue
        provider = providers.get(layer)
        if provider is None:
            attempts.append(_attempt(layer, False, "Provider tidak tersedia."))
            continue
        try:
            result = provider() or {}
        except Exception as exc:
            attempts.append(_attempt(layer, False, str(exc)))
            continue
        matches = result.get("matches")
        if matches is None:
            matches = result.get("elements") or result.get("candidates") or []
        matches = list(matches)
        detail = str(result.get("hint") or result.get("detail") or "")
        if not result.get("active", True) and layer == "cdp":
            attempts.append(_attempt(layer, False, detail or "CDP tidak aktif."))
            continue
        attempts.append(_attempt(layer, bool(matches), detail, len(matches)))
        if not matches:
            continue
        # Query kata tunggal yang hanya terbaca menempel di frasa
        # lebih panjang, misalnya Video di Video singkat, tidak
        # diklik. Elemen berdiri sendiri mungkin belum terbaca.
        if occurrence is None and " " not in query.strip() and all(
                match.get("embedded") for match in matches):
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
            ranked = sorted(matches, key=lambda m: m.get("score", 50),
                            reverse=True)
            # Pemenang jelas, misalnya tab Video berdiri sendiri
            # lawan Video di frasa Video singkat, dipilih langsung.
            if ranked[0].get("score", 50) - ranked[1].get("score", 50) >= 20:
                chosen = ranked[0]
            else:
                return {"ok": False, "path": layer, "attempts": attempts,
                        "candidates": matches, "ambiguous": True,
                        "error": "Ditemukan %d kandidat di lapisan %s. "
                                 "Pilih occurrence atau persempit region."
                                 % (len(matches), layer)}
        else:
            chosen = matches[0]
        return {"ok": True, "path": layer, "attempts": attempts,
                "match": chosen, "candidates": matches,
                "center": chosen.get("center")}
    return {"ok": False, "path": None, "attempts": attempts,
            "candidates": [],
            "error": "Tidak ditemukan di lapisan %s." % ", ".join(wanted)}
