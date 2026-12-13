import os
from types import SimpleNamespace

import agent
import agentctl


BASE = r"C:\Users\Yudha\Videos\Agent 1.8.2"


def proc(pid, script, base=BASE):
    return {"pid": pid,
            "executable": base + r"\runtime\pythonw.exe",
            "command_line": '"%s\\runtime\\pythonw.exe" "%s\\%s"' % (base, base, script)}


def test_process_role_only_own_folder():
    assert agentctl.process_role(proc(10, "watchdog.py"), BASE) == "watchdog"
    assert agentctl.process_role(proc(11, "agent.py"), BASE) == "agent"
    assert agentctl.process_role(proc(12, "menu.py"), BASE) == "menu"
    other = proc(13, "watchdog.py", r"C:\Users\Yudha\Videos\Agent 1.8")
    assert agentctl.process_role(other, BASE) == ""
    unrelated = {"pid": 14, "executable": r"C:\Python\python.exe",
                 "command_line": "python other.py"}
    assert agentctl.process_role(unrelated, BASE) == ""


def test_stop_helpers_watchdog_first_and_verifies(monkeypatch):
    monkeypatch.setattr(agentctl, "BASE_DIR", agentctl.Path(BASE))
    state = {"procs": [proc(11, "agent.py"), proc(10, "watchdog.py"),
                       proc(99, "watchdog.py", r"C:\Other")]}
    killed = []

    def provider():
        return list(state["procs"])

    def terminate(pid):
        killed.append(pid)
        state["procs"] = [p for p in state["procs"] if p["pid"] != pid]
        return True

    result = agentctl.stop_own_helpers(timeout=2, processes_provider=provider,
                                       terminator=terminate)
    assert killed == [10, 11]
    assert result["remaining"] == []
    assert result["inventory_ok"] is True


def test_stop_helpers_reports_menu_and_stuck(monkeypatch):
    monkeypatch.setattr(agentctl, "BASE_DIR", agentctl.Path(BASE))
    procs = [proc(10, "watchdog.py"), proc(12, "menu.py")]
    result = agentctl.stop_own_helpers(timeout=1, processes_provider=lambda: list(procs),
                                       terminator=lambda pid: False)
    roles = {(item["role"], item["pid"]) for item in result["remaining"]}
    assert ("watchdog", 10) in roles
    assert ("menu", 12) in roles


def test_cmd_stop_stale_pid_not_killed(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(agentctl, "BASE_DIR", agentctl.Path(BASE))
    monkeypatch.setattr(agentctl, "PID_FILE", tmp_path / "agent.pid")
    monkeypatch.setattr(agentctl, "WATCHDOG_PID_FILE", tmp_path / "watchdog.pid")
    monkeypatch.setattr(agentctl, "STATE_FILE", tmp_path / "state.json")
    (tmp_path / "agent.pid").write_text("4242")
    # PID 4242 sekarang milik proses lain: inventaris tidak mengenalinya
    # sebagai helper folder ini, jadi tidak boleh dibunuh.
    monkeypatch.setattr(agentctl, "list_processes", lambda: [
        {"pid": 4242, "executable": r"C:\Python\python.exe",
         "command_line": "python unrelated.py"}])
    monkeypatch.setattr(agentctl, "stop_pid",
                        lambda pid: (_ for _ in ()).throw(AssertionError("killed stale pid")))
    assert agentctl.cmd_stop(SimpleNamespace(timeout=2)) == 0
    assert "tidak ada proses helper tersisa" in capsys.readouterr().out.lower()
    assert not (tmp_path / "agent.pid").exists()


def test_cmd_stop_inventory_failure_reports(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(agentctl, "PID_FILE", tmp_path / "agent.pid")
    monkeypatch.setattr(agentctl, "WATCHDOG_PID_FILE", tmp_path / "watchdog.pid")
    monkeypatch.setattr(agentctl, "STATE_FILE", tmp_path / "state.json")
    (tmp_path / "watchdog.pid").write_text(str(os.getpid()))
    monkeypatch.setattr(agentctl, "list_processes", lambda: None)
    assert agentctl.cmd_stop(SimpleNamespace(timeout=2)) == 1
    out = capsys.readouterr().out
    assert "watchdog PID %s" % os.getpid() in out
    assert "tidak dibunuh tanpa verifikasi" in out


def test_version_182():
    assert agent.VERSION == "1.9.0"
    assert agentctl.VERSION == "1.9.0"
