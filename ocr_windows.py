"""OCR klik teks Avelo memakai Windows.Media.Ocr bawaan Windows.

Mesin OCR adalah bagian Windows 10 dan 11, diakses lewat PowerShell
dan WinRT. Offline, tanpa installer terpisah, tanpa unduh model.
Bahasa OCR mengikuti bahasa profil user Windows. Bila mesin atau
bahasa tidak tersedia, modul ini menjawab jujur tidak tersedia dan
tidak menebak posisi teks.

Windows OCR tidak memberi skor keyakinan per kata. Field confidence
karena itu selalu None, bukan angka karangan.
"""
from __future__ import annotations

import base64
import html
import io
import json
import math
import platform
import re
import subprocess
import unicodedata
from pathlib import Path
from typing import Any, Optional

IS_WINDOWS = platform.system() == "Windows"

OCR_UNAVAILABLE = (
    "OCR Windows tidak tersedia di mesin ini. "
    "Windows.Media.Ocr butuh Windows 10 atau 11 dengan bahasa OCR "
    "terpasang untuk bahasa profil user. Endpoint ini tidak menebak "
    "posisi teks. Gunakan UI tree, CDP, atau screenshot wilayah."
)


class OcrUnavailable(RuntimeError):
    pass


class AmbiguousText(RuntimeError):
    def __init__(self, candidates: list[dict[str, Any]],
                 message: str | None = None):
        super().__init__(message or (
            "Teks ditemukan di %d tempat. Pilih occurrence atau "
            "persempit region." % len(candidates)))
        self.candidates = candidates


def hidden_subprocess_kwargs(is_windows: bool | None = None) -> dict:
    if is_windows is None:
        is_windows = IS_WINDOWS
    if not is_windows:
        return {}
    kwargs = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    startupinfo_type = getattr(subprocess, "STARTUPINFO", None)
    if startupinfo_type is not None:
        startupinfo = startupinfo_type()
        startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0x00000001)
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        kwargs["startupinfo"] = startupinfo
    return kwargs


_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufeff]")


def clean_control_chars(value: Any) -> str:
    """Buang karakter kontrol dari keluaran OCR/PowerShell.

    Halaman padat seperti hasil Gambar Google membuat OCR membaca
    karakter kontrol. ConvertTo-Json PowerShell menuliskannya apa
    adanya di dalam string, sehingga json.loads gagal dengan
    "Invalid control character". Tab, baris baru, dan carriage
    return dipertahankan.
    """
    return _CONTROL_CHARS.sub(" ", str(value or ""))


def normalize_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", clean_control_chars(value))
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def _rect(raw: dict[str, Any], offset_x: int, offset_y: int, scale: float) -> dict[str, int]:
    x = float(raw.get("x", raw.get("left", 0)) or 0) / scale + offset_x
    y = float(raw.get("y", raw.get("top", 0)) or 0) / scale + offset_y
    width = float(raw.get("width", 0) or 0) / scale
    height = float(raw.get("height", 0) or 0) / scale
    if width <= 0 and raw.get("right") is not None:
        width = (float(raw["right"]) - float(raw.get("x", raw.get("left", 0)) or 0)) / scale
    if height <= 0 and raw.get("bottom") is not None:
        height = (float(raw["bottom"]) - float(raw.get("y", raw.get("top", 0)) or 0)) / scale
    left, top = int(round(x)), int(round(y))
    w, h = max(1, int(round(width))), max(1, int(round(height)))
    return {"left": left, "top": top, "right": left + w, "bottom": top + h,
            "width": w, "height": h}


def parse_ocr_result(data: Any, offset_x: int = 0, offset_y: int = 0,
                     scale: float = 1.0) -> dict[str, Any]:
    """Ubah hasil JSON PowerShell OCR jadi kata dan baris terstruktur.

    Koordinat digeser offset region dan dibagi scale gambar, sehingga
    hasil akhir selalu koordinat layar asli.
    """
    if not isinstance(data, dict):
        return {"text": "", "lines": [], "words": [], "language": None}
    scale = float(scale) if scale else 1.0
    lines_out: list[dict[str, Any]] = []
    words_out: list[dict[str, Any]] = []
    for line in data.get("lines") or []:
        if not isinstance(line, dict):
            continue
        line_words = []
        for word in line.get("words") or []:
            if not isinstance(word, dict):
                continue
            text = clean_control_chars(word.get("text")).strip()
            if not text:
                continue
            rect = _rect(word, offset_x, offset_y, scale)
            item = {
                "text": text,
                "rect": rect,
                "center": {"x": rect["left"] + rect["width"] // 2,
                           "y": rect["top"] + rect["height"] // 2},
                "confidence": None,
                "source": "ocr",
            }
            line_words.append(item)
            words_out.append(item)
        line_text = clean_control_chars(
            line.get("text") or " ".join(w["text"] for w in line_words)).strip()
        if line_words:
            left = min(w["rect"]["left"] for w in line_words)
            top = min(w["rect"]["top"] for w in line_words)
            right = max(w["rect"]["right"] for w in line_words)
            bottom = max(w["rect"]["bottom"] for w in line_words)
            rect = {"left": left, "top": top, "right": right, "bottom": bottom,
                    "width": right - left, "height": bottom - top}
        elif line.get("rect"):
            rect = _rect(line["rect"], offset_x, offset_y, scale)
        else:
            continue
        lines_out.append({
            "text": line_text,
            "rect": rect,
            "center": {"x": rect["left"] + rect["width"] // 2,
                       "y": rect["top"] + rect["height"] // 2},
            "words": line_words,
            "confidence": None,
            "source": "ocr",
        })
    full_text = clean_control_chars(
        data.get("text") or "\n".join(l["text"] for l in lines_out))
    return {"text": full_text, "lines": lines_out, "words": words_out,
            "language": data.get("language")}


def _rect_overlap_ratio(a: dict[str, Any], b: dict[str, Any]) -> float:
    """Rasio tumpang tindih terhadap rect yang lebih kecil."""
    left = max(a["left"], b["left"])
    top = max(a["top"], b["top"])
    right = min(a["right"], b["right"])
    bottom = min(a["bottom"], b["bottom"])
    if right <= left or bottom <= top:
        return 0.0
    overlap = (right - left) * (bottom - top)
    smaller = min(a["width"] * a["height"], b["width"] * b["height"])
    return overlap / smaller if smaller else 0.0


def _same_place(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Dua kandidat menunjuk tempat yang sama di layar.

    Baris dan kata di dalamnya, span frasa yang tumpang tindih, dan
    hasil tile yang tumpang tindih semuanya menghasilkan kandidat
    untuk tempat yang sama. Itu bukan ambiguitas. Kandidat di
    lokasi yang benar-benar berbeda tetap terpisah.
    """
    if _rect_overlap_ratio(a["rect"], b["rect"]) >= 0.5:
        return True
    ca, cb = a["center"], b["center"]
    for center, rect in ((ca, b["rect"]), (cb, a["rect"])):
        if rect["left"] <= center["x"] <= rect["right"] and \
                rect["top"] <= center["y"] <= rect["bottom"]:
            return True
    distance = math.hypot(ca["x"] - cb["x"], ca["y"] - cb["y"])
    near = max(12.0, min(a["rect"]["height"], b["rect"]["height"]) * 0.75)
    return distance <= near


def deduplicate_candidates(candidates: list[dict[str, Any]],
                           query: str = "") -> list[dict[str, Any]]:
    """Gabung kandidat tempat sama, utamakan kata persis terkecil.

    Kandidat yang teksnya sama persis dengan query menang atas
    span baris yang lebih lebar. Di antara yang sama persis,
    rect terkecil menang karena pusatnya paling presisi.
    """
    wanted = normalize_text(query)

    def priority(candidate: dict[str, Any]) -> tuple:
        exact_word = normalize_text(candidate.get("text") or "") == wanted
        area = candidate["rect"]["width"] * candidate["rect"]["height"]
        # Skor tertinggi menang di tempat yang sama. Kata persis
        # berdiri sendiri mengalahkan frasa yang memuatnya, misalnya
        # View melawan View v atau View details.
        return (0 if exact_word else 1,
                -int(candidate.get("score") or 0), area,
                candidate["rect"]["top"], candidate["rect"]["left"])

    kept: list[dict[str, Any]] = []
    for candidate in sorted(candidates, key=priority):
        if any(_same_place(candidate, other) for other in kept):
            continue
        kept.append(candidate)
    kept.sort(key=lambda c: (c["rect"]["top"], c["rect"]["left"]))
    for index, candidate in enumerate(kept, 1):
        candidate["occurrence"] = index
    return kept


def _phrase_candidates(parsed: dict[str, Any], query: str, exact: bool) -> list[dict[str, Any]]:
    """Cari frasa di kata berurutan dalam satu baris.

    exact: frasa harus sama persis dengan gabungan kata.
    Tidak exact: frasa boleh menjadi bagian gabungan kata.
    """
    wanted = normalize_text(query)
    if not wanted:
        return []
    wanted_words = wanted.split(" ")
    candidates: list[dict[str, Any]] = []
    for line in parsed.get("lines") or []:
        words = line.get("words") or []
        norms = [normalize_text(w["text"]) for w in words]
        spans: list[tuple[int, int]] = []
        if exact:
            count = len(wanted_words)
            for start in range(0, len(words) - count + 1):
                if norms[start:start + count] == wanted_words:
                    spans.append((start, start + count))
        else:
            for start in range(len(words)):
                joined = ""
                for end in range(start, len(words)):
                    joined = (joined + " " + norms[end]).strip()
                    if wanted in joined:
                        spans.append((start, end + 1))
                        break
                    if len(joined) > len(wanted) + 40:
                        break
        seen: set[tuple[int, int]] = set()
        for start, end in spans:
            if (start, end) in seen:
                continue
            seen.add((start, end))
            chosen = words[start:end]
            left = min(w["rect"]["left"] for w in chosen)
            top = min(w["rect"]["top"] for w in chosen)
            right = max(w["rect"]["right"] for w in chosen)
            bottom = max(w["rect"]["bottom"] for w in chosen)
            rect = {"left": left, "top": top, "right": right, "bottom": bottom,
                    "width": right - left, "height": bottom - top}
            line_norm = normalize_text(line.get("text") or "")
            exact_line = line_norm == wanted
            exact_span = normalize_text(" ".join(w["text"] for w in chosen)) == wanted
            # Berdiri sendiri atau menempel di frasa lebih panjang
            # dibedakan dari celah kata di baris yang sama. Di baris
            # tab Google celah antar tab sekitar 30 piksel, sedangkan
            # celah di dalam frasa Video singkat sekitar 6 piksel.
            # Kata dengan celah besar di kedua sisi, atau di ujung
            # baris, adalah elemen berdiri sendiri. Kata yang
            # menempel kata tetangga adalah bagian frasa.
            gap_limit = max(12.0, rect["height"] * 0.75)
            # Panah dropdown sering terbaca sebagai kata v, >, atau
            # simbol kecil menempel di tombol, misalnya View v.
            # Itu hiasan tombol, bukan kata frasa. Lewati hiasan
            # saat menilai kata berdiri sendiri.
            adornments = {"v", "∨", "⌄", "⌃", "^", ">", "<", "»", "«",
                          "•", "·", "|", ":", "x", "×"}
            prev_index = start - 1
            while prev_index >= 0 and norms[prev_index] in adornments:
                prev_index -= 1
            next_index = end
            while next_index < len(words) and norms[next_index] in adornments:
                next_index += 1
            prev_gap = (left - words[prev_index]["rect"]["right"]
                        if prev_index >= 0 else None)
            next_gap = (words[next_index]["rect"]["left"] - right
                        if next_index < len(words) else None)
            # Hiasan di antara kata dan tetangga asli tidak membuat
            # kata berdiri sendiri. View v details tetap frasa.
            if prev_index < start - 1 and prev_gap is not None \
                    and prev_gap <= gap_limit * 3:
                prev_gap = 0
            if next_index > end and next_gap is not None \
                    and next_gap <= gap_limit * 3:
                next_gap = 0
            standalone = exact_line or (
                (prev_gap is None or prev_gap > gap_limit)
                and (next_gap is None or next_gap > gap_limit))
            embedded = exact_span and not standalone
            adornment_adjacent = (prev_index < start - 1
                                  or next_index > end)
            if exact_line:
                score = 100
            elif exact_span and standalone and adornment_adjacent:
                # View v adalah tombol View dengan panah dropdown.
                # Boleh diklik bila sendirian, tapi View berdiri
                # sendiri tanpa hiasan selalu menang atasnya.
                score = 65
            elif exact_span and standalone:
                score = 90
            elif exact_span:
                # Video di dalam Video singkat. Kalah jauh dari tab
                # Video berdiri sendiri, dan tidak boleh diklik
                # sendirian untuk query kata tunggal.
                score = 45
            else:
                score = 50 if standalone else 30
            candidates.append({
                "score": score,
                "standalone": standalone,
                "embedded": embedded,
                "text": " ".join(w["text"] for w in chosen),
                "query": query,
                "rect": rect,
                "center": {"x": left + rect["width"] // 2,
                           "y": top + rect["height"] // 2},
                "confidence": None,
                "source": "ocr",
                "line_text": line.get("text") or "",
            })
    # Baris dan kata di dalamnya adalah tempat yang sama, bukan
    # ambiguitas. Deduplikasi dulu, occurrence sesudahnya stabil.
    return deduplicate_candidates(candidates, query)


def _edit_distance(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 1:
        return 2
    if a == b:
        return 0
    if len(a) == len(b):
        return sum(1 for x, y in zip(a, b) if x != y)
    short, long = (a, b) if len(a) < len(b) else (b, a)
    i = j = edits = 0
    while i < len(short) and j < len(long):
        if short[i] == long[j]:
            i += 1; j += 1
        else:
            edits += 1; j += 1
            if edits > 1:
                return edits
    return edits + (len(long) - j)


def _confusable_fold(value: str) -> str:
    """Samakan huruf yang sering tertukar OCR pada kata pendek.

    Yes bisa terbaca Ycs atau Ye5, View bisa terbaca Vicw.
    Lipatan ini hanya untuk cadangan skor rendah, kata persis
    selalu menang lebih dulu.
    """
    text = normalize_text(value)
    text = text.replace("rn", "m").replace("vv", "w")
    return text.translate(str.maketrans({
        "0": "o", "1": "l", "5": "s", "c": "e", "i": "l",
    }))


def find_text(parsed: dict[str, Any], query: str, exact: bool = False) -> list[dict[str, Any]]:
    found = _phrase_candidates(parsed, query, exact)
    if found or exact:
        return found
    wanted = normalize_text(query)
    if " " in wanted or not wanted:
        return found
    # Kata pendek seperti Yes dan View: huruf tertukar OCR tetap
    # ditemukan dengan skor rendah. Kata persis sudah menang di
    # atas, jadi cadangan ini tidak mengalahkan hasil persis.
    if len(wanted) <= 6:
        folded = _confusable_fold(wanted)
        fuzzy = []
        for word in parsed.get("words") or []:
            if _confusable_fold(word.get("text") or "") != folded:
                continue
            if normalize_text(word.get("text") or "") == wanted:
                continue
            rect = word["rect"]
            fuzzy.append({"text": word["text"], "query": query, "rect": rect,
                          "center": word["center"], "confidence": None,
                          "source": "ocr", "line_text": word.get("line_text") or "",
                          "score": 60, "fuzzy": True, "standalone": True})
        if fuzzy:
            return deduplicate_candidates(fuzzy, query)
    # Cadangan fuzzy satu huruf untuk tab kecil seperti Gambar yang
    # terbaca mirip. Hanya kata tunggal panjang, skor rendah.
    if len(wanted) < 5:
        return found
    fuzzy = []
    for word in parsed.get("words") or []:
        if _edit_distance(normalize_text(word.get("text") or "").replace("rn", "m"), wanted) <= 1:
            rect = word["rect"]
            fuzzy.append({"text": word["text"], "query": query, "rect": rect,
                          "center": word["center"], "confidence": None,
                          "source": "ocr", "line_text": word.get("line_text") or "",
                          "score": 40, "fuzzy": True})
    return deduplicate_candidates(fuzzy, query)


def embedded_only(candidates: list[dict[str, Any]], query: str = "") -> bool:
    """Semua kandidat hanya kata menempel di frasa lebih panjang.

    Untuk query kata tunggal, misalnya Video yang hanya terbaca di
    dalam Video singkat, elemen berdiri sendiri mungkin belum
    terbaca OCR. Mengklik frasa itu adalah klik salah. Lebih baik
    gagal jujur, atau pilih occurrence secara eksplisit.
    """
    wanted = normalize_text(query or (candidates[0].get("query")
                                      if candidates else ""))
    if not candidates or not wanted or " " in wanted:
        return False
    return all(candidate.get("embedded") for candidate in candidates)


def choose_candidate(candidates: list[dict[str, Any]],
                     occurrence: Optional[int] = None) -> dict[str, Any]:
    """Pilih satu kandidat. Ganda tanpa occurrence ditolak, tidak ditebak."""
    if not candidates:
        raise LookupError("Teks tidak ditemukan di layar atau region.")
    if occurrence is None and embedded_only(candidates):
        raise AmbiguousText(candidates, (
            "Teks hanya terbaca di dalam frasa lebih panjang, "
            "misalnya %s. Elemen berdiri sendiri belum terbaca, "
            "jadi tidak diklik. Pilih occurrence atau persempit "
            "region." % (candidates[0].get("line_text") or
                         candidates[0].get("text") or "")))
    if occurrence is not None:
        if occurrence < 1 or occurrence > len(candidates):
            raise LookupError(
                "occurrence %d di luar jumlah kandidat %d."
                % (occurrence, len(candidates)))
        return candidates[occurrence - 1]
    if len(candidates) > 1:
        ranked = sorted(candidates, key=lambda c: c.get("score", 50), reverse=True)
        # Pemenang jelas, misalnya kata persis lawan frasa panjang,
        # dipilih langsung. Skor berdekatan tetap ambiguitas.
        if ranked[0].get("score", 50) - ranked[1].get("score", 50) >= 20:
            return ranked[0]
        raise AmbiguousText(candidates)
    return candidates[0]


_WINRT_PREAMBLE = r"""
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$InformationPreference='SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.DataWriter, Windows.Storage.Streams, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapPixelFormat, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
$script:asTaskGeneric = [System.WindowsRuntimeSystemExtensions].GetMethods() |
  Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and
    $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } |
  Select-Object -First 1
if ($null -eq $script:asTaskGeneric) {
  throw 'AsTask WinRT tidak ditemukan di PowerShell ini.'
}
function Await-Op($op, $resultType) {
  if ($null -eq $op) { throw 'Operasi WinRT kosong.' }
  $method = $script:asTaskGeneric.MakeGenericMethod($resultType)
  $task = $method.Invoke($null, @($op))
  # GetAwaiter membuka exception asli. Task.Wait membungkusnya
  # sebagai AggregateException "One or more errors occurred".
  return $task.GetAwaiter().GetResult()
}
function New-OcrEngine {
  $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
  if ($null -ne $engine) { return $engine }
  # Bahasa profil belum tentu punya paket OCR. Coba bahasa yang
  # benar-benar terpasang, utamakan Indonesia lalu Inggris.
  $available = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages)
  foreach ($tag in @('id-ID','id','en-GB','en-US','en')) {
    foreach ($language in $available) {
      if ([string]$language.LanguageTag -eq $tag) {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
        if ($null -ne $engine) { return $engine }
      }
    }
  }
  foreach ($language in $available) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
    if ($null -ne $engine) { return $engine }
  }
  return $null
}
"""


def clean_powershell_error(text: str) -> str:
    """Bersihkan CLIXML/progress PowerShell dari pesan error.

    EncodedCommand dapat menulis error sebagai CLIXML di stderr.
    Ambil hanya node error, buang markup dan baris progress.
    """
    raw = clean_control_chars(text)
    messages: list[str] = []
    for match in re.findall(r'<S\s+S="Error">(.*?)</S>', raw, flags=re.S):
        cleaned = html.unescape(re.sub(r"<[^>]+>", "", match))
        cleaned = cleaned.replace("_x000D__x000A_", "\n").replace("_x000A_", "\n")
        messages.extend(line.strip() for line in cleaned.splitlines())
    if not messages:
        body = re.sub(r"#< CLIXML.*", "", raw, flags=re.S)
        body = re.sub(r"<[^>]+>", " ", body)
        messages = [html.unescape(line).strip() for line in body.splitlines()]
    kept: list[str] = []
    for line in messages:
        line = re.sub(r"\s+", " ", line).strip()
        if not line or line in kept:
            continue
        if line.startswith(("Preparing modules", "Completed", "CLIXML")):
            continue
        # Jangan bocorkan path lokal pemilik laptop di respons.
        line = re.sub(r"[A-Za-z]:\\[^\s'\"]+", "[path]", line)
        line = re.sub(r"\\\\[^\s'\"]+", "[path]", line)
        kept.append(line)
    return "\n".join(kept)[:1000]


def _extract_json(text: str) -> Any:
    """Parse JSON PowerShell secara toleran.

    OCR halaman padat dapat menghasilkan karakter kontrol di dalam
    teks. ConvertTo-Json menulisnya apa adanya sehingga parse
    ketat gagal "Invalid control character". Karakter kontrol
    dibersihkan dulu, escape CLIXML _x00XX_ dibuang, dan parse
    memakai strict=False sebagai pengaman kedua.
    """
    cleaned = clean_control_chars(text)
    cleaned = re.sub(r"_x00[0-9A-Fa-f]{2}_", " ", cleaned)
    cleaned = re.sub(r"#< CLIXML.*?(?=\{)", "", cleaned, flags=re.S)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0:
        raise OcrUnavailable(clean_powershell_error(text) or OCR_UNAVAILABLE)
    try:
        return json.loads(
            cleaned[start:end + 1] if end > start else cleaned[start:],
            strict=False)
    except json.JSONDecodeError as exc:
        raise OcrUnavailable(
            "Hasil OCR tidak dapat di-parse: %s" % exc.msg) from exc


def _powershell_json(script: str, timeout: int = 30, stdin_data: str | None = None) -> Any:
    # Bungkus supaya error keluar sebagai teks biasa, bukan CLIXML,
    # dan exception asli tidak hilang di AggregateException.
    wrapped = (
        "$ProgressPreference='SilentlyContinue'\n"
        "try {\n" + script + "\n} catch {\n"
        "  $messages = @()\n"
        "  $err = $_.Exception\n"
        "  while ($null -ne $err) {\n"
        "    if ($err.Message) { $messages += [string]$err.Message }\n"
        "    $err = $err.InnerException\n"
        "  }\n"
        "  [Console]::Error.WriteLine(($messages | Select-Object -Unique) -join ' | ')\n"
        "  exit 1\n"
        "}\n"
    )
    encoded = base64.b64encode(wrapped.encode("utf-16le")).decode("ascii")
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-STA",
         "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass",
         "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=timeout, input=stdin_data,
        **hidden_subprocess_kwargs(),
    )
    if result.returncode != 0:
        detail = clean_powershell_error(result.stderr or result.stdout)
        raise OcrUnavailable(detail or OCR_UNAVAILABLE)
    if not result.stdout.strip():
        raise OcrUnavailable(OCR_UNAVAILABLE)
    return _extract_json(result.stdout)


def ocr_status() -> dict[str, Any]:
    """Cek ketersediaan OCR Windows tanpa membaca layar."""
    if not IS_WINDOWS:
        return {"available": False, "engine": "windows.media.ocr",
                "reason": "Hanya tersedia di Windows.", "language": None}
    script = _WINRT_PREAMBLE + r"""
$engine = New-OcrEngine
if ($null -eq $engine) {
  [pscustomobject]@{available=$false;language=$null} | ConvertTo-Json -Compress
} else {
  [pscustomobject]@{available=$true;
    language=[string]$engine.RecognizerLanguage.LanguageTag;
    max_dimension=[int][Windows.Media.Ocr.OcrEngine]::MaxImageDimension} |
    ConvertTo-Json -Compress
}
"""
    try:
        data = _powershell_json(script, timeout=20)
    except Exception as exc:
        return {"available": False, "engine": "windows.media.ocr",
                "reason": str(exc)[:500], "language": None}
    if not isinstance(data, dict) or not data.get("available"):
        return {"available": False, "engine": "windows.media.ocr",
                "reason": "Bahasa OCR profil user tidak terpasang.",
                "language": None}
    return {"available": True, "engine": "windows.media.ocr",
            "language": data.get("language"),
            "max_dimension": data.get("max_dimension")}


def build_recognize_script() -> str:
    """Susun script PowerShell OCR. Dipisah supaya bisa dites.

    Gambar PNG dikirim sebagai base64 lewat stdin dan didecode ke
    InMemoryRandomAccessStream. Cara ini tidak bergantung path file
    sementara. StorageFile dari path gagal di Windows
    asli dengan "An item cannot be found at the specified path"
    untuk file sementara hasil screenshot.
    """
    return _WINRT_PREAMBLE + r"""
$engine = New-OcrEngine
if ($null -eq $engine) { throw 'OCR engine tidak tersedia. Pasang bahasa OCR Windows untuk profil user.' }
$base64 = [Console]::In.ReadToEnd()
if ([string]::IsNullOrWhiteSpace($base64)) { throw 'Gambar OCR kosong.' }
$bytes = [Convert]::FromBase64String($base64.Trim())
$stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
$writer = New-Object Windows.Storage.Streams.DataWriter($stream)
$bitmap = $null
try {
  $writer.WriteBytes($bytes)
  $null = Await-Op ($writer.StoreAsync()) ([System.UInt32])
  $null = Await-Op ($writer.FlushAsync()) ([System.Boolean])
  # Lepaskan writer tanpa menutup stream, lalu kembali ke awal.
  $null = $writer.DetachStream()
  $stream.Seek(0)
  $decoder = Await-Op ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Await-Op ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  if ($bitmap.BitmapPixelFormat -ne [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8 -and
      $bitmap.BitmapPixelFormat -ne [Windows.Graphics.Imaging.BitmapPixelFormat]::Gray8) {
    $converted = [Windows.Graphics.Imaging.SoftwareBitmap]::Convert(
      $bitmap, [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8)
    $bitmap.Dispose()
    $bitmap = $converted
  }
  $result = Await-Op ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  $lines = @()
  # Halaman padat membuat OCR membaca karakter kontrol.
  # ConvertTo-Json menulisnya apa adanya dan parse JSON gagal,
  # jadi bersihkan sebelum serialisasi.
  function Clean-Text($value) {
    return ([string]$value) -replace '[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', ' '
  }
  foreach ($line in $result.Lines) {
    $words = @()
    foreach ($word in $line.Words) {
      $r = $word.BoundingRect
      $words += [pscustomobject]@{text=(Clean-Text $word.Text);
        x=[double]$r.X; y=[double]$r.Y;
        width=[double]$r.Width; height=[double]$r.Height}
    }
    $lines += [pscustomobject]@{text=(Clean-Text $line.Text); words=@($words)}
  }
  [pscustomobject]@{text=(Clean-Text $result.Text); lines=@($lines);
    language=[string]$engine.RecognizerLanguage.LanguageTag} |
    ConvertTo-Json -Depth 6 -Compress
} finally {
  if ($bitmap) { $bitmap.Dispose() }
  if ($stream) { $stream.Dispose() }
}
"""


def merge_parsed(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Gabung hasil OCR beberapa tile, buang kata/baris duplikat.

    Tile tumpang tindih membaca kata yang sama dua kali pada
    koordinat global yang sama. Kata dengan teks sama di tempat
    sama hanya disimpan sekali. Baris yang sama juga sekali,
    utamakan baris dengan kata terbanyak.
    """
    words: list[dict[str, Any]] = []
    for result in results:
        for word in result.get("words") or []:
            duplicate = any(
                normalize_text(word["text"]) == normalize_text(other["text"])
                and _same_place(word, other) for other in words)
            if not duplicate:
                words.append(word)
    lines: list[dict[str, Any]] = []
    for result in sorted(results,
                         key=lambda r: -max((len(l.get("words") or [])
                                             for l in r.get("lines") or []),
                                            default=0)):
        for line in result.get("lines") or []:
            duplicate = any(
                normalize_text(line["text"]) == normalize_text(other["text"])
                and _same_place(line, other) for other in lines)
            if not duplicate:
                lines.append(line)
    lines.sort(key=lambda l: (l["rect"]["top"], l["rect"]["left"]))
    language = next((r.get("language") for r in results if r.get("language")),
                    None)
    return {"text": "\n".join(l["text"] for l in lines),
            "lines": lines, "words": words, "language": language}


def tile_regions(width: int, height: int, tile_width: int = 1280,
                 tile_height: int = 720,
                 overlap: int = 200) -> list[dict[str, int]]:
    """Bagi gambar besar jadi tile tumpang tindih yang menutup semua."""
    def starts(total: int, tile: int) -> list[int]:
        if total <= tile:
            return [0]
        step = max(1, tile - overlap)
        values = list(range(0, total - tile + 1, step))
        if values[-1] != total - tile:
            values.append(total - tile)
        return values

    return [{"x": x, "y": y,
             "width": min(tile_width, width - x),
             "height": min(tile_height, height - y)}
            for y in starts(height, tile_height)
            for x in starts(width, tile_width)]


def _png_bytes(image: Any) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _image_variant(image: Any, variant: str, scale: float) -> Any:
    """Siapkan varian gambar OCR: asli, kontras, atau invert.

    Teks kecil di tema gelap sering hilang di OCR. Kontras otomatis
    dan invert memberi kesempatan kedua tanpa menebak posisi.
    """
    from PIL import Image, ImageOps

    prepared = image.convert("RGB")
    if variant == "contrast":
        from PIL import ImageFilter
        prepared = ImageOps.autocontrast(prepared.convert("L")).convert("RGB")
        prepared = prepared.filter(
            ImageFilter.UnsharpMask(radius=1.5, percent=180, threshold=1))
    elif variant == "invert":
        prepared = ImageOps.invert(prepared)
    if scale != 1.0:
        prepared = prepared.resize(
            (max(1, int(round(prepared.width * scale))),
             max(1, int(round(prepared.height * scale)))),
            Image.Resampling.LANCZOS)
    return prepared


def _ocr_scale(width: int, height: int, query: str, tiled: bool) -> float:
    """Skala perbesar gambar sebelum OCR.

    Kata pendek seperti Apps butuh teks lebih besar. Tile dan
    wilayah kecil diperbesar 2x, kata pendek 3x selama hasil
    masih wajar untuk mesin OCR.
    """
    short = len(normalize_text(query).replace(" ", "")) <= 6
    # Dialog kecil seperti konfirmasi Yes dan No diperbesar 4x.
    # Teks tombolnya kecil dan OCR mudah melewatkannya.
    if len(normalize_text(query).replace(" ", "")) <= 3 \
            and width <= 800 and height <= 600:
        return 4.0
    if short and width <= 1000 and width * 3 <= 3900 and height * 3 <= 2400:
        return 3.0
    if (tiled or width < 1200) and width * 2 <= 3200:
        return 2.0
    return 1.0


def recognize_region_image(image: Any, offset_x: int = 0,
                           offset_y: int = 0,
                           recognizer=None) -> dict[str, Any]:
    """OCR satu daerah, satu lintasan. Untuk live state.

    Tanpa tiling, strip atas, dan varian cadangan. Jalur penuh
    recognize_screen_image untuk cari teks tetap seperti semula.
    Live state hanya butuh teks daerah berubah, cepat dan jujur.
    """
    recognizer = recognizer or recognize_png_bytes
    width, height = int(image.width), int(image.height)
    scale = 2.0 if width <= 900 and height <= 600 else 1.0
    prepared = _image_variant(image, "normal", scale)
    return recognizer(_png_bytes(prepared), offset_x=offset_x,
                      offset_y=offset_y, scale=scale)


def recognize_screen_image(image: Any, offset_x: int = 0, offset_y: int = 0,
                           query: str = "", exact: bool = False,
                           recognizer=None) -> tuple[dict[str, Any], dict[str, Any]]:
    """OCR gambar layar dengan tile dan varian cadangan.

    Urutan: satu gambar dulu. Bila gambar besar gagal atau kata
    pendek tidak ketemu, bagi jadi tile tumpang tindih. Bila masih
    kosong, coba varian kontras lalu invert. Error satu tile tidak
    menggagalkan tile lain. Mengembalikan hasil gabungan dan info
    percobaan untuk bukti.
    """
    recognizer = recognizer or recognize_png_bytes
    width, height = int(image.width), int(image.height)
    large = width > 1400 or height > 900
    short = len(normalize_text(query).replace(" ", "")) <= 6
    attempts: list[dict[str, Any]] = []

    def run_single(variant: str) -> dict[str, Any]:
        scale = _ocr_scale(width, height, query, tiled=False)
        prepared = _image_variant(image, variant, scale)
        return recognizer(_png_bytes(prepared), offset_x=offset_x,
                          offset_y=offset_y, scale=scale)

    def run_tiles(variant: str) -> dict[str, Any]:
        tiles = tile_regions(width, height)
        results: list[dict[str, Any]] = []
        errors: list[str] = []
        for tile in tiles:
            crop = image.crop((tile["x"], tile["y"],
                               tile["x"] + tile["width"],
                               tile["y"] + tile["height"]))
            scale = _ocr_scale(tile["width"], tile["height"], query,
                               tiled=True)
            prepared = _image_variant(crop, variant, scale)
            try:
                results.append(recognizer(
                    _png_bytes(prepared),
                    offset_x=offset_x + tile["x"],
                    offset_y=offset_y + tile["y"], scale=scale))
            except Exception as exc:  # satu tile gagal, tile lain lanjut
                errors.append(str(exc)[:200])
        attempts.append({"mode": "tiles", "variant": variant,
                         "tiles": len(tiles), "ok_tiles": len(results),
                         "errors": errors})
        if not results:
            raise OcrUnavailable(errors[0] if errors else OCR_UNAVAILABLE)
        return merge_parsed(results)

    def run_top_strip(variant: str) -> dict[str, Any]:
        # Wilayah tab atas diperbesar khusus. Tab kecil seperti
        # Video bisa hilang di OCR layar penuh, padahal frasa
        # Video singkat terbaca. Strip atas dengan upscale
        # memberi kesempatan membaca elemen berdiri sendiri.
        strip_height = min(360, max(160, height // 3))
        crop = image.crop((0, 0, width, strip_height))
        scale = 3.0 if width * 3 <= 6000 else 2.0
        prepared = _image_variant(crop, variant, scale)
        return recognizer(_png_bytes(prepared), offset_x=offset_x,
                          offset_y=offset_y, scale=scale)

    def run_dialog(variant: str) -> dict[str, Any]:
        # Dialog konfirmasi biasanya di tengah layar. Wilayah
        # tengah diperbesar 3x supaya kata pendek seperti Yes
        # terbaca, tanpa menunggu varian kontras yang lambat.
        crop_width = max(320, int(width * 0.7))
        crop_height = max(240, int(height * 0.7))
        left = max(0, (width - crop_width) // 2)
        top = max(0, (height - crop_height) // 2)
        crop = image.crop((left, top, left + crop_width,
                           top + crop_height))
        scale = _ocr_scale(crop_width, crop_height, query, tiled=True)
        scale = max(scale, 3.0) if crop_width * 3 <= 4200 else scale
        prepared = _image_variant(crop, variant, scale)
        return recognizer(_png_bytes(prepared),
                          offset_x=offset_x + left,
                          offset_y=offset_y + top, scale=scale)

    def found(parsed: dict[str, Any]) -> bool:
        if not query:
            return False
        candidates = find_text(parsed, query, exact=exact)
        # Hanya frasa lebih panjang yang terbaca belum cukup untuk
        # query kata tunggal. Lanjut cari elemen berdiri sendiri.
        return bool(candidates) and not embedded_only(candidates, query)

    parsed: Optional[dict[str, Any]] = None
    last_error: Optional[Exception] = None
    # Kata pendek di layar besar langsung tile supaya teks cukup
    # besar. Selain itu satu gambar dulu, paling cepat.
    plan: list[tuple[str, str]] = []
    if large and short:
        plan.append(("tiles", "original"))
    else:
        plan.append(("single", "original"))
        if large:
            plan.append(("tiles", "original"))
    # Query kata tunggal di layar besar: cari wilayah tab atas
    # dengan upscale sebelum varian kontras/invert yang lebih
    # lambat. Hanya jalan bila hasil sebelumnya belum cukup.
    if large and query and " " not in normalize_text(query):
        plan.append(("top_strip", "original"))
    # Kata sangat pendek seperti Yes, No, OK: cari dialog tengah
    # dengan upscale sebelum varian kontras dan invert.
    if query and len(normalize_text(query).replace(" ", "")) <= 3:
        plan.append(("dialog", "original"))
    plan.extend([("tiles" if large else "single", "contrast"),
                 ("tiles" if large else "single", "invert")])

    for mode, variant in plan:
        if parsed is not None and found(parsed):
            break
        try:
            if mode == "tiles":
                candidate = run_tiles(variant)
            elif mode == "top_strip":
                candidate = run_top_strip(variant)
            elif mode == "dialog":
                candidate = run_dialog(variant)
            else:
                candidate = run_single(variant)
        except Exception as exc:
            last_error = exc
            if mode != "tiles":
                attempts.append({"mode": mode, "variant": variant,
                                 "ok_tiles": 0, "errors": [str(exc)[:200]]})
            continue
        if mode != "tiles":
            attempts.append({"mode": mode, "variant": variant,
                             "ok_tiles": 1, "errors": []})
        if parsed is None:
            parsed = candidate
        elif found(candidate):
            parsed = merge_parsed([parsed, candidate])
        elif not found(parsed):
            # Simpan teks terbanyak untuk preview yang jujur.
            if len(candidate.get("words") or []) > len(parsed.get("words") or []):
                parsed = candidate
    if parsed is None:
        raise OcrUnavailable(str(last_error)[:500] if last_error
                             else OCR_UNAVAILABLE)
    info = {"attempts": attempts,
            "tiles": max((a.get("tiles", 1) for a in attempts), default=1),
            "scale": _ocr_scale(width, height, query, tiled=large and short)}
    return parsed, info


def recognize_png_bytes(png: bytes, offset_x: int = 0, offset_y: int = 0,
                        scale: float = 1.0, timeout: int = 30) -> dict[str, Any]:
    """OCR bytes gambar PNG/JPEG lewat Windows.Media.Ocr.

    Gambar dikirim base64 lewat stdin PowerShell dan dibaca dari
    stream memori, tanpa file sementara dan tanpa path.
    """
    if not IS_WINDOWS:
        raise OcrUnavailable(OCR_UNAVAILABLE)
    if not png:
        raise OcrUnavailable("Gambar OCR kosong.")
    encoded = base64.b64encode(png).decode("ascii")
    data = _powershell_json(build_recognize_script(), timeout=timeout,
                            stdin_data=encoded)
    return parse_ocr_result(data, offset_x=offset_x, offset_y=offset_y, scale=scale)


def recognize_image_file(path: str | Path, offset_x: int = 0, offset_y: int = 0,
                         scale: float = 1.0, timeout: int = 30) -> dict[str, Any]:
    """OCR satu file gambar. Isi file dibaca lalu dikirim sebagai bytes."""
    return recognize_png_bytes(Path(path).read_bytes(), offset_x, offset_y,
                               scale, timeout)
