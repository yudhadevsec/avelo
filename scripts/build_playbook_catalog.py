"""Bangun atau periksa Playbook/catalog.json.

Katalog berisi nama, versi, hash SHA256, ukuran, aplikasi, dan
kata kunci tugas tiap playbook. Avelo memakai katalog untuk
memilih playbook yang dibutuhkan tugas, lalu mengunduh hanya
playbook itu dan memverifikasi hash sebelum dipakai.

Pakai:
    python scripts/build_playbook_catalog.py
    python scripts/build_playbook_catalog.py --check
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAYBOOK_DIR = ROOT / "Playbook"
CATALOG_FILE = PLAYBOOK_DIR / "catalog.json"


def build_catalog(playbook_dir: Path = PLAYBOOK_DIR) -> dict:
    entries = []
    for folder in sorted(playbook_dir.iterdir()):
        playbook_file = folder / "playbook.json"
        if not folder.is_dir() or not playbook_file.exists():
            continue
        # Normalisasi CRLF checkout Windows ke LF, bentuk byte
        # yang sama dengan file di repo dan unduhan GitHub.
        raw = playbook_file.read_bytes().replace(b"\r\n", b"\n")
        book = json.loads(raw.decode("utf-8"))
        entries.append({
            "id": book["id"],
            "name": book["name"],
            "version": str(book.get("version") or "1.0.0"),
            "app": book.get("app") or book["name"],
            "folder": folder.name,
            "path": "Playbook/%s/playbook.json" % folder.name,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "size": len(raw),
            "keywords": book.get("keywords") or [],
            "aliases": book.get("aliases") or [],
            "tier": book.get("tier") or "free",
        })
    entries.sort(key=lambda item: item["folder"])
    return {"version": 1, "playbooks": entries}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    catalog = build_catalog()
    if "--check" in argv:
        try:
            current = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print("catalog.json hilang atau tidak valid. "
                  "Jalankan scripts/build_playbook_catalog.py")
            return 1
        if current != catalog:
            print("catalog.json tidak cocok dengan isi Playbook. "
                  "Jalankan scripts/build_playbook_catalog.py")
            return 1
        print("catalog.json cocok, %d playbook." % len(catalog["playbooks"]))
        return 0
    CATALOG_FILE.write_text(
        json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    print("catalog.json ditulis, %d playbook." % len(catalog["playbooks"]))
    for entry in catalog["playbooks"]:
        print("-", entry["folder"], entry["version"],
              entry["size"], entry["sha256"][:12])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
