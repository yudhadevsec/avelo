"""Tes Avelo v1.9.5: Team, shared playbook, dashboard, audit."""
import base64
import io
import json
import time
from pathlib import Path

import pytest

import agent
import agentctl
import audit_report
import dashboard
import i18n
import license_client
import menu
import playbooks
import update_checker


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_token(tier="team", device="devhash", extra=None):
    header = b64url(json.dumps(
        {"alg": "EdDSA", "typ": "JWT"}).encode())
    claims = {
        "iss": "avelo-license", "sub": "lic-1", "tier": tier,
        "features": list(license_client.TIER_FEATURES[tier]),
        "device_hash": device, "iat": int(time.time()),
        "exp": int(time.time() + 3600), "jti": "j1",
    }
    claims.update(extra or {})
    payload = b64url(json.dumps(claims).encode())
    message = ("%s.%s" % (header, payload)).encode()
    signature, public = license_client.ed25519_sign(
        b"\x02" * 32, message)
    token = "%s.%s.%s" % (header, payload, b64url(signature))
    return token, base64.b64encode(public).decode()


@pytest.fixture(autouse=True)
def license_config(tmp_path, monkeypatch):
    monkeypatch.setenv("AVELO_LICENSE_CONFIG",
                       str(tmp_path / "license.json"))
    return tmp_path


def test_version_195():
    assert agent.VERSION == "1.9.7"
    assert agentctl.VERSION == "1.9.7"


def test_update_from_194_to_195_available():
    release = {
        "tag_name": "v1.9.5", "name": "Avelo v1.9.5",
        "published_at": "2026-12-14T00:00:00Z",
        "html_url": "https://example.invalid/releases/v1.9.5",
        "body": "# Avelo v1.9.5\n\n"
                "- Team one key per member\n"
                "- Shared team playbooks\n"
                "- Multi laptop dashboard summary\n"
                "- Audit report\n",
        "assets": [{
            "name": "Avelo-v1.9.5.zip",
            "browser_download_url": "https://example.invalid/a.zip",
            "digest": "sha256:" + "b" * 64, "size": 123}],
    }
    result = update_checker.release_result(release, "1.9.4", lang="id")
    assert result["update_available"] is True
    assert result["latest_version"] == "1.9.5"
    assert result["status"] == "update_available"
    note = update_checker.format_update_notification(result, lang="id")
    assert "1.9.5" in note and "Team one key per member" in note
    same = update_checker.release_result(release, "1.9.5", lang="id")
    assert same["update_available"] is False


def test_workflow_catalog_lf_guard():
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github/workflows/release.yml").read_text(
        encoding="utf-8")
    assert "core.autocrlf false" in workflow
    assert workflow.index("core.autocrlf") < workflow.index(
        "actions/checkout")
    attrs = (root / ".gitattributes").read_text(encoding="utf-8")
    assert "Playbook/**/*.json text eol=lf" in attrs
    script = (root / "scripts/build_playbook_catalog.py").read_text(
        encoding="utf-8")
    assert 'replace(b"\\r\\n", b"\\n")' in script


def test_team_one_key_per_member_client_ready(monkeypatch):
    token, public_b64 = make_token(extra={
        "team_name": "Tim SOC", "member_name": "Yudha Pratama",
        "seat_id": "seat-2", "seats_used": 2, "seats_total": 5})
    monkeypatch.setattr(license_client, "PUBLIC_KEY_B64", public_b64)
    payload = {"token": token, "tier": "team",
               "features": list(license_client.TIER_FEATURES["team"]),
               "expires_at": "2027-01-13T00:00:00Z",
               "offline_until": int(time.time()) + 3600,
               "team_name": "Tim SOC", "member_name": "Yudha Pratama",
               "seats_used": 2, "seats_total": 5}
    body = io.BytesIO(json.dumps(payload).encode())

    class Resp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return body.read()

    info = license_client.activate(
        "AVELO-ABCD-1234-EFGH", version="1.9.5",
        opener=lambda request, timeout=15: Resp(),
        dev_hash="devhash")
    assert info["tier"] == "team"
    assert info["team"]["team_name"] == "Tim SOC"
    assert info["team"]["member_name"] == "Yudha Pratama"
    assert info["team"]["seats_used"] == 2
    assert info["team"]["seats_total"] == 5
    status = license_client.status(include_owner=True)
    assert status["team"]["seat_id"] == "seat-2"
    assert status["owner_name"] == "Yudha Pratama"
    assert "AVELO-ABCD" not in json.dumps(status)
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    lines = menu.team_info_lines(status)
    assert "Tim: Tim SOC" in lines
    assert "Anggota: Yudha Pratama" in lines
    assert "Seat: 2/5" in lines
    assert any("satu key per anggota" in line for line in lines)


def test_team_info_absent_no_fake_seat():
    info = {"tier": "team", "team": {}}
    lines = menu.team_info_lines(info)
    assert len(lines) == 1  # hanya hint, tanpa seat palsu
    assert menu.team_info_lines({"tier": "pro", "team": {}}) == []


def test_license_headings_pro_and_team_split(monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "en")
    pro = {"features": list(license_client.TIER_FEATURES["pro"])}
    text = "\n".join(menu.license_feature_lines(pro))
    assert "Pro features, not active yet" not in text
    assert "Team features, not active yet:" in text
    assert "Team Playbooks \u2605 TEAM" in text
    team = {"features": list(license_client.TIER_FEATURES["team"])}
    text_team = "\n".join(menu.license_feature_lines(team))
    assert "not active yet" not in text_team
    assert "\u2605 TEAM" not in text_team
    assert "\u2605 PRO" not in text_team


def test_team_label_disappears_when_active(monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    free = menu.team_label("Playbook Tim", features=[])
    assert free.endswith("\u2605 TEAM")
    active = menu.team_label(
        "Playbook Tim", features=["team_playbooks"])
    assert active == "Playbook Tim"
    monkeypatch.setattr(license_client, "has_feature",
                        lambda feature: False)
    assert menu.require_team() is False


def _write_playbook(path, book_id="team-notes", name="Team Notes"):
    path.write_text(json.dumps({
        "apiVersion": "avelo.dev/v1", "kind": "Playbook",
        "metadata": {"id": book_id, "name": name,
                     "version": "1.0.0", "app": "Notepad"},
        "spec": {
            "keywords": ["team notes", "notepad"],
            "detection_order": ["ui_tree", "ocr"],
            "steps": [{"id": "open", "action": "Open Notepad",
                       "element": "Notepad window",
                       "detection": "ui_tree",
                       "evidence": "Window title contains Notepad"}],
            "success_evidence": ["Notepad terbuka"],
        }}), encoding="utf-8")
    return path


def test_shared_team_playbooks(tmp_path):
    custom_dir = tmp_path / "custom"
    team_dir = tmp_path / "team"
    custom_dir.mkdir()
    source = _write_playbook(custom_dir / "team-notes.json")
    shared = playbooks.share_playbook(
        "team-notes", team_dir=team_dir, custom_dir=custom_dir)
    assert shared["source"] == "team"
    assert Path(shared["path"]).parent == team_dir
    entries = playbooks.list_team_playbooks(team_dir)
    assert [e["id"] for e in entries] == ["team-notes"]
    assert entries[0]["source"] == "team" and entries[0]["valid"]
    # Tanpa Team, playbook tim tidak ikut daftar atau pilihan.
    plain = playbooks.list_playbooks(
        include_custom=False, include_team=False)
    assert "team-notes" not in [b.get("id") for b in plain]
    with_team = playbooks.list_playbooks(
        include_custom=False, include_team=True, team_dir=team_dir)
    assert "team-notes" in [b.get("id") for b in with_team]
    ranked = playbooks.select_playbooks(
        "buka team notes di notepad", include_custom=False,
        include_team=True, team_dir=team_dir)
    assert ranked and ranked[0]["source"] == "team"
    ensured = playbooks.ensure_playbook(
        "team-notes", include_custom=False, include_team=True,
        team_dir=team_dir)
    assert ensured["source"] == "team"
    with pytest.raises(playbooks.PlaybookError):
        playbooks.share_playbook(
            source, team_dir=team_dir, custom_dir=custom_dir)
    again = playbooks.share_playbook(
        source, team_dir=team_dir, custom_dir=custom_dir,
        overwrite=True)
    assert again["ok"] is True


def test_team_playbook_api_gated_free():
    with pytest.raises(agent.HTTPException) as caught:
        agent.playbooks_team(auth={})
    assert caught.value.status_code == 402
    assert caught.value.detail["feature"] == "team_playbooks"


def test_dashboard_multi_laptop_summary():
    html = dashboard.render_dashboard({
        "status": "RUNNING", "version": "1.9.5", "session": {},
        "team": [], "approvals": [], "tasks": {"active": 1},
        "laptops": [
            {"name": "DESKTOP-1", "this_laptop": True,
             "version": "1.9.5", "tier": "team",
             "role_label": "Full Access", "disabled": False},
            {"name": "Connor", "this_laptop": False,
             "role_label": "Full Access", "disabled": False},
            {"name": "Lama", "this_laptop": False,
             "role_label": "View Only", "disabled": True},
        ]}, lang="id")
    assert "Laptop" in html
    assert "1 laptop, 1 agent terhubung" in html
    assert "DESKTOP-1" in html and "Laptop ini" in html
    assert "Account: Team Plan" in html
    html_en = dashboard.render_dashboard({
        "status": "RUNNING", "version": "1.9.5", "session": {},
        "team": [], "approvals": [], "tasks": {},
        "laptops": [{"name": "PC", "this_laptop": True,
                     "version": "1.9.5", "tier": "pro",
                     "disabled": False}]}, lang="en")
    assert "1 laptop, 0 agent connected" in html_en
    assert "This laptop" in html_en


def test_audit_report_summary_and_redaction(tmp_path):
    audit_file = tmp_path / "audit.jsonl"
    rows = [
        {"time": "2026-12-14T01:00:00+00:00", "action": "mouse",
         "agent": "Connor", "task": "t", "source": "x",
         "detail": "token=SECRETVALUE", "result": "ok"},
        {"time": "2026-12-14T02:00:00+00:00", "action": "mouse",
         "agent": "Connor", "task": "t", "source": "x",
         "detail": "", "result": "ok"},
        {"time": "2026-12-14T03:00:00+00:00", "action": "shell",
         "agent": "Owner", "task": "t", "source": "x",
         "detail": "password=hunter2", "result": "blocked"},
    ]
    audit_file.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\nrusak\n",
        encoding="utf-8")
    summary = audit_report.summarize(
        audit_report.read_entries(audit_file))
    assert summary["total"] == 3
    assert summary["by_action"]["mouse"] == 2
    assert summary["by_result"] == {"ok": 2, "blocked": 1}
    report = audit_report.build_report(audit_file, lang="id")
    assert "# Laporan Audit Avelo" in report
    assert "Total catatan: 3" in report
    assert "SECRETVALUE" not in report
    assert "hunter2" not in report
    empty = audit_report.build_report(tmp_path / "none.jsonl",
                                      lang="en")
    assert "No audit records yet." in empty


def test_audit_report_api_and_menu_gated_free(capsys):
    with pytest.raises(agent.HTTPException) as caught:
        agent.audit_report_endpoint(auth={})
    assert caught.value.status_code == 402
    assert caught.value.detail["feature"] == "full_access_audit"
    assert menu.do_audit_report() == 2
    out = capsys.readouterr().out
    assert "\u2605 PRO" in out


def test_masking_grouped_visual():
    # Tampilan prompt key: bintang berkelompok plus hitungan.
    assert license_client.masked_key(
        "avelo abcd 1234 efgh") == "*****-****-****-****"
    out = io.StringIO()
    keys = iter(list("aveloabcd1234efgh") + ["\r"])
    value = license_client.read_secret(
        "Licence key: ", getwch_fn=lambda: next(keys),
        clipboard_fn=lambda: "", out=out)
    assert value == "AVELO-ABCD-1234-EFGH"
    drawn = out.getvalue()
    assert "*****-****-****-**** (17/17)" in drawn
    assert "ABCD" not in drawn


def test_menu_audit_and_i18n_sets(monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    advanced = dict((a, l) for l, a in menu.menu_items(
        "advanced", features=[]))
    assert advanced["audit"].endswith("\u2605 PRO")
    active = dict((a, l) for l, a in menu.menu_items(
        "advanced",
        features=list(license_client.TIER_FEATURES["pro"])))
    assert "\u2605 PRO" not in active["audit"]
    assert set(i18n.STRINGS["en"]) == set(i18n.STRINGS["id"])
    help_text = "\n".join(menu.help_lines([]))
    assert "Laporan Audit" in help_text
