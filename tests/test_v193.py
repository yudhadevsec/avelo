import hashlib
import io
import json
import sys
import urllib.error
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import agent
import agentctl
import dashboard
import i18n
import menu
import navigation
import ocr_windows
import playbooks
import update_checker
import verify


def test_version_193():
    assert agent.VERSION == "1.9.6"
    assert agentctl.VERSION == "1.9.6"


# --- Update checker ---

def fake_release(version="1.9.4", digest="a" * 64):
    return {
        "tag_name": "v" + version,
        "html_url": "https://example.invalid/release",
        "published_at": "2026-12-13T00:00:00Z",
        "body": (
            "# Avelo v1.9.4\n\n"
            "## What's new\n"
            "- **Update summary** in the notification.\n"
            "- Playbook cache is faster.\n"
            "- Download Avelo-v1.9.4.zip from the release page.\n"
            "- SHA256: " + "a" * 64 + "\n"
            "- [Full notes](https://example.invalid/notes)\n"),
        "assets": [{
            "name": "Avelo-v%s.zip" % version,
            "browser_download_url": "https://example.invalid/a.zip",
            "url": "https://api.example.invalid/assets/1",
            "size": 123,
            "digest": "sha256:" + digest,
        }],
    }


def test_update_check_daily_cache(tmp_path):
    cache = tmp_path / "update-cache.json"
    calls = []

    def fetcher(repo, token):
        calls.append(repo)
        return fake_release()

    first = update_checker.check_for_update(
        "1.9.3", cache_file=cache, fetcher=fetcher, now=1000)
    assert first["update_available"] is True
    assert first["latest_version"] == "1.9.4"
    assert first["asset"]["sha256"] == "a" * 64
    assert first["from_cache"] is False
    second = update_checker.check_for_update(
        "1.9.3", cache_file=cache, fetcher=fetcher, now=1100)
    assert second["from_cache"] is True
    assert len(calls) == 1
    third = update_checker.check_for_update(
        "1.9.3", cache_file=cache, fetcher=fetcher,
        now=1000 + 5 * 60 + 1)
    assert third["from_cache"] is False
    assert len(calls) == 2
    assert "token" not in cache.read_text().lower().replace(
        "has_token", "")


def test_update_skip_version(tmp_path):
    cache = tmp_path / "update-cache.json"
    update_checker.skip_version("1.9.4", cache_file=cache)
    result = update_checker.check_for_update(
        "1.9.3", cache_file=cache,
        fetcher=lambda repo, token: fake_release(), now=1000)
    assert result["status"] == "skipped"
    assert result["update_available"] is False


def test_update_summary_and_version_age_en_id(tmp_path):
    cache = tmp_path / "update-cache.json"
    result = update_checker.check_for_update(
        "1.9.3", lang="en", cache_file=cache,
        fetcher=lambda repo, token: fake_release(),
        current_fetcher=lambda repo, token, version: {
            "published_at": "2025-10-13T00:00:00Z"},
        now=1798761600)
    assert result["current_version"] == "1.9.3"
    assert result["latest_version"] == "1.9.4"
    assert result["summary_lines"] == [
        "Update summary in the notification.",
        "Playbook cache is faster.",
    ]
    assert result["behind_days"] == 426
    assert result["far_behind"] is True
    assert "Current version: 1.9.3" in result["notification"]
    assert "Latest version: 1.9.4" in result["notification"]
    assert "Your version is 1 year 2 months 1 day behind." \
        in result["notification"]
    assert "What's new:" in result["notification"]
    assert "- Playbook cache is faster." in result["notification"]
    indonesia = update_checker.format_update_notification(result, "id")
    assert "Versi terpasang: 1.9.3" in indonesia
    assert "Versi terbaru: 1.9.4" in indonesia
    assert "Versi kamu tertinggal 1 tahun 2 bulan 1 hari." in indonesia
    assert "Yang baru:" in indonesia
    cached = update_checker.check_for_update(
        "1.9.3", lang="id", cache_file=cache,
        fetcher=lambda repo, token: (_ for _ in ()).throw(
            AssertionError("cache must be used")),
        now=1798761600 + 60)
    assert cached["from_cache"] is True
    assert cached["summary_lines"] == result["summary_lines"]
    assert "Versi kamu tertinggal" in cached["notification"]


def test_update_age_format_days_months_years():
    assert update_checker.format_age(1, "en") == "1 day"
    assert update_checker.format_age(12, "id") == "12 hari"
    assert update_checker.format_age(65, "en") == "2 months 5 days"
    assert update_checker.format_age(400, "id") == "1 tahun 1 bulan 5 hari"
    assert update_checker.summarize_release_notes(
        "Short release summary for owners.\n\n"
        "Second clear sentence for the menu.") == [
            "Short release summary for owners.",
            "Second clear sentence for the menu."]


def test_menu_update_notification_shows_summary_and_age(
        monkeypatch, capsys):
    result = update_checker.release_result(
        fake_release(), "1.9.3", lang="en",
        current_published_at="2026-09-13T00:00:00Z",
        now=1798761600)
    monkeypatch.setenv("AVELO_LANGUAGE", "en")
    monkeypatch.setattr(update_checker, "mark_later", lambda: None)
    assert menu.do_updates(
        checker=lambda *a, **k: result,
        input_fn=lambda prompt="": "2") == 0
    output = capsys.readouterr().out
    assert "Current version: 1.9.3" in output
    assert "Latest version: 1.9.4" in output
    assert "Your version is 3 months 1 day behind." in output
    assert "- Update summary in the notification." in output


def test_update_private_repo_without_token_fails_honestly(tmp_path, monkeypatch):
    monkeypatch.delenv("AVELO_GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("AVELO_UPDATE_CONFIG", str(tmp_path / "none.json"))

    def fetcher(repo, token):
        assert token == ""
        raise urllib.error.HTTPError(
            "https://api.github.com", 404, "Not Found", None, None)

    result = update_checker.check_for_update(
        "1.9.3", lang="en", cache_file=tmp_path / "c.json",
        fetcher=fetcher, now=1000)
    assert result["ok"] is False
    assert result["error_key"] == "private_no_token"
    assert "private" in result["message"]
    assert "AVELO_GITHUB_TOKEN" in result["message"]


def test_update_download_verifies_sha256(tmp_path):
    payload = b"fake zip bytes"
    digest = hashlib.sha256(payload).hexdigest()
    asset = {"name": "Avelo-v1.9.4.zip", "url": "https://x.invalid/a",
             "api_url": "", "sha256": digest}

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    result = update_checker.download_asset(
        asset, tmp_path / "dl",
        opener=lambda req: Response(payload))
    assert Path(result["path"]).read_bytes() == payload
    bad = dict(asset, sha256="b" * 64)
    with pytest.raises(update_checker.UpdateError):
        update_checker.download_asset(
            bad, tmp_path / "dl2",
            opener=lambda req: Response(payload))
    assert not list((tmp_path / "dl2").glob("*.part"))
    with pytest.raises(update_checker.UpdateError):
        update_checker.download_asset(
            dict(asset, sha256=""), tmp_path / "dl3",
            opener=lambda req: Response(payload))


def make_update_zip(path, extra=None):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("agent.py", 'VERSION = "1.9.4"\n')
        archive.writestr("Start.bat", "@echo off\n")
        archive.writestr("menu.py", "# menu\n")
        archive.writestr("token.txt", "from-zip-must-not-win")
        for name, content in (extra or {}).items():
            archive.writestr(name, content)


def test_update_install_needs_approval_and_keeps_rollback(tmp_path):
    current = tmp_path / "Avelo-v1.9.3"
    current.mkdir()
    (current / "agent.py").write_text('VERSION = "1.9.3"\n')
    (current / "token.txt").write_text("owner-local-token")
    (current / "config.json").write_text("{}")
    zip_path = tmp_path / "Avelo-v1.9.4.zip"
    make_update_zip(zip_path)
    with pytest.raises(update_checker.UpdateError):
        update_checker.install_update(
            zip_path, current, "1.9.4", approved=False)
    result = update_checker.install_update(
        zip_path, current, "1.9.4", approved=True)
    installed = Path(result["installed_to"])
    # In-place: folder yang sama, tanpa folder versi baru.
    assert installed == current.resolve()
    assert result["pending_restart"] is True
    assert not (tmp_path / "Avelo-v1.9.4").exists()
    # Belum diterapkan sebelum restart menu.
    assert (current / "agent.py").read_text() == 'VERSION = "1.9.3"\n'
    applied = update_checker.apply_pending_update(current)
    assert applied["applied"] is True
    assert (installed / "agent.py").read_text() == 'VERSION = "1.9.4"\n'
    # Local owner files kept, zip token never wins.
    assert (installed / "token.txt").read_text() == "owner-local-token"
    assert (installed / "config.json").exists()
    # Rollback satu zip cadangan, bukan folder kedua.
    assert Path(result["rollback_backup"]).exists()


def test_update_install_refuses_traversal(tmp_path):
    current = tmp_path / "old"
    current.mkdir()
    zip_path = tmp_path / "bad.zip"
    make_update_zip(zip_path, {"../evil.txt": "x"})
    with pytest.raises(ValueError):
        update_checker.install_update(
            zip_path, current, "1.9.4", approved=True)
    assert not (tmp_path / "evil.txt").exists()


def test_menu_update_prompt_choices(monkeypatch):
    result = {"ok": True, "update_available": True,
              "latest_version": "1.9.4", "asset": {"sha256": "a" * 64},
              "from_cache": False}
    skipped = []
    monkeypatch.setattr(update_checker, "skip_version",
                        lambda version: skipped.append(version))
    answers = iter(["3"])
    assert menu.do_updates(
        checker=lambda *a, **k: result,
        input_fn=lambda prompt="": next(answers)) == 0
    assert skipped == ["1.9.4"]
    later = []
    monkeypatch.setattr(update_checker, "mark_later",
                        lambda: later.append(True))
    answers = iter(["2"])
    assert menu.do_updates(
        checker=lambda *a, **k: result,
        input_fn=lambda prompt="": next(answers)) == 0
    assert later == [True]
    answers = iter(["1", "y", "y"])
    installed = []
    assert menu.do_updates(
        checker=lambda *a, **k: result,
        downloader=lambda asset, dest, lang="id": {"path": "/tmp/x.zip"},
        installer=lambda *a, **k: installed.append(k) or
        {"installed_to": "/tmp/Avelo-v1.9.5"},
        input_fn=lambda prompt="": next(answers)) == 0
    assert installed[0]["approved"] is True


def test_release_workflow_exists():
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert '"v[0-9]+.[0-9]+.[0-9]+"' in workflow
    assert "pytest" in workflow
    assert "build_playbook_catalog.py --check" in workflow
    assert "build_release.py" in workflow
    assert "SHA256" in workflow
    assert "action-gh-release" in workflow


# --- Playbooks on demand ---

def repo_fetcher(path):
    return (ROOT / path).read_bytes()


def bundled_catalog():
    return json.loads((ROOT / "Playbook" / "catalog.json").read_text())


def test_playbook_catalog_matches_folders():
    catalog = bundled_catalog()
    assert playbooks.validate_catalog(catalog) == []
    folders = [entry["folder"] for entry in catalog["playbooks"]]
    assert folders == ["01-VMware", "02-Windows-Settings",
                       "03-File-Explorer", "04-Control-Panel",
                       "05-Chrome", "06-Firefox", "07-Edge",
                       "08-Installer", "09-Cybersecurity",
                       "10-DevOps", "11-Office"]
    for entry in catalog["playbooks"]:
        raw = (ROOT / entry["path"]).read_bytes()
        assert len(raw) == entry["size"]
        assert hashlib.sha256(raw).hexdigest() == entry["sha256"]
        assert entry["version"] and entry["app"] and entry["keywords"]
        readme = ROOT / "Playbook" / entry["folder"] / "README.md"
        assert readme.exists()
        book = json.loads(raw)
        assert playbooks.validate_playbook(book) == []
        assert book["workflows"] and book["success_evidence"]


def test_playbook_catalog_check_survives_windows_crlf(tmp_path):
    # Checkout Windows dapat mengubah LF menjadi CRLF. Hash dan
    # ukuran katalog harus tetap cocok dengan bentuk LF di repo.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "build_playbook_catalog",
        ROOT / "scripts" / "build_playbook_catalog.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = ROOT / "Playbook" / "01-VMware" / "playbook.json"
    folder = tmp_path / "01-VMware"
    folder.mkdir()
    (folder / "playbook.json").write_bytes(
        source.read_bytes().replace(b"\n", b"\r\n"))
    built = module.build_catalog(tmp_path)
    expected = bundled_catalog()["playbooks"][0]
    assert built["playbooks"][0]["sha256"] == expected["sha256"]
    assert built["playbooks"][0]["size"] == expected["size"]
    attributes = (ROOT / ".gitattributes").read_text()
    assert "Playbook/**/*.json text eol=lf" in attributes


def test_playbook_select_from_task():
    catalog = bundled_catalog()
    cases = {
        "nyalakan vm dc di vmware": "vmware",
        "start the domain controller virtual machine": "vmware",
        "ubah pengaturan wifi di settings": "settings",
        "cari file dokumen di folder download": "explorer",
        "buka control panel programs and features": "control-panel",
        "cari di google pakai chrome": "chrome",
        "buka firefox lalu klik tab video": "firefox",
        "buka microsoft edge": "edge",
        "install aplikasi dari setup": "installer",
    }
    for task, expected in cases.items():
        selected = playbooks.select_playbook(task, catalog=catalog)
        assert selected is not None, task
        assert selected["id"] == expected, task
    assert playbooks.select_playbook(
        "masak nasi goreng", catalog=catalog) is None


def test_playbook_ensure_downloads_only_needed_and_caches(tmp_path):
    fetched = []

    def fetcher(path):
        fetched.append(path)
        return repo_fetcher(path)

    result = playbooks.ensure_playbook(
        "nyalakan vm dc", cache_dir=tmp_path, fetcher=fetcher)
    assert result["source"] == "download"
    assert result["playbook"]["id"] == "vmware"
    assert fetched == ["Playbook/catalog.json",
                       "Playbook/01-VMware/playbook.json"]
    # Second time: cache, no network at all.
    def offline(path):
        raise OSError("offline")

    again = playbooks.ensure_playbook(
        "vmware", cache_dir=tmp_path, fetcher=offline)
    assert again["source"] == "cache"
    assert again["playbook"]["name"] == "VMware Workstation"
    listed = playbooks.list_playbooks(
        catalog=bundled_catalog(), cache_dir=tmp_path)
    cached = {item["id"]: item["cached"] for item in listed}
    assert cached["vmware"] is True
    assert cached["chrome"] is False


def test_playbook_offline_without_cache_fails_honestly(tmp_path):
    def offline(path):
        raise OSError("offline")

    with pytest.raises(playbooks.PlaybookOffline) as excinfo:
        playbooks.ensure_playbook(
            "vmware", catalog=bundled_catalog(),
            cache_dir=tmp_path, fetcher=offline)
    assert "cache" in str(excinfo.value)
    assert not list(tmp_path.glob("vmware*.json"))


def test_playbook_hash_mismatch_refused(tmp_path):
    def tampered(path):
        raw = repo_fetcher(path)
        if path.endswith("playbook.json"):
            return raw.replace(b"VMware", b"Tamper")
        return raw

    with pytest.raises(playbooks.PlaybookHashMismatch):
        playbooks.ensure_playbook(
            "vmware", catalog=bundled_catalog(),
            cache_dir=tmp_path, fetcher=tampered)
    assert not list(tmp_path.glob("vmware*.json"))


def test_playbook_catalog_daily_cache_and_bundled_fallback(tmp_path):
    calls = []

    def fetcher(path):
        calls.append(path)
        return repo_fetcher(path)

    first = playbooks.load_catalog(
        cache_dir=tmp_path, fetcher=fetcher, now=1000)
    assert first["source"] == "download"
    second = playbooks.load_catalog(
        cache_dir=tmp_path, fetcher=fetcher, now=2000)
    assert second["source"] == "cache"
    assert len(calls) == 1

    def offline(path):
        raise OSError("offline")

    bundled = playbooks.load_catalog(
        cache_dir=tmp_path / "empty", fetcher=offline, now=1000)
    assert bundled["source"] == "bundled"
    assert len(bundled["playbooks"]) == 11


def test_playbook_candidate_needs_verified_and_owner(tmp_path):
    store = playbooks.PlaybookStore(
        candidates_path=tmp_path / "candidates.json",
        learned_path=tmp_path / "learned.json")
    book = json.loads(repo_fetcher("Playbook/01-VMware/playbook.json"))
    with pytest.raises(ValueError):
        store.propose(book, "evidence", verified=False)
    candidate = store.propose(
        book, "vmrun list shows the VM", verified=True, source="test")
    assert store.list_candidates(status="pending")
    with pytest.raises(PermissionError):
        store.approve(candidate["id"], owner_approved=False)
    approved = store.approve(candidate["id"], owner_approved=True)
    assert approved["status"] == "approved"
    learned = playbooks.load_learned_playbooks(tmp_path / "learned.json")
    assert learned[0]["id"] == "vmware"


def test_package_excludes_playbook_content_and_secrets():
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_release
    names = {path.relative_to(ROOT).as_posix()
             for path in build_release.collect_files(ROOT)}
    assert "Playbook/catalog.json" in names
    assert "Playbook/README.md" in names
    assert not any(name.startswith("Playbook/0") for name in names)
    for forbidden in ("token.txt", "config.json", "state.json",
                      "agent.log", "update-cache.json",
                      "navigation-map.json"):
        assert forbidden not in names
    assert not any(name.startswith("playbooks-cache/") for name in names)
    assert not any(name.startswith("dist/") for name in names)


# --- Navigation ---

def test_navigation_fastest_path_and_ocr_fallback(tmp_path):
    nav = navigation.NavigationMap(tmp_path / "nav.json")
    slow = [{"action": "click", "element": "Menu", "detection": "ocr"},
            {"action": "click", "element": "Power On",
             "detection": "ocr"}]
    fast = [{"action": "click", "element": "Power On",
             "detection": "ui_tree"}]
    nav.record_success("VMware", "Power On", slow, duration_ms=3000)
    nav.record_success("VMware", "Power On", fast, duration_ms=900)
    plan = nav.plan("VMware", "Power On")
    assert plan["source"] == "remembered"
    assert plan["steps"] == fast
    assert plan["fallback"]["detection"] == "ocr"
    nav.record_failure("VMware", "Power On", fast)
    nav.record_failure("VMware", "Power On", fast)
    nav.record_failure("VMware", "Power On", fast)
    plan = nav.plan("VMware", "Power On")
    assert plan["steps"] == slow
    empty = nav.plan("Chrome", "Open Settings")
    assert empty["source"] == "fallback"
    assert empty["fallback"]["detection"] == "ocr"


# --- Visual verification ---

def test_verify_change_and_honest_failure():
    ok = verify.verify_change(b"before", b"after",
                              target_text="Powered On",
                              ocr_text="VM Powered On now")
    assert ok["passed"] is True
    assert ok["changed"] is True and ok["text_found"] is True
    same = verify.verify_change(b"same", b"same")
    assert same["passed"] is False
    assert same["problems"]
    missing = verify.verify_change(b"a", b"b", target_text="Done",
                                   ocr_text="still working")
    assert missing["passed"] is False
    assert missing["text_found"] is False


def test_verify_retry_at_most_two():
    frames = iter([b"f0", b"f0", b"f0", b"f1", b"f2"])
    actions = []
    result = verify.run_with_verification(
        action=lambda: actions.append(1),
        capture=lambda: next(frames),
        target_text="Done",
        ocr=lambda frame: "Done" if frame == b"f1" else "wait",
        max_retries=99)
    assert result["max_retries"] == 2
    assert result["passed"] is True
    assert result["attempt_count"] == 3
    frames = iter([b"f0", b"f0", b"f0", b"f0"])
    failed = verify.run_with_verification(
        action=lambda: None, capture=lambda: next(frames))
    assert failed["passed"] is False
    assert failed["attempt_count"] == 3
    assert failed["problems"]


# --- OCR short words ---

def parsed_lines(lines):
    return ocr_windows.parse_ocr_result({"lines": [
        {"text": text, "words": [
            {"text": word, "x": x, "y": y, "width": width, "height": 20}
            for word, x, width in words]}
        for text, y, words in lines]})


def test_ocr_view_dropdown_does_not_beat_standalone():
    parsed = parsed_lines([
        ("View v", 10, [("View", 20, 45), ("v", 71, 10)]),
        ("View", 100, [("View", 20, 45)]),
    ])
    candidates = ocr_windows.find_text(parsed, "View")
    chosen = ocr_windows.choose_candidate(candidates)
    assert chosen["rect"]["top"] == 100


def test_ocr_view_dropdown_alone_is_clickable():
    parsed = parsed_lines([
        ("View v", 10, [("View", 20, 45), ("v", 71, 10)]),
    ])
    chosen = ocr_windows.choose_candidate(
        ocr_windows.find_text(parsed, "View"))
    assert chosen["text"] == "View"


def test_ocr_view_inside_phrase_still_refused():
    parsed = parsed_lines([
        ("View details", 10, [("View", 20, 45), ("details", 71, 60)]),
    ])
    with pytest.raises(ocr_windows.AmbiguousText):
        ocr_windows.choose_candidate(
            ocr_windows.find_text(parsed, "View"))


def test_ocr_yes_short_word_fixes():
    assert ocr_windows._ocr_scale(600, 400, "Yes", False) == 4.0
    parsed = parsed_lines([
        ("Ycs No", 10, [("Ycs", 20, 35), ("No", 80, 30)]),
    ])
    candidates = ocr_windows.find_text(parsed, "Yes")
    assert candidates and candidates[0]["text"] == "Ycs"
    assert candidates[0]["score"] < 90
    exact = parsed_lines([
        ("Yes No", 10, [("Yes", 20, 35), ("No", 80, 30)]),
    ])
    chosen = ocr_windows.choose_candidate(
        ocr_windows.find_text(exact, "Yes"))
    assert chosen["text"] == "Yes" and chosen["score"] >= 90


def test_ocr_dialog_crop_attempt_for_short_word():
    from PIL import Image
    image = Image.new("RGB", (1920, 1080), "white")
    modes = []

    def recognizer(png, offset_x=0, offset_y=0, scale=1.0):
        modes.append((offset_x, offset_y, scale))
        return {"text": "", "lines": [], "words": [], "language": "en"}

    _parsed, info = ocr_windows.recognize_screen_image(
        image, query="Yes", recognizer=recognizer)
    assert "dialog" in [attempt["mode"] for attempt in info["attempts"]]


# --- Dashboard ---

def test_dashboard_render_escapes_and_hides_token():
    html = dashboard.render_dashboard({
        "status": "RUNNING", "version": "1.9.4",
        "session": {"agent": "<script>x</script>", "task": "lab"},
        "team": [{"name": "Connor", "role_label": "Control",
                  "disabled": False}],
        "approvals": [{"id": "a1", "task_goal": "lab",
                       "action": "run <b>cmd</b>",
                       "requested_by": "Connor",
                       "role_label": "Control",
                       "remaining_seconds": 60}],
        "tasks": {"active": 1},
    }, lang="en")
    assert "Avelo Dashboard" in html
    assert "1.9.4" in html and "Connor" in html
    assert "<script>x</script>" not in html
    assert 'type="password" name="token"' in html
    assert dashboard.is_loopback("127.0.0.1") is True
    assert dashboard.is_loopback("100.64.0.5") is False


def test_dashboard_api_loopback_and_decide(monkeypatch):
    import license_client
    monkeypatch.setattr(license_client, "status", lambda **kw: {
        "tier": "pro", "features": list(
            license_client.TIER_FEATURES["pro"]), "reason": ""})
    from fastapi.testclient import TestClient
    client = TestClient(agent.app)
    page = client.get("/dashboard?lang=en")
    assert page.status_code == 200
    assert "Avelo Dashboard" in page.text
    assert page.headers["cache-control"] == "no-store"
    task = agent.TASK_STORE.create_task("dashboard test", agent="Tester")
    approval = agent.TASK_STORE.request_approval(
        task["id"], {"type": "shell", "command": "echo hi"},
        "Tester", role="operator")
    # Approval may auto allow in free mode. Force pending shape only
    # when the store created one.
    if approval.get("approval_required") or approval.get("id"):
        approval_id = approval.get("id") or approval.get("approval_id")
        if approval_id:
            bad = client.post(
                "/dashboard/approvals/%s/decide" % approval_id,
                data={"token": "wrong", "decision": "deny"})
            assert bad.status_code == 403
            good = client.post(
                "/dashboard/approvals/%s/decide" % approval_id,
                data={"token": agent.AGENT_TOKEN, "decision": "deny",
                      "lang": "en"})
            assert good.status_code == 200
            assert "Decision saved" in good.text


def test_playbook_api_catalog_select_ensure(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    catalog = bundled_catalog()
    monkeypatch.setattr(
        playbooks, "load_catalog",
        lambda **kwargs: {**catalog, "source": "bundled"})
    monkeypatch.setattr(playbooks, "CACHE_DIR", tmp_path)
    client = TestClient(agent.app)
    headers = {"Authorization": "Bearer " + agent.AGENT_TOKEN}
    listed = client.get("/playbooks", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["count"] == 11
    selected = client.get(
        "/playbooks/select",
        params={"task": "nyalakan vm dc"}, headers=headers)
    assert selected.json()["selected"]["id"] == "vmware"
    # Ensure with a repo fetcher through monkeypatched fetch.
    monkeypatch.setattr(playbooks, "_fetch_bytes",
                        lambda path, fetcher=None, timeout=20:
                        repo_fetcher(path))
    ensured = client.post(
        "/playbooks/ensure", json={"task": "nyalakan vm dc"},
        headers=headers)
    assert ensured.status_code == 200
    assert ensured.json()["playbook"]["id"] == "vmware"
    assert ensured.json()["source"] in ("download", "cache")


def test_navigation_and_verify_api(monkeypatch):
    from fastapi.testclient import TestClient
    client = TestClient(agent.app)
    headers = {"Authorization": "Bearer " + agent.AGENT_TOKEN}
    recorded = client.post("/navigation/record", json={
        "app": "VMware", "goal": "Power On test",
        "path": [{"action": "click", "element": "Power On",
                  "detection": "ui_tree"}],
        "duration_ms": 500, "success": True}, headers=headers)
    assert recorded.status_code == 200
    plan = client.get("/navigation/plan", params={
        "app": "VMware", "goal": "Power On test"}, headers=headers)
    assert plan.json()["source"] == "remembered"
    assert plan.json()["fallback"]["detection"] == "ocr"


def test_i18n_new_strings_both_languages():
    assert set(i18n.STRINGS["en"]) == set(i18n.STRINGS["id"])
    for key in ("updates", "playbooks", "dashboard",
                "update_download", "update_later", "update_skip"):
        assert i18n.t(key, "en") != i18n.t(key, "id") or key == "playbooks"
    assert i18n.t("update_later", "id") == "Nanti"
    assert i18n.t("update_skip", "en") == "Skip this version"
    advanced_en = [label for label, _ in menu.menu_items("advanced")]
    assert "Easy Mode" in advanced_en and advanced_en[-1] in ("Exit", "Keluar")
    assert advanced_en[-2] == "Help"
    assert advanced_en[-1] in ("Exit", "Keluar")


# --- Tukar versi dan navigasi hierarki ---

def fake_versions(current="1.9.4"):
    releases = [fake_release("1.9.5"), fake_release("1.9.4"),
                fake_release("1.9.3"), dict(fake_release("1.9.6"),
                                             draft=True)]
    return update_checker.list_versions(
        current, lang="id",
        fetcher=lambda repo, token: releases)


def test_list_versions_older_newer_current_and_draft():
    result = fake_versions()
    assert result["ok"] is True
    versions = result["versions"]
    assert [v["version"] for v in versions] == ["1.9.5", "1.9.4", "1.9.3"]
    assert versions[0]["relation"] == "newer"
    assert versions[0]["is_latest"] is True
    assert versions[1]["is_current"] is True
    assert versions[2]["relation"] == "older"
    assert versions[2]["downgrade"] is True
    assert versions[2]["asset"]["sha256"] == "a" * 64
    assert update_checker.version_relation("1.9.4", "1.9.3") == "newer"


def test_version_switch_downgrade_yn_cancel_keeps_list(
        monkeypatch, capsys):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    downloads = []
    # Pilih 1.9.3, jawab N di konfirmasi download, lalu Kembali.
    answers = iter(["3", "n", "0"])
    assert menu.do_version_switch(
        lister=lambda current, lang="id": fake_versions(),
        downloader=lambda *a, **k: downloads.append(a),
        input_fn=lambda prompt="": next(answers)) == 0
    assert downloads == []
    output = capsys.readouterr().out
    assert "Tukar Versi Avelo" in output
    assert "Peringatan: ini downgrade" in output
    assert "Batal." in output
    # Daftar versi tampil lagi setelah batal, konteks tidak hilang.
    assert output.count("1. Avelo 1.9.5") == 2
    assert "Menu Utama > Tukar Versi Avelo" in output


def test_version_switch_yn_download_install_and_rollback_note(
        monkeypatch, capsys):
    monkeypatch.setenv("AVELO_LANGUAGE", "en")
    # Simulasikan laptop v1.9.4 yang update ke v1.9.5.
    monkeypatch.setattr(menu.agentctl, "VERSION", "1.9.4")
    installed = []
    prompts = []
    answers = iter(["1", "y", "y", "0"])

    def ask(prompt=""):
        prompts.append(prompt)
        return next(answers)

    assert menu.do_version_switch(
        lister=lambda current, lang="en": fake_versions(),
        downloader=lambda asset, dest, lang="en": {"path": "/tmp/x.zip"},
        installer=lambda *a, **k: installed.append((a, k)) or
        {"installed_to": "/tmp/Avelo-v1.9.5"},
        input_fn=ask) == 0
    assert installed[0][0][2] == "1.9.5"
    assert installed[0][1]["approved"] is True
    assert installed[0][1]["expected_sha256"] == "a" * 64
    assert any("[y/N]" in prompt for prompt in prompts)
    output = capsys.readouterr().out
    assert "Switch Avelo Version" in output
    assert "Done." in output


def test_version_switch_empty_answer_means_no(monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    answers = iter(["1", "", "0"])
    downloads = []
    assert menu.do_version_switch(
        lister=lambda current, lang="id": fake_versions(),
        downloader=lambda *a, **k: downloads.append(a),
        input_fn=lambda prompt="": next(answers)) == 0
    assert downloads == []
    assert menu.confirm_yes_no(input_fn=lambda prompt="": "") is False
    assert menu.confirm_yes_no(input_fn=lambda prompt="": "y") is True
    assert menu.confirm_yes_no(input_fn=lambda prompt="": "N") is False


def test_nav_stack_breadcrumb_and_pop_one_level():
    stack = menu.NavStack()
    stack.push("Playbook").push("Detail", {"playbook": "VMware"})
    assert stack.breadcrumb() == "Menu Utama > Playbook > Detail"
    assert stack.context["playbook"] == "VMware"
    stack.pop()
    assert stack.breadcrumb() == "Menu Utama > Playbook"
    stack.pop()
    stack.pop()
    assert stack.depth == 1


def test_playbook_menu_hierarchy_returns_to_list_not_main(
        monkeypatch, capsys):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    monkeypatch.setattr(playbooks, "list_playbooks", lambda **kwargs: [
        {"name": "VMware", "app": "VMware Workstation",
         "version": "1", "cached": True},
        {"name": "Chrome", "app": "Google Chrome",
         "version": "1", "cached": False}])
    # Detail, pilih VMware, Kembali ke detail, Kembali ke daftar,
    # Kembali ke menu utama.
    answers = iter(["1", "1", "0", "0"])
    assert menu.do_playbooks(
        input_fn=lambda prompt="": next(answers)) == 0
    output = capsys.readouterr().out
    assert "Menu Utama > Playbook" in output
    assert "Menu Utama > Playbook > Lihat detail playbook" in output
    assert "VMware Workstation" in output
    assert "Selesai." in output
    # Daftar playbook tampil lagi setelah kembali dari detail.
    assert output.count("Playbook aplikasi inti") == 2


def test_update_menu_switch_returns_to_update_menu(monkeypatch, capsys):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    result = {"ok": True, "update_available": False,
              "latest_version": "1.9.3", "from_cache": False}
    # Tukar versi, Kembali dari daftar, Kembali dari menu update.
    answers = iter(["1", "0", "0"])
    assert menu.do_updates(
        force=True, checker=lambda *a, **k: result,
        lister=lambda current, lang="id": fake_versions(),
        input_fn=lambda prompt="": next(answers)) == 0
    output = capsys.readouterr().out
    assert "Menu Utama > Cek Update" in output
    assert "Menu Utama > Cek Update > Tukar Versi Avelo" in output
    assert output.count("Avelo sudah versi terbaru.") == 2


def test_language_and_mode_submenus_keep_context(monkeypatch, capsys):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    saved = []
    monkeypatch.setattr(i18n, "set_language",
                        lambda code: saved.append(code) or code)
    answers = iter(["1", "0"])
    menu.do_language(input_fn=lambda prompt="": next(answers))
    assert saved == ["en"]
    output = capsys.readouterr().out
    assert output.count("Bahasa / Language") >= 2
    modes = []
    monkeypatch.setattr(menu, "set_menu_mode",
                        lambda mode: modes.append(mode) or mode)
    monkeypatch.setattr(menu, "menu_mode", lambda: "easy")
    answers = iter(["2", "0"])
    menu.do_mode(input_fn=lambda prompt="": next(answers))
    assert modes == ["advanced"]
    output = capsys.readouterr().out
    assert "Menu Utama > Mode" in output
    assert "Selesai." in output


# --- Custom playbook JSON/YAML ---

CUSTOM_YAML = """
apiVersion: avelo.dev/v1
kind: Playbook
metadata:
  id: my-notepad
  name: My Notepad
  version: 2.0.0
  app: Notepad
spec:
  keywords: [notepad saya, catatan khusus]
  detection_order: [ui_tree, ocr]
  tuning:
    preferred_detection: ocr
    retry: 3
    timeout_seconds: 45
  steps:
    - id: open
      action: Open Notepad
      element: Notepad window
      detection: ui_tree
      evidence: Window title contains Notepad
  success_evidence: [Editor screenshot]
  notes: |
    Ask before saving.
    Never overwrite.
"""


def test_custom_playbook_yaml_and_json_examples_valid():
    yaml_book = playbooks.load_playbook_file(
        ROOT / "custom-playbooks" / "example-notepad.yaml")
    assert yaml_book["id"] == "example-notepad"
    assert yaml_book["source"] == "custom"
    assert yaml_book["tuning"]["retry"] == 2
    json_book = playbooks.load_playbook_file(
        ROOT / "Playbook" / "examples" / "custom-playbook.json")
    assert json_book["id"] == "example-notepad-json"
    schema = json.loads(
        (ROOT / "Playbook" / "playbook.schema.json").read_text())
    assert schema["properties"]["apiVersion"]["const"] == \
        "avelo.dev/v1"
    parsed = playbooks.parse_playbook_text(CUSTOM_YAML, "yaml")
    book = playbooks.normalize_playbook(parsed)
    assert book["version"] == "2.0.0"
    assert "Ask before saving." in book["notes"]
    assert playbooks.validate_playbook_schema(parsed) == []


def test_custom_playbook_schema_refuses_secrets_and_bad_tuning():
    data = playbooks.parse_playbook_text(CUSTOM_YAML, "yaml")
    data["spec"]["tuning"]["retry"] = 99
    data["spec"]["password"] = "must-not-store"
    data["spec"]["steps"][0]["detection"] = "telepathy"
    problems = playbooks.validate_playbook_schema(data)
    assert any("retry" in problem for problem in problems)
    assert any("rahasia" in problem for problem in problems)
    assert any("telepathy" in problem for problem in problems)


def test_custom_playbook_import_validate_and_override(tmp_path):
    source = tmp_path / "mine.yaml"
    source.write_text(CUSTOM_YAML, encoding="utf-8")
    checked = playbooks.validate_playbook_file(source)
    assert checked["ok"] is True
    dest = tmp_path / "custom"
    result = playbooks.import_playbook(source, directory=dest)
    assert Path(result["path"]).name == "my-notepad.yaml"
    with pytest.raises(playbooks.PlaybookError):
        playbooks.import_playbook(source, directory=dest)
    again = playbooks.import_playbook(
        source, directory=dest, overwrite=True)
    assert again["version"] == "2.0.0"
    entries = playbooks.list_custom_playbooks(dest)
    assert entries[0]["valid"] is True
    assert entries[0]["source"] == "custom"
    # File rusak dilaporkan, tidak dipakai.
    (dest / "broken.yaml").write_text(
        "apiVersion: wrong\nkind: Playbook\n", encoding="utf-8")
    entries = playbooks.list_custom_playbooks(dest)
    broken = [e for e in entries if not e["valid"]]
    assert broken and broken[0]["problems"]


def test_custom_playbook_wins_over_core(tmp_path, monkeypatch):
    dest = tmp_path / "custom"
    dest.mkdir()
    custom = CUSTOM_YAML.replace("my-notepad", "vmware").replace(
        "notepad saya", "vmware").replace("My Notepad", "My VMware")
    (dest / "vmware.yaml").write_text(custom, encoding="utf-8")
    monkeypatch.setenv("AVELO_CUSTOM_PLAYBOOKS", str(dest))
    result = playbooks.ensure_playbook("buka vmware")
    assert result["source"] == "custom"
    assert result["playbook"]["name"] == "My VMware"
    selected = playbooks.select_playbook("buka vmware")
    assert selected["source"] == "custom"
    listed = playbooks.list_playbooks()
    vmware = [b for b in listed if b["id"] == "vmware"]
    assert len(vmware) == 1 and vmware[0]["source"] == "custom"


def test_custom_playbook_docs_complete_en_id():
    english = (ROOT / "docs" / "CUSTOM-PLAYBOOKS.md").read_text()
    for heading in ("Create One From Zero", "Structure",
                    "Required And Optional Fields",
                    "Detection Paths And Element Tuning",
                    "Validation", "Import", "Permission Limits",
                    "Success Evidence", "Troubleshooting"):
        assert heading in english
    indonesia = (ROOT / "docs" / "CUSTOM-PLAYBOOKS.id.md").read_text()
    for heading in ("Buat Dari Nol", "Struktur",
                    "Field Wajib Dan Opsional",
                    "Tuning Elemen Dan Jalur Deteksi",
                    "Validasi Dan Impor",
                    "Batas Izin Dan Bukti Berhasil",
                    "Troubleshooting"):
        assert heading in indonesia
    assert "—" not in english and "—" not in indonesia
