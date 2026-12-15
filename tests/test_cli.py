import importlib
import json
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_ctl(tmp_path, monkeypatch):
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
    (tmp_path / "config.json").write_text(json.dumps(
        {"host": "127.0.0.1", "port": 8765}), encoding="utf-8")
    (tmp_path / "token.txt").write_text("master-token", encoding="utf-8")
    sys.modules.pop("agentctl", None)
    sys.modules.pop("menu", None)
    return importlib.import_module("agentctl")


def test_port_busy_by_other_is_not_running(tmp_path, monkeypatch, capsys):
    ctl = load_ctl(tmp_path, monkeypatch)
    # Port menjawab HTTP tapi token beda (agent lama ProgramData).
    monkeypatch.setattr(ctl, "request", lambda *a, **k: (401, {}))
    monkeypatch.setattr(ctl, "port_listening", lambda host, port: True)
    probe = ctl.probe_status()
    assert probe["state"] == "other"
    assert ctl.cmd_status(type("A", (), {})()) == 1
    out = capsys.readouterr().out
    assert "RUNNING" not in out
    assert "8765" in out and "program lain" in out


def test_status_200_with_wrong_pid_is_other(tmp_path, monkeypatch):
    ctl = load_ctl(tmp_path, monkeypatch)
    (tmp_path / "agent.pid").write_text("111", encoding="utf-8")
    monkeypatch.setattr(ctl, "request", lambda *a, **k: (200, {
        "bind_host": "127.0.0.1", "port": 8765, "pid": 222, "is_admin": True}))
    monkeypatch.setattr(ctl, "port_listening", lambda host, port: True)
    assert ctl.probe_status()["state"] == "other"


def test_status_200_with_own_pid_is_running(tmp_path, monkeypatch):
    ctl = load_ctl(tmp_path, monkeypatch)
    (tmp_path / "agent.pid").write_text("111", encoding="utf-8")
    monkeypatch.setattr(ctl, "request", lambda *a, **k: (200, {
        "bind_host": "127.0.0.1", "port": 8765, "pid": 111, "is_admin": True}))
    monkeypatch.setattr(ctl, "port_listening", lambda host, port: True)
    probe = ctl.probe_status()
    assert probe["state"] == "running"
    assert probe["data"]["pid"] == 111


def test_port_listening_real_socket():
    ctl = importlib.import_module("agentctl")
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    try:
        assert ctl.port_listening("127.0.0.1", port) is True
    finally:
        srv.close()
    assert ctl.port_listening("127.0.0.1", port) is False


def test_menu_exit_stops_agent(tmp_path, monkeypatch):
    ctl = load_ctl(tmp_path, monkeypatch)
    menu = importlib.import_module("menu")
    calls = []
    monkeypatch.setattr(menu.agentctl, "cmd_stop",
                        lambda args: calls.append("stop") or 0)
    monkeypatch.setattr(menu.agentctl, "probe_status",
                        lambda: {"state": "stopped", "data": None})
    answers = iter(["16"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert menu.main() == 0
    assert calls == ["stop"]


def test_menu_header_and_choices(tmp_path, monkeypatch, capsys):
    load_ctl(tmp_path, monkeypatch)
    menu = importlib.import_module("menu")
    monkeypatch.setattr(menu.agentctl, "cmd_stop", lambda args: 0)
    monkeypatch.setattr(menu.agentctl, "probe_status",
                        lambda: {"state": "stopped", "data": None})
    monkeypatch.setattr(menu.agentctl, "header_info", lambda probe=None: {
        "status": "STOPPED", "address": "100.64.1.2", "port": 8765,
        "admin": True})
    answers = iter(["16"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    menu.main()
    out = capsys.readouterr().out
    assert "Avelo" in out
    assert "Status" in out and "STOPPED" in out
    assert "100.64.1.2:8765" in out
    assert "Admin" in out and "Ya" in out
    for label in [" 1. Start", " 2. Status", " 3. Stop", " 4. Pairing",
                  " 5. Guide", " 6. Dashboard Pemilik \u2605 PRO",
                  " 7. Lisensi", " 8. Keamanan",
                  " 9. Unduh Patch", "10. Bahasa / Language",
                  "11. Advanced Mode", "12. Profil",
                  "13. Agent Terhubung", "14. Syarat Penggunaan",
                  "15. Help", "16. Keluar",
                  "Account", "Free", "Koneksi belum siap", "Jenis Izin",
                  "Izin menunggu", "Mode", "Easy"]:
        assert label in out
    assert "Nyalakan Avelo supaya" not in out  # deskripsi di Help
    assert "Muse" not in out and "Connor" not in out


def test_start_bat_and_menu_ps1_static():
    bat = (ROOT / "Start.bat").read_text(encoding="utf-8", errors="replace")
    ps1 = (ROOT / "menu.ps1").read_text(encoding="utf-8", errors="replace")
    assert "menu.ps1" in bat
    assert "RunAs" in ps1  # UAC normal lewat PowerShell
    assert "runtime\\python.exe" in ps1
    assert "menu.py" in ps1
    for text in (bat, ps1):
        assert "ProgramData" not in text
        assert "ScheduledTask" not in text and "schtasks" not in text.lower()
        assert "Muse" not in text and "Connor" not in text


def test_no_gui_no_installer_files():
    names = {p.name.lower() for p in ROOT.iterdir()}
    assert "gui.py" not in names
    assert not any(n.endswith(".exe") for n in names)
    assert "start.bat" in names and "menu.ps1" in names and "menu.py" in names
