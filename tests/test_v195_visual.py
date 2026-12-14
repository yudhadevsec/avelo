"""Bug visual revisi v1.9.5 dari uji Windows asli 14 Des 2026."""
import re

import pytest

import agentctl
import avelo_core
import dashboard
import i18n
import menu


@pytest.fixture(autouse=True)
def _restore_language():
    yield
    i18n.set_language("id")


def _dashboard(**over):
    data = {
        "status": "RUNNING", "version": "1.9.5", "plan": "Team Plan",
        "tier": "team", "ram_mb": 0, "approvals": [],
        "tasks": {"active": 0},
        "session": {"agent": "Connor", "provider": "Meta",
                    "model": "Muse Spark", "task": "Uji revisi v1.9.5",
                    "status": "working", "session_type": "permanent"},
        "laptops": [{"name": "DESKTOP-1", "this_laptop": True,
                     "tier": "team", "role_label": "Full Access",
                     "disabled": False}],
        "team": [{"name": "Connor", "provider": "Meta", "model": "",
                  "status": "connected", "task": "",
                  "role_label": "Full Access", "disabled": False}],
        "agents": [],
    }
    data.update(over)
    return dashboard.render_dashboard(data, lang="en")


def test_dashboard_team_orange_no_empty_pill_count_merge():
    html = _dashboard()
    assert 'class="chip plan plan-team"' in html
    assert ".plan-team{color:#fb923c}" in html
    assert '<span class="chip"></span>' not in html  # pill RAM kosong
    assert "1 laptop, 1 agent connected" in html
    assert "2 laptops" not in html
    assert html.count("<strong>Connor</strong>") == 1
    assert "Muse Spark" in html and "Uji revisi v1.9.5" in html
    assert "RAM" not in html.split("Permission requests")[0] \
        or "RAM " not in html


def test_dashboard_plan_colors_and_ram_chip():
    assert "plan-free" in _dashboard(plan="Free Plan", tier="free")
    assert "plan-pro" in _dashboard(plan="Pro Plan", tier="pro")
    assert "RAM agent: 47.3 MB" in _dashboard(ram_mb=47.3)


def test_windows_ram_struct_complete():
    source = open(avelo_core.__file__, encoding="utf-8").read()
    for field in ("PeakPagefileUsage", "QuotaPagedPoolUsage",
                  "K32GetProcessMemoryInfo", "wintypes.HANDLE"):
        assert field in source
    assert avelo_core.process_rss_mb() > 0


def test_doctor_allowlist_counts_effective_folders(monkeypatch):
    monkeypatch.setattr(agentctl, "CONFIG_FILE",
                        agentctl.BASE_DIR / "tidak-ada.json")
    result = agentctl.doctor_checks()
    allow = [c for c in result["checks"]
             if c["name"] == "Allowlist"][0]
    assert not allow["detail"].startswith("0/5")
    assert "folder" in allow["detail"]
    ram = [c for c in result["checks"] if c["name"] == "RAM"][0]
    assert ram["detail"].endswith("MB")


def test_profile_prompt_and_friendly_role(capsys, monkeypatch):
    i18n.set_language("en")
    prompts = []
    monkeypatch.setattr(avelo_core, "load_profiles", lambda: {
        "active": "Yudha", "profiles": {"Default": {}, "Yudha": {}}})
    monkeypatch.setattr(avelo_core, "active_profile", lambda: {
        "name": "Yudha", "role": "operator",
        "permission_type": "balanced", "popup": True})
    menu.do_profile(input_fn=lambda prompt="": prompts.append(prompt)
                    or "0")
    out = capsys.readouterr().out
    assert prompts and prompts[0].startswith("Choose 0-")
    assert "Access: Control" in out and "operator" not in out
    assert "Yudha *" in out


def test_pairing_session_cancel_and_box(capsys, monkeypatch):
    i18n.set_language("en")
    answers = iter(["1", "0"])
    monkeypatch.setattr(agentctl, "cmd_pair",
                        lambda args: (_ for _ in ()).throw(
                            AssertionError("pairing harus batal")))
    menu.do_pairing(input_fn=lambda prompt="": next(answers))
    out = capsys.readouterr().out
    assert "0. Cancel" in out and "Cancelled" in out
    box = "\n".join(agentctl.pairing_box(
        "ABCD-1234", "owner", 5, "100.64.0.1:8765",
        session_type="permanent"))
    assert "Session" in box and "Permanent" in box
    box = "\n".join(agentctl.pairing_box(
        "ABCD-1234", "operator", 5, "100.64.0.1:8765"))
    assert "One Session" in box


def test_connected_agents_task_model_back(capsys, monkeypatch):
    i18n.set_language("en")
    monkeypatch.setattr(agentctl, "connected_agents", lambda: [{
        "name": "Connor", "provider": "Meta", "model": "Muse Spark",
        "status": "working", "task": "Uji revisi", "role": "owner",
        "session_type": "permanent"}])
    menu.do_agents(input_fn=lambda prompt="": "0")
    out = capsys.readouterr().out
    assert "Connected Agents" in out
    assert "Muse Spark" in out and "Uji revisi" in out
    assert "Full Access" in out and "Permanent" in out
    assert "0. Back" in out


def test_tracker_finish_keeps_provider_model_task():
    tracker = avelo_core.AgentTracker()
    tracker.update("Connor", "Meta", "Muse", "uji")
    tracker.finish("Connor")
    row = tracker.snapshot()[0]
    assert row["provider"] == "Meta" and row["model"] == "Muse"
    assert row["task"] == "uji" and row["status"] == "done"


def test_warning_and_terms_wrap_wide():
    text = agentctl.format_terms(
        avelo_core.terms_text("en"), width=100)
    assert "\n\n1. " in text and "\n\n2. " in text
    assert "1. Use Avelo only" in text
    assert not re.search(r"permission\. 2\.", text)
    lines = text.splitlines()
    assert max(len(line) for line in lines) <= 100
    assert menu.terminal_width() >= 60
