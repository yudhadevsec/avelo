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
            (t("updates"), "updates"),
            (t("playbooks"), "playbooks"),
            (t("dashboard"), "dashboard"),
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


def do_settings(input_fn=None, stack=None):
    input_fn = input_fn or input
    stack = (stack or NavStack()).push(t("settings"))
    while True:
        print_nav(stack)
        data = agentctl.print_settings()
        print()
        print("1.", agentctl.mode_plain("strict"))
        print("2.", agentctl.mode_plain("balanced"))
        print("3.", agentctl.mode_plain("free"))
        print("4.", t("revoke_one"))
        print("5.", t("revoke_all"))
        print("6.", t("clear_session"))
        print("0.", t("back"))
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
        print("1.", t("allow_once"))
        print("2.", t("allow_session"))
        print("3.", t("allow_forever"))
        print("4.", t("deny"))
        print("0.", t("skip"))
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
        print("1. English")
        print("2. Indonesia")
        print("0.", t("back"))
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
                if lister is not None:
                    result = lister(agentctl.VERSION, lang=lang)
                else:
                    result = update_checker.list_versions(
                        agentctl.VERSION, lang=lang)
            except Exception as exc:
                print(t("update_failed") % exc)
                input_fn(t("choose_0_4_plain"))
                return 1
            if not result.get("ok"):
                print(result.get("message") or t("update_no_versions"))
                print("0.", t("back"))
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
                print("%d. Avelo %s%s%s" % (
                    number, entry.get("version"),
                    (" (%s)" % ", ".join(marks)) if marks else "",
                    (" - %s %s" % (t("update_published"), date))
                    if date else ""))
            print("0.", t("back"))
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
                downloaded = download(
                    asset,
                    Path(__file__).resolve().parent / "updates",
                    lang=lang)
            except Exception as exc:
                print(t("update_failed") % exc)
                continue
            if not confirm_yes_no(
                    t("update_install_switch_q") % version, input_fn):
                print(t("cancelled"))
                continue
            try:
                install = installer or update_checker.install_update
                installed = install(
                    Path(downloaded["path"]),
                    Path(__file__).resolve().parent,
                    version,
                    approved=True,
                    expected_sha256=asset.get("sha256") or "",
                    lang=lang)
            except Exception as exc:
                print(t("update_failed") % exc)
                continue
            print(t("update_installed") % installed.get("installed_to"))
            print(t("update_next"))
            print(t("done") + ".")
            print("0.", t("back"))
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
            result = check(agentctl.VERSION, lang=lang, force=force)
        except Exception as exc:
            print(t("update_failed") % exc)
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
                print("1.", t("update_switch"))
                print("0.", t("back"))
                choice = input_fn(t("choose_0_4_plain")).strip()
                if choice == "1":
                    do_version_switch(
                        lister=lister, downloader=downloader,
                        installer=installer, input_fn=input_fn,
                        stack=stack)
                    continue
                return 0
            print(update_checker.format_update_notification(result, lang))
            print("1.", t("update_download"))
            print("2.", t("update_later"))
            print("3.", t("update_skip"))
            print("4.", t("update_switch"))
            print("0.", t("back"))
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
                downloaded = download(
                    asset, Path(__file__).resolve().parent / "updates",
                    lang=lang)
            except Exception as exc:
                print(t("update_failed") % exc)
                continue
            if not confirm_yes_no(t("update_install_q"), input_fn):
                print(t("cancelled"))
                continue
            try:
                install = installer or update_checker.install_update
                installed = install(
                    Path(downloaded["path"]),
                    Path(__file__).resolve().parent,
                    result.get("latest_version"),
                    approved=True,
                    expected_sha256=asset.get("sha256") or "",
                    lang=lang)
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
                print("0.", t("back"))
                input_fn(t("choose_0_4_plain"))
                return 0
            for number, item in enumerate(pending, 1):
                book = item.get("playbook") or {}
                print("%d. %s" % (number, book.get("name")
                                  or book.get("id")))
                print("   ", str(item.get("evidence") or "")[:200])
            print("0.", t("back"))
            choice = input_fn(t("playbook_approve_q")).strip()
            if choice in ("", "0"):
                return 0
            try:
                item = pending[int(choice) - 1]
            except (ValueError, IndexError):
                print(t("invalid"))
                continue
            print("1.", t("allow_once"))
            print("2.", t("deny"))
            print("0.", t("cancel"))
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
            print("1.", t("playbook_validate"))
            print("2.", t("playbook_import"))
            print("0.", t("back"))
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
                books = playbook_module.list_playbooks()
                for number, book in enumerate(books, 1):
                    state = (t("playbook_cached") if book.get("cached")
                             else t("playbook_on_demand"))
                    print("%d. %s v%s (%s)" % (
                        number, book.get("name"),
                        book.get("version"), state))
            except Exception as exc:
                print(exc)
            print()
            print("1.", t("playbook_detail"))
            print("2.", t("playbook_candidates_menu"))
            print("3.", t("playbook_custom"))
            print("0.", t("back"))
            choice = input_fn(t("choose_0_4_plain")).strip()
            if choice in ("", "0"):
                return 0
            if choice == "2":
                _playbook_candidates(input_fn, stack)
                continue
            if choice == "3":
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
                        print("%d. %s" % (number, book.get("name")))
                    print("0.", t("back"))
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
            print("1.", t("guide_title"))
            print("0.", t("back"))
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
            print("1. Easy Mode")
            print("2. Advanced Mode")
            print("0.", t("back"))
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



def do_dashboard(opener=None):
    """Buka dashboard pemilik lokal di browser laptop ini."""
    probe = agentctl.probe_status()
    if probe.get("state") != "running":
        print(t("dashboard_stopped"))
        return 1
    port = (probe.get("data") or {}).get("port") or agentctl.configured_port()
    url = "http://127.0.0.1:%s/dashboard" % port
    print(t("dashboard_open") % url)
    print(t("dashboard_note"))
    if opener is None:
        import webbrowser
        opener = webbrowser.open
    try:
        opener(url)
    except Exception:
        pass
    return 0


def main():
    show_intro()
    agentctl.init_config()
    clear()
    check_update_on_open()
    # Satu tumpukan sesi untuk seluruh menu. Submenu mendorong
    # tingkat baru dan Kembali melepas satu tingkat ke induknya.
    stack = NavStack()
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
            do_settings(stack=stack)
        elif action == "approvals":
            do_approvals(stack=stack)
        elif action == "language":
            do_language(stack=stack)
        elif action == "guide":
            do_guide(stack=stack)
        elif action == "updates":
            do_updates(force=True, stack=stack)
        elif action == "playbooks":
            do_playbooks(stack=stack)
        elif action == "dashboard":
            do_dashboard()
        elif action in ("easy", "advanced"):
            do_mode(stack=stack)
        else:
            print(t("invalid"))
        # Tanpa jeda Enter dan tanpa clear: menu langsung tampil lagi,
        # tidak ada layar blank setelah simpan atau pilihan selesai.
        print()
        print("-" * 40)
        print(stack.breadcrumb())


if __name__ == "__main__":
    raise SystemExit(main())
