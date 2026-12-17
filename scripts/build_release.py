"""Bangun paket zip Avelo yang rapi dan ringan.

Isi zip hanya folder inti yang terlihat pengguna:
Start.bat, README, LICENSE di root, lalu app/, docs/,
assets/, dan runtime/. Kode Python tinggal di app/, bukan
berserakan di root. Tests, script build, benchmark, dan
catatan internal tidak masuk paket. Playbook per aplikasi
diunduh on-demand dan dicache lokal.

Token, config, state, log, cache, dan file lokal pemilik tidak
pernah masuk paket. Script gagal bila file terlarang terdeteksi.

Pakai:
    python scripts/build_release.py
    python scripts/build_release.py --version 1.9.3 --out dist
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_NAMES = {
    "token.txt", "config.json", "state.json", "pairing.json",
    "clients.json", "tasks.json", "permissions.json",
    "device-rules.json", "language.txt", "menu-mode.txt",
    "update-cache.json", "license.json", "license-salt.txt", "playbook-candidates.json",
    "learned-playbooks.json", "navigation-map.json", "emergency-stop.json",
    "agent.log", "audit.jsonl", "sessions.jsonl", "startup.log",
    "avelo.log", "profiles.json", "build-hash.txt",
    "build-version.txt",
    ".env",
}
FORBIDDEN_DIRS = {
    "dist", "playbooks-cache", "updates", "__pycache__", ".git",
    ".pytest_cache", "tests", "scripts", ".github",
}
ROOT_FILES = {"Start.bat", "menu.ps1", "README.md", "README.id.md",
              "LICENSE"}
DOC_FILES = {"CHANGELOG.md", "SECURITY.md", "ROADMAP.md",
             "BUILD-RUNTIME.md", "RELEASE-NOTES-v1.9.7.md"}
ASSET_FILES = {"avelo-icon.png", "avelo-logo.png", "avelo-banner.png",
               # GIF logo Avelo untuk splash dan menu, dipertahankan
               # walau menambah ukuran paket.
               "avelo-planet-animated.gif",
               "avelo-planet-frames.json.gz",
               # Logo Avelo kecil untuk popup status agent.
               # Logo agent dinamis menyusul di versi 2.0.
               "avelo-popup.png",
               # Diagram benchmark tiap versi untuk README.
               "avelo-performance.png", "avelo-performance-v197.png"}
FORBIDDEN_SUFFIXES = (".pid", ".log", ".jsonl", ".tmp", ".part", ".pyc")
# Laporan internal dan screenshot benchmark lokal bukan isi paket.
FORBIDDEN_ROOT_PREFIXES = ("LAPORAN-", "benchmark-",
                           "PROMPT-", "UJI-", "BLUEPRINT-")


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
        # Playbook tim pengguna tidak masuk paket, hanya README.
        if parts[0] == "team-playbooks" and relative.name != "README.md":
            continue
        if relative.name.startswith("audit-report."):
            continue
        if len(parts) == 1 and relative.name.startswith(
                "RELEASE-NOTES-") and relative.name not in DOC_FILES:
            continue
        if parts[0] == "assets" and relative.name not in ASSET_FILES:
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


def zip_name(relative: Path) -> str:
    """Path rapi di dalam zip untuk satu file sumber."""
    parts = relative.parts
    if len(parts) == 1:
        if relative.name in ROOT_FILES:
            return relative.name
        if relative.name in DOC_FILES:
            return "docs/" + relative.name
        return "app/" + relative.name
    if parts[0] in ("Playbook", "custom-playbooks", "team-playbooks"):
        return "app/" + relative.as_posix()
    return relative.as_posix()


def build(version: str, out_dir: Path, root: Path = ROOT) -> dict:
    files = collect_files(root)
    problems = check_clean(files, root)
    if problems:
        raise SystemExit(
            "Paket ditolak, file terlarang ikut: " + ", ".join(problems))
    names = {zip_name(path.relative_to(root)) for path in files}
    required = {"Start.bat", "menu.ps1", "README.md", "LICENSE",
                "app/menu.py", "app/agent.py", "app/agentctl.py",
                "app/avelo_core.py", "app/update_checker.py",
                "app/playbooks.py", "app/navigation.py",
                "app/verify.py", "app/dashboard.py",
                "app/license_client.py",
                "app/Playbook/catalog.json",
                "app/Playbook/playbook.schema.json",
                "app/custom-playbooks/example-notepad.yaml",
                "app/team-playbooks/README.md", "app/audit_report.py",
                "app/safety.py", "app/live_state.py",
                "app/performance.py", "app/detection.py",
                "app/crypto_hardening.py", "app/connor_client.py",
                "app/avelo_mcp.py",
                "docs/CUSTOM-PLAYBOOKS.md",
                "docs/CUSTOM-PLAYBOOKS.id.md", "docs/LICENSE.md",
                "docs/LICENSE.id.md", "docs/PLATFORMS.md",
                "assets/avelo-planet-animated.gif",
                "assets/avelo-planet-frames.json.gz",
                "assets/avelo-popup.png",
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
            archive.write(path, zip_name(path.relative_to(root)))
        # Manifest integritas berkas inti: deteksi perubahan lokal.
        manifest = {}
        for name in ("agent.py", "menu.py", "agentctl.py",
                     "license_client.py", "avelo_core.py",
                     "update_checker.py", "dashboard.py", "safety.py",
                     "live_state.py", "performance.py", "detection.py",
                     "crypto_hardening.py",
                     "connor_client.py", "avelo_mcp.py",
                     "browser_cdp.py"):
            source = root / name
            if source.exists():
                manifest[name] = hashlib.sha256(
                    source.read_bytes()).hexdigest()
        archive.writestr("app/integrity.json",
                         json.dumps(manifest, indent=2) + "\n")
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    return {"path": str(target), "version": version,
            "size": target.stat().st_size, "sha256": digest,
            "files": len(files) + 1}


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
