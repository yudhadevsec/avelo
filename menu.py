"""Menu CLI Avelo."""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import io
import os
import re
import shutil
import sys
import textwrap
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import agentctl
import i18n
import license_client
from i18n import t

TITLE = "Avelo"
PRO_ACTIONS = {"updates": "priority_update", "dashboard": "dashboard"}
PRO_COLOR = "192;132;252"
TEAM_COLOR = "255;145;0"
YELLOW = "255;193;7"
GREEN = "0;230;118"
RED = "255;82;82"


def pro_badge():
    """Bintang PRO ungu cerah, tanpa asterix."""
    return agentctl.color_text("\u2605 PRO", PRO_COLOR)


def team_badge():
    return agentctl.color_text("\u2605 TEAM", TEAM_COLOR)


def pro_label(label, feature=None, features=None):
    """Label bintang PRO. Hilang bila fitur sudah aktif."""
    if feature and features is not None and feature in features:
        return label
    if feature and features is None:
        try:
            if license_client.has_feature(feature):
                return label
        except Exception:
            pass
    return "%s %s" % (label, pro_badge())


def account_label(info=None):
    """Account Free, Pro ungu cerah, atau Team oranye cerah."""
    info = info or license_client.status()
    tier = str(info.get("tier") or "free").lower()
    if tier == "pro":
        return agentctl.color_text("Pro", PRO_COLOR)
    if tier == "team":
        return agentctl.color_text("Team", TEAM_COLOR)
    return "Free"


_GREETINGS = {
    "id": {
        "pagi": ("Selamat pagi", "Pagi yang cerah"),
        "siang": ("Selamat siang", "Siang ini tetap semangat"),
        "sore": ("Selamat sore", "Sore yang tenang"),
        "malam": ("Selamat malam", "Malam ini santai saja"),
    },
    "en": {
        "pagi": ("Good morning", "A bright morning"),
        "siang": ("Good afternoon", "Keep the energy up"),
        "sore": ("Good evening", "A calm evening"),
        "malam": ("Good night", "Take it easy tonight"),
    },
}


def greeting(info=None, now=None):
    """Sapaan nama pemilik lisensi. Kosong bila server tanpa nama.

    Kombinasi waktu dan mood stabil per hari, jadi tidak berubah
    tiap menu digambar ulang. Cuaca asli tidak diklaim.
    """
    info = info or license_client.status(include_owner=True)
    name = str(info.get("owner_name") or "").strip()
    if not name or info.get("tier") not in ("pro", "team"):
        return ""
    moment = now or datetime.datetime.now()
    hour = moment.hour
    bucket = ("pagi" if 4 <= hour < 11 else "siang" if hour < 15
              else "sore" if hour < 19 else "malam")
    lang = i18n.language()
    options = _GREETINGS.get(lang, _GREETINGS["id"])[bucket]
    seed = "%s|%s|%s" % (moment.date(), name, bucket)
    pick = int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(options)
    return "%s, %s, %s" % (options[pick], name, t("greeting_ready"))


def next_step(key, *args):
    text = t(key)
    if args:
        text = text % args
    print(t("next_step") + ":", text)


def require_pro(feature):
    """True bila fitur boleh jalan. Free diarahkan ke Lisensi."""
    if license_client.has_feature(feature):
        return True
    print(pro_badge(), t("pro_only"))
    next_step("pro_activate")
    return False


def loading_bar_text(label, step, width=18):
    """Bar terminal interaktif pola blok bergerak, clean."""
    filled = step % (width + 1)
    bar = "\u2588" * filled + "\u2591" * (width - filled)
    return "%s [%s]" % (label, bar)


def run_with_loading(label, fn, out=None, interval=0.08):
    """Jalankan fn dengan loading bar. Diam bila bukan terminal."""
    stream = out or sys.stdout
    enabled = (getattr(stream, "isatty", lambda: False)()
               and os.environ.get("AVELO_NO_ANIMATION", "") != "1"
               and "NO_COLOR" not in os.environ)
    if not enabled:
        return fn()
    done = threading.Event()
    result = {}

    def worker():
        try:
            result["value"] = fn()
        except BaseException as exc:  # diteruskan ke pemanggil
            result["error"] = exc
        finally:
            done.set()

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    step = 0
    last = ""
    while not done.wait(interval):
        text = loading_bar_text(label, step)
        stream.write("\r" + text + " " * max(0, len(last) - len(text)))
        stream.flush()
        last = text
        step += 1
    thread.join()
    stream.write("\r" + " " * len(last) + "\r")
    stream.flush()
    if "error" in result:
        raise result["error"]
    return result.get("value")


MENU_MODE_FILE = Path(__file__).resolve().parent / "menu-mode.txt"


def menu_mode():
    """Easy Mode menyembunyikan pilihan teknis, Advanced menampilkan semua."""
    env = os.environ.get("AVELO_MENU_MODE", "").strip().lower()
    if env in ("easy", "advanced"):
        return env
    try:
        saved = MENU_MODE_FILE.read_text(encoding="utf-8").strip().lower()
    except OSError:
        saved = ""
    return saved if saved in ("easy", "advanced") else "easy"


def set_menu_mode(mode):
    mode = "advanced" if str(mode).lower() == "advanced" else "easy"
    os.environ["AVELO_MENU_MODE"] = mode
    try:
        MENU_MODE_FILE.write_text(mode + "\n", encoding="utf-8")
    except OSError:
        pass
    return mode


def menu_items(mode=None, pending=0, features=None):
    """Menu ringkas tanpa deskripsi. Penjelasan ada di Help.

    1-5 sama di kedua mode. Help sebelum Keluar, Keluar terakhir.
    Label bintang PRO hilang bila fiturnya sudah aktif.
    """
    mode = mode or menu_mode()
    items = [
        ("Start", "start"), ("Status", "status"), ("Stop", "stop"),
        ("Pairing", "pairing"), ("Guide", "guide"),
    ]
    if mode == "advanced":
        items += [
            (t("approvals"), "approvals"),
            (t("settings"), "settings"),
            (t("playbooks"), "playbooks"),
            (pro_label(t("dashboard"), "dashboard", features), "dashboard"),
            (pro_label(t("updates"), "priority_update", features), "updates"),
            (t("license"), "license"),
            ("Logs", "logs"),
            ("Rotate Token", "rotate"),
            ("Bahasa / Language", "language"),
            ("Easy Mode", "easy"),
        ]
    else:
        if pending:
            items.append((t("approvals"), "approvals"))
        items.append((pro_label(t("dashboard"), "dashboard", features),
                      "dashboard"))
        items.append((t("license"), "license"))
        items.append(("Bahasa / Language", "language"))
        items.append(("Advanced Mode", "advanced"))
    items.append((t("help"), "help"))
    items.append((t("exit"), "exit"))
    return items


# Penjelasan singkat tiap pilihan menu, satu kalimat jelas.
MENU_DESCRIPTIONS = {
    "start": "desc_start", "status": "desc_status",
    "stop": "desc_stop", "pairing": "desc_pairing",
    "guide": "desc_guide", "approvals": "desc_approvals",
    "settings": "desc_settings", "playbooks": "desc_playbooks",
    "dashboard": "desc_dashboard", "updates": "desc_updates",
    "license": "desc_license", "language": "desc_language",
    "easy": "desc_easy", "advanced": "desc_advanced",
    "logs": "desc_logs", "rotate": "desc_rotate", "help": "desc_help",
    "exit": "desc_exit",
}


def menu_description(action):
    key = MENU_DESCRIPTIONS.get(action)
    return t(key) if key else ""


def format_menu_lines(items):
    """Baris menu clean: nomor dan nama saja, tanpa deskripsi."""
    return ["%2d. %s" % (number, label)
            for number, (label, _action) in enumerate(items, 1)]


def print_menu_items(items):
    for line in format_menu_lines(items):
        print(line)


HELP_ORDER = [
    "start", "status", "stop", "pairing", "guide", "approvals",
    "settings", "playbooks", "dashboard", "updates", "license",
    "logs", "rotate", "language", "easy", "advanced", "help", "exit",
]
HELP_LABELS = {
    "start": "Start", "status": "Status", "stop": "Stop",
    "pairing": "Pairing", "guide": "Guide", "logs": "Logs",
    "rotate": "Rotate Token", "language": "Bahasa / Language",
    "easy": "Easy Mode", "advanced": "Advanced Mode",
}


HELP_GROUPS = [
    ("help_group_basic",
     ["start", "status", "stop", "pairing", "guide"]),
    ("help_group_permission",
     ["approvals", "settings", "playbooks", "dashboard"]),
    ("help_group_more",
     ["updates", "license", "logs", "rotate", "language",
      "easy", "advanced", "help", "exit"]),
]

_ANSI_RE = re.compile(r"\033\[[0-9;]*m")


def _visible_len(text):
    return len(_ANSI_RE.sub("", text))


def _help_row(label, description, width):
    """Satu baris dua kolom: nama sejajar, penjelasan terbungkus rapi."""
    label_col = 25
    desc_col = 2 + label_col + 2
    desc_width = max(24, width - desc_col)
    wrapped = textwrap.wrap(description, desc_width) or [""]
    pad = " " * max(1, label_col - _visible_len(label))
    lines = ["  " + label + pad + "  " + wrapped[0]]
    lines += [" " * desc_col + part for part in wrapped[1:]]
    return lines


def help_lines(features=None, width=None):
    """Dokumentasi menu untuk submenu Help, EN dan ID.

    Tiga kelompok ringkas, dua kolom sejajar, baris kosong antar
    kelompok. Tidak ada lagi nama dan penjelasan bertumpuk rapat.
    """
    if width is None:
        width = shutil.get_terminal_size((88, 24)).columns
    width = max(72, min(int(width), 100))
    labels = dict(HELP_LABELS)
    for action in ("approvals", "settings", "playbooks", "dashboard",
                   "updates", "license", "help", "exit"):
        labels[action] = t(action)
    lines = [t("help_intro"), ""]
    for group_key, actions in HELP_GROUPS:
        lines.append(t(group_key))
        lines.append("-" * len(t(group_key)))
        for action in actions:
            label = labels[action]
            if action == "dashboard":
                label = pro_label(label, "dashboard", features)
            elif action == "updates":
                label = pro_label(label, "priority_update", features)
            lines += _help_row(label, menu_description(action), width)
        lines.append("")
    lines.append(t("help_notes"))
    lines.append("-" * len(t("help_notes")))
    lines += _help_row("Pairing", t("help_pairing"), width)
    lines += _help_row("Account", t("help_account"), width)
    lines += _help_row("Error", t("help_next"), width)
    return lines


def do_help(input_fn=None, stack=None):
    input_fn = input_fn or input
    stack = (stack or NavStack()).push(t("help"))
    try:
        print_nav(stack)
        try:
            features = license_client.status()["features"]
        except Exception:
            features = []
        for line in help_lines(features):
            print(line)
        print()
        print(" 0.", t("back"))
        while True:
            choice = input_fn(t("choose_back")).strip()
            if choice in ("", "0"):
                return 0
            print(t("invalid"))
            next_step("next_choice")
    finally:
        stack.pop()


# Urutan fitur lisensi yang tetap, Free dulu lalu Pro dan Team.
LICENSE_FEATURE_ORDER = [
    "remote_basic", "pairing_basic", "core_playbook",
    "ocr", "layered_detection", "custom_playbook", "dashboard",
    "priority_update", "full_access_audit", "team_playbooks",
]


def license_feature_lines(info):
    """Fitur lisensi per baris dengan penjelasan, bukan daftar koma.

    Fitur aktif tampil biasa. Fitur Pro yang belum aktif tampil
    dengan label PRO ungu, supaya jelas mana yang terkunci.
    """
    active = [name for name in LICENSE_FEATURE_ORDER
              if name in (info.get("features") or [])]
    lines = [t("license_active_features") + ":"]
    for name in active:
        lines.append("  - " + t("feature_" + name))
        lines.append("    " + t("feature_" + name + "_desc"))
    locked = [name for name in LICENSE_FEATURE_ORDER
              if name not in active]
    if locked:
        lines.append("")
        lines.append(t("license_locked_features") + ":")
        for name in locked:
            label = t("feature_" + name)
            if name == "team_playbooks":
                label = "%s %s" % (label, team_badge())
            else:
                label = pro_label(label, name, active)
            lines.append("  - " + label)
            lines.append("    " + t("feature_" + name + "_desc"))
    return lines



class NavStack:
    """Tumpukan sesi menu berhierarki.

    Sesi lama diteruskan ke sesi baru: tiap submenu didorong ke
    tumpukan dengan konteks pilihannya, lalu Kembali melepas satu
    tingkat saja ke menu induknya. Tidak ada lompatan tiba tiba
    ke menu utama dan informasi yang sudah tampil tidak tertimpa,
    karena tidak ada clear dan garis pemisah sesi memisahkan
    tiap tingkat dengan jalur breadcrumb yang jelas.
    """

    def __init__(self, root=None):
        self._items = [(root or t("main_menu"), {})]

    def push(self, title, context=None):
        self._items.append((str(title), dict(context or {})))
        return self

    def pop(self):
        if len(self._items) > 1:
            return self._items.pop()
        return self._items[0]

    @property
    def depth(self):
        return len(self._items)

    @property
    def title(self):
        return self._items[-1][0]

    @property
    def context(self):
        merged = {}
        for _title, context in self._items:
            merged.update(context)
        return merged

    def breadcrumb(self):
        return " > ".join(title for title, _ctx in self._items)


def print_nav(stack):
    """Garis pemisah sesi plus jalur menu saat ini."""
    print("-" * 40)
    print(stack.breadcrumb())
    print()


def confirm_yes_no(prompt=None, input_fn=None):
    """Konfirmasi y/N. Kosong berarti N, pilihan aman."""
    answer = (input_fn or input)(prompt or t("confirm_yn")).strip().lower()
    return answer in ("y", "yes", "ya")

PLANET_FRAMES = [
    [
        '        .-~~~~-.',
        "      .'        '.",
        '     /   Avelo    \\',
        '    |              |',
        '     \\            /',
        "      '.        .'",
        "        '-____-'",
    ],
    [
        '        .-~~~~-.',
        "      .'        '.",
        '  ---/   Avelo    \\---',
        '    |              |',
        '     \\            /',
        "      '.        .'",
        "        '-____-'",
    ],
    [
        '        .-~~~~-.',
        "      .'        '.",
        ' ---/    Avelo     \\---',
        '    |              |',
        ' ---\\            /---',
        "      '.        .'",
        "        '-____-'",
    ],
    [
        '           *',
        '        .-~~~~-.',
        "      .'        '.",
        ' ---/    Avelo     \\---  o',
        '    |              |',
        ' ---\\            /---',
        "      '.        .'",
        "        '-____-'",
    ],
]


def _key_pressed():
    if os.name == "nt":
        try:
            import msvcrt
            return msvcrt.kbhit()
        except Exception:
            return False
    try:
        import select
        ready, _, _ = select.select([sys.stdin], [], [], 0)
        return bool(ready)
    except Exception:
        return False


def show_intro(frames=None, sleep=time.sleep, key_pressed=None,
               out=None, enabled=None):
    """Splash logo planet di tengah terminal, lalu hilang.

    GIF logo dirender ANSI true color ukuran kecil-sedang.
    Tombol apa saja melewatinya. AVELO_NO_ANIMATION=1 mematikan.
    Tidak jalan bila output bukan terminal.
    Bila GIF atau Pillow tidak tersedia, fallback ASCII planet.
    """
    if enabled is None:
        enabled = os.environ.get("AVELO_NO_ANIMATION", "") != "1"
    stream = out or sys.stdout
    if not enabled:
        return False
    if out is None and not getattr(sys.stdout, "isatty", lambda: False)():
        return False
    pressed = key_pressed or _key_pressed
    if frames is None:
        try:
            import terminal_animation
            if terminal_animation.show_animation(
                    out=stream, sleep=sleep, key_pressed=pressed,
                    enabled=True):
                return True
        except Exception:
            pass
    import shutil
    width = shutil.get_terminal_size((80, 24)).columns
    for frame in (frames or PLANET_FRAMES):
        if pressed():
            return True
        pad = " " * max(0, (width - max(len(line) for line in frame)) // 2)
        stream.write("\n".join(pad + line for line in frame) + "\n")
        stream.flush()
        sleep(0.62)  # fallback splash total sekitar 2,5 detik
    return True


def clear():
    # ANSI langsung, tanpa proses cls yang membuat layar blank sesaat.
    try:
        import terminal_animation
        terminal_animation.enable_ansi()
    except Exception:
        pass
    sys.stdout.write("\033[H\033[2J")
    sys.stdout.flush()


_panel_animated = False


def show_header():
    info = agentctl.header_info()
    # Panel planet kecil di header menu, latar transparan.
    global _panel_animated
    panel = []
    try:
        import terminal_animation
        terminal_animation.enable_ansi()
        # Animasi ringan sekali saat menu pertama tampil, lalu statis
        # dari cache supaya input menu tidak terganggu.
        if not _panel_animated and sys.stdout.isatty():
            _panel_animated = True
            if terminal_animation.show_panel_animation(
                    key_pressed=_key_pressed):
                panel = []
            else:
                panel = terminal_animation.panel_lines()
        else:
            panel = terminal_animation.panel_lines()
    except Exception:
        panel = []
    for line in panel:
        print(line)
    print(TITLE)
    print()
    mode = menu_mode()
    pending = info.get("pending_approvals") or 0
    try:
        license_info = license_client.status(include_owner=True)
    except Exception:
        license_info = {"tier": "free", "features": []}
    greet = greeting(license_info)
    if greet:
        print(greet)
        print()
    rows = [
        (t("account"), account_label(license_info)),
        ("Status", agentctl.color_status(info["status"])),
        (t("address"), "%s:%s" % (info["address"], info["port"])),
        (t("admin"), t("yes") if info["admin"] else t("no")),
        (t("mode"), "Easy" if mode == "easy" else "Advanced"),
    ]
    width = max(len(label) for label, _value in rows)
    for label, value in rows:
        print("%s : %s" % (label.ljust(width), value))
    if (info.get("probe") or {}).get("state") == "other":
        print(t("port_other") % info["port"])
    ready = info["status"] == "RUNNING"
    connection = agentctl.color_text(
        t("connection_ready") if ready else t("connection_waiting"),
        GREEN if ready else YELLOW)
    print("%s \u2022 %s: %s \u2022 %s: %s" % (
        connection, t("permission_summary"),
        agentctl.mode_label(info.get("mode")),
        t("pending_summary"), pending))
    print()
    items = menu_items(mode, pending,
                       features=license_info.get("features"))
    print_menu_items(items)
    info["menu_mode"] = mode
    info["menu_items"] = items
    info["license"] = license_info
    return info


def do_start():
    probe = agentctl.probe_status()
    stop_old = False
    if probe["state"] == "other":
        print(t("port_other") % agentctl.configured_port())
        answer = input(t("stop_old_q")).strip().lower()
        if answer not in ("ya", "yes"):
            print(t("cancelled"))
            return
        stop_old = True
    agentctl.cmd_start(SimpleNamespace(timeout=20, stop_old=stop_old))


def _consume_key():
    """Ambil tombol yang ditekan supaya tidak masuk pilihan menu."""
    if os.name == "nt":
        try:
            import msvcrt
            if msvcrt.kbhit():
                msvcrt.getwch()
        except Exception:
            pass


def pairing_countdown(expires_at=None, out=None, sleep=time.sleep,
                      key_pressed=None, clock=time.time,
                      state_provider=None, total_seconds=300):
    """Menunggu pairing kuning dengan bar, berhasil hijau cerah.

    Tombol ditekan mengembalikan "key" tanpa membatalkan kode.
    Pemanggil meminta konfirmasi ganti baru atau batalkan.
    """
    stream = out or sys.stdout
    if out is None and not getattr(sys.stdout, "isatty", lambda: False)():
        return "skipped"
    provider = state_provider or agentctl.pairing_state
    if expires_at is None:
        expires_at = (provider() or {}).get("expires_at")
    if not expires_at:
        return "skipped"
    pressed = key_pressed or _key_pressed
    last_line = ""
    width = agentctl.BOX_WIDTH
    top, bottom, side = agentctl.box_chars(
        getattr(stream, "encoding", None))
    stream.write(top + "\n")
    stream.flush()

    def show(text, color=None):
        nonlocal last_line
        styled = agentctl.color_text(
            text, color or "255;255;255",
            is_tty=getattr(stream, "isatty", lambda: False)())
        inner = "  " + styled
        pad = max(0, width - len(text) - 2)
        line = side + inner + " " * pad + side
        padded = line + " " * max(0, len(last_line) - len(line))
        stream.write("\r" + padded)
        stream.flush()
        last_line = line

    def finish(text, color=None):
        show(text, color)
        stream.write("\n" + bottom + "\n")
        stream.flush()

    try:
        while True:
            remaining = int(expires_at - clock() + 0.999)
            if remaining <= 0:
                finish(t("pairing_expired"), RED)
                next_step("next_pairing_new")
                return "expired"
            state = provider() or {}
            if not state.get("active"):
                finish(t("pairing_success"), GREEN)
                return "used"
            if pressed():
                _consume_key()
                finish(t("pairing_waiting"), YELLOW)
                return "key"
            total = max(1, int(total_seconds or 300))
            filled = max(0, min(10, round(10 * remaining / total)))
            bar = "\u2588" * filled + "\u2591" * (10 - filled)
            show("%s %d:%02d %s" % (
                t("pairing_waiting"), remaining // 60,
                remaining % 60, bar), YELLOW)
            sleep(min(1.0, max(0.05, expires_at - clock())))
    except KeyboardInterrupt:
        stream.write("\n")
        stream.flush()
        return "key"


def do_pairing(input_fn=None):
    input_fn = input_fn or input
    print(t("pairing_who"))
    print(" 1.", agentctl.role_plain("operator"))
    print(" 2.", agentctl.role_plain("viewer"))
    print(" 3.", agentctl.role_plain("auditor"))
    print(" 4.", agentctl.role_plain("owner"))
    print(" 0.", t("cancel"))
    choice = input_fn(t("choose_0_4")).strip() or "1"
    if choice == "0":
        print(t("cancelled"))
        return
    roles = {"1": "operator", "2": "viewer", "3": "auditor", "4": "owner"}
    role = roles.get(choice)
    if not role:
        print(t("invalid"))
        next_step("next_choice")
        return
    while True:
        result = agentctl.cmd_pair(
            SimpleNamespace(minutes=5, scopes="", role=role))
        if result != 0:
            return
        outcome = pairing_countdown()
        if outcome != "key":
            return
        # Kode masih berlaku. Jangan langsung stop.
        if confirm_yes_no(t("pairing_replace_q"), input_fn):
            continue
        if agentctl.cancel_pairing():
            print(t("pairing_cancelled"))
        else:
            print(t("pairing_cancel_failed"))
            next_step("next_pairing_new")
        return


def do_rotate():
    answer = input(t("rotate_q"))
    if answer.strip().lower() not in ("ya", "yes"):
        print(t("cancelled"))
        return
    agentctl.cmd_rotate(SimpleNamespace(yes=True))


def do_settings(input_fn=None, stack=None):
    input_fn = input_fn or input
    stack = (stack or NavStack()).push(t("settings"))
    while True:
        print_nav(stack)
        data = agentctl.print_settings()
        print()
        print(" 1.", agentctl.mode_plain("strict"))
        print(" 2.", agentctl.mode_plain("balanced"))
        print(" 3.", agentctl.mode_plain("free"))
        print(" 4.", t("revoke_one"))
        print(" 5.", t("revoke_all"))
        print(" 6.", t("clear_session"))
        print(" 0.", t("back"))
        choice = input_fn(t("choose_0_6")).strip()
        print()
        if choice == "0":
            stack.pop()
            return
        if choice in {"1", "2", "3"}:
            agentctl.set_permission_mode(
                {"1": "strict", "2": "balanced", "3": "free"}[choice])
        elif choice == "4":
            grants = data.get("always_allow_forever") or []
            if not grants:
                print(t("no_permanent"))
            else:
                raw = input_fn(t("revoke_number")).strip()
                try:
                    item = grants[int(raw) - 1]
                except (ValueError, IndexError):
                    print(t("invalid_number"))
                else:
                    agentctl.revoke_forever(item.get("role"),
                                            item.get("action_type"))
        elif choice == "5":
            if confirm_yes_no(t("revoke_all_q"), input_fn):
                agentctl.revoke_forever(all_grants=True)
            else:
                print(t("cancelled"))
        elif choice == "6":
            agentctl.clear_session_grants()
        else:
            print(t("invalid"))


def do_approvals(input_fn=None, stack=None):
    input_fn = input_fn or input
    stack = (stack or NavStack()).push(t("approvals"))
    print_nav(stack)
    approvals = agentctl.pending_approvals()
    if not approvals:
        print(t("no_pending"))
        stack.pop()
        return
    mode = agentctl.settings_data().get("mode")
    for item in approvals:
        print(t("request_title"))
        if item.get("task_goal"):
            print(t("task") + ":", item.get("task_goal"))
        print(t("requested") + ":", str(item.get("action") or "")[:300])
        print(t("for") + ":", agentctl.action_plain(item.get("action_type")))
        print(t("requested_by") + ": %s (%s)" % (item.get("requested_by"),
              agentctl.role_label(item.get("role"))))
        print(t("time_left") + ":", int(item.get("remaining_seconds") or 0), t("seconds"))
        print()
        print(" 1.", t("allow_once"))
        print(" 2.", t("allow_session"))
        print(" 3.", t("allow_forever"))
        print(" 4.", t("deny"))
        print(" 0.", t("skip"))
        if mode == "strict":
            print(t("strict_note"))
        choice = input_fn(t("choose_0_4_plain")).strip()
        decisions = {"1": "allow_once", "2": "always_allow",
                     "3": "always_allow_forever", "4": "deny"}
        decision = decisions.get(choice)
        if not decision:
            print(t("skipped"))
            print()
            continue
        pin = input_fn(t("pin_q")).strip()
        agentctl.decide_approval(item.get("id"), decision, pin)
        print()
    stack.pop()

def do_language(input_fn=None, stack=None):
    input_fn = input_fn or input
    stack = (stack or NavStack()).push("Bahasa / Language")
    while True:
        print_nav(stack)
        print(" 1. English")
        print(" 2. Indonesia")
        print(" 0.", t("back"))
        choice = input_fn(t("choose_0_4_plain")).strip()
        if choice == "0":
            stack.pop()
            return
        if choice in ("1", "2"):
            code = i18n.set_language("en" if choice == "1" else "id")
            print(t("language_saved") % i18n.language_name(code))
            # Tetap di submenu bahasa dengan konteks yang sama,
            # pemilik memilih Kembali sendiri untuk naik satu tingkat.
            continue
        print(t("invalid"))


def do_version_switch(lister=None, downloader=None, installer=None,
                      input_fn=None, stack=None):
    """Pilih versi lama atau baru dari GitHub Releases.

    Konfirmasi y/N sebelum download dan sebelum pasang.
    Downgrade diberi peringatan jelas. Download diverifikasi
    SHA256 oleh update_checker, pasang ke folder baru, folder
    sekarang tetap ada untuk rollback. Batal di tingkat mana pun
    kembali ke daftar versi yang sama, konteks tidak hilang.
    """
    import update_checker
    input_fn = input_fn or input
    lang = i18n.language()
    stack = (stack or NavStack()).push(t("update_switch_title"))
    try:
        while True:
            print_nav(stack)
            print(t("update_switch_note"))
            print(t("update_current_version") % agentctl.VERSION)
            print()
            try:
                result = run_with_loading(
                    t("loading_versions"),
                    lambda: (lister(agentctl.VERSION, lang=lang)
                             if lister is not None else
                             update_checker.list_versions(
                                 agentctl.VERSION, lang=lang)))
            except Exception as exc:
                print(t("update_failed") % exc)
                next_step("next_update")
                input_fn(t("choose_0_4_plain"))
                return 1
            if not result.get("ok"):
                print(result.get("message") or t("update_no_versions"))
                print(" 0.", t("back"))
                input_fn(t("choose_0_4_plain"))
                return 1
            versions = result.get("versions") or []
            for number, entry in enumerate(versions, 1):
                marks = []
                if entry.get("is_current"):
                    marks.append(t("update_version_current"))
                if entry.get("is_latest"):
                    marks.append(t("update_version_latest"))
                relation = entry.get("relation")
                if relation == "newer":
                    marks.append(t("update_version_newer"))
                elif relation == "older":
                    marks.append(t("update_version_older"))
                date = str(entry.get("published_at") or "")[:10]
                print("%2d. Avelo %s%s%s" % (
                    number, entry.get("version"),
                    (" (%s)" % ", ".join(marks)) if marks else "",
                    (" - %s %s" % (t("update_published"), date))
                    if date else ""))
            print(" 0.", t("back"))
            choice = input_fn(t("update_choose_version")).strip()
            if choice in ("", "0"):
                return 0
            try:
                entry = versions[int(choice) - 1]
            except (ValueError, IndexError):
                print(t("invalid"))
                continue
            version = str(entry.get("version") or "")
            # Detail versi terpilih tampil di sesi yang sama.
            print()
            print("Avelo", version)
            for line in entry.get("summary_lines") or []:
                print("-", line)
            if entry.get("is_current") or version == agentctl.VERSION:
                print(t("update_version_same"))
                continue
            if entry.get("downgrade") or entry.get("relation") == "older":
                print(t("update_downgrade_warn"))
            if not confirm_yes_no(
                    t("update_download_q") % version, input_fn):
                print(t("cancelled"))
                continue
            asset = entry.get("asset") or {}
            try:
                download = downloader or update_checker.download_asset
                downloaded = run_with_loading(
                    t("loading_download"),
                    lambda: download(
                        asset,
                        Path(__file__).resolve().parent / "updates",
                        lang=lang))
            except Exception as exc:
                print(t("update_failed") % exc)
                continue
            if not confirm_yes_no(
                    t("update_install_switch_q") % version, input_fn):
                print(t("cancelled"))
                continue
            try:
                install = installer or update_checker.install_update
                installed = run_with_loading(
                    t("loading_install"),
                    lambda: install(
                        Path(downloaded["path"]),
                        Path(__file__).resolve().parent,
                        version,
                        approved=True,
                        expected_sha256=asset.get("sha256") or "",
                        lang=lang))
            except Exception as exc:
                print(t("update_failed") % exc)
                continue
            print(t("update_installed") % installed.get("installed_to"))
            print(t("update_next"))
            print(t("done") + ".")
            print(" 0.", t("back"))
            input_fn(t("choose_0_4_plain"))
            return 0
    finally:
        stack.pop()


def do_updates(force=False, checker=None, downloader=None,
               installer=None, input_fn=None, lister=None, stack=None):
    """Menu update berhierarki.

    Cek biasa maksimal sehari sekali lewat cache update_checker.
    Dari sini pemilik bisa download versi terbaru, nanti,
    lewati versi ini, atau tukar ke versi lama atau baru.
    Kembali dari submenu tukar versi menampilkan menu update
    yang sama lagi, bukan menu utama.
    """
    import update_checker
    input_fn = input_fn or input
    lang = i18n.language()
    check = checker or update_checker.check_for_update
    stack = (stack or NavStack()).push(t("updates"))
    try:
        try:
            result = run_with_loading(
                t("loading_update"),
                lambda: check(agentctl.VERSION, lang=lang, force=force))
        except Exception as exc:
            print(t("update_failed") % exc)
            next_step("next_update")
            return 1
        if not result.get("ok"):
            if force or not result.get("from_cache"):
                print(result.get("message") or t("update_failed") % "")
            return 1
        while True:
            print_nav(stack)
            if not result.get("update_available"):
                if not force:
                    return 0
                print(t("update_none"))
                print(t("update_current_version") % agentctl.VERSION)
                print(" 1.", t("update_switch"))
                print(" 0.", t("back"))
                choice = input_fn(t("choose_0_4_plain")).strip()
                if choice == "1":
                    do_version_switch(
                        lister=lister, downloader=downloader,
                        installer=installer, input_fn=input_fn,
                        stack=stack)
                    continue
                return 0
            print(update_checker.format_update_notification(result, lang))
            print(" 1.", t("update_download"))
            print(" 2.", t("update_later"))
            print(" 3.", t("update_skip"))
            print(" 4.", t("update_switch"))
            print(" 0.", t("back"))
            choice = input_fn(t("choose") % 4).strip()
            if choice == "0":
                return 0
            if choice == "4":
                do_version_switch(
                    lister=lister, downloader=downloader,
                    installer=installer, input_fn=input_fn, stack=stack)
                continue
            if choice == "3":
                update_checker.skip_version(result.get("latest_version"))
                print(t("update_skip") + ": "
                      + str(result.get("latest_version")))
                return 0
            if choice != "1":
                update_checker.mark_later()
                return 0
            asset = result.get("asset") or {}
            if not confirm_yes_no(
                    t("update_download_q")
                    % result.get("latest_version"), input_fn):
                print(t("cancelled"))
                continue
            try:
                download = downloader or update_checker.download_asset
                downloaded = run_with_loading(
                    t("loading_download"),
                    lambda: download(
                        asset,
                        Path(__file__).resolve().parent / "updates",
                        lang=lang))
            except Exception as exc:
                print(t("update_failed") % exc)
                continue
            if not confirm_yes_no(t("update_install_q"), input_fn):
                print(t("cancelled"))
                continue
            try:
                install = installer or update_checker.install_update
                installed = run_with_loading(
                    t("loading_install"),
                    lambda: install(
                        Path(downloaded["path"]),
                        Path(__file__).resolve().parent,
                        result.get("latest_version"),
                        approved=True,
                        expected_sha256=asset.get("sha256") or "",
                        lang=lang))
            except Exception as exc:
                print(t("update_failed") % exc)
                continue
            print(t("update_installed") % installed.get("installed_to"))
            print(t("update_next"))
            print(t("done") + ".")
            return 0
    finally:
        stack.pop()


def check_update_on_open():
    """Cek update saat menu dibuka, maksimal sehari sekali."""
    if os.environ.get("AVELO_NO_UPDATE_CHECK") == "1":
        return None
    if not license_client.has_feature("priority_update"):
        return None
    if not getattr(sys.stdout, "isatty", lambda: False)():
        return None
    try:
        return do_updates(force=False)
    except Exception:
        return None


def _playbook_candidates(input_fn, stack, store=None):
    """Submenu kandidat. Keputusan kembali ke daftar kandidat."""
    import playbooks as playbook_module
    store = store or playbook_module.PlaybookStore()
    stack.push(t("playbook_candidates_menu"))
    try:
        while True:
            print_nav(stack)
            pending = store.list_candidates(status="pending")
            if not pending:
                print(t("playbook_none"))
                print(" 0.", t("back"))
                input_fn(t("choose_0_4_plain"))
                return 0
            for number, item in enumerate(pending, 1):
                book = item.get("playbook") or {}
                print("%2d. %s" % (number, book.get("name")
                                  or book.get("id")))
                print("    ", str(item.get("evidence") or "")[:200])
            print(" 0.", t("back"))
            choice = input_fn(t("playbook_approve_q")).strip()
            if choice in ("", "0"):
                return 0
            try:
                item = pending[int(choice) - 1]
            except (ValueError, IndexError):
                print(t("invalid"))
                continue
            print(" 1.", t("allow_once"))
            print(" 2.", t("deny"))
            print(" 0.", t("cancel"))
            decision = input_fn(t("choose_0_4_plain")).strip()
            if decision == "1":
                store.approve(item.get("id"), owner_approved=True)
                print(t("playbook_approved"))
            elif decision == "2":
                store.reject(item.get("id"), owner_approved=True)
                print(t("playbook_rejected"))
            elif decision == "0":
                print(t("cancelled"))
            else:
                print(t("invalid"))
            # Tetap di submenu kandidat, daftar dimuat ulang di
            # sesi yang sama. Kembali hanya lewat pilihan 0.
    finally:
        stack.pop()


def _playbook_custom(input_fn, stack):
    """Submenu custom playbook: daftar, validasi, impor."""
    import playbooks as playbook_module
    stack.push(t("playbook_custom"))
    try:
        while True:
            print_nav(stack)
            entries = playbook_module.list_custom_playbooks()
            if not entries:
                print(t("playbook_custom_none"))
                print(playbook_module.custom_playbook_dir())
            for entry in entries:
                state = t("playbook_valid") if entry.get("valid") \
                    else t("playbook_invalid")
                print("-", entry.get("name"),
                      "v%s" % entry.get("version"), "(%s)" % state)
                for problem in entry.get("problems") or []:
                    print("  ", problem)
            print()
            print(" 1.", t("playbook_validate"))
            print(" 2.", t("playbook_import"))
            print(" 0.", t("back"))
            choice = input_fn(t("choose_0_4_plain")).strip()
            if choice in ("", "0"):
                return 0
            if choice not in ("1", "2"):
                print(t("invalid"))
                continue
            path = input_fn(t("playbook_path_q")).strip().strip('"')
            if not path:
                print(t("cancelled"))
                continue
            if choice == "1":
                result = playbook_module.validate_playbook_file(path)
                if result["ok"]:
                    book = result["playbook"]
                    print(t("playbook_valid") + ":",
                          book.get("name"),
                          "v%s" % book.get("version"))
                else:
                    print(t("playbook_invalid") + ":")
                    for problem in result["problems"]:
                        print("-", problem)
                print(t("done") + ".")
                continue
            try:
                result = playbook_module.import_playbook(path)
            except Exception as exc:
                print(exc)
                if confirm_yes_no(t("playbook_overwrite_q"), input_fn):
                    try:
                        result = playbook_module.import_playbook(
                            path, overwrite=True)
                    except Exception as exc2:
                        print(exc2)
                        continue
                else:
                    print(t("cancelled"))
                    continue
            print(t("playbook_imported") + ":", result["path"])
            print(t("done") + ".")
            # Tetap di submenu custom, daftar dimuat ulang.
    finally:
        stack.pop()



def do_playbooks(input_fn=None, stack=None):
    """Menu playbook berhierarki.

    Daftar yang sudah tampil tidak hilang: detail dan kandidat
    adalah submenu di atas daftar ini. Kembali dari submenu
    menampilkan daftar playbook lagi, bukan menu utama.
    """
    import playbooks as playbook_module
    input_fn = input_fn or input
    stack = (stack or NavStack()).push(t("playbooks"))
    try:
        while True:
            print_nav(stack)
            print(t("playbook_list"))
            books = []
            try:
                books = playbook_module.list_playbooks(
                    include_custom=license_client.has_feature(
                        "custom_playbook"))
                for number, book in enumerate(books, 1):
                    state = (t("playbook_cached") if book.get("cached")
                             else t("playbook_on_demand"))
                    print("%2d. %s v%s (%s)" % (
                        number, book.get("name"),
                        book.get("version"), state))
            except Exception as exc:
                print(exc)
            print()
            print(" 1.", t("playbook_detail"))
            print(" 2.", t("playbook_candidates_menu"))
            print(" 3.", pro_label(t("playbook_custom"), "custom_playbook"))
            print(" 0.", t("back"))
            choice = input_fn(t("choose_0_4_plain")).strip()
            if choice in ("", "0"):
                return 0
            if choice == "2":
                _playbook_candidates(input_fn, stack)
                continue
            if choice == "3":
                if require_pro("custom_playbook"):
                    _playbook_custom(input_fn, stack)
                continue
            if choice != "1":
                print(t("invalid"))
                continue
            # Submenu detail: konteks daftar playbook dipertahankan.
            stack.push(t("playbook_detail"),
                       {"playbooks": [b.get("name") for b in books]})
            try:
                while True:
                    print_nav(stack)
                    for number, book in enumerate(books, 1):
                        print("%2d. %s" % (number, book.get("name")))
                    print(" 0.", t("back"))
                    pick = input_fn(t("playbook_choose")).strip()
                    if pick in ("", "0"):
                        break
                    try:
                        book = books[int(pick) - 1]
                    except (ValueError, IndexError):
                        print(t("invalid"))
                        continue
                    print()
                    print(book.get("name"))
                    print(t("playbook_app") + ":",
                          book.get("app") or "-")
                    print(t("playbook_version") + ":",
                          book.get("version") or "-")
                    print(t("playbook_state") + ":",
                          t("playbook_cached") if book.get("cached")
                          else t("playbook_on_demand"))
                    print(t("done") + ".")
                    # Detail selesai, tetap di submenu detail.
            finally:
                stack.pop()
    finally:
        stack.pop()


def do_guide(input_fn=None, stack=None):
    """Guide sebagai submenu: hasil tetap terlihat, bisa ulang."""
    input_fn = input_fn or input
    stack = (stack or NavStack()).push(t("guide_title"))
    try:
        while True:
            print_nav(stack)
            agentctl.cmd_guide(SimpleNamespace())
            print()
            print(" 1.", t("guide_title"))
            print(" 0.", t("back"))
            choice = input_fn(t("choose_0_4_plain")).strip()
            if choice != "1":
                return 0
    finally:
        stack.pop()


def do_mode(input_fn=None, stack=None):
    """Easy dan Advanced Mode sebagai submenu berhierarki."""
    input_fn = input_fn or input
    stack = (stack or NavStack()).push(t("mode"))
    try:
        while True:
            print_nav(stack)
            print(t("mode") + ":",
                  "Easy" if menu_mode() == "easy" else "Advanced")
            print(" 1. Easy Mode")
            print(" 2. Advanced Mode")
            print(" 0.", t("back"))
            choice = input_fn(t("choose_0_4_plain")).strip()
            if choice in ("", "0"):
                return menu_mode()
            if choice in ("1", "2"):
                mode = set_menu_mode(
                    "easy" if choice == "1" else "advanced")
                print(t("now_mode")
                      % ("Easy" if mode == "easy" else "Advanced"))
                print(t("done") + ".")
                continue
            print(t("invalid"))
    finally:
        stack.pop()



def do_license(input_fn=None, stack=None, client=None):
    """Submenu Lisensi: status tier, sisa masa, laptop terikat,
    masukkan key, validasi online, unbind. Easy dan Advanced."""
    input_fn = input_fn or input
    client = client or license_client
    stack = (stack or NavStack()).push(t("license"))
    try:
        while True:
            print_nav(stack)
            info = client.status(include_owner=True) \
                if client is license_client else client.status()
            print(t("account") + ":", account_label(info))
            greet = greeting(info)
            if greet:
                print(greet)
            print()
            for line in license_feature_lines(info):
                print(line)
            print()
            if info.get("expires_at"):
                print(t("license_expires") + ":", info["expires_at"])
            if info.get("offline_until"):
                print(t("license_offline") + ":", info["offline_until"])
            print(t("license_device") + ":",
                  info.get("device_hash_short") or "-")
            if info.get("reason"):
                print(t("license_reason") + ":", info["reason"])
            if not info.get("has_key"):
                print(t("license_none"))
            print()
            print(" 1.", t("license_enter"))
            print(" 2.", t("license_validate"))
            print(" 3.", t("license_unbind"))
            print(" 0.", t("back"))
            choice = input_fn(t("choose_0_3")).strip()
            print()
            if choice in ("", "0"):
                return 0
            try:
                if choice == "1":
                    print(t("license_key_hint"))
                    if input_fn is input:
                        key = license_client.read_secret(
                            t("license_key_q"))
                    else:
                        key = input_fn(t("license_key_q"))
                    result = run_with_loading(
                        t("loading_license"),
                        lambda: client.activate(
                            license_client.normalize_key(key),
                            version=agentctl.VERSION))
                    print(t("license_activated")
                          % result["tier"].capitalize())
                    greet = greeting(result)
                    if greet:
                        print(greet)
                elif choice == "2":
                    result = run_with_loading(
                        t("loading_license"),
                        lambda: client.validate(
                            version=agentctl.VERSION))
                    print(t("license_tier") + ":",
                          result["tier"].capitalize())
                    if result.get("reason"):
                        print(t("license_reason") + ":", result["reason"])
                elif choice == "3":
                    run_with_loading(t("loading_license"),
                                     client.deactivate)
                    print(t("license_unbound"))
                else:
                    print(t("invalid"))
                    continue
            except KeyboardInterrupt:
                print(t("license_cancelled"))
                continue
            except license_client.LicenseError as exc:
                print(t("license_failed") % exc.code)
                if exc.code == "invalid_format":
                    actual = getattr(exc, "actual_length", None)
                    if actual:
                        next_step("next_license_length", actual)
                    else:
                        next_step("next_license_empty")
                elif exc.code in ("already_bound", "device_mismatch") \
                        or exc.status == 409:
                    next_step("next_license_bound")
                elif exc.code in ("license_expired", "license_revoked") \
                        or exc.status == 403:
                    next_step("next_license_expired")
                else:
                    next_step("next_license_check")
            print(t("done") + ".")
    finally:
        stack.pop()


def _activate_dashboard_tab(url):
    """Pakai lagi tab dashboard yang sudah terbuka, bila ada.

    Hanya lewat CDP localhost yang sudah aktif. Mengembalikan
    True bila tab lama berhasil diaktifkan, jadi tidak perlu
    membuka tab baru. Tanpa CDP hasilnya False dan browser
    yang memutuskan tab baru atau tidak.
    """
    try:
        import browser_cdp
        import urllib.request
        found = browser_cdp.detect_cdp()
        if not found.get("active"):
            return False
        for tab in found.get("tabs") or []:
            tab_url = str(tab.get("url") or "")
            if tab_url.rstrip("/") == url.rstrip("/") and tab.get("id"):
                request = urllib.request.Request(
                    "http://127.0.0.1:%d/json/activate/%s"
                    % (int(found["port"]), tab["id"]))
                with urllib.request.urlopen(request, timeout=2):
                    pass
                return True
    except Exception:
        return False
    return False


def do_dashboard(opener=None):
    """Buka dashboard pemilik lokal di browser laptop ini."""
    if not require_pro("dashboard"):
        return 2
    probe = agentctl.probe_status()
    if probe.get("state") != "running":
        print(t("dashboard_stopped"))
        return 1
    port = (probe.get("data") or {}).get("port") or agentctl.configured_port()
    url = "http://127.0.0.1:%s/dashboard" % port
    print(t("dashboard_open") % url)
    print(t("dashboard_note"))
    if opener is None and _activate_dashboard_tab(url):
        print(t("dashboard_already_open"))
        return 0
    if opener is None:
        import webbrowser
        # new=0 meminta browser memakai jendela yang ada.
        opener = lambda target: webbrowser.open(target, new=0)
    try:
        opener(url)
    except Exception:
        pass
    return 0


def _summary_lines(text, limit=6):
    """Baris terakhir hasil aksi, untuk ditampilkan lagi di
    atas prompt supaya tidak tertutup redraw menu panjang."""
    lines = [line.rstrip() for line in str(text or "").splitlines()
             if line.strip()]
    return lines[-limit:]


# Aksi tanpa input di tengah jalan. Hasilnya ditangkap lalu
# ringkasannya tampil lagi tepat di atas prompt berikutnya.
_CAPTURE_ACTIONS = {"start", "status", "stop", "logs", "dashboard", ""}


def main():
    # Splash 2-3 detik, lalu menu muncul sendiri tanpa Enter.
    show_intro()
    agentctl.init_config()
    clear()
    # Satu tumpukan sesi untuk seluruh menu. Submenu mendorong
    # tingkat baru dan Kembali melepas satu tingkat ke induknya.
    stack = NavStack()
    last_result = []
    while True:
        info = show_header()
        items = info.get("menu_items") or menu_items()
        if last_result:
            print()
            print(t("last_result"))
            for line in last_result:
                print(line)
            last_result = []
        try:
            choice = input(t("choose") % len(items)).strip()
        except (EOFError, KeyboardInterrupt):
            choice = str(next(
                (i for i, item in enumerate(items, 1)
                 if item[1] == "exit"), len(items)))
        print()
        try:
            action = items[int(choice) - 1][1]
        except (ValueError, IndexError):
            action = ""
        capture = action in _CAPTURE_ACTIONS or (
            action == "updates"
            and not license_client.has_feature("priority_update"))
        exit_result = None
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer) if capture \
                else contextlib.nullcontext():
            if action == "start":
                do_start()
            elif action == "status":
                agentctl.cmd_status(SimpleNamespace())
            elif action == "stop":
                agentctl.cmd_stop(SimpleNamespace(timeout=10))
            elif action == "pairing":
                do_pairing()
            elif action == "logs":
                agentctl.cmd_logs(SimpleNamespace(lines=50, audit=False))
            elif action == "rotate":
                do_rotate()
            elif action == "exit":
                result = agentctl.cmd_stop(SimpleNamespace(timeout=10))
                if result == 0:
                    print(t("exit_done"))
                else:
                    print(t("exit_warn"))
                exit_result = result
            elif action == "settings":
                do_settings(stack=stack)
            elif action == "approvals":
                do_approvals(stack=stack)
            elif action == "language":
                do_language(stack=stack)
            elif action == "guide":
                do_guide(stack=stack)
            elif action == "updates":
                if require_pro("priority_update"):
                    do_updates(force=True, stack=stack)
            elif action == "playbooks":
                do_playbooks(stack=stack)
            elif action == "dashboard":
                do_dashboard()
            elif action == "license":
                do_license(stack=stack)
            elif action == "help":
                do_help(stack=stack)
            elif action in ("easy", "advanced"):
                do_mode(stack=stack)
            else:
                print(t("invalid"))
                next_step("next_choice")
        if capture:
            printed = buffer.getvalue()
            print(printed, end="")
            last_result = _summary_lines(printed)
        if exit_result is not None:
            return exit_result
        # Tanpa jeda Enter dan tanpa clear: menu langsung tampil lagi,
        # tidak ada layar blank setelah simpan atau pilihan selesai.
        print()
        print("-" * 40)
        print(stack.breadcrumb())


if __name__ == "__main__":
    raise SystemExit(main())
