import json
from pathlib import Path

import playbooks

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "Playbook" / "catalog.json").read_text())


def test_catalog_valid_and_tiers():
    assert playbooks.validate_catalog(CATALOG) == []
    tiers = {e["id"]: e.get("tier") for e in CATALOG["playbooks"]}
    assert tiers["vmware"] == "free"
    assert tiers["cybersecurity-kit"] == "pro"
    assert tiers["devops-kit"] == "pro"
    assert tiers["office-kit"] == "pro"
    assert len(CATALOG["playbooks"]) == 11


def test_kit_playbooks_valid():
    for folder in ("09-Cybersecurity", "10-DevOps", "11-Office"):
        book = json.loads(
            (ROOT / "Playbook" / folder / "playbook.json").read_text())
        assert playbooks.validate_playbook(book) == []
        assert book["tier"] == "pro"
        assert book["detection_order"][0] == "direct"
        assert book["detection_order"][-1] == "region_screenshot"


def test_kits_selected_from_indonesian_tasks():
    cases = {
        "audit proses mencurigakan dan koneksi jaringan aktif":
            "cybersecurity-kit",
        "cek docker dan container yang jalan": "devops-kit",
        "rapikan downloads berdasarkan jenis file": "office-kit",
        "buat laporan dari template": "office-kit",
    }
    for task, expected in cases.items():
        picked = playbooks.select_playbook(
            task, catalog=CATALOG, include_custom=False)
        assert picked and picked["id"] == expected, task


def test_core_playbooks_still_selected():
    cases = {
        "nyalakan vm domain controller": "vmware",
        "buka chrome": "chrome",
        "cari file di folder dokumen": "explorer",
    }
    for task, expected in cases.items():
        picked = playbooks.select_playbook(
            task, catalog=CATALOG, include_custom=False)
        assert picked and picked["id"] == expected, task


def test_ensure_kit_downloads_once_then_cache(tmp_path):
    calls = []

    def fetcher(path):
        calls.append(path)
        return (ROOT / path).read_bytes()

    first = playbooks.ensure_playbook(
        "cybersecurity-kit", catalog=CATALOG,
        cache_dir=tmp_path, fetcher=fetcher, include_custom=False)
    assert first["source"] == "download"
    assert first["playbook"]["id"] == "cybersecurity-kit"
    second = playbooks.ensure_playbook(
        "cybersecurity-kit", catalog=CATALOG,
        cache_dir=tmp_path, fetcher=fetcher, include_custom=False)
    assert second["source"] == "cache"
    assert len(calls) == 1
