import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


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
        ("AGENT_REMOTE_PERMISSIONS_FILE", "permissions.json"),
        ("AGENT_REMOTE_TASKS_FILE", "tasks.json"),
    ]:
        monkeypatch.setenv(name, str(tmp_path / fname))
    (tmp_path / "config.json").write_text(
        json.dumps({"host": "127.0.0.1", "port": 8765}), encoding="utf-8")
    (tmp_path / "token.txt").write_text("test-token", encoding="utf-8")
    sys.modules.pop("agent", None)
    return importlib.import_module("agent")


def test_version_180(tmp_path, monkeypatch):
    agent = load_agent(tmp_path, monkeypatch)
    assert agent.VERSION == "1.9.7"
    ctl_text = (ROOT / "agentctl.py").read_text(encoding="utf-8")
    assert 'VERSION = "1.9.7"' in ctl_text


def test_batch_validation(tmp_path, monkeypatch):
    agent = load_agent(tmp_path, monkeypatch)
    actions = agent.validate_batch_actions([
        {"type": "click_element", "name_contains": "Apply"},
        {"type": "keys", "keys": ["ctrl", "a"]},
        {"type": "text", "value": "255.255.255.224"},
        {"type": "wait_ms", "ms": 100},
        {"type": "wait_ui", "screen_stable_ms": 500, "timeout_ms": 5000},
    ])
    assert [a["type"] for a in actions] == [
        "click_element", "keys", "text", "wait_ms", "wait_ui"]
    for bad in ([], [{"type": "shell"}], [{"type": "wait_ms", "ms": 999999}],
                [{"type": "keys", "keys": "enter"}]):
        try:
            agent.validate_batch_actions(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"batch invalid lolos: {bad}")


def test_batch_execute_mocked(tmp_path, monkeypatch):
    agent = load_agent(tmp_path, monkeypatch)
    calls = []
    monkeypatch.setattr(agent, "do_keyboard",
                        lambda req: calls.append((req.text, req.keys)) or {"ok": True})
    result = agent.execute_batch([
        {"type": "text", "value": "halo"},
        {"type": "keys", "keys": ["enter"]},
        {"type": "wait_ms", "ms": 1},
    ])
    assert result["ok"] is True
    assert result["completed"] == 3
    assert calls == [("halo", None), (None, ["enter"])]


def test_element_matching():
    ui = importlib.import_module("ui_automation")
    elements = [
        ui.normalize_element({"name": "Apply", "role": "Button",
                              "automation_id": "applyBtn",
                              "rect": {"left": 10, "top": 20, "right": 110, "bottom": 60},
                              "window_title": "Virtual Network Editor"}, 0),
        ui.normalize_element({"name": "Subnet mask", "role": "Edit",
                              "rect": {"left": 0, "top": 0, "right": 100, "bottom": 20}}, 1),
    ]
    assert elements[0]["center"] == {"x": 60, "y": 40}
    assert ui.match_elements(elements, {"name_contains": "app"})[0]["name"] == "Apply"
    assert ui.match_elements(elements, {"automation_id": "applybtn"})[0]["name"] == "Apply"
    assert ui.match_elements(elements, {"role": "edit"})[0]["name"] == "Subnet mask"
    assert ui.match_elements(elements, {"name": "Apply", "exact": True})[0]["id"] == elements[0]["id"]


def test_wait_logic_mock():
    ui = importlib.import_module("ui_automation")
    snapshots = [
        [ui.normalize_element({"name": "Loading"}, 0)],
        [ui.normalize_element({"name": "Apply"}, 0)],
    ]
    result = ui.wait_for_ui(
        {"element_name_contains": "Apply"}, timeout_ms=2000, poll_ms=50,
        tree_provider=lambda: snapshots.pop(0) if snapshots else
        [ui.normalize_element({"name": "Apply"}, 0)],
    )
    assert result["ok"] is True
    assert result["attempts"] == 2

    hashes = iter(["a", "b", "b", "b", "b"])
    stable = ui.wait_for_ui(
        {"screen_stable_ms": 100}, timeout_ms=2000, poll_ms=50,
        frame_hash_provider=lambda: next(hashes, "b"),
    )
    assert stable["ok"] is True


def test_live_frame_change_hash(tmp_path, monkeypatch):
    agent = load_agent(tmp_path, monkeypatch)
    changed, digest = agent.frame_changed("", b"frame-1")
    assert changed is True
    changed2, digest2 = agent.frame_changed(digest, b"frame-1")
    assert changed2 is False and digest2 == digest
    changed3, _ = agent.frame_changed(digest, b"frame-2")
    assert changed3 is True
