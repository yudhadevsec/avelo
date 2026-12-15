"""Diagram benchmark Avelo, clean dan clear, bisa dipakai ulang.

Tiap versi: ganti angka di DATA dengan hasil benchmark asli,
jalankan script ini, chart assets/avelo-performance.png terbarui.
Angka hanya dari bukti benchmark nyata, jangan invent.

Pakai: python scripts/benchmark_chart.py
Butuh Pillow, hanya untuk membuat chart, bukan runtime Avelo.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "avelo-performance.png"

DATA = {
    "title": "Avelo benchmark: v1.9.6 live state vs earlier versions",
    "subtitle": ("Real Windows laptop DESKTOP-3BNK6TC, 15 Dec 2026. "
                 "Honest numbers, including failures."),
    # Panel 1: waktu uji ulang 1.9.6, detik.
    "times": [
        ("Snapshot Explorer (98 el)", 2.70),
        ("Snapshot Settings (91 el)", 2.81),
        ("Snapshot Notepad (39 el)", 2.47),
        ("Doctor 10/10", 2.19),
        ("Click ref", 2.79),
        ("Delta read", 2.35),
        ("Wait settle", 0.39),
        ("OCR, no changed region", 1.34),
        ("Stale ref rejected", 0.92),
    ],
    # Panel 2: payload snapshot lawan delta, byte.
    "payloads": [
        ("Explorer snapshot", 19343),
        ("Settings snapshot", 17158),
        ("Notepad snapshot", 8151),
        ("Delta", 722),
    ],
    # Panel 3: sebelum lawan sesudah perbaikan 1.9.6.
    # (label, sebelum, sesudah, satuan)
    "before_after": [
        ("Explorer payload", 34386, 19343, "byte"),
        ("Delta payload", 1452, 722, "byte"),
        ("OCR region time*", 12.69, 1.34, "s"),
    ],
    # Panel 4: akurasi dan hasil uji antar versi, persen.
    "accuracy": [
        ("OCR click v1.9.2 first", 5, 10),
        ("OCR click v1.9.2 fix 1", 8, 10),
        ("OCR click v1.9.2 fix 2", 9, 10),
        ("OCR click v1.9.2 final", 10, 10),
        ("Brutal benchmark", 13, 15),
        ("10-step v1.9.5", 10, 10),
        ("Live state v1.9.6 first", 15, 16),
    ],
    "notes": [
        "Region screenshot v1.9.1: 44% faster, 88% smaller than full screenshot. "
        "General GUI v1.9.1: 77 actions in 89.2 s. Drag 1.4 to 1.6 s.",
        "Test suite: v1.9.5 264 passed. v1.9.6 358 passed (see README).",
        "*OCR before read 128 elements across the window. After: no changed "
        "region, 0 elements. Different conditions, not a pure speed claim.",
        "set_text content matched exactly on Windows, API gave a false "
        "verify_failed. Fixed in tests, Windows retest still pending.",
    ],
}

W, H = 1680, 1080
BLUE = (37, 99, 235)
GRAY = (156, 163, 175)
LIGHT = (229, 231, 235)
BLACK = (17, 24, 39)
MUTED = (75, 85, 99)
WHITE = (255, 255, 255)


def font(size, bold=False):
    names = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def panel(draw, box, title):
    x0, y0, x1, y1 = box
    draw.rounded_rectangle(box, radius=14, outline=LIGHT, width=2)
    draw.text((x0 + 24, y0 + 18), title, font=font(25, bold=True),
              fill=BLACK)
    return x0 + 24, y0 + 64, x1 - 24, y1 - 20


def bars(draw, box, rows, fmt, max_value=None):
    """Bar horizontal sederhana: label kiri, bar, nilai kanan."""
    x0, y0, x1, y1 = box
    label_w = 300
    value_w = 130
    bar_x0 = x0 + label_w
    bar_x1 = x1 - value_w
    top = max_value or max(v for _l, v in rows)
    step = (y1 - y0) / len(rows)
    bar_h = min(30, step - 12)
    for i, (label, value) in enumerate(rows):
        cy = y0 + step * i + step / 2
        draw.text((x0, cy), label, font=font(21), fill=BLACK,
                  anchor="lm")
        draw.rounded_rectangle(
            (bar_x0, cy - bar_h / 2, bar_x1, cy + bar_h / 2),
            radius=6, fill=LIGHT)
        width = (bar_x1 - bar_x0) * value / top if top else 0
        if width > 8:
            draw.rounded_rectangle(
                (bar_x0, cy - bar_h / 2, bar_x0 + width,
                 cy + bar_h / 2), radius=6, fill=BLUE)
        draw.text((bar_x1 + 14, cy), fmt(value), font=font(21),
                  fill=BLACK, anchor="lm")


def before_after(draw, box, rows):
    x0, y0, x1, y1 = box
    draw.text((x0 + 300, y0 - 6), "before", font=font(19),
              fill=MUTED, anchor="lm")
    draw.rectangle((x0 + 372, y0 - 14, x0 + 392, y0 + 2), fill=GRAY)
    draw.text((x0 + 470, y0 - 6), "after", font=font(19),
              fill=MUTED, anchor="lm")
    draw.rectangle((x0 + 532, y0 - 14, x0 + 552, y0 + 2), fill=BLUE)
    label_w, value_w = 300, 210
    bar_x0, bar_x1 = x0 + label_w, x1 - value_w
    step = (y1 - y0 - 24) / len(rows)
    for i, (label, before, after, unit) in enumerate(rows):
        cy = y0 + 24 + step * i + step / 2
        draw.text((x0, cy), label, font=font(21), fill=BLACK,
                   anchor="lm")
        top = max(before, after)
        for j, (value, color) in enumerate(
                ((before, GRAY), (after, BLUE))):
            by = cy - 26 + j * 30
            draw.rounded_rectangle(
                (bar_x0, by, bar_x1, by + 22), radius=6, fill=LIGHT)
            width = (bar_x1 - bar_x0) * value / top
            draw.rounded_rectangle(
                (bar_x0, by, bar_x0 + width, by + 22),
                radius=6, fill=color)
        fmt = (lambda v: "%s %s" % (format(int(v), ","), unit)
               if unit == "byte" else "%.2f %s" % (v, unit))
        draw.text((bar_x1 + 14, cy - 15), fmt(before),
                   font=font(20), fill=MUTED, anchor="lm")
        draw.text((bar_x1 + 14, cy + 15), fmt(after),
                   font=font(20, bold=True), fill=BLACK, anchor="lm")


def main():
    img = Image.new("RGB", (W, H), WHITE)
    draw = ImageDraw.Draw(img)
    draw.text((48, 40), DATA["title"], font=font(38, bold=True),
              fill=BLACK)
    draw.text((48, 94), DATA["subtitle"], font=font(23), fill=MUTED)

    left, right = 48, W - 48
    mid = W // 2
    top, bottom = 148, 880
    half_y = (top + bottom) // 2

    box = panel(draw, (left, top, mid - 12, half_y - 12),
                "v1.9.6 time, seconds (lower is better)")
    bars(draw, box, DATA["times"], lambda v: "%.2f s" % v)

    box = panel(draw, (mid + 12, top, right, half_y - 12),
                "v1.9.6 payload, bytes (lower is better)")
    bars(draw, box, DATA["payloads"],
         lambda v: "%s B" % format(int(v), ","))

    box = panel(draw, (left, half_y + 12, mid - 12, bottom),
                "v1.9.6 before vs after fixes")
    before_after(draw, box, DATA["before_after"])

    box = panel(draw, (mid + 12, half_y + 12, right, bottom),
                "Accuracy by version (higher is better)")
    rows = [(label, 100.0 * got / total)
            for label, got, total in DATA["accuracy"]]
    labels = {label: "%d/%d" % (got, total)
              for label, got, total in DATA["accuracy"]}
    x0, y0, x1, y1 = box
    label_w, value_w = 300, 160
    bar_x0, bar_x1 = x0 + label_w, x1 - value_w
    step = (y1 - y0) / len(rows)
    bar_h = min(30, step - 12)
    for i, (label, pct) in enumerate(rows):
        cy = y0 + step * i + step / 2
        draw.text((x0, cy), label, font=font(21), fill=BLACK,
                   anchor="lm")
        draw.rounded_rectangle(
            (bar_x0, cy - bar_h / 2, bar_x1, cy + bar_h / 2),
            radius=6, fill=LIGHT)
        width = (bar_x1 - bar_x0) * pct / 100.0
        draw.rounded_rectangle(
            (bar_x0, cy - bar_h / 2, bar_x0 + width, cy + bar_h / 2),
            radius=6, fill=BLUE)
        draw.text((bar_x1 + 14, cy),
                  "%s  %d%%" % (labels[label], round(pct)),
                  font=font(21), fill=BLACK, anchor="lm")

    y = bottom + 28
    for note in DATA["notes"]:
        draw.text((48, y), note, font=font(20), fill=MUTED)
        y += 34
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT)
    print("chart:", OUT, img.size)


if __name__ == "__main__":
    main()
