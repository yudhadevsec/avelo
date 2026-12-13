"""Verifikasi visual Avelo.

Screenshot sebelum dan sesudah dibandingkan lewat hash perubahan.
Teks target dibuktikan lewat OCR. Retry terbatas maksimal 2 kali.
Gagal selalu jujur dengan bukti, tidak pernah diklaim berhasil.
"""
from __future__ import annotations

import hashlib
import io
import re
import time
import unicodedata
from typing import Any, Callable, Optional

MAX_RETRIES = 2


def image_hash(data: bytes) -> str:
    return hashlib.sha256(data or b"").hexdigest()


def average_hash(data: bytes) -> Optional[str]:
    """Hash perseptual sederhana bila Pillow tersedia.

    Dua screenshot yang sama isinya tapi beda kompresi tetap
    dekat. Mengembalikan None bila gambar tidak bisa dibaca,
    pemanggil lalu memakai hash bytes persis.
    """
    try:
        from PIL import Image
        image = Image.open(io.BytesIO(data)).convert("L").resize((8, 8))
        pixels = list(image.getdata())
    except Exception:
        return None
    average = sum(pixels) / len(pixels) if pixels else 0
    bits = "".join("1" if pixel >= average else "0" for pixel in pixels)
    return "%016x" % int(bits, 2)


def hash_distance(first: Optional[str], second: Optional[str]) -> Optional[int]:
    if not first or not second:
        return None
    try:
        return bin(int(first, 16) ^ int(second, 16)).count("1")
    except ValueError:
        return None


def normalize_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", " ", text).strip().lower()


def text_found(target: str, ocr_text: str) -> bool:
    wanted = normalize_text(target)
    return bool(wanted) and wanted in normalize_text(ocr_text)


def verify_change(before: bytes, after: bytes,
                  target_text: str = "",
                  ocr_text: Optional[str] = None,
                  require_change: bool = True) -> dict:
    """Buktikan satu aksi dari screenshot sebelum dan sesudah."""
    before_hash = image_hash(before)
    after_hash = image_hash(after)
    distance = hash_distance(average_hash(before), average_hash(after))
    changed = before_hash != after_hash
    if distance is not None:
        changed = changed and distance > 0
    evidence = []
    problems = []
    if changed:
        evidence.append("Screenshot berubah, hash sebelum dan sesudah beda.")
    elif require_change:
        problems.append("Screenshot tidak berubah setelah aksi.")
    found = None
    if target_text:
        if ocr_text is None:
            found = False
            problems.append("Teks target tidak bisa dibuktikan, OCR tidak jalan.")
        else:
            found = text_found(target_text, ocr_text)
            if found:
                evidence.append("OCR menemukan teks target: %s" % target_text)
            else:
                problems.append(
                    "OCR tidak menemukan teks target: %s" % target_text)
    passed = not problems
    return {
        "ok": passed,
        "passed": passed,
        "changed": changed,
        "before_hash": before_hash,
        "after_hash": after_hash,
        "hash_distance": distance,
        "target_text": target_text or "",
        "text_found": found,
        "evidence": evidence,
        "problems": problems,
        "message": ("Verifikasi visual lulus." if passed else
                    "Verifikasi visual gagal. " + " ".join(problems)),
    }


def run_with_verification(action: Callable[[], Any],
                          capture: Callable[[], bytes],
                          target_text: str = "",
                          ocr: Optional[Callable[[bytes], str]] = None,
                          max_retries: int = MAX_RETRIES,
                          require_change: bool = True,
                          sleep: Callable[[float], None] = time.sleep,
                          settle_seconds: float = 0.0) -> dict:
    """Jalankan aksi, verifikasi, retry maksimal 2 kali.

    Setiap percobaan dicatat dengan hash dan bukti. Hasil akhir
    jujur: passed hanya bila verifikasi benar benar lulus.
    """
    retries = max(0, min(int(max_retries), MAX_RETRIES))
    attempts = []
    before = capture()
    last_result = None
    for attempt in range(1, retries + 2):
        action_error = ""
        action_result = None
        try:
            action_result = action()
        except Exception as exc:
            action_error = str(exc)[:500]
        if settle_seconds:
            sleep(settle_seconds)
        after = capture()
        ocr_text = None
        ocr_error = ""
        if target_text and ocr is not None:
            try:
                ocr_text = ocr(after)
            except Exception as exc:
                ocr_error = str(exc)[:500]
        result = verify_change(before, after, target_text, ocr_text,
                               require_change=require_change)
        if action_error:
            result["passed"] = False
            result["ok"] = False
            result["problems"] = result["problems"] + [
                "Aksi gagal: %s" % action_error]
            result["message"] = ("Verifikasi visual gagal. "
                                 + " ".join(result["problems"]))
        if ocr_error:
            result["problems"] = result["problems"] + [
                "OCR gagal: %s" % ocr_error]
        result["attempt"] = attempt
        result["action_result"] = action_result
        result["action_error"] = action_error
        attempts.append(result)
        last_result = result
        if result["passed"]:
            break
        before = after
    return {
        "ok": bool(last_result and last_result["passed"]),
        "passed": bool(last_result and last_result["passed"]),
        "attempts": attempts,
        "attempt_count": len(attempts),
        "max_retries": retries,
        "evidence": (last_result or {}).get("evidence") or [],
        "problems": (last_result or {}).get("problems") or [],
        "message": (last_result or {}).get("message")
        or "Verifikasi visual gagal.",
    }
