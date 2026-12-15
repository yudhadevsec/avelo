"""Update in-place satu folder 1.9.6."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import update_checker


def make_zip(path, files):
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_install(tmp):
    root = tmp / "1.9.6"
    app = root / "app"
    app.mkdir(parents=True)
    (root / "Start.bat").write_text("lama")
    (root / "menu.ps1").write_text("lama")
    (app / "agent.py").write_text('VERSION = "lama"\n')
    (app / "menu.py").write_text("lama")
    kept = {"config.json": '{"dev_mode": true, "cdp_opt_in": true}',
            "license.json": "lisensi", "license-salt.txt": "salt",
            "clients.json": "pairing-permanent",
            "token.txt": "master", "audit.jsonl": "audit"}
    for name, data in kept.items():
        (app / name).write_text(data)
    playbook = app / "custom-playbooks" / "punyaku.json"
    playbook.parent.mkdir()
    playbook.write_text("punyaku")
    return root, app, kept


def patch_zip(tmp):
    zip_path = tmp / "patch.zip"
    digest = make_zip(zip_path, {
        "Start.bat": "baru", "menu.ps1": "baru",
        "app/agent.py": 'VERSION = "baru"\n',
        "app/menu.py": "baru", "app/baru.py": "baru",
        "app/config.json": '{"dev_mode": false}',
        "app/token.txt": "dari-zip-tidak-boleh-menang"})
    return zip_path, digest


class InplaceTest(unittest.TestCase):
    def test_satu_folder_tidak_ada_folder_versi_baru(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root, app, kept = make_install(tmp)
            zip_path, digest = patch_zip(tmp)
            result = update_checker.install_update(
                zip_path, app, "1.9.6-dev.3", approved=True,
                expected_sha256=digest)
            self.assertEqual(result["installed_to"], str(root))
            self.assertTrue(result["pending_restart"])
            # Belum diterapkan, file jalan tidak disentuh.
            self.assertIn("lama", (app / "agent.py").read_text())
            self.assertFalse((root / "Avelo-v1.9.6-dev.3").exists())
            self.assertFalse((tmp / "Avelo-v1.9.6-dev.3").exists())
            applied = update_checker.apply_pending_update(app)
            self.assertTrue(applied["applied"], applied)
            self.assertIn("baru", (app / "agent.py").read_text())
            self.assertEqual((root / "Start.bat").read_text(), "baru")
            self.assertTrue((app / "baru.py").exists())
            for name, data in kept.items():
                self.assertEqual((app / name).read_text(), data, name)
            self.assertEqual(
                (app / "custom-playbooks" / "punyaku.json")
                .read_text(), "punyaku")
            self.assertTrue(
                (root / ".avelo-update" / "backup.zip").exists())
            self.assertFalse(
                (root / ".avelo-update" / "staging").exists())
            self.assertFalse(
                (root / ".avelo-update" / "pending.json").exists())
            self.assertFalse((root / "Avelo-v1.9.6-dev.3").exists())

    def test_agent_jalan_ditunda_lalu_terapkan_sesudah_berhenti(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root, app, _kept = make_install(tmp)
            zip_path, digest = patch_zip(tmp)
            update_checker.install_update(
                zip_path, app, "1.9.6-dev.3", approved=True,
                expected_sha256=digest)
            sleeper = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(30)"])
            try:
                (app / "agent.pid").write_text(str(sleeper.pid))
                deferred = update_checker.apply_pending_update(app)
                self.assertTrue(deferred["deferred"])
                self.assertIn("lama", (app / "agent.py").read_text())
                self.assertTrue(
                    (root / ".avelo-update" / "pending.json").exists())
            finally:
                sleeper.terminate()
                sleeper.wait(timeout=10)
            applied = update_checker.apply_pending_update(app)
            self.assertTrue(applied["applied"], applied)
            self.assertIn("baru", (app / "agent.py").read_text())

    def test_file_terkunci_digeser_avelo_old(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root, app, _kept = make_install(tmp)
            zip_path, digest = patch_zip(tmp)
            update_checker.install_update(
                zip_path, app, "1.9.6-dev.3", approved=True,
                expected_sha256=digest)
            real_copy = update_checker.shutil.copy2
            state = {"locked": True}

            def flaky_copy(source, destination):
                if state["locked"] and \
                        str(destination).endswith("agent.py"):
                    state["locked"] = False
                    raise PermissionError("terkunci")
                return real_copy(source, destination)

            with mock.patch.object(update_checker.shutil, "copy2",
                                   flaky_copy):
                applied = update_checker.apply_pending_update(app)
            self.assertTrue(applied["applied"], applied)
            self.assertIn("baru", (app / "agent.py").read_text())
            self.assertIn(
                "lama",
                (app / "agent.py.avelo-old").read_text())

    def test_gagal_di_tengah_rollback_utuh(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root, app, kept = make_install(tmp)
            zip_path, digest = patch_zip(tmp)
            update_checker.install_update(
                zip_path, app, "1.9.6-dev.3", approved=True,
                expected_sha256=digest)
            real_replace = update_checker._replace_file
            calls = {"count": 0}

            def failing_replace(source, destination):
                calls["count"] += 1
                if calls["count"] == 3:
                    raise OSError("disk penuh simulasi")
                return real_replace(source, destination)

            with mock.patch.object(update_checker, "_replace_file",
                                   failing_replace):
                result = update_checker.apply_pending_update(app)
            self.assertFalse(result["applied"])
            self.assertTrue(result["rolled_back"])
            self.assertIn("lama", (app / "agent.py").read_text())
            self.assertEqual((root / "Start.bat").read_text(), "lama")
            for name, data in kept.items():
                self.assertEqual((app / name).read_text(), data, name)
            self.assertFalse(
                (root / ".avelo-update" / "staging").exists())
            self.assertFalse(
                (root / ".avelo-update" / "pending.json").exists())

    def test_rollback_manual_dari_cadangan(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root, app, kept = make_install(tmp)
            zip_path, digest = patch_zip(tmp)
            update_checker.install_update(
                zip_path, app, "1.9.6-dev.3", approved=True,
                expected_sha256=digest)
            self.assertTrue(
                update_checker.apply_pending_update(app)["applied"])
            result = update_checker.rollback_update(app)
            self.assertTrue(result["ok"], result)
            self.assertIn("lama", (app / "agent.py").read_text())
            for name, data in kept.items():
                self.assertEqual((app / name).read_text(), data, name)

    def test_hash_salah_tidak_mengubah_instalasi(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root, app, _kept = make_install(tmp)
            zip_path, _digest = patch_zip(tmp)
            with self.assertRaises(update_checker.UpdateError):
                update_checker.install_update(
                    zip_path, app, "1.9.6-dev.3", approved=True,
                    expected_sha256="0" * 64)
            self.assertIn("lama", (app / "agent.py").read_text())
            self.assertFalse(
                (root / ".avelo-update" / "pending.json").exists())


if __name__ == "__main__":
    unittest.main()
