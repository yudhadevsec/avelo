"""Terbitkan patch development ke GitHub prerelease channel.

Hanya dijalankan Connor atas keputusan Yudha. Script ini tidak
menyimpan token apa pun. Autentikasi memakai gh CLI yang sudah
login di mesin penerbit.

Pakai:
    python scripts/publish_dev_patch.py --tag v1.9.6-dev.1
    python scripts/publish_dev_patch.py --tag v1.9.6-dev.1 --dry-run

Alur: build zip, hitung SHA256, tulis file .sha256, lalu
gh release create <tag> --prerelease dengan zip dan checksum.
Menu "Unduh Patch Development" mengambil prerelease terbaru ini.
Release stabil tidak disentuh.
"""
from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "yudhadevsec/avelo"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True,
                        help="Tag prerelease, contoh v1.9.6-dev.1")
    parser.add_argument("--notes", default="Patch development Avelo.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Tampilkan perintah tanpa menjalankan")
    args = parser.parse_args()
    if "-dev" not in args.tag:
        raise SystemExit("Tag patch wajib mengandung -dev, "
                         "contoh v1.9.6-dev.1")
    build = [sys.executable, str(ROOT / "scripts" / "build_release.py")]
    print("+", " ".join(build))
    if not args.dry_run:
        subprocess.run(build, check=True, cwd=ROOT)
    version = args.tag.lstrip("v").split("-dev")[0]
    zip_path = ROOT / "dist" / ("Avelo-v%s.zip" % version)
    if args.dry_run:
        print("Zip:", zip_path)
        print("Checksum:", str(zip_path) + ".sha256")
    else:
        digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
        checksum = Path(str(zip_path) + ".sha256")
        checksum.write_text("%s  %s\n" % (digest, zip_path.name),
                            encoding="utf-8")
        print("SHA256:", digest)
    command = ["gh", "release", "create", args.tag, str(zip_path),
               str(zip_path) + ".sha256", "--repo", REPO,
               "--prerelease", "--title", "Avelo %s" % args.tag,
               "--notes", args.notes]
    print("+", " ".join(command))
    if args.dry_run:
        print("Dry run. Tidak ada yang diterbitkan.")
        return 0
    subprocess.run(command, check=True, cwd=ROOT)
    print("Prerelease terbit:", args.tag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
