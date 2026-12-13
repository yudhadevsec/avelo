"""Watchdog Agent Remote Controller by yudhadevsec."""
from __future__ import annotations
import os, signal, subprocess, sys, time
from collections import deque
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent
AGENT = Path(os.environ.get("AGENT_REMOTE_AGENT_FILE", BASE_DIR / "agent.py"))
PID_FILE = Path(os.environ.get("AGENT_REMOTE_WATCHDOG_PID_FILE", BASE_DIR / "watchdog.pid"))
LOG_FILE = Path(os.environ.get("AGENT_REMOTE_WATCHDOG_LOG_FILE", BASE_DIR / "watchdog.log"))
STARTUP_LOG_FILE = Path(os.environ.get("AGENT_REMOTE_STARTUP_LOG_FILE", BASE_DIR / "startup.log"))
def log(message):
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as h:
            h.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    except OSError: pass

def hidden_subprocess_kwargs(is_windows=None):
    """Kwargs agar agent anak tidak memunculkan jendela console."""
    if is_windows is None:
        is_windows = os.name == "nt"
    if not is_windows:
        return {}
    kwargs = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    startupinfo_type = getattr(subprocess, "STARTUPINFO", None)
    if startupinfo_type is not None:
        startupinfo = startupinfo_type()
        startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0x00000001)
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        kwargs["startupinfo"] = startupinfo
    return kwargs
def python_exe():
    if os.name == "nt":
        candidate = Path(sys.executable).with_name("pythonw.exe")
        if candidate.exists(): return str(candidate)
    return sys.executable
def main():
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    restarts = deque(); child = None
    def _terminate(signum, frame):
        if child and child.poll() is None:
            child.terminate()
        raise KeyboardInterrupt
    try:
        signal.signal(signal.SIGTERM, _terminate)
    except (OSError, ValueError):
        pass
    try:
        while True:
            log("start agent")
            STARTUP_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with STARTUP_LOG_FILE.open("a", encoding="utf-8") as startup:
                startup.write("\n--- agent start %s ---\n" % time.strftime("%Y-%m-%d %H:%M:%S")); startup.flush()
                child = subprocess.Popen([python_exe(), str(AGENT)], cwd=str(BASE_DIR),
                    stdin=subprocess.DEVNULL, stdout=startup, stderr=subprocess.STDOUT,
                    **hidden_subprocess_kwargs())
                code = child.wait()
            log("agent berhenti, exit=%s" % code)
            if code == 0: return 0
            now = time.time()
            while restarts and restarts[0] <= now - 600: restarts.popleft()
            if len(restarts) >= 5:
                log("restart berhenti: terlalu sering crash. Lihat startup.log")
                return 1
            restarts.append(now); time.sleep(2)
    except KeyboardInterrupt:
        if child and child.poll() is None:
            child.terminate()
            try: child.wait(timeout=5)
            except subprocess.TimeoutExpired: child.kill()
        return 0
    finally:
        try:
            if PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                PID_FILE.unlink(missing_ok=True)
        except OSError: pass
if __name__ == "__main__":
    raise SystemExit(main())
