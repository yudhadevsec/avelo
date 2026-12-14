"""Revisi v1.9.5: token ringkas, Plan, pairing sesi, dashboard,
audit export, update hash, profil, Terms, warna, agent status."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import agent
import agentctl
import audit_report
import avelo_core
import dashboard
import license_client
import menu
import update_checker
from connor_client import AgentClient


def test_token_context_compact_and_delta():
    big = {"status": "RUNNING", "blob": "x" * 5000,
           "items": list(range(100)), "empty": "", "none": None,
           "secret": "token=abc123"}
    out = avelo_core.compact_response(big, max_tokens=200)
    assert out["_context"]["tokens_after"] < out["_context"]["tokens_before"]
    assert "abc123" not in json.dumps(out)
    assert "empty" not in out and "none" not in out
    delta = avelo_core.compact_response(
        {"a": 1, "b": 2}, before={"a": 1, "b": 1})
    assert delta["b"] == 2 and "a" not in delta
    assert delta["_context"]["delta"] is True
    client = AgentClient("http://127.0.0.1:8765", token="t",
                         provider="Meta", model="Muse")
    assert client.compact(big)["_context"]["budget_tokens"] == 800


def test_plan_labels_and_date_one_format():
    assert avelo_core.plan_label("free") == "Free Plan"
    assert avelo_core.plan_label("pro") == "Pro Plan"
    assert avelo_core.plan_label("team") == "Team Plan"
    assert menu.account_label({"tier": "free"}) == "Free Plan"
    assert agentctl.friendly_date("2027-01-13T02:43:18Z") == \
        "13 Jan 2027, 09:43 WIB"
    assert agentctl.friendly_date(1798761600).endswith("WIB")
    assert agentctl.friendly_date("") == "-"


def test_mode_colors_bold(monkeypatch):
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(menu.agentctl.sys.stdout, "isatty",
                        lambda: True, raising=False)
    strict = menu.mode_label_colored("strict")
    balanced = menu.mode_label_colored("balanced")
    free = menu.mode_label_colored("free")
    assert "0;230;118" in strict and "Strict" in strict
    assert "255;193;7" in balanced
    assert "255;82;82" in free


def test_pairing_one_session_and_permanent(tmp_path, monkeypatch):
    clients = tmp_path / "clients.json"
    pairing = tmp_path / "pairing.json"
    monkeypatch.setattr(agent, "CLIENTS_FILE", clients)
    monkeypatch.setattr(agent, "PAIRING_FILE", pairing)
    monkeypatch.setattr(agent, "AGENT_TOKEN", "master-test")
    from fastapi.testclient import TestClient
    client = TestClient(agent.app)
    headers = {"Authorization": "Bearer master-test"}
    created = client.post("/pair/create", headers=headers, json={
        "role": "operator", "session_type": "one_session"})
    assert created.status_code == 200
    assert created.json()["session_type"] == "one_session"
    redeemed = client.post("/pair/redeem", json={
        "code": created.json()["code"], "client_name": "Connor",
        "provider": "Meta", "model": "Muse"})
    assert redeemed.status_code == 200
    body = redeemed.json()
    assert body["session_type"] == "one_session"
    record = json.loads(clients.read_text())["clients"][0]
    assert record["provider"] == "Meta"
    assert record["token_expires_at"] is not None
    # Sesi dilepas: token One Session hangus.
    agent._expire_one_session_client(record["id"])
    record = json.loads(clients.read_text())["clients"][0]
    assert record["disabled"] is True
    # Permanent: tanpa kedaluwarsa.
    created = client.post("/pair/create", headers=headers, json={
        "role": "operator", "session_type": "permanent"})
    redeemed = client.post("/pair/redeem", json={
        "code": created.json()["code"], "client_name": "Tetap"})
    assert redeemed.json()["session_type"] == "permanent"
    record = json.loads(clients.read_text())["clients"][1]
    assert record["token_expires_at"] is None


def test_dashboard_dark_table_custom_columns():
    html = dashboard.render_dashboard({
        "status": "RUNNING", "version": "1.9.5", "plan": "Team Plan",
        "ram_mb": 42.0, "columns": ["name", "provider", "status"],
        "theme": "dark", "session": {}, "approvals": [],
        "tasks": {"active": 1},
        "laptops": [{"name": "PC", "this_laptop": True,
                     "version": "1.9.5", "tier": "team",
                     "role_label": "Full Access", "disabled": False}],
        "team": [{"name": "Connor", "provider": "Meta",
                  "status": "working", "task": "uji",
                  "role_label": "Control", "disabled": False}],
        "agents": []}, lang="id")
    assert 'data-theme="dark"' in html and "<table>" in html
    assert "Team Plan" in html and "Connor" in html and "Meta" in html
    assert "RAM agent: 42.0 MB" in html
    assert "<th>Tugas</th>" not in html  # kolom custom dihormati


def test_audit_export_md_csv_pdf(tmp_path):
    audit_file = tmp_path / "audit.jsonl"
    audit_file.write_text(json.dumps({
        "time": "2026-12-14T01:00:00+00:00", "action": "mouse",
        "agent": "Connor", "task": "t", "source": "x",
        "detail": "token=supersecretvalue", "result": "ok"}) + "\n")
    md = audit_report.export_report(tmp_path / "a.md", audit_file)
    csv_path = audit_report.export_report(tmp_path / "a.csv", audit_file)
    pdf = audit_report.export_report(tmp_path / "a.pdf", audit_file)
    assert "avelo-icon.png" in Path(md).read_text()
    assert "mouse" in Path(csv_path).read_text()
    assert Path(pdf).read_bytes().startswith(b"%PDF-1.4")
    assert "supersecretvalue" not in Path(md).read_text()


def test_update_hash_prefix_same_version():
    assert update_checker.CHECK_INTERVAL_SECONDS == 300
    release = {"tag_name": "v1.9.5", "published_at": "",
               "body": "- Build baru",
               "assets": [{"name": "Avelo-v1.9.5.zip",
                           "browser_download_url": "https://x/a.zip",
                           "url": "", "size": 1,
                           "digest": "sha256:" + "b" * 64}]}
    same = update_checker.release_result(
        release, "1.9.5", current_hash="b" * 64)
    assert same["update_available"] is False
    changed = update_checker.release_result(
        release, "1.9.5", current_hash="a" * 64)
    assert changed["update_available"] is True
    assert changed["hash_changed"] is True
    assert changed["current_hash_prefix"] == "aaaaaaa"
    assert changed["latest_hash_prefix"] == "bbbbbbb"
    unknown = update_checker.release_result(release, "1.9.5")
    assert unknown["update_available"] is False


def test_profile_local_terms_and_tracker(tmp_path):
    path = tmp_path / "profiles.json"
    profile = avelo_core.upsert_profile(
        {"name": "Kerja", "role": "owner",
         "permission_type": "free", "popup": False}, path=path)
    assert profile["role"] == "owner" and profile["popup"] is False
    assert avelo_core.active_profile(path)["name"] == "Kerja"
    assert "Full Access" in avelo_core.terms_text("id")
    assert "Terms of Service" in avelo_core.terms_text("en")
    tracker = avelo_core.AgentTracker()
    tracker.update("Connor", "Meta", "Muse", "uji dashboard")
    rows = tracker.snapshot()
    assert rows[0]["provider"] == "Meta"
    assert avelo_core.popup_lines(rows)
    popup = avelo_core.TrackerPopup(tracker, enabled=False)
    assert popup.start() is False


def test_log_format_and_ram_and_integrity(tmp_path):
    line = avelo_core.format_log_line(
        "info", "pair.redeem", "Connor", "ok", "token=rahasia")
    assert "event=pair.redeem" in line and "rahasia" not in line
    log_file = tmp_path / "avelo.log"
    assert avelo_core.append_log(log_file, "INFO", "start", "Avelo")
    assert "event=start" in log_file.read_text()
    assert avelo_core.process_rss_mb() >= 0
    manifest = avelo_core.integrity_manifest(ROOT, ["avelo_core.py"])
    assert avelo_core.verify_integrity(manifest, ROOT)["ok"] is True
    manifest["avelo_core.py"] = "0" * 64
    assert avelo_core.verify_integrity(manifest, ROOT)["ok"] is False


def test_license_clock_rollback_and_plan(tmp_path, monkeypatch):
    store = tmp_path / "license.json"
    monkeypatch.setattr(license_client, "license_path", lambda: store)
    store.write_text(json.dumps({
        "license_key": "AVELO-XXXX-XXXX-XXXX", "token": "x.y.z",
        "last_seen_at": 2000000000, "expires_at": "2027-01-13T02:43:18Z",
        "offline_until": "2026-12-21T02:45:47Z"}))
    info = license_client.status(now=2000000000 - 3600)
    assert info["tier"] == "free"
    assert info["reason"] == "clock_rollback"
    assert info["plan"] == "Free Plan"
    assert info["expires_label"] == "13 Jan 2027, 09:43 WIB"


def test_menu_profile_agents_terms_items():
    actions = [a for _l, a in menu.menu_items("easy")]
    assert actions[-4:] == ["agents", "terms", "help", "exit"] or \
        "profile" in actions and "terms" in actions
    assert actions[-1] == "exit"


def test_zip_layout_tidy():
    import build_release
    assert build_release.zip_name(Path("agent.py")) == "app/agent.py"
    assert build_release.zip_name(Path("Start.bat")) == "Start.bat"
    assert build_release.zip_name(Path("CHANGELOG.md")) == \
        "docs/CHANGELOG.md"
    names = {build_release.zip_name(path.relative_to(ROOT))
             for path in build_release.collect_files(ROOT)}
    assert "app/avelo_core.py" in names
    assert "docs/PLATFORMS.md" in names
    assert not any(name.startswith("tests/") for name in names)
    assert not any(name.startswith("benchmark-") for name in names)
    root_files = {name for name in names if "/" not in name}
    assert root_files <= {"Start.bat", "menu.ps1", "README.md",
                          "README.id.md", "LICENSE"}
