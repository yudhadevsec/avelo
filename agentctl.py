"""CLI lokal Avelo."""
from __future__ import annotations
import argparse, hashlib, ipaddress, json, os, secrets, socket, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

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
VERSION = "1.9.1"
PAIR_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ROLES = ("owner", "operator", "viewer", "auditor")
MODES = ("strict", "balanced", "free")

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
        data = json.loads(path.read_text(encoding="utf-8"))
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

def detect_tailscale_ip():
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
    config.setdefault("owner_label", owner_label)
    if owner_label: config["owner_label"] = owner_label
    config.setdefault("host", "auto"); config.setdefault("port", 8765)
    config.setdefault("allowed_ips", allowed_ips or [])
    if allowed_ips: config["allowed_ips"] = allowed_ips
    config.setdefault("allowed_roots", []); config.setdefault("idle_timeout_seconds", 600)
    config.setdefault("cors_origins", ["http://127.0.0.1:8765", "http://localhost:8765"])
    # Tulis hanya bila memang berubah.
    if config != before or not CONFIG_FILE.exists():
        write_json(CONFIG_FILE, config)
    try:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip() if TOKEN_FILE.exists() else ""
    except OSError:
        token = "unreadable"
    if not token:
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(secrets.token_urlsafe(32), encoding="utf-8"); restrict(TOKEN_FILE)
    return config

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

def request(path, method="GET", body=None, timeout=2, base=None):
    try:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip() if TOKEN_FILE.exists() else ""
    except OSError:
        return 0, {"error": "token tidak bisa dibaca"}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request((base or agent_url()) + path, data=data, method=method, headers={
        "Authorization": "Bearer " + token, "Content-Type": "application/json",
        "X-Agent-Name": "Owner", "X-Agent-Task": "CLI lokal"})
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

def probe_status():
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

def status_data():
    probe = probe_status()
    return probe["data"] if probe["state"] == "running" else None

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
    print("Status: RUNNING")
    print("Alamat: %s:%s" % (data.get("bind_host"), data.get("port")))
    print("Admin:", "ya" if data.get("is_admin") else "tidak")
    if data.get("warning"): print("Peringatan:", data["warning"])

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


def settings_data():
    """Setting dari agent bila jalan, else dari file lokal."""
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    code, data = request("/settings", base="http://127.0.0.1:%s" % port)
    if code == 200 and data.get("mode"):
        return data
    return _permission_store().settings()


def set_permission_mode(mode):
    mode = str(mode or "").strip().lower()
    if mode not in MODES:
        print("Mode tidak dikenal. Pilih strict, balanced, atau free.")
        return 2
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    code, data = request("/settings/mode", "POST", {"mode": mode},
                         base="http://127.0.0.1:%s" % port)
    if code != 200:
        _permission_store().set_mode(mode)
        audit_local("settings.mode", "mode=%s via=menu" % mode)
    print("Mode izin:", mode)
    return 0


def revoke_forever(role="", action_type="", all_grants=False):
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
    print("Izin forever dicabut:", data.get("removed", 0))
    return 0


def clear_session_grants():
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    code, data = request("/settings/clear-session", "POST", {},
                         base="http://127.0.0.1:%s" % port)
    if code != 200:
        print("Agent belum jalan. Izin session hanya hidup selama agent jalan.")
        return 1
    print("Izin session dibersihkan:", data.get("removed", 0))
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
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    code, data = request(
        "/approvals/%s/decide-local" % approval_id, "POST",
        {"decision": decision, "decided_by": "Owner", "pin": pin},
        base="http://127.0.0.1:%s" % port)
    if code == 200:
        approval = data.get("approval") or {}
        print("Approval %s: %s (%s)" % (
            approval_id, approval.get("status"), approval.get("decision")))
        return 0
    print("Keputusan gagal:", data.get("detail") or code or "agent belum jalan")
    return 1


def print_settings():
    data = settings_data()
    print("Mode izin:", data.get("mode"))
    print("Strict: kuning dan merah minta persetujuan, always allow tidak ada.")
    print("Balanced: hijau bebas, kuning minta persetujuan, merah diblokir.")
    print("Free: semua dalam scope bebas, merah tetap diblokir.")
    print()
    print("Always allow session:")
    grants = data.get("always_allow") or []
    if grants:
        for item in grants:
            print("- %s / %s" % (item.get("role"), item.get("action_type")))
    else:
        print("- Tidak ada.")
    print("Always allow forever:")
    grants = data.get("always_allow_forever") or []
    if grants:
        for index, item in enumerate(grants, 1):
            print("%d. %s / %s oleh %s" % (
                index, item.get("role"), item.get("action_type"),
                item.get("granted_by") or "Owner"))
    else:
        print("- Tidak ada.")
    print()
    print("Token client:")
    clients = client_roles()
    if clients:
        for item in clients:
            print("- %s role=%s scopes=%s%s" % (
                item.get("name"), item.get("role"),
                ",".join(item.get("scopes") or []),
                " disabled" if item.get("disabled") else ""))
    else:
        print("- Belum ada pairing.")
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


def cmd_approvals(args):
    approvals = pending_approvals()
    if not approvals:
        print("Tidak ada approval menunggu.")
        return 0
    for item in approvals:
        print("- %s task=%s role=%s peminta=%s sisa=%d detik" % (
            item.get("id"), item.get("task_id") or "-",
            item.get("role") or "operator", item.get("requested_by"),
            int(item.get("remaining_seconds") or 0)))
        print("  aksi:", str(item.get("action") or "")[:200])
    return 0


def cmd_approve(args):
    return decide_approval(args.approval_id, args.decision, args.pin)


def cmd_init(args):
    config = init_config(args.owner_label, args.allowed_ip)
    print("Config siap:", CONFIG_FILE); print("Port:", config.get("port"))
    print("Token tidak ditampilkan."); return 0

def cmd_status(args):
    probe = probe_status()
    if probe["state"] == "running":
        print_running(probe["data"]); return 0
    if probe["state"] == "other":
        print("Status: STOPPED")
        print("Port %d dipakai agent lama atau proses lain, bukan CLI ini."
              % configured_port())
        print("Pilih Start, nanti ditawari berhentiin agent lama dulu.")
        return 1
    if probe["state"] == "not_answering":
        state = read_json(STATE_FILE)
        print("Status: TIDAK MENJAWAB")
        if state: print("Alamat terakhir: %s:%s" % (state.get("bind_host"), state.get("port")))
        print("Lihat Logs, lalu Stop dan Start lagi.")
        print("Log:", STARTUP_LOG_FILE)
        return 1
    clean_runtime_files()
    print("Status: STOPPED")
    print("Pilih Start untuk menjalankan agent.")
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
    print("Agent dan watchdog berhenti. Tidak ada proses helper tersisa dari folder ini.")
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

def create_pairing_code(minutes=5, now=None, scopes=None, role="operator"):
    raw = "".join(secrets.choice(PAIR_ALPHABET) for _ in range(8))
    code = raw[:4] + "-" + raw[4:]
    created = int(time.time() if now is None else now)
    write_json(PAIRING_FILE, {
        "code_hash": pairing_hash(code), "created_at": created,
        "expires_at": created + max(1, int(minutes)) * 60, "attempts": 0, "max_attempts": 5,
        "scopes": scopes, "role": role})
    return code

def cmd_pair(args):
    minutes = max(1, min(int(getattr(args, "minutes", 5) or 5), 15))
    scopes = [item.strip() for item in str(getattr(args, "scopes", "") or "").split(",") if item.strip()] or None
    role = str(getattr(args, "role", "") or "operator").strip().lower()
    if role not in ROLES:
        print("Role tidak dikenal. Pilih owner, operator, viewer, atau auditor.")
        return 2
    if not status_data():
        print("Agent belum jalan. Pilih Start dulu, lalu Pairing lagi.")
        return 1
    # Agent yang menulis pairing.json.
    code = None
    port = read_json(STATE_FILE).get("port") or read_json(CONFIG_FILE).get("port") or 8765
    for base in ["http://127.0.0.1:%s" % port] + agent_urls():
        status, data = request("/pair/create", "POST",
                               {"minutes": minutes, "scopes": scopes, "role": role},
                               base=base)
        if status == 200 and data.get("code"):
            code = data["code"]
            break
        if status not in (0, 404, 405):
            break
    if not code:
        # Agent versi lama belum punya endpoint ini. Tulis lokal bila izin ada.
        try:
            code = create_pairing_code(minutes=minutes, scopes=scopes, role=role)
        except OSError:
            print("Pairing gagal. Stop lalu Start agent, coba lagi.")
            return 1
    print("Role:", role)
    print("Kode pairing:", code)
    print("Berlaku %d menit, sekali pakai." % minutes)
    print("Alamat:", agent_url())
    return 0

def cmd_rotate(args):
    if not args.yes:
        print("Rotate mengganti token lama. Jalankan lagi dengan --yes."); return 2
    cmd_stop(args)
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(secrets.token_urlsafe(32), encoding="utf-8"); restrict(TOKEN_FILE)
    for path in (PAIRING_FILE, CLIENTS_FILE):
        try: path.unlink(missing_ok=True)
        except OSError: pass
    print("Token baru dibuat. Token tidak ditampilkan.")
    print("Pairing lama dicabut. Start agent lagi."); return 0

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
                      help="owner, operator, viewer, auditor")
    pair.set_defaults(func=cmd_pair)
    logs = sub.add_parser("logs", help="lihat log terakhir")
    logs.add_argument("--lines", type=int, default=50); logs.add_argument("--audit", action="store_true")
    logs.set_defaults(func=cmd_logs)
    rotate = sub.add_parser("rotate", help="ganti token"); rotate.add_argument("--yes", action="store_true")
    rotate.set_defaults(func=cmd_rotate)
    settings = sub.add_parser("settings", help="mode izin dan always allow")
    settings.add_argument("--mode", default="", help="strict, balanced, free")
    settings.add_argument("--revoke", default="", help="role:action_type")
    settings.add_argument("--revoke-all", action="store_true")
    settings.add_argument("--clear-session", action="store_true")
    settings.set_defaults(func=cmd_settings)
    approvals = sub.add_parser("approvals", help="approval menunggu keputusan")
    approvals.set_defaults(func=cmd_approvals)
    approve = sub.add_parser("approve", help="putuskan approval dari laptop ini")
    approve.add_argument("approval_id")
    approve.add_argument("--decision", required=True,
                         help="allow_once, always_allow, always_allow_forever, deny")
    approve.add_argument("--pin", default="")
    approve.set_defaults(func=cmd_approve)
    version = sub.add_parser("version", help="lihat versi"); version.set_defaults(func=lambda args: print(VERSION) or 0)
    args = parser.parse_args(argv)
    return args.func(args)

if __name__ == "__main__":
    raise SystemExit(main())
