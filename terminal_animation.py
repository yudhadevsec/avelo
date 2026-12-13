"""Animasi planet Avelo di terminal dari GIF logo.

Frame GIF dirender sebagai karakter blok ANSI true color.
Ukuran seperti dulu: intro sampai 96 kolom dan panel menu
40 kolom. Render tetap tajam dari GIF 1152x648 dengan LANCZOS
dan sharpening. Latar hitam GIF dibuat transparan, jadi logo
menyesuaikan warna terminal dan tidak tampil sebagai kotak hitam.
Bila terminal tidak cukup lebar, skala otomatis turun.
Panel planet statis tampil di header menu dan dirender sekali
lalu di-cache.
Pillow sudah ada di runtime bundle, tanpa installer terpisah.
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

GIF_PATH = Path(__file__).resolve().parent / "assets" / "avelo-planet-animated.gif"
# Frame 96 kolom dirender di depan saat build, seperti animasi
# terminal klasik, supaya intro langsung jalan tanpa render 1 detik.
FRAMES_PATH = Path(__file__).resolve().parent / "assets" / "avelo-planet-frames.json.gz"
# Ukuran lama yang diminta: intro sedang, panel menu kecil.
MAX_COLUMNS = 96
PANEL_COLUMNS = 40
# Kotak logo di dalam GIF 1152x648. Crop tetap untuk semua frame
# supaya animasi tidak meloncat dan ruang hitam kosong hilang.
LOGO_CROP = (100, 160, 1060, 480)
ASPECT = (LOGO_CROP[3] - LOGO_CROP[1]) / (LOGO_CROP[2] - LOGO_CROP[0])
# Piksel di bawah ambang ini dianggap latar transparan.
TRANSPARENT_MAX = 18
_frame_cache = {}
_panel_cache = None
FRAME_SECONDS = 2.5 / 48  # splash 2,5 detik, lalu menu sendiri
PANEL_FRAME_SECONDS = 0.5 / 12  # panel menu ringan 0,5 detik


def enable_ansi():
    """Aktifkan VT processing di CMD Windows bila perlu."""
    if os.name != "nt":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass


def fit_columns(requested, terminal_columns=None, terminal_rows=None):
    """Skala kolom render ke lebar dan tinggi terminal.

    Terminal sempit atau pendek otomatis turun, tidak meluber
    dan tidak mendorong menu keluar layar.
    """
    columns = max(8, int(requested))
    if terminal_columns:
        columns = min(columns, max(8, int(terminal_columns) - 2))
    if terminal_rows:
        # Satu baris terminal menampung dua piksel vertikal blok atas.
        max_by_rows = int(max(4, int(terminal_rows) - 2) * 2 / ASPECT)
        columns = min(columns, max(8, max_by_rows))
    return columns


# LUT kuantisasi warna langkah 8, diterapkan Pillow per kanal.
# Jauh lebih cepat dari loop Python per sel.
_QUANTIZE_LUT = [min(255, round(value / 8) * 8) for value in range(256)] * 3


def _is_transparent(pixel):
    return max(pixel) <= TRANSPARENT_MAX


def frame_to_ansi(frame, columns=MAX_COLUMNS, terminal_columns=None):
    """Satu frame PIL menjadi baris ANSI rata kanan.

    Latar hitam GIF transparan: sel latar menjadi spasi dengan
    warna latar bawaan terminal, bukan blok hitam. Sel campuran
    memakai blok atas atau bawah supaya tepi logo tetap halus.
    LANCZOS plus sharpening menjaga ketajaman pada ukuran kecil.
    Escape warna hanya dikirim saat warna berubah dari sel
    sebelumnya, jadi output jauh lebih kecil dari escape per sel.
    """
    columns = max(8, int(columns))
    from PIL import Image, ImageEnhance, ImageFilter
    image = frame.convert("RGB")
    if image.size == (1152, 648):
        image = image.crop(LOGO_CROP)
    src_w, src_h = image.size
    rows = max(1, int(columns * src_h / src_w / 2))
    pixel_h = rows * 2
    resized = image.resize((columns, pixel_h), Image.Resampling.LANCZOS)
    resized = ImageEnhance.Contrast(resized).enhance(1.12)
    resized = ImageEnhance.Color(resized).enhance(1.08)
    resized = resized.filter(ImageFilter.UnsharpMask(radius=1.2, percent=140, threshold=1))
    resized = resized.point(_QUANTIZE_LUT)
    px = resized.load()
    pad = ""
    if terminal_columns:
        pad = " " * max(0, int(terminal_columns) - columns)
    lines = []
    for y in range(0, pixel_h, 2):
        pieces = [pad]
        last = None
        for x in range(columns):
            top = px[x, y]
            bottom = px[x, y + 1]
            top_clear = _is_transparent(top)
            bottom_clear = _is_transparent(bottom)
            if top_clear and bottom_clear:
                cell = (" ", None)
            elif bottom_clear:
                cell = ("\u2580", ("fg", top))
            elif top_clear:
                cell = ("\u2584", ("fg", bottom))
            else:
                cell = ("\u2580", ("fg_bg", top, bottom))
            if cell[1] != last:
                if cell[1] is None:
                    pieces.append("\033[0m")
                elif cell[1][0] == "fg":
                    pieces.append("\033[49;38;2;%d;%d;%dm" % cell[1][1])
                else:
                    pieces.append(
                        "\033[38;2;%d;%d;%dm\033[48;2;%d;%d;%dm"
                        % (cell[1][1] + cell[1][2]))
                last = cell[1]
            pieces.append(cell[0])
        lines.append("".join(pieces).rstrip() + "\033[0m")
    # Buang baris kosong di atas dan bawah, logo jadi ringkas.
    while lines and not lines[0].replace("\033[0m", "").strip():
        lines.pop(0)
    while lines and not lines[-1].replace("\033[0m", "").strip():
        lines.pop()
    return lines


def load_frames(path=None, columns=MAX_COLUMNS, terminal_columns=None):
    """Semua frame ANSI, dari cache build bila ukuran standar.

    Frame 96 kolom sudah dirender di depan dan disimpan gzip
    sekitar 30 KB. Ukuran lain dirender dari GIF. Rata kanan
    ditambahkan saat dimuat, mengikuti lebar terminal.
    """
    key = (str(path or GIF_PATH), int(columns), terminal_columns)
    if key in _frame_cache:
        return _frame_cache[key]
    frames = None
    if path is None and int(columns) == MAX_COLUMNS and FRAMES_PATH.exists():
        try:
            import gzip
            import json
            data = json.loads(gzip.decompress(FRAMES_PATH.read_bytes()))
            frames = data.get("intro") if isinstance(data, dict) else data
        except Exception:
            frames = None
    if frames is None:
        from PIL import Image, ImageSequence
        gif = Image.open(str(path or GIF_PATH))
        frames = []
        for frame in ImageSequence.Iterator(gif):
            frames.append(frame_to_ansi(frame.copy(), columns))
    if terminal_columns:
        pad = " " * max(0, int(terminal_columns) - int(columns))
        if pad:
            frames = [[pad + line for line in frame] for frame in frames]
    _frame_cache[key] = frames
    return frames


def render_stats(columns=MAX_COLUMNS):
    """Ukur waktu render semua frame dan frame rate target.

    Frame dirender sekali di depan, seperti animasi terminal
    klasik, supaya saat diputar tidak ada kerja render per frame
    dan frame rate stabil.
    """
    _frame_cache.clear()
    started = time.perf_counter()
    frames = load_frames(columns=columns)
    elapsed = time.perf_counter() - started
    return {"frames": len(frames), "columns": columns,
            "rows": len(frames[0]) if frames else 0,
            "render_seconds": elapsed,
            "target_fps": round(1 / FRAME_SECONDS),
            "play_seconds": len(frames) * FRAME_SECONDS}


def load_panel_frames(terminal_columns=None):
    """Frame panel menu 40 kolom, dari cache build bila ada."""
    key = ("panel", PANEL_COLUMNS, terminal_columns)
    if key in _frame_cache:
        return _frame_cache[key]
    frames = None
    if FRAMES_PATH.exists():
        try:
            import gzip
            import json
            data = json.loads(gzip.decompress(FRAMES_PATH.read_bytes()))
            if isinstance(data, dict):
                frames = data.get("panel")
        except Exception:
            frames = None
    if frames is None:
        from PIL import Image, ImageSequence
        gif = Image.open(str(GIF_PATH))
        frames = [frame_to_ansi(frame.copy(), PANEL_COLUMNS)
                  for frame in ImageSequence.Iterator(gif)]
    _frame_cache[key] = frames
    return frames


def show_panel_animation(out=None, sleep=time.sleep, key_pressed=None,
                         frames=None, clock=time.perf_counter):
    """Animasi ringan panel menu, digambar ulang di tempat.

    Satu putaran singkat sebelum menu pertama tampil. Sesudah itu
    panel statis dari cache, jadi input menu tidak terganggu.
    """
    stream = out or sys.stdout
    if out is None and not getattr(sys.stdout, "isatty", lambda: False)():
        return False
    if os.environ.get("AVELO_NO_ANIMATION", "") == "1":
        return False
    pressed = key_pressed or (lambda: False)
    if frames is None:
        try:
            frames = load_panel_frames()
        except Exception:
            return False
    if not frames or pressed():
        return False
    # Ringan: 12 frame dari 48, sekitar 0,5 detik.
    frames = frames[::4]
    enable_ansi()
    rows = max(len(lines) for lines in frames)
    padded = []
    for lines in frames:
        frame = list(lines) + [""] * (rows - len(lines))
        padded.append("\r\n".join(line + "\033[K" for line in frame))
    started = clock()
    try:
        stream.write("\033[?25l")
        for index, frame in enumerate(padded):
            if pressed():
                break
            if index:
                stream.write("\033[%dA" % rows)
            stream.write("\r" + frame + "\r\n")
            stream.flush()
            wait = started + (index + 1) * PANEL_FRAME_SECONDS - clock()
            if wait > 0:
                sleep(wait)
    finally:
        stream.write("\033[0m\033[?25h")
        stream.flush()
    return True


def panel_lines(columns=None, terminal_columns=None, terminal_rows=None):
    """Panel planet statis untuk header menu, dirender sekali.

    Target 40 kolom seperti dulu. Bila terminal tidak
    cukup lebar, skala otomatis ke lebar terminal. Hasil di-cache
    per ukuran efektif, jadi menu berikutnya tidak render ulang.
    """
    global _panel_cache
    if terminal_columns is None and terminal_rows is None:
        size = shutil.get_terminal_size((160, 50))
        terminal_columns, terminal_rows = size.columns, size.lines
    effective = fit_columns(columns or PANEL_COLUMNS, terminal_columns)
    if _panel_cache is not None and _panel_cache[0] == effective:
        return _panel_cache[1]
    try:
        from PIL import Image, ImageSequence
        gif = Image.open(str(GIF_PATH))
        frame = None
        for item in ImageSequence.Iterator(gif):
            frame = item.copy()
        lines = frame_to_ansi(frame, effective) if frame is not None else []
    except Exception:
        lines = []
    _panel_cache = (effective, lines)
    return lines


def _visible_len(line):
    import re
    return len(re.sub(r"\033\[[0-9;]*[A-Za-z]", "", line))


def show_animation(out=None, sleep=time.sleep, key_pressed=None,
                   enabled=None, terminal_columns=None, frames=None,
                   terminal_rows=None, clock=time.perf_counter):
    """Splash logo di tengah terminal, 2 detik, lalu hilang bersih.

    Layar alternatif terminal dipakai selama splash, jadi logo
    besar tidak menetap dan tidak masuk scrollback. Sesudahnya
    layar kembali seperti semula dan menu tampil dengan logo
    kecilnya saja. Tombol apa saja melewatinya.
    AVELO_NO_ANIMATION=1 mematikan.
    """
    if enabled is None:
        enabled = os.environ.get("AVELO_NO_ANIMATION", "") != "1"
    stream = out or sys.stdout
    if not enabled:
        return False
    if out is None and not getattr(sys.stdout, "isatty", lambda: False)():
        return False
    pressed = key_pressed or (lambda: False)
    size = shutil.get_terminal_size((160, 50))
    width = terminal_columns or size.columns
    height = terminal_rows or size.lines
    if frames is None:
        columns = fit_columns(MAX_COLUMNS, width, height)
        columns = max(24, columns)
        try:
            frames = load_frames(columns=columns)
        except Exception:
            return False
    if not frames:
        return False
    if pressed():
        return True
    enable_ansi()
    rows = max(len(lines) for lines in frames)
    frame_width = max(_visible_len(line) for frame in frames for line in frame)
    left = max(0, (width - frame_width) // 2)
    top = max(1, (height - rows) // 2 + 1)
    pad = " " * left
    padded = []
    for lines in frames:
        frame = list(lines) + [""] * (rows - len(lines))
        padded.append("\r\n".join(pad + line + "\033[K" for line in frame))
    started = clock()
    try:
        # Layar alternatif: splash hilang bersih saat keluar.
        stream.write("\033[?1049h\033[?25l\033[2J")
        for index, frame in enumerate(padded):
            if pressed():
                break
            stream.write("\033[%d;1H\r" % top + frame)
            stream.flush()
            deadline = started + (index + 1) * FRAME_SECONDS
            wait = deadline - clock()
            if wait > 0:
                sleep(wait)
    finally:
        stream.write("\033[0m\033[?25h\033[?1049l")
        stream.flush()
    return True
