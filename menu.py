"""Menu CLI Avelo."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import agentctl
import i18n
from i18n import t

TITLE = "Avelo"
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


def menu_items(mode=None, pending=0):
    """Menu bernomor konsisten. Nomor inti sama di kedua mode.

    1-5 selalu Start, Status, Stop, Pairing, Guide.
    Easy hanya menambah Advanced Mode lalu Keluar.
    Advanced menambah pilihan teknis sebelum Easy Mode dan Keluar.
    Keluar selalu terakhir.
    """
    mode = mode or menu_mode()
    items = [
        ("Start", "start"), ("Status", "status"), ("Stop", "stop"),
        ("Pairing", "pairing"), ("Guide", "guide"),
    ]
    if mode == "advanced":
        items += [
            ("Logs", "logs"),
            (t("settings"), "settings"),
            (t("approvals"), "approvals"),
            ("Rotate Token", "rotate"),
            ("Bahasa / Language", "language"),
            ("Easy Mode", "easy"),
        ]
    else:
        if pending:
            items.append((t("approvals"), "approvals"))
        items.append(("Bahasa / Language", "language"))
        items.append(("Advanced Mode", "advanced"))
    items.append((t("exit"), "exit"))
    return items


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
        sleep(0.18)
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
    print("Status:", agentctl.color_status(info["status"]))
    if (info.get("probe") or {}).get("state") == "other":
        print(t("port_other") % info["port"])
    print("%s: %s:%s" % (t("address"), info["address"], info["port"]))
    print(t("admin") + ":", t("yes") if info["admin"] else t("no"))
    print(t("permission_type") + ":", agentctl.mode_label(info.get("mode")))
    mode = menu_mode()
    print(t("mode") + ":", "Easy" if mode == "easy" else "Advanced")
    pending = info.get("pending_approvals") or 0
    if pending:
        print(t("pending") + ":", pending)
    print()
    items = menu_items(mode, pending)
    for number, (label, _action) in enumerate(items, 1):
        print("%d. %s" % (number, label))
    print()
    print(t("exit_note"))
    info["menu_mode"] = mode
    info["menu_items"] = items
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
                      state_provider=None):
    """Timer hitung mundur pairing di baris yang sama.

    Sisa waktu berkurang tiap detik tanpa clear dan tanpa blank.
    Berhenti saat kode dipakai, kedaluwarsa, atau tombol ditekan.
    Menu utama mencetak garis pemisah sesi sesudahnya.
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

    def show(text):
        nonlocal last_line
        styled = agentctl.bold_text(
            text, is_tty=getattr(stream, "isatty", lambda: False)())
        inner = "  " + styled
        pad = max(0, width - len(text) - 2)
        line = side + inner + " " * pad + side
        padded = line + " " * max(0, len(last_line) - len(line))
        stream.write("\r" + padded)
        stream.flush()
        last_line = line

    def finish(text):
        show(text)
        stream.write("\n" + bottom + "\n")
        stream.flush()

    try:
        while True:
            remaining = int(expires_at - clock() + 0.999)
            if remaining <= 0:
                finish(t("pairing_expired"))
                return "expired"
            state = provider() or {}
            if not state.get("active"):
                finish(t("pairing_used"))
                return "used"
            if pressed():
                _consume_key()
                finish(t("timer_stopped"))
                return "key"
            show(t("time_remaining")
                 % (remaining // 60, remaining % 60))
            sleep(min(1.0, max(0.05, expires_at - clock())))
    except KeyboardInterrupt:
        stream.write("\n")
        stream.flush()
        return "key"


def do_pairing():
    print(t("pairing_who"))
    print("1.", agentctl.role_plain("operator"))
    print("2.", agentctl.role_plain("viewer"))
    print("3.", agentctl.role_plain("auditor"))
    print("4.", agentctl.role_plain("owner"))
    print("0.", t("cancel"))
    choice = input(t("choose_0_4")).strip() or "1"
    if choice == "0":
        print(t("cancelled"))
        return
    roles = {"1": "operator", "2": "viewer", "3": "auditor", "4": "owner"}
    role = roles.get(choice)
    if not role:
        print(t("invalid"))
        return
    result = agentctl.cmd_pair(
        SimpleNamespace(minutes=5, scopes="", role=role))
    if result == 0:
        pairing_countdown()


def do_rotate():
    answer = input(t("rotate_q"))
    if answer.strip().lower() not in ("ya", "yes"):
        print(t("cancelled"))
        return
    agentctl.cmd_rotate(SimpleNamespace(yes=True))


def do_settings():
    while True:
        print()
        print(t("settings"))
        print()
        data = agentctl.print_settings()
        print()
        print("1.", agentctl.mode_plain("strict"))
        print("2.", agentctl.mode_plain("balanced"))
        print("3.", agentctl.mode_plain("free"))
        print("4.", t("revoke_one"))
        print("5.", t("revoke_all"))
        print("6.", t("clear_session"))
        print("0.", t("back"))
        choice = input(t("choose_0_6")).strip()
        print()
        if choice == "0":
            return
        if choice in {"1", "2", "3"}:
            agentctl.set_permission_mode(
                {"1": "strict", "2": "balanced", "3": "free"}[choice])
        elif choice == "4":
            grants = data.get("always_allow_forever") or []
            if not grants:
                print(t("no_permanent"))
            else:
                raw = input(t("revoke_number")).strip()
                try:
                    item = grants[int(raw) - 1]
                except (ValueError, IndexError):
                    print(t("invalid_number"))
                else:
                    agentctl.revoke_forever(item.get("role"),
                                            item.get("action_type"))
        elif choice == "5":
            answer = input(t("revoke_all_q"))
            if answer.strip().lower() in ("ya", "yes"):
                agentctl.revoke_forever(all_grants=True)
            else:
                print(t("cancelled"))
        elif choice == "6":
            agentctl.clear_session_grants()
        else:
            print(t("invalid"))


def do_approvals():
    approvals = agentctl.pending_approvals()
    if not approvals:
        print(t("no_pending"))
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
        print("1.", t("allow_once"))
        print("2.", t("allow_session"))
        print("3.", t("allow_forever"))
        print("4.", t("deny"))
        print("0.", t("skip"))
        if mode == "strict":
            print(t("strict_note"))
        choice = input(t("choose_0_4_plain")).strip()
        decisions = {"1": "allow_once", "2": "always_allow",
                     "3": "always_allow_forever", "4": "deny"}
        decision = decisions.get(choice)
        if not decision:
            print(t("skipped"))
            print()
            continue
        pin = input(t("pin_q")).strip()
        agentctl.decide_approval(item.get("id"), decision, pin)
        print()

def do_language():
    print("1. English")
    print("2. Indonesia")
    print("0.", t("back"))
    choice = input(t("choose_0_4_plain")).strip()
    if choice in ("1", "2"):
        code = i18n.set_language("en" if choice == "1" else "id")
        print(t("language_saved") % i18n.language_name(code))


def main():
    show_intro()
    agentctl.init_config()
    clear()
    while True:
        info = show_header()
        items = info.get("menu_items") or menu_items()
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
            return result
        elif action == "settings":
            do_settings()
        elif action == "approvals":
            do_approvals()
        elif action == "language":
            do_language()
        elif action == "guide":
            agentctl.cmd_guide(SimpleNamespace())
        elif action in ("easy", "advanced"):
            set_menu_mode(action)
            print(t("now_mode")
                  % ("Easy" if action == "easy" else "Advanced"))
        else:
            print(t("invalid"))
        # Tanpa jeda Enter dan tanpa clear: menu langsung tampil lagi,
        # tidak ada layar blank setelah simpan atau pilihan selesai.
        print()
        print("-" * 40)


if __name__ == "__main__":
    raise SystemExit(main())
