"""Diagram benchmark Avelo v1.9.7 lawan v1.9.6, clean dan clear.

Angka hanya dari bukti benchmark nyata di
BENCHMARK-WINDOWS-1.9.7.md (laptop Windows DESKTOP-3BNK6TC,
17 Desember 2026) dan angka tercatat v1.9.6. Jangan invent.
Kegagalan awal targeted dan metode ukur yang berbeda
ditulis apa adanya di chart.

Pakai: python scripts/benchmark_chart.py
Butuh Pillow, hanya untuk membuat chart, bukan runtime Avelo.
Hasil: assets/avelo-performance-v197.png
Chart v1.9.6 lama tetap di assets/avelo-performance.png.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "avelo-performance-v197.png"

W, H = 1680, 1080
BLUE = (37, 99, 235)
BLUE_SOFT = (147, 197, 253)
GRAY = (156, 163, 175)
LIGHT = (229, 231, 235)
BLACK = (17, 24, 39)
MUTED = (75, 85, 99)
WHITE = (255, 255, 255)
RED = (220, 38, 38)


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
    return x0 + 24, y0 + 68, x1 - 24, y1 - 20


def hbar(draw, x0, cy, bar_x0, bar_x1, label, value, top, color,
         value_text, bar_h=34):
    draw.text((x0, cy), label, font=font(21), fill=BLACK, anchor="lm")
    draw.rounded_rectangle(
        (bar_x0, cy - bar_h / 2, bar_x1, cy + bar_h / 2),
        radius=6, fill=LIGHT)
    width = (bar_x1 - bar_x0) * value / top if top else 0
    if width > 8:
        draw.rounded_rectangle(
            (bar_x0, cy - bar_h / 2, bar_x0 + width, cy + bar_h / 2),
            radius=6, fill=color)
    draw.text((bar_x1 + 14, cy), value_text, font=font(21, bold=True),
              fill=BLACK, anchor="lm")


def legend(draw, x, y):
    draw.rectangle((x, y - 8, x + 20, y + 8), fill=GRAY)
    draw.text((x + 28, y), "v1.9.6 / early", font=font(19),
              fill=MUTED, anchor="lm")
    draw.rectangle((x + 215, y - 8, x + 235, y + 8), fill=BLUE)
    draw.text((x + 243, y), "v1.9.7 final", font=font(19),
              fill=MUTED, anchor="lm")


def main():
    img = Image.new("RGB", (W, H), WHITE)
    draw = ImageDraw.Draw(img)
    draw.text((48, 38),
              "Avelo benchmark: v1.9.7 vs v1.9.6",
              font=font(38, bold=True), fill=BLACK)
    draw.text((48, 92),
              "Real Windows laptop DESKTOP-3BNK6TC, 17 Dec 2026. "
              "Honest numbers, including the early targeted failure.",
              font=font(23), fill=MUTED)

    left, right, mid = 48, W - 48, W // 2
    top, bottom = 148, 848
    half_y = (top + bottom) // 2

    # Panel 1: waktu act. Metode beda, ditandai bintang.
    box = panel(draw, (left, top, mid - 12, half_y - 12),
                "Act time, ms (lower is better)")
    x0, y0, x1, y1 = box
    bar_x0, bar_x1 = x0 + 300, x1 - 190
    rows = [
        ("Early fallback median*", 3884, GRAY, "3,884 client*"),
        ("Targeted median", 1820, BLUE, "1,820 server"),
        ("Targeted p95", 2125, BLUE_SOFT, "2,125 server"),
    ]
    for i, (label, value, color, text) in enumerate(rows):
        hbar(draw, x0, y0 + 34 + i * 72, bar_x0, bar_x1,
             label, value, 4200, color, text)
    # Garis target 150 ms: jauh di kiri median, tidak tercapai.
    tx = bar_x0 + (bar_x1 - bar_x0) * 150 / 4200
    for yy in range(int(y0 + 8), int(y0 + 210), 14):
        draw.line((tx, yy, tx, yy + 8), fill=RED, width=3)
    draw.line((x0, y1 - 18, x0 + 34, y1 - 18), fill=RED, width=3)
    draw.text((x0 + 44, y1 - 18),
              "150 ms target: not met. Median is 1,820 ms.",
              font=font(20, bold=True), fill=RED, anchor="lm")

    # Panel 2: counter targeted success.
    box = panel(draw, (mid + 12, top, right, half_y - 12),
                "Targeted revalidation success (higher is better)")
    x0, y0, x1, y1 = box
    bar_x0, bar_x1 = x0 + 300, x1 - 190
    hbar(draw, x0, y0 + 44, bar_x0, bar_x1,
         "1.9.7 early build", 0, 12, GRAY, "0 success")
    hbar(draw, x0, y0 + 116, bar_x0, bar_x1,
         "1.9.7 final", 11, 12, BLUE, "11 success")
    draw.text((x0, y0 + 182),
              "Final: clicks 10/10, failed 0, full_detect 0.",
              font=font(20), fill=BLACK, anchor="lm")
    draw.text((x0, y1 - 18),
              "11 = 10 clicks + 1 set_text. Early: fallback only.",
              font=font(20), fill=MUTED, anchor="lm")

    # Panel 3: Doctor dan suite tes, bar berpasangan per baris.
    box = panel(draw, (left, half_y + 12, mid - 12, bottom),
                "Doctor checks and test suite (higher is better)")
    x0, y0, x1, y1 = box
    legend(draw, x0, y0 + 6)
    bar_x0, bar_x1 = x0 + 300, x1 - 120
    pairs = [
        ("Doctor checks", 14, 15),
        ("Tests passed", 358, 374),
    ]
    for i, (label, before, after) in enumerate(pairs):
        cy = y0 + 74 + i * 108
        draw.text((x0, cy), label, font=font(21), fill=BLACK,
                   anchor="lm")
        top_v = max(before, after)
        for j, (value, color) in enumerate(
                ((before, GRAY), (after, BLUE))):
            by = cy - 34 + j * 38
            draw.rounded_rectangle(
                (bar_x0, by, bar_x1, by + 26), radius=6, fill=LIGHT)
            width = (bar_x1 - bar_x0) * value / top_v
            draw.rounded_rectangle(
                (bar_x0, by, bar_x0 + width, by + 26),
                radius=6, fill=color)
            draw.text((bar_x1 + 14, by + 13), str(value),
                      font=font(21, bold=True), fill=BLACK,
                      anchor="lm")

    # Panel 4: delta payload, titik lawan rentang.
    box = panel(draw, (mid + 12, half_y + 12, right, bottom),
                "Delta payload, bytes (lower is better)")
    x0, y0, x1, y1 = box
    bar_x0, bar_x1 = x0 + 300, x1 - 190
    scale = 800.0

    def dx(value):
        return bar_x0 + (bar_x1 - bar_x0) * value / scale

    cy = y0 + 52
    draw.text((x0, cy), "v1.9.6 delta", font=font(21), fill=BLACK,
               anchor="lm")
    draw.rounded_rectangle((bar_x0, cy - 17, bar_x1, cy + 17),
                           radius=6, fill=LIGHT)
    draw.ellipse((dx(722) - 11, cy - 11, dx(722) + 11, cy + 11),
                 fill=GRAY)
    draw.text((bar_x1 + 14, cy), "722 B", font=font(21, bold=True),
              fill=BLACK, anchor="lm")

    cy = y0 + 124
    draw.text((x0, cy), "v1.9.7 delta range", font=font(21),
               fill=BLACK, anchor="lm")
    draw.rounded_rectangle((bar_x0, cy - 17, bar_x1, cy + 17),
                           radius=6, fill=LIGHT)
    draw.rounded_rectangle((dx(711), cy - 11, dx(752), cy + 11),
                           radius=6, fill=BLUE)
    for cap in (711, 752):
        draw.line((dx(cap), cy - 20, dx(cap), cy + 20),
                  fill=BLUE, width=4)
    draw.text((bar_x1 + 14, cy), "711-752 B",
              font=font(21, bold=True), fill=BLACK, anchor="lm")

    for tick in (0, 400, 800):
        draw.text((dx(tick), y0 + 168), str(tick), font=font(18),
                  fill=MUTED, anchor="mm")
    draw.text((x0, y1 - 18),
              "Essentially unchanged. No delta size claim.",
              font=font(20), fill=MUTED, anchor="lm")

    notes = [
        "* Methods differ: early fallback median was client-side incl. "
        "proxy; targeted median/p95 are server totals. Not a pure "
        "speedup ratio.",
        "Early failure: targeted success stayed 0; clicks first failed "
        "stale_ref 10/10 with zero clicks, then passed via "
        "full-snapshot fallback.",
        "Fix: targeted revalidation on the foreground UI Automation "
        "tree, strict identity matching. Final clicks 10/10, "
        "counter success 11.",
        "Doctor 15/15, stale_ref zero clicks, clean audit: proven "
        "earlier 17 Dec before the targeted fix, not repeated in "
        "the final session.",
    ]
    y = bottom + 30
    for note in notes:
        draw.text((48, y), note, font=font(19), fill=MUTED)
        y += 36

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT)
    print("chart:", OUT, img.size)


if __name__ == "__main__":
    main()
