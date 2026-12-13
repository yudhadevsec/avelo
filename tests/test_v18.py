import importlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import task_engine


def make_store(tmp_path):
    rules = tmp_path / "device-rules.json"
    rules.write_text(json.dumps({"rules": [
        "VM boot dari hard disk, bukan ISO installer.",
        "Keyboard guest English (United States) saja.",
    ]}), encoding="utf-8")
    return task_engine.TaskStore(tmp_path / "tasks.json", rules)


def test_queue_status_and_rules(tmp_path):
    store = make_store(tmp_path)
    task = store.create_task("Install Wazuh agent", target="DC", timeout_seconds=600,
                             completion_condition="Agent Active di manager", agent="Connor")
    assert task["status"] == "queued"
    assert task["device_rules"][0].startswith("VM boot")
    task = store.start_task(task["id"])
    assert task["status"] == "running" and task["started_at"]
    task = store.heartbeat(task["id"], active_step="Install MSI", screenshot="before.jpg")
    assert task["active_step"] == "Install MSI"
    assert store.live_status()["counts"]["running"] == 1


def test_policy_levels():
    assert task_engine.classify_action({"type": "status"})["level"] == "green"
    assert task_engine.classify_action(
        {"type": "shell", "command": "Restart-Computer"})["level"] == "yellow"
    assert task_engine.classify_action(
        {"type": "shell", "command": "Remove-Item C:\\VM -Recurse -Force"})["level"] == "red"
    assert task_engine.classify_action(
        {"type": "shell", "command": "format D:"})["level"] == "red"


def test_approval_expiry_and_self_approval(tmp_path):
    store = make_store(tmp_path)
    task = store.create_task("Restart service", agent="Connor")
    store.start_task(task["id"])
    approval = store.request_approval(
        task["id"], {"type": "services.control", "command": "restart service WazuhSvc"},
        requested_by="Connor", expires_in_seconds=60, return_token=True)
    assert approval["approval_required"] is True
    assert store.get_task(task["id"])["status"] == "waiting_approval"
    try:
        store.decide_approval(approval["id"], approval["approval_token"], True, "Connor")
    except PermissionError:
        pass
    else:
        raise AssertionError("self-approval lolos")
    store.set_approval_pin("1234")
    try:
        store.decide_approval(approval["id"], approval["approval_token"], True, "Owner", pin="9999")
    except PermissionError:
        pass
    else:
        raise AssertionError("PIN salah lolos")
    decided = store.decide_approval(
        approval["id"], approval["approval_token"], True, "Owner", pin="1234")
    assert decided["status"] == "approved"
    assert store.get_task(task["id"])["status"] == "running"

    task2 = store.create_task("Restart VM", agent="Connor")
    approval2 = store.request_approval(
        task2["id"], {"type": "shell", "command": "restart vm SOC"},
        requested_by="Connor", expires_in_seconds=30, return_token=True)
    data = json.loads((tmp_path / "tasks.json").read_text(encoding="utf-8"))
    data["approvals"][-1]["expires_at_ts"] = time.time() - 1
    (tmp_path / "tasks.json").write_text(json.dumps(data), encoding="utf-8")
    try:
        store.decide_approval(approval2["id"], approval2["approval_token"], True, "Owner", pin="1234")
    except PermissionError:
        pass
    else:
        raise AssertionError("approval kedaluwarsa lolos")


def test_verifier_required_and_report(tmp_path):
    store = make_store(tmp_path)
    task = store.create_task("Setting GPO", target="SOC-CLIENT-01", agent="Connor",
                             screenshot_before="before.jpg")
    store.start_task(task["id"])
    store.add_checkpoint(task["id"], "before-gpo", "vm-snapshot", "Snapshot dibuat")
    store.add_success(task["id"], "GPO dibuat", "SOC323-Baseline ter-link")
    try:
        store.complete_task(task["id"])
    except ValueError:
        pass
    else:
        raise AssertionError("done tanpa verifier lolos")
    store.verify_task(task["id"], True, "gpresult menunjukkan SOC323-Baseline", "gpresult /r")
    done = store.complete_task(task["id"], remaining_risk="OPNsense belum hidup",
                               next_step="Tes jalur VLAN", screenshot_after="after.jpg")
    assert done["status"] == "done"
    report = store.report(task["id"])["markdown"]
    for text in ("Setting GPO", "GPO dibuat", "before-gpo", "gpresult",
                 "before.jpg", "after.jpg", "OPNsense belum hidup", "Tes jalur VLAN",
                 "Keyboard guest English"):
        assert text in report


def test_watchdog_stale_recovery_then_stop(tmp_path):
    calls = []
    rules = tmp_path / "device-rules.json"
    rules.write_text('{"rules": []}', encoding="utf-8")
    store = task_engine.TaskStore(
        tmp_path / "tasks.json", rules,
        recovery_hook=lambda task, reason: calls.append(reason) or {"ok": True, "detail": "cek ulang"})
    task = store.create_task("Tugas lama", agent="Connor")
    store.start_task(task["id"])
    store.heartbeat(task["id"], active_step="Menunggu GUI")
    future = time.time() + 61
    events = store.watchdog_check(now=future)
    assert events[0]["event"] == "recovery_attempted" and calls
    assert store.get_task(task["id"])["status"] == "running"
    events = store.watchdog_check(now=future + 61)
    assert events[0]["event"] == "stopped"
    assert store.get_task(task["id"])["status"] == "stopped"


def test_token_scope_helpers():
    assert task_engine.normalize_scopes(["read", "gui"]) == ["gui", "read"]
    assert task_engine.has_scope(["read"], "read") is True
    assert task_engine.has_scope(["read"], "shell") is False
    assert task_engine.has_scope(["admin"], "shell") is True
    try:
        task_engine.normalize_scopes(["root"])
    except ValueError:
        pass
    else:
        raise AssertionError("scope tidak dikenal lolos")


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
    (tmp_path / "device-rules.json").write_text(
        json.dumps({"rules": ["Keyboard guest English (United States) saja."]}), encoding="utf-8")
    sys.modules.pop("agent", None)
    return importlib.import_module("agent")


def test_api_task_flow_and_emergency_stop(tmp_path, monkeypatch):
    agent = load_agent(tmp_path, monkeypatch)
    assert agent.VERSION == "1.9.3"
    from fastapi.testclient import TestClient
    client = TestClient(agent.app)
    headers = {"Authorization": "Bearer test-token", "X-Agent-Name": "Connor",
               "X-Agent-Task": "Tes v1.8"}
    created = client.post("/tasks", headers=headers, json={
        "goal": "Cek Wazuh", "target": "DC", "completion_condition": "Agent Active"})
    assert created.status_code == 200, created.text
    task_id = created.json()["task"]["id"]
    assert client.post(f"/tasks/{task_id}/start", headers=headers).status_code == 200
    assert client.post(f"/tasks/{task_id}/complete", headers=headers, json={}).status_code == 400
    assert client.post(f"/tasks/{task_id}/verify", headers=headers, json={
        "passed": True, "evidence": "dc-vlan50 Active", "method": "agent_control -l"}).status_code == 200
    done = client.post(f"/tasks/{task_id}/complete", headers=headers, json={
        "remaining_risk": "Tidak ada", "next_step": "Lanjut client"})
    assert done.status_code == 200 and "dc-vlan50 Active" in done.json()["report"]

    # Pairing dengan scope read saja, lalu emergency stop token itu.
    pair = client.post("/pair/create", headers=headers, json={"minutes": 5, "scopes": ["read"]})
    assert pair.status_code == 200, pair.text
    redeemed = client.post("/pair/redeem", json={
        "code": pair.json()["code"], "client_name": "Reader"})
    assert redeemed.status_code == 200, redeemed.text
    reader_headers = {"Authorization": "Bearer " + redeemed.json()["token"],
                      "X-Agent-Name": "Reader", "X-Agent-Task": "Baca saja"}
    assert client.get("/status", headers=reader_headers).status_code == 200
    assert client.get("/files", headers=reader_headers).status_code == 403
    client_id = redeemed.json()["client_id"]
    stopped = client.post(f"/tokens/{client_id}/emergency-stop", headers=headers)
    assert stopped.status_code == 200, stopped.text
    assert client.get("/status", headers=reader_headers).status_code == 401
