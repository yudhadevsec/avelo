"""Menu patch production dan fix config BOM 1.9.6."""
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import agent
import agentctl
import menu
import update_checker


def make_zip(path, files):
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def release(tag, prerelease, digest, published="2026-12-15T00:00:00Z",
            draft=False):
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft,
            "published_at": published, "body": "- Patch uji",
            "assets": [{"name": "Avelo-v1.9.6.zip", "size": 123,
                        "browser_download_url": "https://x/z.zip",
                        "url": "https://api.x/z",
                        "digest": "sha256:" + digest}]}


class ConfigTest(unittest.TestCase):
    def test_bom_cdp_dev_dan_kunci_asing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            data = {"cdp_opt_in": True, "dev_mode": True,
                    "kunci_pemilik": "tetap"}
            path.write_bytes(b"\xef\xbb\xbf" +
                             json.dumps(data).encode())
            config = agent.load_config(path)
            self.assertTrue(config["cdp_opt_in"])
            self.assertTrue(config["dev_mode"])
            self.assertEqual(config["kunci_pemilik"], "tetap")
            self.assertEqual(agentctl.read_json(path), data)

    def test_config_lama_default_baru(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text('{"port": 8765}', encoding="utf-8")
            config = agent.load_config(path)
            self.assertFalse(config["cdp_opt_in"])
            self.assertFalse(config["dev_mode"])

    def test_ensure_tidak_menimpa(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_bytes(b"\xef\xbb\xbf" + json.dumps(
                {"cdp_opt_in": True, "asing": 1}).encode())
            before = path.read_bytes()
            agent.ensure_config_file(path)
            self.assertEqual(path.read_bytes(), before)

    def test_init_config_bom_tidak_menghapus(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_bytes(b"\xef\xbb\xbf" + json.dumps(
                {"cdp_opt_in": True, "dev_mode": True,
                 "asing": "x"}).encode())
            with mock.patch.object(agentctl, "CONFIG_FILE", path), \
                    mock.patch.object(agentctl, "read_master_token",
                                      return_value="ada"):
                config = agentctl.init_config()
            saved = json.loads(path.read_text(encoding="utf-8-sig"))
            self.assertTrue(saved["cdp_opt_in"])
            self.assertTrue(saved["dev_mode"])
            self.assertEqual(saved["asing"], "x")
            self.assertTrue(config["cdp_opt_in"])


class MenuDevTest(unittest.TestCase):
    def test_tampil_untuk_semua_pengguna(self):
        for mode in ("easy", "advanced"):
            for dev in (False, True, None):
                items = menu.menu_items(mode, dev=dev)
                actions = [a for _l, a in items]
                self.assertIn("dev_patch", actions, (mode, dev))
                label = dict((a, l) for l, a in items)["dev_patch"]
                self.assertNotIn("Development", label)
        help_text = "\n".join(
            line for block in menu.help_blocks() for line in block)
        self.assertIn("Unduh Patch", help_text)

    def test_dev_mode_env_dan_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_bytes(b"\xef\xbb\xbf" +
                             b'{"dev_mode": true}')
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("AVELO_DEV_MODE", None)
                self.assertTrue(menu.dev_mode(path))
            path.write_text('{"dev_mode": false}')
            self.assertFalse(menu.dev_mode(path))
            with mock.patch.dict(os.environ,
                                 {"AVELO_DEV_MODE": "1"}):
                self.assertTrue(menu.dev_mode(path))


class PrereleaseTest(unittest.TestCase):
    def test_pilih_prerelease_bukan_stabil(self):
        digest = "a" * 64
        releases = [release("v1.9.7", False, "b" * 64,
                            "2026-12-16T00:00:00Z"),
                    release("v1.9.6-dev.1", True, digest),
                    release("v1.9.6-dev.2", True, "c" * 64,
                            "2026-12-14T00:00:00Z"),
                    release("v1.9.6-dev.3", True, "d" * 64,
                            "2026-12-17T00:00:00Z", draft=True)]
        result = update_checker.latest_prerelease(
            "1.9.6", fetcher=lambda repo, token: releases,
            installed_version="1.9.6")
        self.assertTrue(result["ok"])
        self.assertEqual(result["patch"]["tag"], "v1.9.6-dev.2")
        self.assertGreater(update_checker.patch_key("1.9.6-dev.3"),
                           update_checker.patch_key("1.9.6"))
        self.assertEqual(result["patch"]["asset"]["sha256"], "c" * 64)

    def test_tidak_ada_prerelease(self):
        result = update_checker.latest_prerelease(
            "1.9.6", fetcher=lambda repo, token: [
                release("v1.9.7", False, "b" * 64)])
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_key"], "no_prerelease")

    def test_patch_sudah_terbaru_tidak_dipasang_ulang(self):
        releases = [release("v1.9.6-dev.3", True, "a" * 64),
                    release("v1.9.6-dev.2", True, "b" * 64,
                            "2026-12-14T00:00:00Z")]
        result = update_checker.latest_prerelease(
            "1.9.6", fetcher=lambda repo, token: releases,
            installed_version="1.9.6-dev.3")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_key"], "patch_current")
        self.assertIn("terbaru", result["message"])

    def test_checksum_asset_fallback(self):
        item = release("v1.9.6-dev.1", True, "")
        item["assets"][0]["digest"] = ""
        item["assets"].append({
            "name": "Avelo-v1.9.6.zip.sha256",
            "browser_download_url": "https://x/z.sha256", "url": ""})
        result = update_checker.latest_prerelease(
            "1.9.6", fetcher=lambda repo, token: [item],
            checksum_fetcher=lambda asset: "e" * 64)
        self.assertTrue(result["ok"])
        self.assertEqual(result["patch"]["asset"]["sha256"], "e" * 64)

    def test_hash_salah_ditolak_instalasi_utuh(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            zip_path = tmp / "patch.zip"
            make_zip(zip_path, {"Start.bat": "x", "app/agent.py": "x"})
            current = tmp / "Avelo-lama"
            (current / "app").mkdir(parents=True)
            (current / "app" / "config.json").write_text("{}")
            with self.assertRaises(update_checker.UpdateError):
                update_checker.install_update(
                    zip_path, current, "1.9.6-dev.1", approved=True,
                    expected_sha256="0" * 64)
            self.assertTrue((current / "app" / "config.json").exists())
            self.assertFalse((tmp / "Avelo-v1.9.6-dev.1").exists())

    def test_pasang_mempertahankan_data_pemilik(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            current = tmp / "Avelo-lama"
            app = current / "app"
            app.mkdir(parents=True)
            kept = {"config.json": '{"dev_mode": true}',
                    "license.json": "lisensi", "clients.json": "pairing",
                    "pairing.json": "kode", "token.txt": "master",
                    "audit.jsonl": "audit",
                    "license-salt.txt": "salt"}
            for name, data in kept.items():
                (app / name).write_text(data)
            zip_path = tmp / "patch.zip"
            digest = make_zip(zip_path, {
                "Start.bat": "baru", "app/agent.py": "baru",
                "app/config.json": '{"dev_mode": false}'})
            result = update_checker.install_update(
                zip_path, current, "1.9.6-dev.1", approved=True,
                expected_sha256=digest)
            new_app = Path(result["installed_to"]) / "app"
            for name, data in kept.items():
                self.assertEqual((new_app / name).read_text(), data, name)
            self.assertTrue(current.exists())

    def test_konfirmasi_pemilik_wajib(self):
        patch = {"tag": "v1.9.6-dev.1", "version": "1.9.6-dev.1",
                 "summary_lines": [],
                 "asset": {"size": 1, "sha256": "a" * 64}}
        calls = []
        answers = iter(["n"])
        with mock.patch("sys.stdout", io.StringIO()):
            code = menu.do_dev_patch(
                checker=lambda v, lang="id": {"ok": True,
                                              "patch": patch},
                downloader=lambda *a, **k: calls.append("dl"),
                installer=lambda *a, **k: calls.append("in"),
                input_fn=lambda prompt="": next(answers))
        self.assertEqual(code, 0)
        self.assertEqual(calls, [])
        answers = iter(["y", "n"])
        with mock.patch("sys.stdout", io.StringIO()):
            code = menu.do_dev_patch(
                checker=lambda v, lang="id": {"ok": True,
                                              "patch": patch},
                downloader=lambda *a, **k: {"path": "/tmp/x.zip"},
                installer=lambda *a, **k: calls.append("in"),
                input_fn=lambda prompt="": next(answers))
        self.assertEqual(code, 0)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
