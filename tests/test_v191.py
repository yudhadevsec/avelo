import importlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import rbac
import task_engine


def make_store(tmp_path):
    permissions = rbac.PermissionStore(tmp_path / "permissions.json")
    store = task_engine.TaskStore(
        tmp_path / "tasks.json", permission_store=permissions)
    return store, permissions


def yellow(store, goal="Restart service"):
    task = store.create_task(goal, agent="Connor")
    store.start_task(task["id"])
    return task, store.request_approval(
        task["id"],
        {"type": "services.control", "command": "restart service WazuhSvc"},
        requested_by="Connor", expires_in_seconds=60, return_token=True,
        role="operator")


def test_role_defaults_and_legacy_compat():
    assert rbac.normalize_role(None) == "operator"
    assert rbac.normalize_role("") == "operator"
    assert rbac.scopes_for_role("viewer") == ["read"]
    assert rbac.scopes_for_role("auditor") == ["read"]
    assert "shell" in rbac.scopes_for_role("operator")
    assert rbac.role_can("viewer", "screenshot") is True
    assert rbac.role_can("viewer", "gui") is False
    assert rbac.role_can("auditor", "audit") is True
    assert rbac.role_can("auditor", "screenshot") is False
    assert rbac.role_can("owner", "tokens") is True
    assert rbac.role_can("operator", "tokens") is False
    try:
        rbac.scopes_for_role("viewer", ["read", "shell"])
    except ValueError:
        pass
    else:
        raise AssertionError("viewer scope shell lolos")
    try:
        rbac.normalize_role("root")
    except ValueError:
        pass
    else:
        raise AssertionError("role tidak dikenal lolos")


def test_modes_evaluate(tmp_path):
    _, permissions = make_store(tmp_path)
    assert permissions.mode() == "balanced"
    assert permissions.evaluate("green", "operator", "status")["decision"] == "allow"
    assert permissions.evaluate("yellow", "operator", "shell")["decision"] == "approval"
    assert permissions.evaluate("red", "operator", "shell")["decision"] == "blocked"
    permissions.set_mode("free")
    assert permissions.evaluate("yellow", "operator", "shell")["decision"] == "allow"
    assert permissions.evaluate("red", "operator", "shell")["decision"] == "blocked"
    permissions.set_mode("strict")
    assert permissions.evaluate("yellow", "operator", "shell")["decision"] == "approval"
    assert permissions.evaluate("red", "operator", "shell")["decision"] == "approval"
    # Grant forever tidak dipakai di strict.
    permissions.grant_forever("operator", "shell")
    assert permissions.evaluate("yellow", "operator", "shell")["decision"] == "approval"
    permissions.set_mode("balanced")
    verdict = permissions.evaluate("yellow", "operator", "shell")
    assert verdict["decision"] == "allow" and verdict["grant"]["scope"] == "forever"


def test_allow_once_then_asks_again(tmp_path):
    store, _ = make_store(tmp_path)
    _, approval = yellow(store)
    assert approval["approval_required"] is True
    assert approval["role"] == "operator"
    assert approval["action_type"] == "services.control"
    decided = store.decide_approval(
        approval["id"], approval["approval_token"], decided_by="Owner",
        decision="allow_once")
    assert decided["status"] == "approved" and decided["decision"] == "allow_once"
    _, approval2 = yellow(store, "Restart lagi")
    assert approval2["approval_required"] is True


def test_always_allow_session(tmp_path):
    store, permissions = make_store(tmp_path)
    _, approval = yellow(store)
    store.decide_approval(
        approval["id"], approval["approval_token"], decided_by="Owner",
        decision="always_allow")
    task, result = yellow(store, "Restart kedua")
    assert result["approval_required"] is False
    assert result["auto_approved"] is True
    assert result["grant"]["scope"] == "session"
    # Role lain tetap minta approval.
    task2 = store.create_task("Restart viewer", agent="Lain")
    other = store.request_approval(
        task2["id"],
        {"type": "services.control", "command": "restart service WazuhSvc"},
        requested_by="Lain", role="viewer", return_token=True)
    assert other["approval_required"] is True
    # Full Access jalan tanpa approval.
    task3 = store.create_task("Restart owner", agent="Owner")
    full = store.request_approval(
        task3["id"],
        {"type": "services.control", "command": "restart service WazuhSvc"},
        requested_by="Owner", role="owner", return_token=True)
    assert full["approval_required"] is False
    permissions.clear_session_grants()
    _, result2 = yellow(store, "Restart ketiga")
    assert result2["approval_required"] is True


def test_always_allow_forever_persist_and_revoke(tmp_path):
    store, permissions = make_store(tmp_path)
    _, approval = yellow(store)
    store.decide_approval(
        approval["id"], approval["approval_token"], decided_by="Owner",
        decision="always_allow_forever")
    # Store baru membaca grant dari disk.
    store2, permissions2 = make_store(tmp_path)
    _, result = yellow(store2, "Restart setelah restart agent")
    assert result["approval_required"] is False
    assert result["grant"]["scope"] == "forever"
    removed = permissions2.revoke_forever("operator", "services.control")
    assert removed["removed"] == 1
    _, result2 = yellow(store2, "Restart setelah cabut")
    assert result2["approval_required"] is True
    permissions2.grant_forever("operator", "shell")
    permissions2.grant_forever("viewer", "screenshot")
    assert permissions2.revoke_forever()["removed"] == 2
    assert permissions2.forever_grants() == []


def test_deny_expiry_self_and_strict(tmp_path):
    store, permissions = make_store(tmp_path)
    task, approval = yellow(store)
    try:
        store.decide_approval(
            approval["id"], approval["approval_token"], decided_by="Connor",
            decision="allow_once")
    except PermissionError:
        pass
    else:
        raise AssertionError("self-approval lolos")
    decided = store.decide_approval(
        approval["id"], approval["approval_token"], decided_by="Owner",
        decision="deny")
    assert decided["status"] == "rejected"
    assert store.get_task(task["id"])["status"] == "stopped"

    _, approval2 = yellow(store, "Kedaluwarsa")
    data = json.loads((tmp_path / "tasks.json").read_text(encoding="utf-8"))
    data["approvals"][-1]["expires_at_ts"] = time.time() - 1
    (tmp_path / "tasks.json").write_text(json.dumps(data), encoding="utf-8")
    try:
        store.decide_approval(
            approval2["id"], approval2["approval_token"], decided_by="Owner",
            decision="allow_once")
    except PermissionError:
        pass
    else:
        raise AssertionError("approval kedaluwarsa lolos")

    # Balanced: merah diblokir. Strict: merah minta approval,
    # always allow ditolak, allow once boleh.
    task3 = store.create_task("Hapus VM", agent="Connor")
    try:
        store.request_approval(
            task3["id"], {"type": "shell", "command": "delete vm SOC"},
            requested_by="Connor", role="operator")
    except PermissionError:
        pass
    else:
        raise AssertionError("aksi merah balanced lolos")
    permissions.set_mode("strict")
    red = store.request_approval(
        task3["id"], {"type": "shell", "command": "delete vm SOC"},
        requested_by="Connor", role="operator", return_token=True)
    assert red["approval_required"] is True
    try:
        store.decide_approval(
            red["id"], red["approval_token"], decided_by="Owner",
            decision="always_allow_forever")
    except PermissionError:
        pass
    else:
        raise AssertionError("always allow strict lolos")
    decided = store.decide_approval(
        red["id"], red["approval_token"], decided_by="Owner",
        decision="allow_once")
    assert decided["status"] == "approved"


def test_free_mode_auto_approves_yellow(tmp_path):
    store, permissions = make_store(tmp_path)
    permissions.set_mode("free")
    _, result = yellow(store)
    assert result["approval_required"] is False
    assert result["mode"] == "free"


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


def pair_role(client, master, role, name, scopes=None):
    body = {"minutes": 5, "role": role}
    if scopes is not None:
        body["scopes"] = scopes
    pair = client.post("/pair/create", headers=master, json=body)
    assert pair.status_code == 200, pair.text
    redeemed = client.post("/pair/redeem", json={
        "code": pair.json()["code"], "client_name": name})
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json()["role"] == role
    return {"Authorization": "Bearer " + redeemed.json()["token"],
            "X-Agent-Name": name, "X-Agent-Task": "Tes RBAC"}


def test_api_rbac_roles_and_settings(tmp_path, monkeypatch):
    agent = load_agent(tmp_path, monkeypatch)
    assert agent.VERSION == "1.9.6"
    monkeypatch.setattr(
        agent, "capture_jpeg_region",
        lambda quality=70, region=None: (b"\xff\xd8fake", {
            "x": 0, "y": 0, "width": 10, "height": 10,
            "screen_width": 10, "screen_height": 10}))
    from fastapi.testclient import TestClient
    client = TestClient(agent.app)
    master = {"Authorization": "Bearer test-token",
              "X-Agent-Name": "Owner", "X-Agent-Task": "Tes RBAC"}

    viewer = pair_role(client, master, "viewer", "Viewer")
    assert client.get("/status", headers=viewer).status_code == 200
    assert client.get("/status", headers=viewer).json()["role"] == "viewer"
    assert client.get("/screenshot", headers=viewer).status_code == 200
    assert client.get("/inventory", headers=viewer).status_code == 403
    assert client.get("/tasks", headers=viewer).status_code == 403
    assert client.get("/files", headers=viewer).status_code == 403
    assert client.get("/audit", headers=viewer).status_code == 403
    assert client.post("/session/claim", headers=viewer,
                       json={"agent": "Viewer"}).status_code == 403

    auditor = pair_role(client, master, "auditor", "Auditor")
    assert client.get("/status", headers=auditor).status_code == 200
    assert client.get("/tasks", headers=auditor).status_code == 200
    assert client.get("/audit", headers=auditor).status_code == 200
    assert client.get("/screenshot", headers=auditor).status_code == 403
    assert client.post("/tasks", headers=auditor,
                       json={"goal": "Tidak boleh"}).status_code == 403
    assert client.post("/session/claim", headers=auditor,
                       json={"agent": "Auditor"}).status_code == 403

    # Scope melewati batas role ditolak saat pairing dibuat.
    bad = client.post("/pair/create", headers=master, json={
        "minutes": 5, "role": "viewer", "scopes": ["read", "shell"]})
    assert bad.status_code == 400

    operator = pair_role(client, master, "operator", "Connor")
    assert client.get("/settings", headers=operator).status_code == 200
    assert client.get("/tokens", headers=operator).status_code == 403
    # Client remote tidak bisa ubah mode, walau dari loopback test.
    assert client.post("/settings/mode", headers=operator,
                       json={"mode": "free"}).status_code == 403
    assert client.get("/settings", headers=master).json()["mode"] == "balanced"

    # Balanced: shell operator minta approval, diputuskan lokal oleh owner.
    assert client.post("/session/claim", headers=operator,
                       json={"agent": "Connor", "task": "Tes shell"}).status_code == 200
    blocked = client.post("/shell", headers=operator,
                          json={"command": "echo halo", "timeout": 10})
    assert blocked.status_code == 403, blocked.text
    detail = blocked.json()["detail"]
    assert detail["error"] == "approval_required"
    pending = client.get("/approvals/pending", headers=master)
    assert pending.status_code == 200
    assert pending.json()["approvals"][0]["role"] == "operator"
    assert pending.json()["approvals"][0]["remaining_seconds"] > 0
    decided = client.post(
        "/approvals/%s/decide-local" % detail["approval_id"], headers=master,
        json={"decision": "always_allow", "decided_by": "Owner"})
    assert decided.status_code == 200, decided.text
    ok = client.post("/shell", headers=operator,
                     json={"command": "echo halo", "timeout": 10})
    assert ok.status_code == 200 and "halo" in ok.json()["stdout"]

    # Strict: always allow ditolak, allow once jalan.
    assert client.post("/settings/mode", headers=master,
                       json={"mode": "strict"}).status_code == 200
    blocked = client.post("/shell", headers=operator,
                          json={"command": "echo strict", "timeout": 10})
    assert blocked.status_code == 403
    approval_id = blocked.json()["detail"]["approval_id"]
    rejected = client.post(
        "/approvals/%s/decide-local" % approval_id, headers=master,
        json={"decision": "always_allow_forever", "decided_by": "Owner"})
    assert rejected.status_code == 403
    decided = client.post(
        "/approvals/%s/decide-local" % approval_id, headers=master,
        json={"decision": "allow_once", "decided_by": "Owner"})
    assert decided.status_code == 200
    ok = client.post("/shell", headers=operator,
                     json={"command": "echo strict", "timeout": 10})
    assert ok.status_code == 200

    # Free: kuning bebas, merah tetap diblokir.
    assert client.post("/settings/mode", headers=master,
                       json={"mode": "free"}).status_code == 200
    ok = client.post("/shell", headers=operator,
                     json={"command": "echo bebas", "timeout": 10})
    assert ok.status_code == 200
    red = client.post("/shell", headers=operator, json={
        "command": "Remove-Item C:\\VM -Recurse -Force", "timeout": 10})
    assert red.status_code == 403

    # Audit mencatat keputusan dan perubahan setting.
    audit_text = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    for text in ("permission.approval_required", "task.approval.decide",
                 "always_allow", "settings.mode", "pair.create"):
        assert text in audit_text
    assert client.post("/session/release", headers=operator,
                       json={"agent": "Connor"}).status_code == 200


def test_menu_settings_and_approval(tmp_path, monkeypatch, capsys):
    for name, fname in [
        ("AGENT_REMOTE_CONFIG", "config.json"),
        ("AGENT_REMOTE_TOKEN_FILE", "token.txt"),
        ("AGENT_REMOTE_STATE_FILE", "state.json"),
        ("AGENT_REMOTE_PID_FILE", "agent.pid"),
        ("AGENT_REMOTE_WATCHDOG_PID_FILE", "watchdog.pid"),
        ("AGENT_REMOTE_LOG_FILE", "agent.log"),
        ("AGENT_REMOTE_STARTUP_LOG_FILE", "startup.log"),
        ("AGENT_REMOTE_AUDIT_FILE", "audit.jsonl"),
        ("AGENT_REMOTE_PAIRING_FILE", "pairing.json"),
        ("AGENT_REMOTE_CLIENTS_FILE", "clients.json"),
        ("AGENT_REMOTE_PERMISSIONS_FILE", "permissions.json"),
        ("AGENT_REMOTE_TASKS_FILE", "tasks.json"),
    ]:
        monkeypatch.setenv(name, str(tmp_path / fname))
    (tmp_path / "config.json").write_text(
        json.dumps({"host": "127.0.0.1", "port": 8765}), encoding="utf-8")
    (tmp_path / "token.txt").write_text("master-token", encoding="utf-8")
    for module in ("menu", "agentctl"):
        sys.modules.pop(module, None)
    menu = importlib.import_module("menu")

    decisions = []
    monkeypatch.setattr(menu.agentctl, "pending_approvals", lambda: [{
        "id": "approval-1", "task_id": "task-1", "task_goal": "Restart service",
        "action": "restart service WazuhSvc", "action_type": "services.control",
        "requested_by": "Connor", "role": "operator", "mode": "balanced",
        "remaining_seconds": 300}])
    monkeypatch.setattr(
        menu.agentctl, "decide_approval",
        lambda approval_id, decision, pin="": decisions.append(
            (approval_id, decision)) or 0)
    answers = iter(["3", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    menu.do_approvals()
    assert decisions == [("approval-1", "always_allow_forever")]
    out = capsys.readouterr().out
    for text in ("restart service", "Connor", "Control",
                 "Izinkan sekali ini saja",
                 "Selalu izinkan, juga setelah Avelo dimulai lagi",
                 "Tolak"):
        assert text in out

    # Settings menu: ganti mode lalu kembali.
    answers = iter(["1", "", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    menu.do_settings()
    assert menu.agentctl.settings_data()["mode"] == "strict"
    out = capsys.readouterr().out
    assert "Jenis Izin:" in out and "Terhubung:" in out
