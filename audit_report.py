"""Laporan audit Avelo: ringkasan catatan aksi dan izin.

Membaca audit.jsonl lokal, menghitung aksi per jenis, hasil,
dan agent, lalu menulis laporan Markdown ringkas EN/ID.
Detail aksi tidak disalin utuh: hanya hitungan dan contoh
terakhir yang sudah teredaksi, dipotong pendek. Token, key,
dan password tidak pernah masuk laporan.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_AUDIT_FILE = BASE_DIR / "audit.jsonl"

STRINGS = {
    "id": {
        "title": "Laporan Audit Avelo",
        "period": "Periode",
        "total": "Total catatan",
        "by_result": "Hasil",
        "by_action": "Aksi terbanyak",
        "by_agent": "Agent",
        "recent": "Catatan terakhir",
        "none": "Belum ada catatan audit.",
        "note": "Detail perintah tidak disalin utuh. "
                "Nilai rahasia tidak masuk laporan ini.",
    },
    "en": {
        "title": "Avelo Audit Report",
        "period": "Period",
        "total": "Total records",
        "by_result": "Results",
        "by_action": "Top actions",
        "by_agent": "Agents",
        "recent": "Latest records",
        "none": "No audit records yet.",
        "note": "Command details are not copied in full. "
                "Secret values never enter this report.",
    },
}

_SECRET_RE = re.compile(
    r"(?i)(bearer\s+|(?:token|password|passwd|secret|api[_-]?key|"
    r"license[_-]?key)\s*[:=]\s*)[^\s,;]+")


def _redact(text):
    return _SECRET_RE.sub(r"\1[redacted]", str(text or ""))[:160]


def read_entries(path=None, limit=5000):
    """Baca audit.jsonl. Baris rusak dilewati, bukan gagal."""
    path = Path(path or DEFAULT_AUDIT_FILE)
    try:
        lines = path.read_text(
            encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    entries = []
    for line in lines[-int(limit):]:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            entries.append(item)
    return entries


def summarize(entries):
    """Hitungan ringkas: total, hasil, aksi, agent, periode."""
    entries = list(entries or [])
    by_result = Counter(str(item.get("result") or "ok")
                          for item in entries)
    by_action = Counter(str(item.get("action") or "-")
                          for item in entries)
    by_agent = Counter(str(item.get("agent") or "-")
                         for item in entries)
    times = [str(item.get("time") or "") for item in entries
             if item.get("time")]
    return {
        "total": len(entries),
        "by_result": dict(by_result.most_common()),
        "by_action": dict(by_action.most_common(15)),
        "by_agent": dict(by_agent.most_common(15)),
        "first_time": min(times) if times else "",
        "last_time": max(times) if times else "",
        "recent": [{
            "time": str(item.get("time") or ""),
            "action": str(item.get("action") or "-"),
            "agent": str(item.get("agent") or "-"),
            "result": str(item.get("result") or "ok"),
            "detail": _redact(item.get("detail")),
        } for item in entries[-10:]][::-1],
    }


def render_markdown(summary, lang="id"):
    text = STRINGS.get(lang, STRINGS["id"])
    lines = ["![Avelo](assets/avelo-icon.png)", "", "# " + text["title"], ""]
    if not summary.get("total"):
        lines.append(text["none"])
        lines.append("")
        lines.append(text["note"])
        return "\n".join(lines) + "\n"
    if summary.get("first_time"):
        lines.append("- %s: %s - %s" % (
            text["period"], summary["first_time"],
            summary["last_time"]))
    lines.append("- %s: %d" % (text["total"], summary["total"]))
    lines.append("")
    for key in ("by_result", "by_action", "by_agent"):
        lines.append("## " + text[key])
        lines.append("")
        for name, count in (summary.get(key) or {}).items():
            lines.append("- %s: %d" % (name, count))
        lines.append("")
    lines.append("## " + text["recent"])
    lines.append("")
    for item in summary.get("recent") or []:
        lines.append("- %s %s, %s, %s" % (
            item["time"], item["action"], item["agent"],
            item["result"]))
    lines.append("")
    lines.append(text["note"])
    return "\n".join(lines) + "\n"


def build_report(path=None, lang="id"):
    """Laporan Markdown dari file audit lokal."""
    return render_markdown(summarize(read_entries(path)), lang)


def write_report(out_path, path=None, lang="id"):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_report(path, lang), encoding="utf-8")
    return str(out_path)


def render_csv(summary, lang="id"):
    """CSV rapi: bagian, nama, jumlah. Plus catatan terakhir."""
    import csv
    import io
    text = STRINGS.get(lang, STRINGS["id"])
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Avelo Audit Report"])
    writer.writerow([text["total"], summary.get("total", 0)])
    writer.writerow([])
    writer.writerow(["section", "name", "count"])
    for key in ("by_result", "by_action", "by_agent"):
        for name, count in (summary.get(key) or {}).items():
            writer.writerow([text[key], _redact(name), count])
    writer.writerow([])
    writer.writerow(["time", "action", "agent", "result"])
    for item in summary.get("recent") or []:
        writer.writerow([item["time"], item["action"], item["agent"],
                         item["result"]])
    return out.getvalue()


def _pdf_escape(text):
    return str(text).replace("\\", "\\\\").replace("(", "\\(") \
        .replace(")", "\\)")


def render_pdf(summary, lang="id"):
    """PDF satu halaman tanpa dependensi, logo planet digambar vektor.

    Judul, total, hitungan hasil/aksi/agent, catatan terakhir.
    Teks ASCII aman; karakter lain diganti tanda tanya oleh encode.
    """
    text = STRINGS.get(lang, STRINGS["id"])
    lines = [text["title"], ""]
    if summary.get("first_time"):
        lines.append("%s: %s - %s" % (text["period"],
                                      summary["first_time"],
                                      summary["last_time"]))
    lines.append("%s: %d" % (text["total"], summary.get("total", 0)))
    for key in ("by_result", "by_action", "by_agent"):
        lines += ["", text[key]]
        for name, count in list((summary.get(key) or {}).items())[:10]:
            lines.append("  %s: %d" % (_redact(name), count))
    lines += ["", text["recent"]]
    for item in (summary.get("recent") or [])[:8]:
        lines.append("  %s %s %s %s" % (item["time"], item["action"],
                                        item["agent"], item["result"]))
    lines += ["", text["note"]]
    stream = ["0.08 0.09 0.16 rg 0 742 612 50 re f",
              "0.55 0.36 0.96 rg 46 758 m 58 746 82 746 94 758 c "
              "82 770 58 770 46 758 c f",
              "1 1 1 rg BT /F1 16 Tf 110 760 Td (Avelo) Tj ET",
              "0 0 0 rg BT /F1 11 Tf 48 716 Td 14 TL"]
    for line in lines[:44]:
        safe = _pdf_escape(line.encode("ascii", "replace").decode())
        stream.append("(%s) Tj T*" % safe)
    stream.append("ET")
    content = "\n".join(stream).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objects) + 1, xref))
    return bytes(out)


def export_report(out_path, path=None, lang="id", fmt=None):
    """Ekspor audit ke md, csv, atau pdf. Format dari akhiran file."""
    out_path = Path(out_path)
    fmt = (fmt or out_path.suffix.lstrip(".") or "md").lower()
    if fmt == "markdown":
        fmt = "md"
    if fmt not in ("md", "csv", "pdf"):
        raise ValueError("format tidak didukung: %s" % fmt)
    summary = summarize(read_entries(path))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "pdf":
        out_path.write_bytes(render_pdf(summary, lang))
    elif fmt == "csv":
        out_path.write_text(render_csv(summary, lang), encoding="utf-8")
    else:
        out_path.write_text(render_markdown(summary, lang),
                            encoding="utf-8")
    return str(out_path)
