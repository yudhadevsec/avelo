import importlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import agentctl
import ui_automation
import watchdog


def assert_hidden(kwargs):
    assert kwargs["creationflags"] & getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    # STARTUPINFO hanya ada di Windows. Di Linux helper tetap mengembalikan
    # creationflags agar perilakunya bisa dites.
    if hasattr(subprocess, "STARTUPINFO"):
        info = kwargs["startupinfo"]
        assert info.dwFlags & getattr(subprocess, "STARTF_USESHOWWINDOW", 0x00000001)
        assert info.wShowWindow == getattr(subprocess, "SW_HIDE", 0)


def test_hidden_helpers():
    assert agentctl.hidden_subprocess_kwargs(False) == {}
    assert ui_automation.hidden_subprocess_kwargs(False) == {}
    assert watchdog.hidden_subprocess_kwargs(False) == {}
    assert_hidden(agentctl.hidden_subprocess_kwargs(True))
    assert_hidden(ui_automation.hidden_subprocess_kwargs(True))
    assert_hidden(watchdog.hidden_subprocess_kwargs(True))


def test_all_helper_calls_use_hidden_kwargs():
    for name in ("agent.py", "agentctl.py", "ui_automation.py", "watchdog.py"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "hidden_subprocess_kwargs" in text
    agent_text = (ROOT / "agent.py").read_text(encoding="utf-8")
    assert '"-WindowStyle", "Hidden"' in agent_text
    assert '"-WindowStyle", "Hidden"' in (ROOT / "ui_automation.py").read_text(encoding="utf-8")
    # Menu utama pemilik tidak disembunyikan.
    assert "hidden_subprocess_kwargs" not in (ROOT / "menu.py").read_text(encoding="utf-8")


def load_agent(tmp_path, monkeypatch):
    for name, fname in [
        ("AGENT_REMOTE_CONFIG", "config.json"),
        ("AGENT_REMOTE_TOKEN_FILE", "token.txt"),
        ("AGENT_REMOTE_LOG_FILE", "agent.log"),
        ("AGENT_REMOTE_AUDIT_FILE", "audit.jsonl"),
        ("AGENT_REMOTE_SESSION_FILE", "sessions.jsonl"),
        ("AGENT_REMOTE_STATE_FILE", "state.json"),
        ("AGENT_REMOTE_PID_FILE", "agent.pid"),
        ("AGENT_REMOTE_PAIRING_FILE", "pairing.json"),
        ("AGENT_REMOTE_CLIENTS_FILE", "clients.json"),
        ("AGENT_REMOTE_TASKS_FILE", "tasks.json"),
        ("AGENT_REMOTE_DEVICE_RULES_FILE", "device-rules.json"),
        ("AGENT_REMOTE_PERMISSIONS_FILE", "permissions.json"),
    ]:
        monkeypatch.setenv(name, str(tmp_path / fname))
    (tmp_path / "config.json").write_text(
        json.dumps({"host": "127.0.0.1", "port": 8765}), encoding="utf-8")
    (tmp_path / "token.txt").write_text("test-token", encoding="utf-8")
    sys.modules.pop("agent", None)
    return importlib.import_module("agent")


def test_success_message_and_detail_aliases(tmp_path, monkeypatch):
    agent = load_agent(tmp_path, monkeypatch)
    assert agent.VERSION == "1.9.1"
    assert_hidden(agent.hidden_subprocess_kwargs(True))
    assert agent.hidden_subprocess_kwargs(False) == {}

    from fastapi.testclient import TestClient
    client = TestClient(agent.app)
    headers = {"Authorization": "Bearer test-token", "X-Agent-Name": "Connor",
               "X-Agent-Task": "Tes v1.8.1"}
    created = client.post("/tasks", headers=headers, json={"goal": "Cek status"})
    assert created.status_code == 200, created.text
    task_id = created.json()["task"]["id"]
    assert client.post(f"/tasks/{task_id}/start", headers=headers).status_code == 200

    # Bentuk yang gagal 422 di tes Windows v1.8.
    ok = client.post(f"/tasks/{task_id}/success", headers=headers, json={
        "message": "Status dan screenshot berhasil",
        "evidence": "/status 200 versi 1.8.1"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["task"]["successes"][-1]["title"] == "Status dan screenshot berhasil"

    # Alias detail untuk evidence.
    ok2 = client.post(f"/tasks/{task_id}/success", headers=headers, json={
        "message": "Screenshot diterima", "detail": "screenshot-yudha-v18.jpg"})
    assert ok2.status_code == 200, ok2.text
    assert ok2.json()["task"]["successes"][-1]["evidence"] == "screenshot-yudha-v18.jpg"
