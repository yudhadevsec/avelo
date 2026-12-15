"""CLI lokal Avelo."""
from __future__ import annotations
import argparse, hashlib, re, ipaddress, json, os, secrets, socket, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

import avelo_core
import crypto_hardening
import i18n

def L(en, id_text):
    return en if i18n.language() == "en" else id_text


def friendly_date(value):
    """Satu format tanggal lisensi: 13 Jan 2027, 09:43 WIB."""
    return avelo_core.format_license_date(value)

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = Path(os.environ.get("AGENT_REMOTE_CONFIG", BASE_DIR / "config.json"))
TOKEN_FILE = Path(os.environ.get("AGENT_REMOTE_TOKEN_FILE", BASE_DIR / "token.txt"))
STATE_FILE = Path(os.environ.get("AGENT_REMOTE_STATE_FILE", BASE_DIR / "state.json"))
PID_FILE = Path(os.environ.get("AGENT_REMOTE_PID_FILE", BASE_DIR / "agent.pid"))
WATCHDOG_PID_FILE = Path(os.environ.get("AGENT_REMOTE_WATCHDOG_PID_FILE", BASE_DIR / "watchdog.pid"))
LOG_FILE = Path(os.environ.get("AGENT_REMOTE_LOG_FILE", BASE_DIR / "agent.log"))
STARTUP_LOG_FILE = Path(os.environ.get("AGENT_REMOTE_STARTUP_LOG_FILE", BASE_DIR / "startup.log"))
AUDIT_FILE = Path(os.environ.get("AGENT_REMOTE_AUDIT_FILE", BASE_DIR / "audit.jsonl"))
PAIRING_FILE = Path(os.environ.get("AGENT_REMOTE_PAIRING_FILE", BASE_DIR / "pairing.json"))
CLIENTS_FILE = Path(os.environ.get("AGENT_REMOTE_CLIENTS_FILE", BASE_DIR / "clients.json"))
PERMISSIONS_FILE = Path(os.environ.get("AGENT_REMOTE_PERMISSIONS_FILE", BASE_DIR / "permissions.json"))
TASKS_FILE = Path(os.environ.get("AGENT_REMOTE_TASKS_FILE", BASE_DIR / "tasks.json"))
WATCHDOG_FILE = Path(os.environ.get("AGENT_REMOTE_WATCHDOG_FILE", BASE_DIR / "watchdog.py"))
VERSION = "1.9.6"
PAIR_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ROLES = ("owner", "operator", "viewer", "auditor")
MODES = ("strict", "balanced", "free")
_cache = {}

def _cached(key, ttl, fn):
    now = time.monotonic()
    hit = _cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    value = fn()
    _cache[key] = (now, value)
    return value

def clear_cache():
    _cache.clear()

def hidden_subprocess_kwargs(is_windows=None):
    """Kwargs agar helper Windows tidak memunculkan jendela console."""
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


def read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def restrict(path):
    """Batasi file rahasia ke user ini, Administrators, SYSTEM. Best effort."""
    if os.name != "nt":
        try: path.chmod(0o600)
        except OSError: pass
        return
    user = os.environ.get("USERNAME", "")
    if not user or not path.exists():
        return
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r",
             "%s:(R,W)" % user, "Administrators:(F)", "SYSTEM:(F)"],
            capture_output=True, text=True, timeout=10, **hidden_subprocess_kwargs())
    except (OSError, subprocess.TimeoutExpired):
        pass

def is_admin():
    if os.name == "nt":
        try:
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False

def _detect_tailscale_ip_uncached():
    env_ip = os.environ.get("AGENT_REMOTE_TAILSCALE_IP", "").strip()
    candidates = [env_ip]
    for command in (["tailscale", "ip", "-4"], ["tailscale.exe", "ip", "-4"]):
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=2, **hidden_subprocess_kwargs())
            candidates += result.stdout.splitlines()
        except (OSError, subprocess.TimeoutExpired):
            pass
    for candidate in candidates:
        candidate = candidate.strip()
        try:
            if ipaddress.ip_address(candidate) in ipaddress.ip_network("100.64.0.0/10"):
                return candidate
        except ValueError:
            continue
    return ""

def detect_tailscale_ip():
    return _cached('tailscale', 30, _detect_tailscale_ip_uncached)

def configured_port():
    state, config = read_json(STATE_FILE), read_json(CONFIG_FILE)
    try:
        return int(state.get("port") or config.get("port") or 8765)
    except (TypeError, ValueError):
        return 8765

def port_listening(host, port):
    try:
        with socket.create_connection((host, int(port)), timeout=1):
            return True
    except OSError:
        return False

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    restrict(tmp)
    tmp.replace(path)
    restrict(path)

def init_config(owner_label="", allowed_ips=None):
    config = read_json(CONFIG_FILE)
    before = dict(config)
    # Config ada tapi tidak terbaca: jangan timpa dengan default.
    # Itu yang menghapus cdp_opt_in pemilik pada 15 Des 2026.
    unreadable = False
    if CONFIG_FILE.exists() and not config:
        try:
            unreadable = bool(CONFIG_FILE.read_text(
                encoding="utf-8-sig").strip() not in ("", "{}"))
        except OSError:
            unreadable = True
    config.setdefault("owner_label", owner_label)
    if owner_label: config["owner_label"] = owner_label
    config.setdefault("host", "auto"); config.setdefault("port", 8765)
    config.setdefault("allowed_ips", allowed_ips or [])
    if allowed_ips: config["allowed_ips"] = allowed_ips
    config.setdefault("allowed_roots", []); config.setdefault("idle_timeout_seconds", 600)
    for key in ("allowed_apps", "allowed_commands", "allowed_domains",
                "allowed_tools"):
        config.setdefault(key, [])
    config.setdefault("cdp_opt_in", False)
    config.setdefault("dev_mode", False)
    config.setdefault("cors_origins", ["http://127.0.0.1:8765", "http://localhost:8765"])
    # Tulis hanya bila memang berubah.
    if not unreadable and (config != before or not CONFIG_FILE.exists()):
        write_json(CONFIG_FILE, config)
    try:
        token = read_master_token()
    except Exception:
        token = "unreadable"
    if not token:
        write_master_token(secrets.token_urlsafe(32))
    return config

def read_master_token():
    if not TOKEN_FILE.exists():
        return ""
    return crypto_hardening.read_secret_text(
        TOKEN_FILE, restrict=restrict).strip()

def write_master_token(token):
    return crypto_hardening.write_secret_text(
        TOKEN_FILE, token, restrict=restrict)

def agent_urls():
    state, config = read_json(STATE_FILE), read_json(CONFIG_FILE)
    port = state.get("port") or config.get("port") or 8765
    hosts = []
    for host in (state.get("bind_host"), state.get("tailscale_ip"), config.get("host"), "127.0.0.1"):
        if not host or host in ("auto", "0.0.0.0"):
            continue
        if host not in hosts:
            hosts.append(host)
    if "127.0.0.1" not in hosts:
        hosts.append("127.0.0.1")
    return ["http://%s:%s" % (host, port) for host in hosts]

def agent_url():
    return agent_urls()[0]

def request(path, method="GET", body=None, timeout=0.6, base=None):
    try:
        token = read_master_token()
    except Exception:
        return 0, {"error": "token tidak bisa dibaca"}
    data = json.dumps(body).encode() if body is not None else None
    target = base or agent_url()
    # Bearer hanya ke loopback pemilik. Alamat lain signed HMAC,
    # token tidak dikirim di kabel.
    if any(host in target for host in
           ("://127.0.0.1", "://localhost", "://[::1]")):
        headers = {"Authorization": "Bearer " + token}
    else:
        headers = crypto_hardening.sign_headers(
            token, method, path, data or b"")
    headers.update({"Content-Type": "application/json",
                    "X-Agent-Name": "Owner",
                    "X-Agent-Task": "CLI lokal"})
    req = urllib.request.Request(target + path, data=data,
                                 method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        try: return exc.code, json.loads(exc.read().decode() or "{}")
        except ValueError: return exc.code, {}
    except (OSError, ValueError) as exc:
        return 0, {"error": str(exc)}

def pid_alive(pid):
    if pid <= 0: return False
    if os.name == "nt":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle: return False
            try:
                code = ctypes.c_ulong()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)): return False
                return code.value == 259  # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    try:
        os.kill(pid, 0); return True
    except OSError:
        return False

def read_pid(path):
    try: return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError): return 0

def stop_pid(pid):
    if not pid_alive(pid): return False
    if os.name == "nt":
        return subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, text=True, **hidden_subprocess_kwargs()).returncode == 0
    try:
        os.kill(pid, 15); return True
    except OSError:
        return False

def _norm_path_text(value):
    return str(value or "").replace("\\", "/").strip().strip('"').lower().rstrip("/")

def process_role(proc, base_dir=None):
    """Kenali helper milik folder ini dari executable dan command line."""
    base = _norm_path_text(base_dir or BASE_DIR)
    exe = _norm_path_text(proc.get("executable") or proc.get("ExecutablePath"))
    cmd = _norm_path_text(proc.get("command_line") or proc.get("CommandLine"))
    for role, script in (("watchdog", "watchdog.py"), ("agent", "agent.py"), ("menu", "menu.py")):
        script_path = base + "/" + script
        if script_path in cmd:
            return role
    # Runtime di folder ini saja tidak cukup: menu juga memakainya. Tanpa
    # nama script yang jelas, jangan sentuh proses itu.
    return ""

def list_processes():
    """Inventaris proses. Windows lewat CIM tersembunyi, Linux lewat /proc."""
    if os.name == "nt":
        script = ("Get-CimInstance Win32_Process | Select-Object ProcessId,ExecutablePath,CommandLine "
                  "| ConvertTo-Json -Compress")
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                 "-ExecutionPolicy", "Bypass", "-Command", script],
                capture_output=True, text=True, timeout=20, **hidden_subprocess_kwargs())
            if result.returncode != 0 or not result.stdout.strip():
                return None
            data = json.loads(result.stdout)
            if isinstance(data, dict):
                data = [data]
            return [{"pid": int(item.get("ProcessId") or 0),
                     "executable": item.get("ExecutablePath") or "",
                     "command_line": item.get("CommandLine") or ""} for item in data]
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None
    processes = []
    proc_root = Path("/proc")
    if not proc_root.exists():
        return None
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmd = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
            exe = os.readlink(entry / "exe")
        except OSError:
            continue
        processes.append({"pid": int(entry.name), "executable": exe, "command_line": cmd})
    return processes

def own_helper_processes(processes=None, base_dir=None, exclude_pid=None):
    if processes is None:
        processes = list_processes()
    if processes is None:
        return None
    exclude_pid = os.getpid() if exclude_pid is None else exclude_pid
    found = []
    for proc in processes:
        pid = int(proc.get("pid") or 0)
        if not pid or pid == exclude_pid:
            continue
        role = process_role(proc, base_dir)
        if role:
            found.append({**proc, "pid": pid, "role": role})
    order = {"watchdog": 0, "agent": 1, "menu": 2}
    return sorted(found, key=lambda item: (order.get(item["role"], 9), item["pid"]))

def wait_pid_exit(pid, timeout=5):
    deadline = time.time() + max(0, timeout)
    while time.time() < deadline:
        if not pid_alive(pid):
            return True
        time.sleep(0.1)
    return not pid_alive(pid)

def terminate_pid(pid, timeout=5):
    if not pid_alive(pid):
        return True
    stop_pid(pid)
    if wait_pid_exit(pid, timeout):
        return True
    if os.name != "nt":
        try:
            os.kill(pid, 9)
        except OSError:
            pass
        return wait_pid_exit(pid, 2)
    return False

def stop_own_helpers(timeout=10, processes_provider=None, terminator=None):
    """Matikan watchdog lalu agent milik folder ini, tunggu, lalu verifikasi.

    PID file hanya petunjuk. Proses hanya disentuh bila command line-nya
    menunjuk agent.py/watchdog.py di folder ini, jadi PID basi yang sudah
    dipakai proses lain tidak ikut terbunuh. Menu lain dilaporkan sebagai
    sisa, tidak dibunuh.
    """
    provider = processes_provider or list_processes
    terminate = terminator or terminate_pid
    deadline = time.time() + max(1, timeout)
    stopped = []
    inventory_ok = True
    while True:
        processes = provider()
        if processes is None:
            inventory_ok = False
            break
        helpers = own_helper_processes(processes)
        targets = [item for item in helpers if item["role"] in ("watchdog", "agent")]
        if not targets:
            remaining = helpers
            break
        for item in targets:
            if terminate(item["pid"]):
                stopped.append(item)
        if time.time() >= deadline:
            processes = provider()
            remaining = own_helper_processes(processes) if processes is not None else targets
            break
        time.sleep(0.2)
    if not inventory_ok:
        # Inventaris gagal: jangan bunuh PID yang tidak terverifikasi.
        remaining = []
        for path, role in ((WATCHDOG_PID_FILE, "watchdog"), (PID_FILE, "agent")):
            pid = read_pid(path)
            if pid and pid_alive(pid):
                remaining.append({"pid": pid, "role": role, "command_line": "", "executable": ""})
    return {"stopped": stopped, "remaining": remaining, "inventory_ok": inventory_ok}


def clean_runtime_files():
    for path in (PID_FILE, WATCHDOG_PID_FILE, STATE_FILE):
        try: path.unlink(missing_ok=True)
        except OSError: pass

def _probe_status_uncached():
    """Bedakan agent CLI ini, agent lama/proses lain di port yang sama, dan mati.

    state: running | other | not_answering | stopped
    """
    state = read_json(STATE_FILE)
    own_pid = read_pid(PID_FILE) or int(state.get("pid") or 0)
    for base in agent_urls():
        code, data = request("/status", base=base)
        if code == 200:
            pid = int(data.get("pid") or 0)
            if pid and own_pid and pid == own_pid:
                return {"state": "running", "data": data}
            if not pid and own_pid and pid_alive(own_pid):
                # Agent lama tanpa field pid, tapi pid file CLI ini hidup.
                return {"state": "running", "data": data}
            return {"state": "other", "data": data}
        if code in (401, 403):
            # Ada agent yang menjawab, tapi token beda: agent lama.
            return {"state": "other", "data": None}
    port = configured_port()
    hosts = []
    for host in (detect_tailscale_ip(), state.get("bind_host"), "127.0.0.1"):
        if host and host not in hosts:
            hosts.append(host)
    listening = any(port_listening(host, port) for host in hosts)
    if pid_alive(own_pid) or pid_alive(read_pid(WATCHDOG_PID_FILE)):
        return {"state": "not_answering", "data": None}
    if listening:
        return {"state": "other", "data": None}
    return {"state": "stopped", "data": None}

def probe_status():
    return _cached('probe', 1.5, _probe_status_uncached)

def status_data():
    probe = probe_status()
    return probe["data"] if probe["state"] == "running" else None

def color_status(label, env=None, is_tty=None):
    """RUNNING hijau cerah, STOPPED merah cerah, ANSI true colour.

    Hormati NO_COLOR dan TERM=dumb. Output bukan terminal tetap
    polos supaya log dan pipe bersih dari escape.
    """
    environ = os.environ if env is None else env
    if "NO_COLOR" in environ or environ.get("TERM") == "dumb":
        return label
    if is_tty is None:
        is_tty = getattr(sys.stdout, "isatty", lambda: False)()
    if not is_tty:
        return label
    colors = {"RUNNING": "0;230;118", "STOPPED": "255;82;82",
              "TIDAK MENJAWAB": "255;193;7"}
    color = colors.get(label)
    if not color:
        return label
    return "\033[1;38;2;%sm%s\033[0m" % (color, label)

def color_text(label, color, env=None, is_tty=None, bold=True):
    """Teks berwarna cerah dan bold, hormati NO_COLOR."""
    environ = os.environ if env is None else env
    if "NO_COLOR" in environ or environ.get("TERM") == "dumb":
        return label
    if is_tty is None:
        is_tty = getattr(sys.stdout, "isatty", lambda: False)()
    if not is_tty:
        return label
    weight = "1;" if bold else ""
    return "\033[%s38;2;%sm%s\033[0m" % (weight, color, label)


def bold_text(label, env=None, is_tty=None):
    return color_text(label, "255;255;255", env=env, is_tty=is_tty)


def header_info(probe=None):
    probe = probe or probe_status()
    data = probe.get("data") or {}
    state = read_json(STATE_FILE)
    address = data.get("bind_host") or detect_tailscale_ip() \
        or state.get("bind_host") or "127.0.0.1"
    label = {"running": "RUNNING", "other": "STOPPED",
             "not_answering": "TIDAK MENJAWAB", "stopped": "STOPPED"}[probe["state"]]
    return {"status": label, "address": address,
            "port": data.get("port") or configured_port(),
            "admin": is_admin(), "probe": probe,
            "mode": data.get("permission_mode") or settings_data().get("mode"),
            "pending_approvals": data.get("pending_approvals")}

def print_running(data):
    print("Status:", color_status("RUNNING"))
    print("%s: %s:%s" % (L("Address", "Alamat"), data.get("bind_host"), data.get("port")))
    print("Admin:", L("Yes", "Ya") if data.get("is_admin") else L("No", "Tidak"))
    if data.get("warning"): print(L("Warning:", "Peringatan:"), data["warning"])

def audit_local(action, detail=""):
    entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "action": action, "agent": "Owner", "task": "menu lokal",
             "source": "local", "detail": detail, "result": "ok"}
    try:
        with AUDIT_FILE.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _permission_store():
    import rbac
    return rbac.PermissionStore(PERMISSIONS_FILE)


# Nama yang dilihat user. Kunci internal owner, operator, viewer,
# auditor tetap dipakai API dan log, tidak ditampilkan di menu.
ROLE_LABEL = {
    "owner": "Full Access",
    "operator": "Control",
    "viewer": "View Only",
    "auditor": "Log Only",
}
ROLE_PLAIN = {
    "id": {
        "owner": "Full Access: boleh semua, termasuk mengatur izin",
        "operator": "Control: boleh mengendalikan layar dan menjalankan perintah",
        "viewer": "View Only: hanya boleh melihat status dan layar",
        "auditor": "Log Only: hanya boleh melihat status, catatan, dan laporan",
    },
    "en": {
        "owner": "Full Access: everything, including permission settings",
        "operator": "Control: control the screen and run commands",
        "viewer": "View Only: view status and screen only",
        "auditor": "Log Only: view status, logs, and reports only",
    },
}
ROLE_ALIASES = {
    "owner": "owner", "full": "owner", "full-access": "owner",
    "full_access": "owner", "fullaccess": "owner",
    "operator": "operator", "control": "operator",
    "viewer": "viewer", "view": "viewer", "view-only": "viewer",
    "view_only": "viewer", "viewonly": "viewer",
    "auditor": "auditor", "log": "auditor", "log-only": "auditor",
    "log_only": "auditor", "logonly": "auditor",
}
MODE_PLAIN = {
    "id": {
        "strict": "Strict: selalu minta izin dulu untuk aksi berisiko",
        "balanced": "Balanced: aksi biasa langsung jalan, aksi berisiko "
                    "minta izin dulu, aksi berbahaya ditolak",
        "free": "Free: semua aksi yang diizinkan langsung jalan, "
                "aksi berbahaya tetap ditolak",
    },
    "en": {
        "strict": "Strict: always ask first for risky actions",
        "balanced": "Balanced: normal actions run, risky actions ask "
                    "first, dangerous actions are denied",
        "free": "Free: allowed actions run at once, "
                "dangerous actions are still denied",
    },
}


def normalize_role(role):
    """Nama level akses user atau kunci internal menjadi kunci internal."""
    return ROLE_ALIASES.get(str(role or "operator").strip().lower())


def role_label(role):
    """Nama level akses yang familiar untuk menu."""
    return ROLE_LABEL.get(normalize_role(role) or "", "Control")


def role_plain(role):
    """Level akses dengan penjelasan sederhana satu baris."""
    return ROLE_PLAIN[i18n.language()].get(normalize_role(role) or "operator")


def mode_label(mode):
    """Nama Jenis Izin saja, tanpa penjelasan, untuk menu utama."""
    return {"strict": "Strict", "balanced": "Balanced",
            "free": "Free"}.get(str(mode or "balanced").lower(), "Balanced")


def mode_plain(mode):
    """Jenis Izin dengan penjelasan sederhana satu baris."""
    return MODE_PLAIN[i18n.language()].get(
        str(mode or "balanced").lower(),
        str(mode or "Balanced").capitalize())


def action_plain(action_type):
    """Jenis aksi dalam bahasa sehari-hari untuk menu izin."""
    kind = str(action_type or "").lower()
    rules = [
        ("service", "mengatur layanan Windows"),
        ("shell", "menjalankan perintah"),
        ("command", "menjalankan perintah"),
        ("process", "mengatur program yang jalan"),
        ("kill", "menghentikan program"),
        ("file", "mengubah file"),
        ("upload", "mengirim file"),
        ("network", "mengatur jaringan"),
        ("firewall", "mengatur firewall"),
        ("gui", "mengendalikan layar"),
        ("click", "mengendalikan layar"),
        ("mouse", "mengendalikan layar"),
        ("keyboard", "mengendalikan layar"),
        ("screenshot", "melihat layar"),
        ("stop", "menghentikan Avelo"),
    ]
    for marker, label in rules:
        if marker in kind:
            return label
    return "aksi %s" % (action_type or "lainnya")


def settings_data():
    """Setting dari agent bila jalan, else dari file lokal, dengan cache singkat."""
    return _cached("settings", 1.5, _settings_data_uncached)


def _settings_data_uncached():
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    code, data = request("/settings", base="http://127.0.0.1:%s" % port)
    if code == 200 and data.get("mode"):
        return data
    return _permission_store().settings()


def set_permission_mode(mode):
    clear_cache()
    mode = str(mode or "").strip().lower()
    if mode not in MODES:
        print("Jenis Izin tidak dikenal. Pilih Strict, Balanced, atau Free.")
        return 2
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    code, data = request("/settings/mode", "POST", {"mode": mode},
                         base="http://127.0.0.1:%s" % port)
    if code != 200:
        _permission_store().set_mode(mode)
        audit_local("settings.mode", "mode=%s via=menu" % mode)
    print("Jenis Izin sekarang:", mode_plain(mode))
    return 0


def revoke_forever(role="", action_type="", all_grants=False):
    clear_cache()
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    code, data = request("/settings/revoke-forever", "POST",
                         {"role": role, "action_type": action_type,
                          "all": bool(all_grants)},
                         base="http://127.0.0.1:%s" % port)
    if code != 200:
        data = _permission_store().revoke_forever(
            "" if all_grants else role, "" if all_grants else action_type)
        audit_local("settings.revoke_forever",
                    "role=%s action_type=%s removed=%s via=menu" % (
                        role, action_type, data.get("removed")))
    print("Izin tetap dicabut:", data.get("removed", 0))
    return 0


def clear_session_grants():
    clear_cache()
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    code, data = request("/settings/clear-session", "POST", {},
                         base="http://127.0.0.1:%s" % port)
    if code != 200:
        print("Avelo belum jalan. Izin sementara hanya berlaku selama Avelo jalan.")
        return 1
    print("Izin sementara dihapus:", data.get("removed", 0))
    return 0


def client_roles():
    clients = read_json(CLIENTS_FILE).get("clients") or []
    result = []
    for client in clients:
        if isinstance(client, dict):
            result.append({
                "id": client.get("id"), "name": client.get("name"),
                "role": client.get("role") or "operator",
                "scopes": client.get("scopes"),
                "disabled": bool(client.get("disabled")),
            })
    return result


def pending_approvals():
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    code, data = request("/approvals/pending", base="http://127.0.0.1:%s" % port)
    if code == 200:
        return data.get("approvals") or []
    now = time.time()
    result = []
    for approval in read_json(TASKS_FILE).get("approvals") or []:
        if isinstance(approval, dict) and approval.get("status") == "pending":
            item = {k: v for k, v in approval.items()
                    if k not in ("token_hash", "pin")}
            item["remaining_seconds"] = max(
                0, int(float(approval.get("expires_at_ts") or 0) - now))
            result.append(item)
    return result


def decide_approval(approval_id, decision, pin=""):
    if decision in ("always_allow", "always_allow_forever"):
        print_warning("warn_always_allow")
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    code, data = request(
        "/approvals/%s/decide-local" % approval_id, "POST",
        {"decision": decision, "decided_by": "Owner", "pin": pin},
        base="http://127.0.0.1:%s" % port)
    if code == 200:
        approval = data.get("approval") or {}
        labels = {"allow_once": L("allowed this once", "diizinkan sekali ini saja"),
                  "always_allow": L("always allowed while Avelo runs", "selalu diizinkan selama Avelo jalan"),
                  "always_allow_forever": L("always allowed", "selalu diizinkan"),
                  "deny": L("denied", "ditolak")}
        print(L("Permission request %s.", "Permintaan izin %s.") % labels.get(
            approval.get("decision"), approval.get("status")))
        return 0
    print(L("Decision failed:", "Keputusan gagal:"), data.get("detail") or code or L("agent is not running", "agent belum jalan"))
    return 1


def print_settings():
    data = settings_data()
    print(L("Permission Type:", "Jenis Izin:"), mode_plain(data.get("mode")))
    print()
    print(L("Temporary permissions:", "Izin sementara:"))
    grants = data.get("always_allow") or []
    if grants:
        for item in grants:
            print(L("- %s may %s", "- %s boleh %s") % (
                role_label(item.get("role")),
                action_plain(item.get("action_type"))))
    else:
        print(L("- None.", "- Tidak ada."))
    print(L("Permanent permissions:", "Izin tetap:"))
    grants = data.get("always_allow_forever") or []
    if grants:
        for index, item in enumerate(grants, 1):
            print(L("%d. %s may %s, granted by %s", "%d. %s boleh %s, diberikan oleh %s") % (
                index, role_label(item.get("role")),
                action_plain(item.get("action_type")),
                item.get("granted_by") or "Owner"))
    else:
        print(L("- None.", "- Tidak ada."))
    print()
    print(L("Connected:", "Terhubung:"))
    clients = client_roles()
    if clients:
        for item in clients:
            print("- %s, %s%s" % (
                item.get("name"), role_plain(item.get("role")),
                L(", disabled", ", sedang dimatikan") if item.get("disabled") else ""))
    else:
        print(L("- None yet. Use the Pairing menu.", "- Belum ada. Pakai menu Pairing."))
    return data

def cmd_settings(args):
    if getattr(args, "mode", ""):
        return set_permission_mode(args.mode)
    if getattr(args, "revoke_all", False):
        return revoke_forever(all_grants=True)
    if getattr(args, "revoke", ""):
        role, _, action_type = args.revoke.partition(":")
        return revoke_forever(role.strip(), action_type.strip())
    if getattr(args, "clear_session", False):
        return clear_session_grants()
    print_settings()
    return 0


def security_mode_state():
    """Mode Keamanan efektif plus tier, untuk menu dan CLI."""
    import license_client
    info = license_client.status()
    state = avelo_core.effective_security_mode(info.get("tier"))
    state["plan"] = info.get("plan")
    return state


def set_security_mode(mode, confirmed=False, input_fn=None):
    """Ubah mode Keamanan dari laptop pemilik.

    Bebas hanya Pro/Team. Peringatan dan konfirmasi y/N wajib,
    kecuali confirmed eksplisit dari pemanggil lokal. Agent
    yang jalan dicoba dulu lewat loopback supaya auditnya
    satu jalur; agent mati berarti profil lokal langsung.
    """
    import license_client
    mode = str(mode or "").strip().lower()
    if mode not in avelo_core.SECURITY_MODES:
        print(L("Unknown Security Mode. Choose strict, balanced, "
                "or free.",
                "Mode Keamanan tidak dikenal. Pilih strict, "
                "balanced, atau free."))
        return 2
    info = license_client.status()
    tier = str(info.get("tier") or "free").lower()
    if mode == "free" and tier not in ("pro", "team"):
        print(i18n.t("security_free_locked"))
        print(i18n.t("next_step") + ":", i18n.t("pro_activate"))
        return 2
    if mode == "free" and not confirmed:
        print_warning("security_warn_free")
        profile = avelo_core.active_profile()
        full = profile.get("role") == "owner" or any(
            client.get("role") == "owner"
            and not client.get("disabled")
            for client in client_roles())
        if full:
            print_warning("security_warn_full_access")
        answer = (input_fn or input)(
            i18n.t("security_free_q")).strip().lower()
        if answer not in ("y", "yes", "ya"):
            print(i18n.t("cancelled"))
            return 1
        confirmed = True
    port = read_json(STATE_FILE).get("port") \
        or read_json(CONFIG_FILE).get("port") or 8765
    code, data = request(
        "/security-mode", "POST",
        {"mode": mode, "confirmed": bool(confirmed)},
        base="http://127.0.0.1:%s" % port)
    if code == 200:
        result = data
    elif code in (400, 402, 403):
        detail = data.get("detail") or {}
        error = detail.get("error") if isinstance(detail, dict) \
            else str(detail)
        if error == "security_mode_team_locked":
            print(i18n.t("security_team_locked"))
        elif error == "security_mode_pro_required":
            print(i18n.t("security_free_locked"))
            print(i18n.t("next_step") + ":",
                  i18n.t("pro_activate"))
        else:
            print(L("Security Mode failed:", "Mode Keamanan gagal:"),
                  error or code)
        return 2
    else:
        try:
            result = avelo_core.set_security_mode(
                mode, tier=tier, confirmed=bool(confirmed))
        except ValueError as exc:
            if str(exc) == "security_mode_team_locked":
                print(i18n.t("security_team_locked"))
            elif str(exc) == "security_mode_pro_required":
                print(i18n.t("security_free_locked"))
            else:
                print(i18n.t("invalid"))
            return 2
        audit_local("security_mode.change",
                    "mode=%s previous=%s tier=%s via=cli" % (
                        result["mode"], result["previous"], tier))
    print(i18n.t("security_saved") % avelo_core.security_mode_label(
        result["mode"], i18n.language()))
    return 0


def cmd_security_mode(args, input_fn=None):
    mode = getattr(args, "mode", "") or ""
    if not mode:
        state = security_mode_state()
        print("%s: %s" % (
            i18n.t("security_current"),
            avelo_core.security_mode_label(state["mode"],
                                          i18n.language())))
        print("Account:", state.get("plan") or "")
        if state["team_locked"]:
            print(i18n.t("security_team_locked"))
        return 0
    return set_security_mode(
        mode, confirmed=bool(getattr(args, "yes", False)),
        input_fn=input_fn)


def cmd_approvals(args):
    approvals = pending_approvals()
    if not approvals:
        print(L("No pending permission requests.", "Tidak ada permintaan izin menunggu."))
        return 0
    for item in approvals:
        print(L("- Request %s from %s, %s, %d seconds left", "- Permintaan %s dari %s, %s, sisa %d detik") % (
            item.get("id"), item.get("requested_by"),
            role_plain(item.get("role")),
            int(item.get("remaining_seconds") or 0)))
        print(L("  Requested:", "  Yang diminta:"), str(item.get("action") or "")[:200])
    return 0


def cmd_approve(args):
    if getattr(args, "native", False):
        import safety
        answer = safety.native_approval(
            "Avelo",
            L("Approve request %s?" % args.approval_id,
              "Setujui permintaan %s?" % args.approval_id))
        if answer is None:
            print(L("Native dialog unavailable. Use the menu.",
                    "Dialog native tidak tersedia. Pakai menu."))
            return 2
        args.decision = "allow_once" if answer else "deny"
    return decide_approval(args.approval_id, args.decision, args.pin)



def print_warning(key):
    """Peringatan kuning terbungkus selebar terminal."""
    import shutil
    import textwrap
    width = min(110, max(60, shutil.get_terminal_size(
        (88, 24)).columns - 2))
    for line in textwrap.wrap(i18n.t(key), width) or [i18n.t(key)]:
        print(color_text(line, "255;193;7"))

def doctor_checks(probes=None, process_label="menu"):
    """Doctor: Guide plus lisensi, emergency, allowlist, MCP."""
    import license_client
    import safety
    result = guide_checks(probes)
    checks = list(result.get("checks") or [])
    info = license_client.status()
    checks.append(_guide_check(
        "Account", True, avelo_core.plan_label(info["tier"]),
        L("Activate in the License menu.",
          "Aktifkan di menu Lisensi.")))
    emergency_file = BASE_DIR / "emergency-stop.json"
    stop = safety.EmergencyStop(emergency_file)
    security = avelo_core.effective_security_mode(info["tier"])
    checks.append(_guide_check(
        L("Security Mode", "Mode Keamanan"), True,
        avelo_core.security_mode_label(security["mode"],
                                      i18n.language()),
        L("Change it in the Security menu.",
          "Ubah di menu Keamanan.")))
    checks.append(_guide_check(
        "Emergency stop", not stop.active,
        safety.HOTKEY_LABEL,
        L("Clear it in the Advanced menu on this laptop.",
          "Bersihkan di menu Advanced laptop ini.")))
    try:
        config = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        config = {}
    # Folder memakai root efektif yang sama dengan agent, jadi
    # Doctor tidak menulis 0/5 padahal file_roots ada 3 folder.
    roots = config.get("allowed_roots") or []
    if not roots:
        home = Path.home()
        roots = [str(home / name) for name in
                 ("Documents", "Downloads", "Desktop")
                 if (home / name).exists()] or [str(home)]
    summary = safety.allowlist_summary(config, effective_roots=roots)
    configured = sum(1 for value in summary.values() if value)
    checks.append(_guide_check(
        "Allowlist", True,
        "%d/5 %s, %d %s" % (configured, L("configured", "diatur"),
                             summary.get("folder") or 0,
                             L("folder" if summary.get("folder") == 1
                               else "folders", "folder")),
        L("Optional. Set allowed_apps, allowed_commands, "
          "allowed_domains, allowed_tools in config.json.",
          "Opsional. Atur allowed_apps, allowed_commands, "
          "allowed_domains, allowed_tools di config.json.")))
    rss = avelo_core.process_rss_mb()
    # RAM proses ini saja: menu dan agent proses berbeda, angka
    # keduanya beda dan harus berlabel supaya tidak dikira bocor.
    checks.append(_guide_check(
        "RAM", rss < 250,
        "%s: %.1f MB" % (process_label, rss) if rss else "-",
        L("Restart Avelo if RAM keeps growing.",
          "Restart Avelo bila RAM terus naik.")))
    checks.append(_guide_check(
        L("Local MCP", "MCP lokal"),
        (BASE_DIR / "avelo_mcp.py").exists(),
        "avelo_mcp.py",
        L("Reinstall Avelo.", "Pasang ulang Avelo.")))
    checks.append(_guide_check(
        "Request signing", True,
        "HMAC-SHA256",
        L("Update the official client.", "Perbarui client resmi.")))
    dpapi = crypto_hardening.dpapi_status()
    checks.append(_guide_check(
        "DPAPI", dpapi["available"], dpapi["detail"],
        L("Windows DPAPI protects licence and master token. "
          "Fallback is a permission-restricted file.",
          "DPAPI Windows melindungi lisensi dan token master. "
          "Fallback file terbatasi izin.")))
    integrity = crypto_hardening.integrity_status(BASE_DIR)
    checks.append(_guide_check(
        L("Integrity", "Integritas"), integrity["ok"],
        integrity["detail"],
        L("Reinstall the official Avelo package.",
          "Pasang ulang paket resmi Avelo.")))
    state = read_json(STATE_FILE)
    bind_mode = state.get("bind_mode") or ""
    checks.append(_guide_check(
        "Transport", bind_mode == "tailscale",
        "Tailscale WireGuard" if bind_mode == "tailscale"
        else (bind_mode or L("agent not running",
                             "agent belum jalan")),
        L("Start Avelo on Tailscale.", "Jalankan Avelo di Tailscale.")))
    ready = all(check.get("ok") for check in checks)
    return {"ok": ready, "ready": ready, "checks": checks,
            "account": info["tier"],
            "summary": "Ready to set" if ready else
            L("%d of %d checks not passed.",
              "%d dari %d cek belum lulus.") % (
                sum(1 for c in checks if not c.get("ok")), len(checks))}


def cmd_doctor(args):
    result = doctor_checks(process_label=getattr(
        args, "process_label", "agentctl"))
    print_guide(result, title="Doctor Avelo",
                is_tty=getattr(args, "is_tty", None))
    print("Account:", avelo_core.plan_label(result["account"]))
    return 0 if result["ready"] else 1


def cmd_emergency(args):
    import safety
    stop = safety.EmergencyStop(BASE_DIR / "emergency-stop.json")
    if getattr(args, "clear", False):
        status = stop.clear()
        print(L("Emergency stop cleared.",
                "Emergency stop dibersihkan."))
    else:
        status = stop.trigger("menu")
        print(L("Emergency stop active. Hotkey: ",
                "Emergency stop aktif. Hotkey: ")
              + safety.HOTKEY_LABEL)
    audit_local("emergency_stop", str(status.get("active")))
    return 0


def firewall_rule_ok(port=None, runner=None):
    """Cek aturan firewall Avelo. Hanya Windows yang bisa membuktikan."""
    if os.name != "nt":
        return False, L("Can only be checked on Windows.",
                        "Hanya bisa dicek di Windows.")
    run = runner or (lambda cmd: subprocess.run(
        cmd, capture_output=True, text=True, timeout=15,
        **hidden_subprocess_kwargs()))
    try:
        result = run(["netsh", "advfirewall", "firewall", "show", "rule",
                      "name=Avelo"])
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, L("Firewall check failed: %s",
                        "Cek firewall gagal: %s") % exc
    text = (result.stdout or "") + (result.stderr or "")
    if result.returncode != 0 or "Avelo" not in text:
        return False, L("Not set up yet.", "Belum ada.")
    if port and str(port) not in text:
        return False, L(
            "Firewall rule exists, but port %s could not be read.",
            "Aturan firewall ada, tapi port %s tidak terbaca.") % port
    return True, L("Ready.", "Siap.")


def _guide_check(name, ok, detail, fix):
    return {"name": name, "ok": bool(ok), "detail": str(detail or ""),
            "fix": "" if ok else str(fix or "")}


def guide_checks(probes=None):
    """Cek kesiapan Avelo. probes bisa disuntik untuk tes.

    Kunci probes: admin, tailscale_ip, probe, firewall, clients,
    mode, ocr, ui. Nilai bawaan membaca mesin ini.
    """
    probes = probes or {}
    admin = probes.get("admin", is_admin())
    tailscale_ip = probes.get("tailscale_ip", detect_tailscale_ip())
    probe = probes.get("probe") or probe_status()
    data = probe.get("data") or {}
    port = data.get("port") or configured_port()
    address = data.get("bind_host") or tailscale_ip or ""
    if "firewall" in probes:
        firewall_ok, firewall_detail = probes["firewall"]
    else:
        firewall_ok, firewall_detail = firewall_rule_ok(port)
    clients = probes.get("clients", client_roles())
    mode = probes.get("mode") or settings_data().get("mode") or ""
    if "ocr" in probes:
        ocr = probes["ocr"]
    else:
        try:
            import ocr_windows
            ocr = ocr_windows.ocr_status()
        except Exception as exc:
            ocr = {"available": False, "reason": str(exc)}
    if "ui" in probes:
        ui = probes["ui"]
    else:
        try:
            import ui_automation
            ui = ui_automation.ui_status()
        except Exception as exc:
            ui = {"available": False, "reason": str(exc)}
    roles = sorted({str(c.get("role") or "operator") for c in clients})
    checks = [
        _guide_check("Admin", admin,
                     L("Yes.", "Ya.") if admin
                     else L("Not yet.", "Belum."),
                     L("Close the menu, open Start.bat, click Yes.", "Tutup menu, buka Start.bat, klik Yes.")),
        _guide_check("Tailscale", bool(tailscale_ip),
                     "%s." % tailscale_ip if tailscale_ip
                     else L("Not connected.", "Belum terhubung."),
                     L("Open Tailscale and sign in.", "Buka Tailscale dan login.")),
        _guide_check(L("Address", "Alamat"), bool(address and port),
                     "%s:%s" % (address, port) if address
                     else L("Address unknown.", "Alamat belum diketahui."),
                     L("Choose Start, then check again.", "Pilih Start, lalu cek lagi.")),
        _guide_check(L("Avelo running", "Avelo berjalan"), probe.get("state") == "running",
                     L("RUNNING, version %s.", "RUNNING, versi %s.") % data.get("version")
                     if probe.get("state") == "running"
                     else L("Not running.", "Belum berjalan."),
                     L("Choose Start. If it fails, open Advanced Mode, then Logs.", "Pilih Start. Bila gagal, buka Advanced Mode lalu Logs.")),
        _guide_check("Firewall", firewall_ok, firewall_detail,
                     L("Choose Start as administrator.", "Pilih Start sebagai administrator.")),
        _guide_check("Pairing", bool(clients),
                     L("%d connected.", "%d sudah terhubung.") % len(clients) if clients
                     else L("None connected yet.", "Belum ada yang terhubung."),
                     L("Choose 4. Pairing, then share the code.", "Pilih 4. Pairing, lalu beri kodenya.")),
        _guide_check(L("Access Level", "Level Akses"), bool(roles) and all(r in ROLES for r in roles),
                     "%s." % "; ".join(role_label(r) for r in roles) if roles
                     else L("None connected yet.", "Belum ada yang terhubung."),
                     L("Choose Pairing, then set the Access Level.", "Pilih Pairing, lalu tentukan Level Akses.")),
        _guide_check(L("Permission Type", "Jenis Izin"), mode in MODES,
                     mode_plain(mode) + "." if mode in MODES
                     else L("Unknown Permission Type: %s", "Jenis Izin tidak dikenal: %s") % mode,
                     L("Open Advanced Mode, then Permission Settings.", "Buka Advanced Mode, lalu Pengaturan Izin.")),
        _guide_check(L("Read screen text", "Baca teks layar"), bool(ocr.get("available")),
                     L("Ready, language %s.", "Siap, bahasa %s.") % ocr.get("language")
                     if ocr.get("available")
                     else str(ocr.get("reason") or L("OCR is not ready.", "OCR belum siap.")),
                     L("Install a Windows OCR language, then check again.", "Pasang bahasa OCR Windows, lalu cek lagi.")),
        _guide_check(L("Read display", "Baca tampilan"), bool(ui.get("available")),
                     L("Ready.", "Siap.") if ui.get("available")
                     else str(ui.get("reason") or L("UI Automation is not ready.", "UI Automation belum siap.")),
                     L("Run on Windows 10 or 11.", "Jalankan di Windows 10 atau 11.")),
    ]
    ready = all(check["ok"] for check in checks)
    return {"ready": ready, "checks": checks,
            "summary": "Ready to set" if ready else
            L("%d of %d checks not passed.", "%d dari %d cek belum lulus.") % (
                sum(1 for c in checks if not c["ok"]), len(checks))}


def guide_status_label(check, env=None, is_tty=None):
    """[OK] hijau cerah bold, peringatan kuning, gagal merah.

    Status peringatan dari kunci level warn atau warning.
    Belum diatur dan gagal sama-sama merah cerah bold.
    """
    level = str(check.get("level") or "").lower()
    if check.get("ok"):
        return color_text("[OK]", "0;230;118", env=env, is_tty=is_tty)
    if level in ("warn", "warning", "peringatan"):
        return color_text(L("[WARNING]", "[PERINGATAN]"), "255;193;7",
                          env=env, is_tty=is_tty)
    return color_text(L("[NOT READY]", "[BELUM]"), "255;82;82", env=env, is_tty=is_tty)


def print_guide(result=None, title="Guide Avelo", is_tty=None):
    # is_tty diteruskan pemanggil yang menangkap output ke buffer
    # (Doctor di menu), supaya [OK] tetap hijau seperti Guide.
    result = result or guide_checks()
    print(title)
    print()
    for check in result["checks"]:
        print("%s %s: %s" % (guide_status_label(check, is_tty=is_tty),
                             check["name"], check["detail"]))
        if not check["ok"] and check["fix"]:
            print("       ", check["fix"])
    print()
    summary = result.get("summary") or (
        "Ready to set" if result.get("ready") else
        L("Some checks not passed.", "Sebagian cek belum lulus."))
    if result.get("ready"):
        print(color_text(summary, "0;230;118", is_tty=is_tty))
    else:
        print(color_text(summary, "255;82;82", is_tty=is_tty))
    return result


def cmd_guide(args):
    result = print_guide(is_tty=getattr(args, "is_tty", None))
    return 0 if result["ready"] else 1

def cmd_init(args):
    config = init_config(args.owner_label, args.allowed_ip)
    print("Config siap:", CONFIG_FILE); print("Port:", config.get("port"))
    print("Token tidak ditampilkan."); return 0

def cmd_status(args):
    probe = probe_status()
    if probe["state"] == "running":
        print_running(probe["data"]); return 0
    if probe["state"] == "other":
        print("Status:", color_status("STOPPED"))
        print("Port %d dipakai program lain."
              % configured_port())
        print("Pilih Start, nanti ditawari menghentikannya dulu.")
        return 1
    if probe["state"] == "not_answering":
        state = read_json(STATE_FILE)
        print("Status:", color_status("TIDAK MENJAWAB"))
        if state: print("Alamat terakhir: %s:%s" % (state.get("bind_host"), state.get("port")))
        print("Pilih Stop, lalu Start lagi.")
        print("Log:", STARTUP_LOG_FILE)
        return 1
    clean_runtime_files()
    print("Status:", color_status("STOPPED"))
    print("Pilih Start untuk menjalankan Avelo.")
    return 1

def ensure_firewall():
    """Firewall hanya dari Tailscale. Gagal tidak menghentikan Start."""
    if os.name != "nt":
        return
    tailscale_ip = detect_tailscale_ip()
    if not tailscale_ip:
        print("Tailscale tidak terdeteksi. Agent hanya jalan di localhost.")
        return
    if not is_admin():
        print("Firewall tidak dibuat: menu tidak jalan sebagai administrator.")
        return
    port = configured_port()
    name = "Avelo"
    try:
        subprocess.run(["netsh", "advfirewall", "firewall", "delete", "rule",
                        "name=" + name], capture_output=True, text=True, timeout=15,
                       **hidden_subprocess_kwargs())
        result = subprocess.run(
            ["netsh", "advfirewall", "firewall", "add", "rule", "name=" + name,
             "dir=in", "action=allow", "protocol=TCP",
             "localport=%d" % port, "localip=" + tailscale_ip,
             "remoteip=100.64.0.0/10", "profile=any"],
            capture_output=True, text=True, timeout=15, **hidden_subprocess_kwargs())
        if result.returncode == 0:
            print("Firewall: port %d hanya dari Tailscale ke %s" % (port, tailscale_ip))
        else:
            print("Firewall gagal dibuat. Agent tetap jalan, tapi mungkin tidak bisa diakses dari tailnet.")
    except (OSError, subprocess.TimeoutExpired):
        print("Firewall gagal dibuat. Agent tetap jalan, tapi mungkin tidak bisa diakses dari tailnet.")

def stop_old_agent():
    """Hentikan agent lama versi installer. Hanya proses ProgramData yang disentuh."""
    if os.name != "nt":
        return False
    print("Menghentikan agent lama...")
    for task in ("AgentRemoteController",):
        try:
            subprocess.run(["schtasks.exe", "/End", "/TN", task],
                           capture_output=True, text=True, timeout=15,
                           **hidden_subprocess_kwargs())
        except (OSError, subprocess.TimeoutExpired):
            pass
    port = configured_port()
    deadline = time.time() + 8
    while time.time() < deadline:
        if probe_status()["state"] != "other":
            return True
        time.sleep(0.5)
    # Masih dipakai: bunuh hanya proses agent lama di ProgramData.
    script = (
        "$pids = Get-NetTCPConnection -LocalPort %d -State Listen "
        "-ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique; "
        "foreach ($id in $pids) { $proc = Get-CimInstance Win32_Process "
        "-Filter \"ProcessId=$id\" -ErrorAction SilentlyContinue; "
        "if ($proc -and $proc.CommandLine -like '*ProgramData*Agent Remote Controller*') "
        "{ Stop-Process -Id $id -Force -ErrorAction SilentlyContinue } }" % port)
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                        "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass",
                        "-Command", script],
                       capture_output=True, text=True, timeout=20,
                       **hidden_subprocess_kwargs())
    except (OSError, subprocess.TimeoutExpired):
        pass
    deadline = time.time() + 8
    while time.time() < deadline:
        if probe_status()["state"] != "other":
            return True
        time.sleep(0.5)
    print("Agent lama belum berhenti. Tutup dari Task Manager, lalu Start lagi.")
    return False

def python_exe():
    if os.name == "nt":
        candidate = Path(sys.executable).with_name("pythonw.exe")
        if candidate.exists(): return str(candidate)
    return sys.executable

def cmd_start(args):
    init_config()
    probe = probe_status()
    if probe["state"] == "running":
        print_running(probe["data"]); print("Agent sudah jalan."); return 0
    if probe["state"] == "other":
        print("Port %d dipakai agent lama atau proses lain." % configured_port())
        if not getattr(args, "stop_old", False):
            print("Jalankan Start dari menu, atau tambah --stop-old.")
            return 1
        if not stop_old_agent():
            return 1
    # Bersihkan sisa proses mati. Bila proses hidup tapi tidak menjawab, hentikan dulu.
    if pid_alive(read_pid(PID_FILE)) or pid_alive(read_pid(WATCHDOG_PID_FILE)):
        cmd_stop(args)
    clean_runtime_files()
    ensure_firewall()
    STARTUP_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    log_handle = STARTUP_LOG_FILE.open("a", encoding="utf-8")
    log_handle.write("\n--- start %s ---\n" % time.strftime("%Y-%m-%d %H:%M:%S")); log_handle.flush()
    kwargs = {"cwd": str(BASE_DIR), "stdin": subprocess.DEVNULL, "stdout": log_handle, "stderr": subprocess.STDOUT}
    if os.name == "nt":
        kwargs.update(hidden_subprocess_kwargs())
        kwargs["creationflags"] = (kwargs.get("creationflags", 0)
            | getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    else:
        kwargs["start_new_session"] = True
    try:
        child = subprocess.Popen([python_exe(), str(WATCHDOG_FILE)], **kwargs)
    except OSError as exc:
        log_handle.write("Gagal start: %s\n" % exc); log_handle.close()
        print("Agent gagal start. Lihat log:", STARTUP_LOG_FILE); return 1
    timeout = max(1, int(getattr(args, "timeout", 20) or 20))
    deadline = time.time() + timeout
    while time.time() < deadline:
        probe = probe_status()
        if probe["state"] == "running":
            log_handle.close(); print_running(probe["data"]); return 0
        if child.poll() is not None:
            break
        time.sleep(0.25)
    # Gagal: jangan tinggalkan watchdog yang restart tanpa kendali.
    try:
        stop_own_helpers(timeout=10)
    except Exception:
        pass
    log_handle.close(); clean_runtime_files()
    print("Agent gagal start. Lihat log:", STARTUP_LOG_FILE)
    print("Pilih Logs untuk detail.")
    return 1

def cmd_stop(args):
    result = stop_own_helpers(timeout=max(1, int(getattr(args, "timeout", 10) or 10)))
    remaining = result["remaining"]
    if remaining:
        print("Agent belum berhenti bersih. Proses dari folder ini masih jalan:")
        for item in remaining:
            print("- %s PID %s" % (item["role"], item["pid"]))
        if not result["inventory_ok"]:
            print("Inventaris proses gagal dibaca, jadi PID lama tidak dibunuh tanpa verifikasi.")
        print("Tutup proses itu dari Task Manager, lalu coba Stop lagi.")
        return 1
    clean_runtime_files()
    print("Avelo berhenti.")
    return 0

def cmd_logs(args):
    paths = [AUDIT_FILE] if args.audit else [STARTUP_LOG_FILE, LOG_FILE]
    shown = False
    for path in paths:
        if path.exists():
            shown = True
            print("==", path.name, "==")
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            for line in lines[-args.lines:]: print(line)
    if not shown:
        print("Log belum ada. Start agent dulu."); return 1
    return 0

def normalize_pairing_code(code):
    return "".join(ch for ch in str(code).upper() if ch.isalnum())

def pairing_hash(code):
    return hashlib.sha256(normalize_pairing_code(code).encode()).hexdigest()

def create_pairing_code(minutes=5, now=None, scopes=None, role="operator", session_type="one_session"):
    raw = "".join(secrets.choice(PAIR_ALPHABET) for _ in range(8))
    code = raw[:4] + "-" + raw[4:]
    created = int(time.time() if now is None else now)
    write_json(PAIRING_FILE, {
        "code_hash": pairing_hash(code), "created_at": created,
        "expires_at": created + max(1, int(minutes)) * 60, "attempts": 0, "max_attempts": 5,
        "scopes": scopes, "role": role,
        "session_type": session_type if session_type in ("one_session", "permanent") else "one_session"})
    return code

def pairing_state(now=None):
    """Keadaan kode pairing aktif untuk timer menu.

    File pairing dihapus agent saat kode dipakai atau percobaan
    habis. File hilang berarti kode sudah tidak aktif.
    """
    data = read_json(PAIRING_FILE)
    expires_at = int(data.get("expires_at") or 0)
    current = int(time.time() if now is None else now)
    if not expires_at:
        return {"active": False, "expires_at": None,
                "remaining_seconds": 0}
    remaining = max(0, expires_at - current)
    return {"active": remaining > 0, "expires_at": expires_at,
            "remaining_seconds": remaining}

BOX_WIDTH = 46


def box_chars(encoding=None):
    """Kotak Unicode rapi, fallback ASCII bila encoding tidak mendukung.

    Blok logo sudah tampil di CMD Windows, jadi kotak Unicode
    aman. Encoding lama seperti cp1252 memakai ASCII rapi.
    """
    enc = str(encoding or getattr(sys.stdout, "encoding", "") or "").lower()
    if enc and "utf" not in enc:
        return ("+" + "-" * BOX_WIDTH + "+",
                "+" + "-" * BOX_WIDTH + "+", "|")
    return ("\u256d" + "\u2500" * BOX_WIDTH + "\u256e",
            "\u2570" + "\u2500" * BOX_WIDTH + "\u256f", "\u2502")


def _box_line(text, side, styled=None):
    visible = len(text)
    pad = max(0, BOX_WIDTH - visible - 2)
    return side + "  " + (styled if styled is not None else text) \
        + " " * pad + side


def pairing_box(code, role, minutes, address, encoding=None,
                session_type="one_session"):
    """Tabel pairing rapi. Kode besar secara visual dan bold."""
    top, bottom, side = box_chars(encoding)
    spaced = " ".join(str(code))
    rows = [
        (L("Pairing Code", "Kode Pairing"), spaced, True),
        (L("Access Level", "Level Akses"), role_label(role), False),
        (L("Valid", "Berlaku"),
         L("%d minutes, one time", "%d menit, sekali pakai") % minutes, False),
        (L("Session", "Sesi"),
         L("Permanent, until revoked", "Permanent (Selamanya)")
         if session_type == "permanent"
         else L("One Session", "One Session (Satu Sesi)"), False),
        (L("Address", "Alamat"), str(address), False),
    ]
    lines = [top]
    for label, value, bold in rows:
        text = "%-13s %s" % (label, value)
        styled = "%-13s %s" % (label, bold_text(value)) if bold else None
        lines.append(_box_line(text, side, styled))
    lines.append(bottom)
    return lines


def cmd_pair(args):
    minutes = max(1, min(int(getattr(args, "minutes", 5) or 5), 15))
    scopes = [item.strip() for item in str(getattr(args, "scopes", "") or "").split(",") if item.strip()] or None
    role = normalize_role(getattr(args, "role", "") or "operator")
    session_type = getattr(args, "session_type", "one_session")
    if session_type not in ("one_session", "permanent"):
        session_type = "one_session"
    if role not in ROLES:
        print("Pilihan tidak dikenal. Pilih Full Access, Control, "
              "View Only, atau Log Only.")
        return 2
    if role == "owner":
        print_warning("warn_full_access")
    if not status_data():
        print("Avelo belum jalan. Pilih Start dulu.")
        return 1
    # Agent yang menulis pairing.json.
    code = None
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    for base in ["http://127.0.0.1:%s" % port] + agent_urls():
        status, data = request("/pair/create", "POST",
                               {"minutes": minutes, "scopes": scopes, "role": role,
                                "session_type": session_type},
                               base=base)
        if status == 200 and data.get("code"):
            code = data["code"]
            break
        if status not in (0, 404, 405):
            break
    if not code:
        # Agent versi lama belum punya endpoint ini. Tulis lokal bila izin ada.
        try:
            code = create_pairing_code(minutes=minutes, scopes=scopes, role=role, session_type=session_type)
        except OSError:
            print("Pairing gagal. Stop lalu Start lagi.")
            return 1
    for line in pairing_box(code, role, minutes, agent_url(),
                            session_type=session_type):
        print(line)
    return 0

def cancel_pairing():
    """Batalkan kode pairing aktif dari laptop ini."""
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    for base in ["http://127.0.0.1:%s" % port] + agent_urls():
        status, _data = request("/pair/cancel", "POST", {}, base=base)
        if status == 200:
            return True
        if status not in (0, 404, 405):
            break
    try:
        PAIRING_FILE.unlink(missing_ok=True)
        return not PAIRING_FILE.exists()
    except OSError:
        return False


def cmd_rotate(args):
    if not args.yes:
        print("Rotate mengganti token lama. Jalankan lagi dengan --yes."); return 2
    cmd_stop(args)
    write_master_token(secrets.token_urlsafe(32))
    for path in (PAIRING_FILE, CLIENTS_FILE):
        try: path.unlink(missing_ok=True)
        except OSError: pass
    print("Token baru dibuat. Token tidak ditampilkan.")
    print("Pairing lama dicabut. Start agent lagi."); return 0


def _pro_gate(feature):
    """True bila fitur Pro aktif. Free diarahkan ke Lisensi."""
    import license_client
    if license_client.has_feature(feature):
        return True
    print(color_text("\u2605 PRO", "192;132;252"),
          L("This feature is Pro only.",
            "Fitur ini hanya untuk Pro."))
    print(L("Next step: activate a Pro licence in the License menu.",
            "Langkah berikutnya: aktifkan lisensi Pro di menu Lisensi."))
    return False


def cmd_update(args):
    """Cek update GitHub Releases dari CLI lokal pemilik."""
    if not _pro_gate("priority_update"):
        return 2
    import menu as menu_module
    return menu_module.do_updates(force=bool(getattr(args, "force", False)))


def _team_gate(feature="team_playbooks"):
    """True bila Team aktif. Selain itu diarahkan ke Lisensi."""
    import license_client
    if license_client.has_feature(feature):
        return True
    print(color_text("\u2605 TEAM", "255;145;0"),
          L("This feature is Team only.",
            "Fitur ini hanya untuk Team."))
    print(L("Next step: activate a Team licence in the License "
            "menu. One key per member.",
            "Langkah berikutnya: aktifkan lisensi Team di menu "
            "Lisensi. Satu key per anggota."))
    return False


def cmd_playbooks(args):
    import playbooks as playbook_module
    if (getattr(args, "team", False)
            or getattr(args, "share", "")):
        if not _team_gate():
            return 2
    if (getattr(args, "validate", "")
            or getattr(args, "import_path", "")
            or getattr(args, "custom", False)
            or getattr(args, "share", "")):
        if not _pro_gate("custom_playbook"):
            return 2
    if getattr(args, "share", ""):
        try:
            result = playbook_module.share_playbook(
                args.share,
                overwrite=bool(getattr(args, "overwrite", False)))
        except Exception as exc:
            print(exc)
            return 1
        print(L("Playbook shared to the team folder:",
                "Playbook dibagikan ke folder tim:"), result["path"])
        return 0
    if getattr(args, "team", False):
        entries = playbook_module.list_team_playbooks()
        if not entries:
            print(L("No team playbooks yet.",
                    "Belum ada playbook tim."))
            print(playbook_module.team_playbook_dir())
            return 0
        for entry in entries:
            state = "valid" if entry.get("valid") else \
                L("invalid", "tidak valid")
            print("-", entry.get("name"),
                  "v%s" % entry.get("version"), "(%s)" % state)
            for problem in entry.get("problems") or []:
                print("  ", problem)
        return 0
    if getattr(args, "validate", ""):
        result = playbook_module.validate_playbook_file(args.validate)
        if result["ok"]:
            book = result["playbook"]
            print(L("Playbook is valid:", "Playbook valid:"),
                  book.get("name"), "v%s" % book.get("version"))
            return 0
        print(L("Playbook is not valid:", "Playbook tidak valid:"))
        for problem in result["problems"]:
            print("-", problem)
        return 1
    if getattr(args, "import_path", ""):
        try:
            result = playbook_module.import_playbook(
                args.import_path,
                overwrite=bool(getattr(args, "overwrite", False)))
        except Exception as exc:
            print(exc)
            return 1
        print(L("Custom playbook imported:", "Custom playbook diimpor:"),
              result["path"])
        return 0
    if getattr(args, "custom", False):
        entries = playbook_module.list_custom_playbooks()
        if not entries:
            print(L("No custom playbooks yet.",
                    "Belum ada custom playbook."))
            print(playbook_module.custom_playbook_dir())
            return 0
        for entry in entries:
            state = "valid" if entry.get("valid") else \
                L("invalid", "tidak valid")
            print("-", entry.get("name"),
                  "v%s" % entry.get("version"), "(%s)" % state)
            for problem in entry.get("problems") or []:
                print("  ", problem)
        return 0
    query = getattr(args, "task", "") or getattr(args, "name", "")
    if query:
        try:
            import license_client
            result = playbook_module.ensure_playbook(
                query,
                include_custom=license_client.has_feature(
                    "custom_playbook"),
                include_team=license_client.has_feature(
                    "team_playbooks"))
        except Exception as exc:
            print(exc)
            return 1
        book = result["playbook"]
        print(book.get("name"), "v%s" % result["version"],
              "(%s)" % result["source"])
        for step in book.get("steps") or []:
            print("-", step.get("action"),
                  "|", step.get("element"),
                  "|", step.get("detection"))
        print(L("Success evidence:", "Bukti berhasil:"),
              "; ".join(book.get("success_evidence") or []))
        return 0
    try:
        import license_client
        for book in playbook_module.list_playbooks(
                include_custom=license_client.has_feature(
                    "custom_playbook"),
                include_team=license_client.has_feature(
                    "team_playbooks")):
            state = "cache" if book.get("cached") else "on-demand"
            print("-", book.get("name"),
                  "v%s" % book.get("version"), "(%s)" % state)
    except Exception as exc:
        print(exc)
        return 1
    pending = playbook_module.PlaybookStore().list_candidates(status="pending")
    print(L("Candidates waiting for approval:",
            "Kandidat menunggu persetujuan:"), len(pending))
    return 0

def connected_agents():
    """Agent terhubung dari clients.json plus sesi aktif bila ada."""
    rows = []
    for client in read_json(CLIENTS_FILE).get("clients") or []:
        if not isinstance(client, dict) or client.get("disabled"):
            continue
        rows.append({
            "name": client.get("name") or "client",
            "provider": client.get("provider") or "",
            "model": client.get("model") or "",
            "status": client.get("status") or "connected",
            "task": client.get("task") or "",
            "role": client.get("role") or "",
            "session_type": client.get("session_type") or "permanent",
        })
    return rows


def cmd_agents(args):
    rows = connected_agents()
    if not rows:
        print(L("No agent connected yet.", "Belum ada agent terhubung."))
        return 0
    for row in rows:
        who = row["name"]
        if row.get("provider"):
            who += " \u00b7 " + row["provider"]
        if row.get("model"):
            who += " \u00b7 " + row["model"]
        print("-", who)
        print(" ", L("Status", "Status") + ":", row["status"],
              "|", L("Task", "Tugas") + ":", row["task"] or "-",
              "|", L("Access", "Akses") + ":",
              role_label(row.get("role")),
              "|", L("Session", "Sesi") + ":",
              L("Permanent", "Permanent (Selamanya)")
              if row.get("session_type") == "permanent"
              else L("One Session", "One Session (Satu Sesi)"))
    return 0



def _print_json_result(status, data):
    print(json.dumps(data, indent=2, ensure_ascii=False)[:20000])
    return 0 if status and status < 400 else 1


def cmd_state(args):
    """Live state pemilik lokal: snapshot atau delta."""
    import urllib.parse
    params = {"sources": args.sources, "marks": args.marks}
    if args.since:
        params["since"] = args.since
    status, data = request(
        "/state?" + urllib.parse.urlencode(params), timeout=30)
    return _print_json_result(status, data)


def cmd_state_act(args):
    body = {"snapshot_id": args.snapshot_id, "ref": args.ref,
            "action": args.action,
            "require_settled": not args.no_settle}
    if args.value:
        body["value"] = args.value
    status, data = request("/state/act", method="POST", body=body,
                           timeout=30)
    return _print_json_result(status, data)


def cmd_state_wait(args):
    condition = {}
    if args.settle:
        condition["settle"] = True
    if args.text:
        condition["text_contains"] = args.text
    if args.window:
        condition["window_title_contains"] = args.window
    status, data = request(
        "/state/wait", method="POST",
        body={"condition": condition,
              "timeout_ms": args.timeout_ms,
              "sources": args.sources}, timeout=130)
    return _print_json_result(status, data)


def cmd_agent_state(args):
    status, data = request("/agent-state", timeout=10)
    return _print_json_result(status, data)


def cmd_profile(args):
    if getattr(args, "name", ""):
        profile = avelo_core.upsert_profile({
            "name": args.name, "role": args.role,
            "permission_type": args.permission_type,
            "popup": not args.no_popup})
        print(L("Profile saved:", "Profil tersimpan:"), profile["name"])
        return 0
    data = avelo_core.load_profiles()
    print(L("Active profile:", "Profil aktif:"), data["active"])
    for name, profile in data["profiles"].items():
        print("-", name, role_label(profile.get("role")),
              mode_label(profile.get("permission_type")),
              "popup" if profile.get("popup") else "no-popup")
    return 0


def cmd_terms(args):
    print(format_terms(avelo_core.terms_text(i18n.language())))
    return 0


def format_terms(text, width=None):
    """Terms rapi: judul, lalu tiap nomor paragraf sendiri."""
    import shutil
    import textwrap
    if width is None:
        width = min(110, max(60, shutil.get_terminal_size(
            (88, 24)).columns - 2))
    lines = [line.strip() for line in str(text).splitlines()
             if line.strip()]
    if not lines:
        return ""
    out = [lines[0], ""]
    for item in lines[1:]:
        out.extend(textwrap.wrap(item, width,
                                 subsequent_indent="   ") or [item])
        out.append("")
    return "\n".join(out).rstrip()


def cmd_audit_report(args):
    """Laporan audit ringkas. Fitur Pro full_access_audit."""
    if not _pro_gate("full_access_audit"):
        return 2
    import audit_report
    lang = i18n.language()
    fmt = getattr(args, "format", "") or "md"
    out = getattr(args, "out", "") or str(
        Path(__file__).resolve().parent / ("audit-report." + fmt))
    saved = audit_report.export_report(out, lang=lang, fmt=fmt)
    print(i18n.t("audit_saved") % saved)
    print(audit_report.build_report(lang=lang))
    return 0


def cmd_dashboard(args):
    import menu as menu_module
    return menu_module.do_dashboard()


def cmd_license(args):
    """Status, aktivasi, validasi, unbind lisensi. Key tidak dicetak."""
    import license_client
    try:
        if args.action == "activate":
            key = os.environ.get("AVELO_LICENSE_KEY", "")
            if not key:
                print(i18n.t("license_key_hint"))
                key = license_client.read_secret(
                    i18n.t("license_key_q"))
            info = license_client.activate(key, version=VERSION)
        elif args.action == "trial":
            email = getattr(args, "email", "") or input(
                i18n.t("license_email_q"))
            info = license_client.request_trial(email, version=VERSION)
        elif args.action == "validate":
            info = license_client.validate(version=VERSION)
        elif args.action == "deactivate":
            info = license_client.deactivate()
        else:
            info = license_client.status()
    except license_client.LicenseError as exc:
        print(i18n.t("license_failed") % exc.code)
        actual = getattr(exc, "actual_length", None)
        if exc.code == "invalid_format" and actual:
            print(i18n.t("next_step") + ":",
                  i18n.t("next_license_length") % actual)
        elif exc.code == "invalid_format":
            print(i18n.t("next_step") + ":",
                  i18n.t("next_license_empty"))
        return 1
    import menu as menu_module
    if args.action == "status":
        import license_client as _lc
        info = _lc.status(include_owner=True)
    print("Account:", menu_module.account_label(info))
    for line in menu_module.team_info_lines(info):
        print(line)
    greet = menu_module.greeting(info)
    if greet:
        print(greet)
    print()
    for line in menu_module.license_feature_lines(info):
        print(line)
    print()
    if info.get("expires_at"):
        print(L("Expires:", "Berlaku sampai:"),
              friendly_date(info["expires_at"]))
    if info.get("offline_until"):
        print(L("Offline until:", "Offline sampai:"),
              friendly_date(info["offline_until"]))
    print(L("Bound laptop:", "Laptop terikat:"),
          info.get("device_hash_short") or "-")
    if info.get("reason"):
        print(L("Note:", "Catatan:"), info["reason"])
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="agentctl", description="Avelo CLI lokal")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="buat config dan token lokal")
    init.add_argument("--owner-label", default=""); init.add_argument("--allowed-ip", action="append", default=[])
    init.set_defaults(func=cmd_init)
    start = sub.add_parser("start", help="start agent dan tunggu siap")
    start.add_argument("--timeout", type=int, default=20)
    start.add_argument("--stop-old", action="store_true",
                       help="hentikan agent lama yang memakai port")
    start.set_defaults(func=cmd_start)
    status = sub.add_parser("status", help="cek status agent"); status.set_defaults(func=cmd_status)
    stop = sub.add_parser("stop", help="hentikan agent dan watchdog"); stop.add_argument("--timeout", type=int, default=10); stop.set_defaults(func=cmd_stop)
    pair = sub.add_parser("pair", help="buat kode pairing sekali pakai")
    pair.add_argument("--minutes", type=int, default=5)
    pair.add_argument("--scopes", default="", help="read,file,shell,gui,admin")
    pair.add_argument("--role", default="operator",
                      help="full-access, control, view-only, log-only")
    pair.add_argument("--session-type", default="one_session",
                      choices=("one_session", "permanent"),
                      help="one_session hangus setelah sesi, permanent sampai dicabut")
    pair.set_defaults(func=cmd_pair)
    logs = sub.add_parser("logs", help="lihat log terakhir")
    logs.add_argument("--lines", type=int, default=50); logs.add_argument("--audit", action="store_true")
    logs.set_defaults(func=cmd_logs)
    rotate = sub.add_parser("rotate", help="ganti token"); rotate.add_argument("--yes", action="store_true")
    rotate.set_defaults(func=cmd_rotate)
    settings = sub.add_parser("settings", help="Jenis Izin dan izin tersimpan")
    settings.add_argument("--mode", default="", help="strict, balanced, free")
    settings.add_argument("--revoke", default="", help="role:action_type")
    settings.add_argument("--revoke-all", action="store_true")
    settings.add_argument("--clear-session", action="store_true")
    settings.set_defaults(func=cmd_settings)
    approvals = sub.add_parser("approvals", help="approval menunggu keputusan")
    approvals.set_defaults(func=cmd_approvals)
    approve = sub.add_parser("approve", help="putuskan approval dari laptop ini")
    approve.add_argument("approval_id")
    approve.add_argument("--decision", default="",
                         help="allow_once, always_allow, always_allow_forever, deny")
    approve.add_argument("--pin", default="")
    approve.add_argument("--native", action="store_true",
                         help="dialog Yes/No native Windows")
    approve.set_defaults(func=cmd_approve)
    guide = sub.add_parser("guide", help="cek kesiapan, Ready to set")
    guide.set_defaults(func=cmd_guide)
    update = sub.add_parser("update", help="cek update GitHub Releases")
    update.add_argument("--force", action="store_true",
                        help="cek sekarang, abaikan cache harian")
    update.set_defaults(func=cmd_update)
    playbooks_cmd = sub.add_parser("playbooks", help="playbook aplikasi inti")
    playbooks_cmd.add_argument("name", nargs="?", default="")
    playbooks_cmd.add_argument(
        "--task", default="",
        help="pilih dan unduh playbook untuk tugas ini")
    playbooks_cmd.add_argument(
        "--custom", action="store_true",
        help="daftar custom playbook lokal pengguna")
    playbooks_cmd.add_argument(
        "--validate", default="", metavar="FILE",
        help="validasi file custom playbook YAML/JSON")
    playbooks_cmd.add_argument(
        "--import", dest="import_path", default="", metavar="FILE",
        help="impor custom playbook ke folder lokal pengguna")
    playbooks_cmd.add_argument(
        "--overwrite", action="store_true",
        help="ganti custom playbook yang sudah ada saat impor")
    playbooks_cmd.add_argument(
        "--team", action="store_true",
        help="daftar playbook tim bersama, fitur Team")
    playbooks_cmd.add_argument(
        "--share", default="", metavar="ID",
        help="bagikan custom playbook ke folder tim, fitur Team")
    playbooks_cmd.set_defaults(func=cmd_playbooks)
    dashboard_cmd = sub.add_parser(
        "dashboard", help="buka dashboard pemilik lokal")
    dashboard_cmd.set_defaults(func=cmd_dashboard)
    audit_cmd = sub.add_parser(
        "audit-report", help="laporan audit ringkas, fitur Pro")
    audit_cmd.add_argument(
        "--out", default="",
        help="path file laporan")
    audit_cmd.add_argument(
        "--format", default="md", choices=("md", "csv", "pdf"),
        help="format laporan audit")
    audit_cmd.set_defaults(func=cmd_audit_report)
    license_cmd = sub.add_parser(
        "license", help="status dan aktivasi lisensi")
    license_cmd.add_argument(
        "action", nargs="?", default="status",
        choices=("status", "activate", "validate", "deactivate", "trial"))
    license_cmd.add_argument("--email", default="",
                             help="email trial Pro")
    license_cmd.set_defaults(func=cmd_license)
    doctor = sub.add_parser(
        "doctor", help="satu cek kesiapan Avelo")
    doctor.set_defaults(func=cmd_doctor)
    emergency = sub.add_parser(
        "emergency-stop", help="hentikan semua kontrol jarak jauh")
    emergency.add_argument("--clear", action="store_true",
                           help="bersihkan emergency stop")
    emergency.set_defaults(func=cmd_emergency)
    agents_cmd = sub.add_parser("agents", help="agent terhubung, provider, status")
    agents_cmd.set_defaults(func=cmd_agents)
    profile_cmd = sub.add_parser("profile", help="profil lokal, awet setelah update")
    profile_cmd.add_argument("--name", default="")
    profile_cmd.add_argument("--role", default="operator")
    profile_cmd.add_argument("--permission-type", default="balanced")
    profile_cmd.add_argument("--no-popup", action="store_true")
    profile_cmd.set_defaults(func=cmd_profile)
    security_cmd = sub.add_parser(
        "security-mode",
        help="mode Keamanan: strict, balanced, free Pro/Team")
    security_cmd.add_argument(
        "mode", nargs="?", default="",
        choices=("", "strict", "balanced", "free"),
        help="kosong untuk melihat mode sekarang")
    security_cmd.add_argument(
        "--yes", action="store_true",
        help="konfirmasi eksplisit mode Bebas tanpa filter")
    security_cmd.set_defaults(func=cmd_security_mode)

    state_cmd = sub.add_parser(
        "state", help="live state: snapshot elemen atau delta, fitur Pro")
    state_cmd.add_argument("--since", type=int, default=0)
    state_cmd.add_argument("--sources", default="uia",
                           help="uia, cdp, ocr, pisah koma")
    state_cmd.add_argument("--marks", action="store_true")
    state_cmd.set_defaults(func=cmd_state)
    state_act_cmd = sub.add_parser(
        "state-act", help="aksi pada ref live state, fitur Pro")
    state_act_cmd.add_argument("snapshot_id", type=int)
    state_act_cmd.add_argument("ref")
    state_act_cmd.add_argument(
        "action",
        choices=("click", "right_click", "double_click", "set_text",
                 "select", "toggle", "scroll_to", "focus"))
    state_act_cmd.add_argument("--value", default="")
    state_act_cmd.add_argument("--no-settle", action="store_true")
    state_act_cmd.set_defaults(func=cmd_state_act)
    state_wait_cmd = sub.add_parser(
        "state-wait", help="tunggu elemen, teks, jendela, atau settle")
    state_wait_cmd.add_argument("--text", default="")
    state_wait_cmd.add_argument("--window", default="")
    state_wait_cmd.add_argument("--settle", action="store_true")
    state_wait_cmd.add_argument("--timeout-ms", type=int, default=10000)
    state_wait_cmd.add_argument("--sources", default="uia")
    state_wait_cmd.set_defaults(func=cmd_state_wait)
    agent_state_cmd = sub.add_parser(
        "agent-state", help="status agent sekarang")
    agent_state_cmd.set_defaults(func=cmd_agent_state)
    terms_cmd = sub.add_parser("terms", help="syarat penggunaan")
    terms_cmd.set_defaults(func=cmd_terms)
    version = sub.add_parser("version", help="lihat versi"); version.set_defaults(func=lambda args: print(VERSION) or 0)
    args = parser.parse_args(argv)
    return args.func(args)

if __name__ == "__main__":
    raise SystemExit(main())
