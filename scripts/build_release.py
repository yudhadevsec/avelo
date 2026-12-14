"""Bangun paket zip Avelo yang bersih dan ringan.

Isi paket: menu, agent, modul, assets, dokumen, tests, workflow,
runtime Python Windows, dan snapshot Playbook/catalog.json saja.
Isi folder Playbook per aplikasi tidak masuk paket. Playbook
diunduh on-demand per tugas dan dicache lokal.

Token, config, state, log, cache, dan file lokal pemilik tidak
pernah masuk paket. Script gagal bila file terlarang terdeteksi.

Pakai:
    python scripts/build_release.py
    python scripts/build_release.py --version 1.9.3 --out dist
"""
from __future__ import annotations

import argparse
import hashlib
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_NAMES = {
    "token.txt", "config.json", "state.json", "pairing.json",
    "clients.json", "tasks.json", "permissions.json",
    "device-rules.json", "language.txt", "menu-mode.txt",
    "update-cache.json", "license.json", "license-salt.txt", "playbook-candidates.json",
    "learned-playbooks.json", "navigation-map.json",
    "agent.log", "audit.jsonl", "sessions.jsonl", "startup.log",
    ".env",
}
FORBIDDEN_DIRS = {
    "dist", "playbooks-cache", "updates", "__pycache__", ".git",
    ".pytest_cache",
}
FORBIDDEN_SUFFIXES = (".pid", ".log", ".jsonl", ".tmp", ".part", ".pyc")
# Laporan internal dan screenshot benchmark lokal bukan isi paket.
FORBIDDEN_ROOT_PREFIXES = ("LAPORAN-", "benchmark-",
                           "PROMPT-", "UJI-")


def version_from_agent(root: Path = ROOT) -> str:
    text = (root / "agent.py").read_text(encoding="utf-8")
    match = re.search(r'^VERSION = "([^"]+)"', text, re.M)
    if not match:
        raise SystemExit("VERSION tidak ditemukan di agent.py")
    return match.group(1)


def collect_files(root: Path = ROOT) -> list[Path]:
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        parts = relative.parts
        if any(part in FORBIDDEN_DIRS for part in parts):
            continue
        # Playbook per aplikasi tinggal di repo, bukan di paket.
        # Hanya katalog dan README Playbook yang ikut.
        if parts[0] == "Playbook" and len(parts) > 2:
            continue
        # Custom playbook pengguna tidak masuk paket. Hanya
        # README dan contoh bawaan yang ikut.
        if parts[0] == "custom-playbooks" and relative.name not in (
                "README.md", "example-notepad.yaml"):
            continue
        if relative.name in FORBIDDEN_NAMES and len(parts) == 1:
            continue
        if len(parts) == 1 and relative.name.startswith(
                FORBIDDEN_ROOT_PREFIXES):
            continue
        if relative.name.endswith(FORBIDDEN_SUFFIXES):
            continue
        files.append(path)
    return files


def check_clean(files: list[Path], root: Path = ROOT) -> list[str]:
    problems = []
    for path in files:
        relative = path.relative_to(root).as_posix()
        if path.name in FORBIDDEN_NAMES and "/" not in relative:
            problems.append(relative)
        if "/" not in relative and path.name.startswith(
                FORBIDDEN_ROOT_PREFIXES):
            problems.append(relative)
        if relative.startswith("Playbook/") and relative.count("/") > 1:
            problems.append(relative)
        if any(part in FORBIDDEN_DIRS
               for part in Path(relative).parts):
            problems.append(relative)
    return problems


def build(version: str, out_dir: Path, root: Path = ROOT) -> dict:
    files = collect_files(root)
    problems = check_clean(files, root)
    if problems:
        raise SystemExit(
            "Paket ditolak, file terlarang ikut: " + ", ".join(problems))
    names = {path.relative_to(root).as_posix() for path in files}
    required = {"Start.bat", "menu.py", "agent.py", "agentctl.py",
                "update_checker.py", "playbooks.py", "navigation.py",
                "verify.py", "dashboard.py", "license_client.py",
                "Playbook/catalog.json", "Playbook/playbook.schema.json",
                "custom-playbooks/example-notepad.yaml",
                "docs/CUSTOM-PLAYBOOKS.md",
                "docs/CUSTOM-PLAYBOOKS.id.md", "docs/LICENSE.md", "docs/LICENSE.id.md",
                "runtime/python.exe"}
    missing = sorted(required - names)
    if missing:
        raise SystemExit(
            "Paket tidak lengkap, hilang: " + ", ".join(missing))
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / ("Avelo-v%s.zip" % version)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=9) as archive:
        for path in files:
            archive.write(path, path.relative_to(root).as_posix())
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    return {"path": str(target), "version": version,
            "size": target.stat().st_size, "sha256": digest,
            "files": len(files)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Bangun zip Avelo")
    parser.add_argument("--version", default="")
    parser.add_argument("--out", default=str(ROOT / "dist"))
    args = parser.parse_args(argv)
    result = build(args.version or version_from_agent(), Path(args.out))
    print("Paket:", result["path"])
    print("Versi:", result["version"])
    print("File:", result["files"])
    print("Ukuran:", result["size"])
    print("SHA256:", result["sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
