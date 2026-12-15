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
import avelo_core
import crypto_hardening
import i18n
import license_client
from i18n import t

TITLE = "Avelo"
PRO_ACTIONS = {"updates": "priority_update", "dashboard": "dashboard",
               "audit": "full_access_audit"}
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


def team_label(label, feature="team_playbooks", features=None):
    """Label bintang TEAM oranye. Hilang bila fitur sudah aktif."""
    if features is not None and feature in features:
        return label
    if features is None:
        try:
            if license_client.has_feature(feature):
                return label
        except Exception:
            pass
    return "%s %s" % (label, team_badge())


def account_label(info=None):
    """Account Free Plan merah, Pro Plan ungu, Team Plan oranye. Bold."""
    info = info or license_client.status()
    tier = str(info.get("tier") or "free").lower()
    color = {"pro": PRO_COLOR, "team": TEAM_COLOR}.get(tier, RED)
    return agentctl.color_text(avelo_core.plan_label(tier), color)


def mode_label_colored(mode):
    """Jenis Izin berwarna bold: Strict hijau, Balanced kuning, Free merah."""
    key = str(mode or "balanced").lower()
    color = {"strict": GREEN, "balanced": YELLOW, "free": RED}.get(key, YELLOW)
    return agentctl.color_text(agentctl.mode_label(key), color)


def security_label_colored(mode):
    """Mode Keamanan berwarna bold: Ketat hijau, Seimbang kuning,
    Bebas merah mencolok selama filter konten mati."""
    key = str(mode or "balanced").lower()
    color = {"strict": GREEN, "balanced": YELLOW, "free": RED}.get(
        key, YELLOW)
    return agentctl.color_text(
        avelo_core.security_mode_label(key, i18n.language()), color)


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
        "sore": ("Good afternoon", "A calm afternoon"),
        "malam": ("Good evening", "Take it easy tonight"),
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


def terminal_width(cap=110):
    return min(cap, max(60, shutil.get_terminal_size(
        (88, 24)).columns - 2))


def print_warning(key, width=None):
    """Peringatan risiko kuning bold, terbungkus selebar terminal."""
    width = width or terminal_width()
    for line in textwrap.wrap(t(key), width) or [t(key)]:
        print(agentctl.color_text(line, YELLOW))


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


def require_team(feature="team_playbooks"):
    """True bila Team aktif. Selain itu diarahkan ke Lisensi."""
    if license_client.has_feature(feature):
        return True
    print(team_badge(), t("team_only"))
    next_step("team_activate")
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


def dev_mode(config_file=None):
    """Menu patch development hanya untuk pemilik yang mengaktifkan.

    Aktif bila env AVELO_DEV_MODE=1 atau "dev_mode": true di
    app/config.json. Tanpa itu menu tidak tampil sama sekali.
    """
    if os.environ.get("AVELO_DEV_MODE") == "1":
        return True
    path = Path(config_file) if config_file else (
        Path(__file__).resolve().parent / "config.json")
    try:
        import json as _json
        data = _json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("dev_mode") is True


def menu_items(mode=None, pending=0, features=None, dev=None):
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
            (t("security"), "security"),
            (t("playbooks"), "playbooks"),
            (pro_label(t("dashboard"), "dashboard", features), "dashboard"),
            (pro_label(t("updates"), "priority_update", features), "updates"),
            *([(t("dev_patch"), "dev_patch")]
              if (dev_mode() if dev is None else dev) else []),
            (pro_label(t("audit_report"), "full_access_audit", features),
             "audit"),
            (t("license"), "license"),
            (t("doctor"), "doctor"),
            (t("emergency"), "emergency"),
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
        items.append((t("security"), "security"))
        if dev_mode() if dev is None else dev:
            items.append((t("dev_patch"), "dev_patch"))
        items.append(("Bahasa / Language", "language"))
        items.append(("Advanced Mode", "advanced"))
    items.append((t("profile"), "profile"))
    items.append((t("agents"), "agents"))
    items.append((t("terms"), "terms"))
    items.append((t("help"), "help"))
    items.append((t("exit"), "exit"))
    return items


# Penjelasan singkat tiap pilihan menu, satu kalimat jelas.
MENU_DESCRIPTIONS = {
    "start": "desc_start", "status": "desc_status",
    "stop": "desc_stop", "pairing": "desc_pairing",
    "guide": "desc_guide", "approvals": "desc_approvals",
    "settings": "desc_settings", "security": "desc_security",
    "playbooks": "desc_playbooks",
    "dashboard": "desc_dashboard", "updates": "desc_updates",
    "dev_patch": "desc_dev_patch",
    "audit": "desc_audit",
    "license": "desc_license", "language": "desc_language",
    "easy": "desc_easy", "advanced": "desc_advanced",
    "logs": "desc_logs", "rotate": "desc_rotate", "help": "desc_help",
    "doctor": "desc_doctor", "emergency": "desc_emergency",
    "profile": "desc_profile", "agents": "desc_agents",
    "terms": "desc_terms", "exit": "desc_exit",
}


def menu_description(action):
    key = MENU_DESCRIPTIONS.get(action)
    return t(key) if key else ""


# Kategori menu utama. Nomor pilihan tidak berubah; kategori
# hanya judul kelompok di atas itemnya, supaya menu 1-24 enak
# dikelola dan tidak jadi satu daftar panjang tanpa arah.
MENU_CATEGORIES = {
    "advanced": [
        ("menu_cat_main",
         {"start", "status", "stop", "pairing", "guide"}),
        ("menu_cat_work",
         {"approvals", "settings", "security", "playbooks",
          "dashboard"}),
        ("menu_cat_account",
         {"updates", "dev_patch", "audit", "license", "doctor",
          "emergency", "logs", "rotate"}),
        ("menu_cat_more",
         {"language", "easy", "advanced", "profile", "agents",
          "terms", "help", "exit"}),
    ],
    "easy": [
        ("menu_cat_main",
         {"start", "status", "stop", "pairing", "guide"}),
        ("menu_cat_work_account",
         {"approvals", "dashboard", "license", "security",
          "dev_patch"}),
        ("menu_cat_more",
         {"language", "easy", "advanced", "profile", "agents",
          "terms", "help", "exit"}),
    ],
}
CATEGORY_COLOR = "56;189;248"


def menu_category(action, mode="advanced"):
    """Kunci kategori satu aksi menu, atau kosong."""
    for key, actions in MENU_CATEGORIES.get(mode, []):
        if action in actions:
            return key
    return ""


def format_menu_lines(items, mode=None):
    """Baris menu berkategori: judul kelompok, nomor, nama.

    Tanpa deskripsi, clean. Nomor pilihan tetap sama seperti
    sebelumnya, kategori tidak ikut dipilih.
    """
    if mode is None:
        actions = {action for _label, action in items}
        mode = "advanced" if actions & {"settings", "playbooks",
                                         "doctor"} else "easy"
    lines = []
    current = None
    for number, (label, action) in enumerate(items, 1):
        category = menu_category(action, mode)
        if category and category != current:
            current = category
            lines.append(agentctl.color_text(t(category),
                                             CATEGORY_COLOR))
        lines.append("%2d. %s" % (number, label))
    return lines


def print_menu_items(items, mode=None):
    for line in format_menu_lines(items, mode=mode):
        print(line)


HELP_ORDER = [
    "start", "status", "stop", "pairing", "guide", "approvals",
    "settings", "security", "playbooks", "dashboard", "updates", "audit",
    "license", "doctor", "emergency",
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
     ["approvals", "settings", "security", "playbooks",
      "dashboard"]),
    ("help_group_more",
     ["updates", "dev_patch", "audit", "license", "doctor",
      "emergency", "logs",
      "rotate", "language", "easy", "advanced", "profile",
      "agents", "terms", "help", "exit"]),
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


def help_blocks(features=None, width=None, is_tty=None):
    """Blok Help utuh: satu entri tidak terbelah antar halaman.

    Judul kelompok menempel ke entri pertama, peringatan Full
    Access dan Always Allow selalu utuh dalam satu halaman.
    """
    if width is None:
        width = shutil.get_terminal_size((88, 24)).columns
    width = max(72, min(int(width), 100))
    labels = dict(HELP_LABELS)
    for action in ("approvals", "settings", "security", "playbooks",
                   "dashboard",
                   "updates", "license", "doctor", "emergency",
                   "profile", "agents", "terms", "help", "exit"):
        labels[action] = t(action)
    labels["audit"] = t("audit_report")
    labels["dev_patch"] = t("dev_patch")
    blocks = [[t("help_intro"), ""]]
    groups = [(key, [a for a in actions
                      if a != "dev_patch" or dev_mode()])
              for key, actions in HELP_GROUPS]
    for group_key, actions in groups:
        heading = [t(group_key), "-" * len(t(group_key))]
        for index, action in enumerate(actions):
            label = labels[action]
            if action == "dashboard":
                label = pro_label(label, "dashboard", features)
            elif action == "updates":
                label = pro_label(label, "priority_update", features)
            elif action == "audit":
                label = pro_label(label, "full_access_audit", features)
            row = _help_row(label, menu_description(action), width)
            if index == 0:
                row = heading + row
            if index == len(actions) - 1:
                row = row + [""]
            blocks.append(row)
    notes = [("Pairing", t("help_pairing")),
             ("Full Access", t("warn_full_access")),
             ("Always Allow", t("warn_always_allow")),
             (t("security"), t("help_security")),
             ("Account", t("help_account")),
             ("Update", t("help_update")),
             ("Error", t("help_next"))]
    for index, (label, text) in enumerate(notes):
        row = _help_row(label, text, width)
        if label in ("Full Access", "Always Allow"):
            # Peringatan risiko kuning bold, sama seperti
            # print_warning di menu Pairing dan License.
            row = [agentctl.color_text(line, YELLOW, is_tty=is_tty)
                   for line in row]
        if index == 0:
            row = [t("help_notes"), "-" * len(t("help_notes"))] + row
        blocks.append(row)
    return blocks


def help_lines(features=None, width=None, is_tty=None):
    """Dokumentasi menu untuk submenu Help, EN dan ID."""
    return [line for block in help_blocks(features, width,
                                          is_tty=is_tty)
            for line in block]


def _terminal_rows(default=50):
    try:
        return max(12, shutil.get_terminal_size((88, default)).lines)
    except Exception:
        return default


def paginate_blocks(blocks, rows=None, reserve=8):
    """Susun blok utuh jadi halaman yang muat satu layar.

    Blok tidak terbelah antar halaman kecuali bloknya sendiri
    lebih tinggi dari satu halaman. Reserve menyisakan ruang
    breadcrumb, footer halaman, Back, dan prompt.
    """
    rows = _terminal_rows() if rows is None else max(12, int(rows))
    page_size = max(8, rows - int(reserve))
    pages, current = [], []
    for block in blocks or []:
        block = list(block)
        if len(block) > page_size:
            if current:
                pages.append(current)
                current = []
            for i in range(0, len(block), page_size):
                pages.append(block[i:i + page_size])
            continue
        if current and len(current) + len(block) > page_size:
            pages.append(current)
            current = []
        current += block
    if current or not pages:
        pages.append(current)
    return pages


def help_pages(lines, rows=None):
    """Halaman Help dari baris atau blok, tanpa membelah entri."""
    if lines and isinstance(lines[0], (list, tuple)):
        return paginate_blocks(lines, rows=rows)
    return paginate_blocks([[line] for line in lines], rows=rows)


def show_paged(blocks, stack, input_fn=None, rows=None):
    """Tampilkan halaman: footer dan prompt benar di halaman akhir."""
    input_fn = input_fn or input
    pages = paginate_blocks(blocks, rows=rows)
    page = 0
    while True:
        print_nav(stack)
        for line in pages[page]:
            print(line)
        print()
        last = page + 1 >= len(pages)
        if len(pages) > 1:
            print(t("page_last" if last else "page_next")
                  % (page + 1, len(pages)))
        print(" 0.", t("back"))
        prompt = t("page_prompt_last" if last else "page_prompt_next") \
            if len(pages) > 1 else t("choose_back")
        choice = input_fn(prompt).strip()
        if choice == "0":
            return 0
        if choice == "":
            if last:
                return 0
            page += 1
            continue
        print(t("invalid"))
        next_step("next_choice")


def do_help(input_fn=None, stack=None, rows=None):
    stack = (stack or NavStack()).push(t("help"))
    try:
        try:
            features = license_client.status()["features"]
        except Exception:
            features = []
        return show_paged(help_blocks(features), stack,
                          input_fn=input_fn, rows=rows)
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
    locked_pro = [name for name in locked if name != "team_playbooks"]
    locked_team = [name for name in locked
                   if name == "team_playbooks"]
    if locked_pro:
        lines.append("")
        lines.append(t("license_locked_features") + ":")
        for name in locked_pro:
            label = pro_label(t("feature_" + name), name, active)
            lines.append("  - " + label)
            lines.append("    " + t("feature_" + name + "_desc"))
    if locked_team:
        lines.append("")
        lines.append(t("license_locked_team") + ":")
        for name in locked_team:
            label = team_label(t("feature_" + name), name, active)
            lines.append("  - " + label)
            lines.append("    " + t("feature_" + name + "_desc"))
    return lines



class NavStack:
    """Tumpukan sesi menu berhierarki.

    Sesi lama diteruskan ke sesi baru: tiap submenu didorong ke
    tumpukan dengan konteks pilihannya, lalu Kembali melepas satu
    tingkat saja ke menu induknya. Tidak ada lompatan tiba tiba
    ke menu utama. Tampilan sesi ditimpa di tempat (redraw),
    bukan dicetak memanjang ke bawah, jadi tidak capek scroll.
    Breadcrumb tetap menunjukkan jalur sesi saat ini. Output
    panjang yang memang perlu dibaca (log, audit) tetap tampil
    penuh dan menunggu Enter sebelum menu digambar ulang.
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


def redraw_screen(out=None):
    """Timpa tampilan sesi di tempat, bukan printing memanjang.

    Hanya di terminal asli. Output pipa/tes tetap urut biasa.
    AVELO_NO_REDRAW=1 mematikan untuk yang suka scrollback.
    """
    stream = out or sys.stdout
    if os.environ.get("AVELO_NO_REDRAW", "") == "1":
        return False
    if not getattr(stream, "isatty", lambda: False)():
        return False
    try:
        import terminal_animation
        terminal_animation.enable_ansi()
    except Exception:
        pass
    stream.write("\033[H\033[2J")
    stream.flush()
    return True


def print_nav(stack):
    """Gambar ulang sesi di tempat plus jalur menu saat ini."""
    redraw_screen()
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


def emergency_active():
    """Status emergency dari file bersama menu dan agent."""
    try:
        import safety
        return safety.EmergencyStop(
            Path(__file__).resolve().parent
            / "emergency-stop.json").active
    except Exception:
        return False


def show_header():
    info = agentctl.header_info()
    # Panel planet kecil di header menu, latar transparan.
    global _panel_animated
    panel = []
    panel_height = 0
    term_rows = _terminal_rows()
    mode = menu_mode()
    # Terminal pendek: panel logo lebih kecil, bukan hilang.
    # Advanced berkategori 27 baris: panel ikut mengecil di
    # viewport biasa supaya redraw tetap muat satu layar.
    if mode == "advanced" and term_rows < 54:
        panel_columns = 40 if term_rows >= 38 else 32
    else:
        panel_columns = 48 if term_rows >= 46 else 40 if term_rows >= 38 else 32
    try:
        import terminal_animation
        terminal_animation.enable_ansi()
        # Animasi ringan sekali saat menu pertama tampil, lalu statis
        # dari cache supaya input menu tidak terganggu.
        if not _panel_animated and sys.stdout.isatty():
            _panel_animated = True
            if terminal_animation.show_panel_animation(
                    key_pressed=_key_pressed):
                # Animasi panel sudah menggambar logo; hitung
                # tingginya supaya batas hasil aksi tetap akurat.
                panel = []
                panel_height = len(terminal_animation.panel_lines(
                    columns=panel_columns))
            else:
                panel = terminal_animation.panel_lines(
                    columns=panel_columns)
                panel_height = len(panel)
        else:
            panel = terminal_animation.panel_lines(
                columns=panel_columns)
            panel_height = len(panel)
    except Exception:
        panel = []
    for line in panel:
        print(line)
    print(TITLE)
    print()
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
    if emergency_active():
        print(agentctl.color_text(t("emergency_active_header"), RED))
    integrity_modified = crypto_hardening.integrity_status(
        Path(__file__).resolve().parent).get("modified")
    if integrity_modified:
        print(agentctl.color_text(
            t("integrity_modified_header"), RED))
    ready = info["status"] == "RUNNING"
    connection = agentctl.color_text(
        t("connection_ready") if ready else t("connection_waiting"),
        GREEN if ready else YELLOW)
    security = avelo_core.effective_security_mode(
        license_info.get("tier"))
    print("%s \u2022 %s: %s \u2022 %s: %s \u2022 %s: %s" % (
        connection, t("permission_summary"),
        mode_label_colored(info.get("mode")),
        t("security"), security_label_colored(security["mode"]),
        t("pending_summary"), pending))
    print()
    items = menu_items(mode, pending,
                       features=license_info.get("features"))
    menu_lines = format_menu_lines(items, mode=mode)
    for line in menu_lines:
        print(line)
    # Tinggi header persis, untuk membatasi ringkasan hasil aksi
    # supaya logo GIF tidak tergulung keluar atas layar redraw.
    header_lines = panel_height + 2  # panel + judul + baris kosong
    if greet:
        header_lines += 2
    header_lines += len(rows) + 2  # baris status + koneksi + kosong
    if (info.get("probe") or {}).get("state") == "other":
        header_lines += 1
    if emergency_active():
        header_lines += 1
    if integrity_modified:
        header_lines += 1
    info["header_lines"] = header_lines
    info["menu_mode"] = mode
    info["menu_items"] = items
    info["menu_lines"] = len(menu_lines)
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
    if role == "owner":
        print_warning("warn_full_access")
        if not confirm_yes_no(t("warn_full_access_q"), input_fn):
            print(t("cancelled"))
            return
    print(t("pairing_session_q"))
    print(" 1.", t("pairing_one_session"))
    print(" 2.", t("pairing_permanent"))
    print(" 0.", t("cancel"))
    session_choice = input_fn(t("choose_0_2")).strip() or "1"
    if session_choice == "0":
        print(t("cancelled"))
        return
    if session_choice not in ("1", "2"):
        print(t("invalid"))
        next_step("next_choice")
        return
    session_type = "permanent" if session_choice == "2" else "one_session"
    while True:
        result = agentctl.cmd_pair(
            SimpleNamespace(minutes=5, scopes="", role=role,
                            session_type=session_type))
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
        print(" 1.", agentctl.color_text(agentctl.mode_plain("strict"), GREEN))
        print(" 2.", agentctl.color_text(agentctl.mode_plain("balanced"), YELLOW))
        print(" 3.", agentctl.color_text(agentctl.mode_plain("free"), RED))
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


def _full_access_active(profile_path=None):
    """True bila ada client Full Access atau profil Full Access."""
    try:
        if avelo_core.active_profile(profile_path).get("role") == "owner":
            return True
    except Exception:
        pass
    try:
        return any(client.get("role") == "owner"
                   and not client.get("disabled")
                   for client in agentctl.client_roles())
    except Exception:
        return False


def do_security(input_fn=None, stack=None, tier=None, profile_path=None):
    """Menu Keamanan: Ketat, Seimbang, Bebas Pro/Team.

    Bebas tanpa filter konten hanya Pro/Team, dengan layar
    peringatan dan konfirmasi y/N. Kosong berarti batal.
    """
    input_fn = input_fn or input
    stack = (stack or NavStack()).push(t("security"))
    while True:
        print_nav(stack)
        info = license_client.status()
        tier_key = str(tier or info.get("tier") or "free").lower()
        state = avelo_core.effective_security_mode(
            tier_key, path=profile_path)
        if state["reset_to_balanced"]:
            print(t("security_reset_free"))
            agentctl.audit_local(
                "security_mode.reset",
                "mode=balanced reason=tier_free via=menu")
        print("%s: %s" % (t("security_current"),
                          security_label_colored(state["mode"])))
        print()
        print(" 1.", agentctl.color_text(t("security_strict"), GREEN))
        print(" 2.", agentctl.color_text(t("security_balanced"), YELLOW))
        free_label = t("security_free")
        if tier_key not in ("pro", "team"):
            free_label = pro_label(free_label, "ocr",
                                   info.get("features"))
        print(" 3.", agentctl.color_text(free_label, RED))
        print(" 0.", t("back"))
        if state["team_locked"]:
            print(t("security_team_locked"))
        choice = input_fn(t("choose_0_3")).strip()
        print()
        if choice == "0":
            stack.pop()
            return 0
        mode = {"1": "strict", "2": "balanced",
                "3": "free"}.get(choice)
        if not mode:
            print(t("invalid"))
            continue
        confirmed = False
        if mode == "free":
            if tier_key not in ("pro", "team"):
                print(pro_badge(), t("security_free_locked"))
                next_step("pro_activate")
                continue
            print_warning("security_warn_free")
            if _full_access_active(profile_path):
                print_warning("security_warn_full_access")
            confirmed = confirm_yes_no(t("security_free_q"), input_fn)
            if not confirmed:
                print(t("cancelled"))
                continue
        try:
            result = avelo_core.set_security_mode(
                mode, tier=tier_key, confirmed=confirmed,
                path=profile_path)
        except ValueError as exc:
            if str(exc) == "security_mode_team_locked":
                print(t("security_team_locked"))
            elif str(exc) == "security_mode_pro_required":
                print(pro_badge(), t("security_free_locked"))
                next_step("pro_activate")
            else:
                print(t("invalid"))
            continue
        agentctl.audit_local(
            "security_mode.change",
            "mode=%s previous=%s tier=%s via=menu" % (
                result["mode"], result["previous"], tier_key))
        print(t("security_saved") % avelo_core.security_mode_label(
            result["mode"], i18n.language()))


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
        print_warning("warn_always_allow")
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
    SHA256 oleh update_checker, disiapkan in-place di folder
    yang sama dan diterapkan sesudah Stop dan buka menu lagi.
    Batal di tingkat mana pun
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


def do_dev_patch(checker=None, downloader=None, installer=None,
                 input_fn=None, stack=None, current_dir=None):
    """Unduh patch prerelease development, hanya mode development.

    Konfirmasi pemilik sebelum unduh dan sebelum pasang. SHA256
    diverifikasi update_checker. Patch disiapkan in-place di
    folder yang sama, config, lisensi, pairing, dan data pemilik
    dipertahankan, cadangan satu zip untuk rollback. Pemilik
    Stop lalu buka menu lagi untuk menerapkan. Restart tidak
    dipaksa.
    """
    import update_checker
    input_fn = input_fn or input
    lang = i18n.language()
    stack = (stack or NavStack()).push(t("dev_patch_title"))
    try:
        print_nav(stack)
        print(t("dev_patch_note"))
        print(t("update_current_version") % agentctl.VERSION)
        try:
            check = checker or update_checker.latest_prerelease
            result = run_with_loading(
                t("loading_update"),
                lambda: check(agentctl.VERSION, lang=lang))
        except Exception as exc:
            print(t("dev_patch_failed") % exc)
            return 1
        if not result.get("ok"):
            print(result.get("message") or t("dev_patch_failed") % "")
            return 1
        patch = result.get("patch") or {}
        asset = patch.get("asset") or {}
        tag = str(patch.get("tag") or patch.get("version") or "")
        print()
        print("%s: %s" % (t("dev_patch_tag"), tag))
        print("%s: %s byte" % (t("dev_patch_size"),
                               asset.get("size") or 0))
        print("SHA256: %s" % (asset.get("sha256") or "-"))
        for line in patch.get("summary_lines") or []:
            print("-", line)
        if not confirm_yes_no(t("dev_patch_download_q") % tag,
                              input_fn):
            print(t("cancelled"))
            return 0
        base = Path(current_dir) if current_dir else (
            Path(__file__).resolve().parent)
        try:
            download = downloader or update_checker.download_asset
            downloaded = run_with_loading(
                t("loading_download"),
                lambda: download(asset, base / "updates", lang=lang))
        except Exception as exc:
            print(t("dev_patch_failed") % exc)
            return 1
        if not confirm_yes_no(t("dev_patch_install_q") % tag,
                              input_fn):
            print(t("cancelled"))
            return 0
        try:
            install = installer or update_checker.install_update
            installed = run_with_loading(
                t("loading_install"),
                lambda: install(
                    Path(downloaded["path"]), base,
                    patch.get("version") or tag,
                    approved=True,
                    expected_sha256=asset.get("sha256") or "",
                    lang=lang))
        except Exception as exc:
            print(t("dev_patch_failed") % exc)
            return 1
        print(t("dev_patch_installed") % installed.get("installed_to"))
        print(t("dev_patch_next"))
        print(t("done") + ".")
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
                        "custom_playbook"),
                    include_team=license_client.has_feature(
                        "team_playbooks"))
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
            print(" 4.", team_label(t("playbook_team")))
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
            if choice == "4":
                if require_team():
                    _playbook_team(input_fn, stack)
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



def do_doctor(input_fn=None, stack=None, rows=None):
    """Doctor lengkap sebagai submenu berhalaman.

    Hasil tidak lagi diringkas ke baris terakhir di bawah menu
    (yang memotong cek awal), tetapi tampil utuh per halaman
    dengan breadcrumb, footer, dan prompt yang benar.
    """
    # Warna diputuskan dari terminal asli sebelum output
    # ditangkap ke buffer; buffer bukan tty, jadi tanpa ini
    # [OK] Doctor tampil putih padahal Guide hijau.
    is_tty = getattr(sys.stdout, "isatty", lambda: False)()
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        result = agentctl.cmd_doctor(
            SimpleNamespace(process_label="menu", is_tty=is_tty))
    lines = buffer.getvalue().splitlines()
    blocks, current = [], []
    for line in lines:
        plain = _ANSI_RE.sub("", line)
        if plain.startswith(("[OK]", "[!]", "[NOT READY]", "[BELUM]",
                             "[WARNING]", "[PERINGATAN]")):
            if current:
                blocks.append(current)
            current = [line]
        elif current and (line.startswith("       ") or not line.strip()):
            current.append(line)
        else:
            if current:
                blocks.append(current)
            current = [line]
    if current:
        blocks.append(current)
    stack = (stack or NavStack()).push(t("doctor"))
    try:
        show_paged(blocks, stack, input_fn=input_fn, rows=rows)
    finally:
        stack.pop()
    return result


def do_emergency(input_fn=None):
    input_fn = input_fn or input
    import safety
    stop = safety.EmergencyStop(
        Path(__file__).resolve().parent / "emergency-stop.json")
    if stop.active:
        answer = input_fn(t("emergency_clear_q")).strip().lower()
        if answer in ("y", "yes", "ya"):
            stop.clear()
            print(t("emergency_cleared"))
        return 0
    answer = input_fn(t("emergency_q")).strip().lower()
    if answer in ("y", "yes", "ya"):
        stop.trigger("menu")
        print(t("emergency_done"))
    return 0


def do_terms(input_fn=None, stack=None):
    input_fn = input_fn or input
    stack = (stack or NavStack()).push(t("terms"))
    try:
        print_nav(stack)
        print(agentctl.format_terms(
            avelo_core.terms_text(i18n.language()),
            width=terminal_width()))
        print()
        print(" 0.", t("back"))
        while True:
            if input_fn(t("choose_back")).strip() in ("", "0"):
                return 0
            print(t("invalid"))
    finally:
        stack.pop()


def do_profile(input_fn=None, stack=None):
    input_fn = input_fn or input
    stack = (stack or NavStack()).push(t("profile"))
    try:
        while True:
            print_nav(stack)
            data = avelo_core.load_profiles()
            active = avelo_core.active_profile()
            print(t("profile_active") + ":", active["name"])
            print(" ", t("access") + ":",
                  agentctl.role_label(active["role"]), "|",
                  t("permission_type") + ":",
                  mode_label_colored(active["permission_type"]),
                  "| Popup:", t("yes") if active["popup"] else t("no"))
            names = list(data["profiles"])
            for number, name in enumerate(names, 1):
                mark = " *" if name == active["name"] else ""
                print("%2d." % number, t("profile_choose") + ":",
                      name + mark)
            print("%2d." % (len(names) + 1), t("profile_new"))
            print(" 0.", t("back"))
            choice = input_fn(
                t("choose_0_n") % (len(names) + 1)).strip()
            if choice in ("", "0"):
                return 0
            try:
                index = int(choice)
            except ValueError:
                print(t("invalid")); continue
            if 1 <= index <= len(names):
                avelo_core.set_active_profile(names[index - 1])
                print(t("profile_saved")); continue
            if index == len(names) + 1:
                name = input_fn(t("profile_name_q")).strip() or active["name"]
                popup = confirm_yes_no(t("profile_popup_q"), input_fn)
                avelo_core.upsert_profile(dict(active, name=name, popup=popup))
                print(t("profile_saved")); continue
            print(t("invalid"))
    finally:
        stack.pop()


def do_agents(input_fn=None, stack=None):
    input_fn = input_fn or input
    stack = (stack or NavStack()).push(t("agents"))
    try:
        print_nav(stack)
        rows = agentctl.connected_agents()
        if not rows:
            print(t("agents_none"))
        for row in rows:
            who = row.get("name") or "-"
            if row.get("provider"):
                who += " \u00b7 " + row["provider"]
            if row.get("model"):
                who += " \u00b7 " + row["model"]
            print("-", who)
            print(" ", t("status_label") + ":",
                  row.get("status") or "-",
                  "|", t("task") + ":", row.get("task") or "-",
                  "|", t("access") + ":",
                  agentctl.role_label(row.get("role")),
                  "|", t("session_label") + ":",
                  t("pairing_permanent").split(" - ")[0]
                  if row.get("session_type") == "permanent"
                  else t("pairing_one_session").split(" - ")[0])
        print()
        print(" 0.", t("back"))
        while True:
            if input_fn(t("choose_back")).strip() in ("", "0"):
                return 0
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
            for line in team_info_lines(info):
                print(line)
            greet = greeting(info)
            if greet:
                print(greet)
            print()
            for line in license_feature_lines(info):
                print(line)
            print()
            if info.get("expires_at"):
                print(t("license_expires") + ":",
                      agentctl.friendly_date(info["expires_at"]))
            if info.get("offline_until"):
                print(t("license_offline") + ":",
                      agentctl.friendly_date(info["offline_until"]))
            print(t("license_device") + ":",
                  info.get("device_hash_short") or "-")
            if info.get("reason"):
                print(t("license_reason") + ":", info["reason"])
            if not info.get("has_key"):
                print(t("license_none"))
            print()
            print_warning("warn_full_access")
            print_warning("warn_always_allow")
            print()
            print(" 1.", t("license_enter"))
            print(" 2.", t("license_validate"))
            print(" 3.", t("license_unbind"))
            print(" 4.", t("license_trial"))
            print(" 0.", t("back"))
            choice = input_fn(t("choose_0_4_license")).strip()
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
                elif choice == "4":
                    email = input_fn(t("license_email_q")).strip()
                    result = run_with_loading(
                        t("loading_license"),
                        lambda: client.request_trial(
                            email, version=agentctl.VERSION))
                    print(t("license_trial_done")
                          % result["tier"].capitalize())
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


def team_info_lines(info):
    """Baris Team satu key per anggota. Kosong bila bukan Team."""
    if str(info.get("tier") or "").lower() != "team":
        return []
    team = info.get("team") or {}
    lines = []
    if team.get("team_name"):
        lines.append(t("license_team_name") + ": "
                     + str(team["team_name"]))
    member = team.get("member_name") or info.get("owner_name")
    if member:
        lines.append(t("license_member") + ": " + str(member))
    used, total = team.get("seats_used"), team.get("seats_total")
    if used is not None and total is not None:
        lines.append(t("license_seat") + ": %s/%s" % (used, total))
    elif team.get("seat_id"):
        lines.append(t("license_seat") + ": " + str(team["seat_id"]))
    lines.append(t("license_team_hint"))
    return lines


def _playbook_team(input_fn, stack):
    """Submenu playbook tim: daftar bersama dan bagikan custom."""
    import playbooks as playbook_module
    stack.push(t("playbook_team"))
    try:
        while True:
            print_nav(stack)
            entries = playbook_module.list_team_playbooks()
            if not entries:
                print(t("playbook_team_none"))
            for entry in entries:
                state = t("playbook_valid") if entry.get("valid") \
                    else t("playbook_invalid")
                print("-", entry.get("name"),
                      "v%s" % entry.get("version"), "(%s)" % state)
                for problem in entry.get("problems") or []:
                    print("  ", problem)
            print(t("playbook_team_dir") + ":",
                  playbook_module.team_playbook_dir())
            print()
            print(" 1.", t("playbook_team_share"))
            print(" 0.", t("back"))
            choice = input_fn(t("choose_0_4_plain")).strip()
            if choice in ("", "0"):
                return 0
            if choice != "1":
                print(t("invalid"))
                continue
            if not require_pro("custom_playbook"):
                continue
            custom = [entry for entry in
                      playbook_module.list_custom_playbooks()
                      if entry.get("valid")]
            if not custom:
                print(t("playbook_custom_none"))
                continue
            for number, entry in enumerate(custom, 1):
                print("%2d. %s" % (number, entry.get("name")))
            pick = input_fn(t("playbook_choose")).strip()
            try:
                chosen = custom[int(pick) - 1]
            except (ValueError, IndexError):
                print(t("cancelled"))
                continue
            try:
                result = playbook_module.share_playbook(
                    chosen.get("id"))
            except Exception as exc:
                print(exc)
                if confirm_yes_no(t("playbook_overwrite_q"),
                                  input_fn):
                    try:
                        result = playbook_module.share_playbook(
                            chosen.get("id"), overwrite=True)
                    except Exception as exc2:
                        print(exc2)
                        continue
                else:
                    print(t("cancelled"))
                    continue
            print(t("playbook_team_shared") % result["path"])
            print(t("done") + ".")
    finally:
        stack.pop()


def do_audit_report(out_path=None, lang=None):
    """Laporan audit ringkas. Fitur Pro full_access_audit."""
    if not require_pro("full_access_audit"):
        return 2
    import audit_report
    lang = lang or i18n.language()
    if out_path is None:
        out_path = (Path(__file__).resolve().parent
                    / "audit-report.md")
    saved = audit_report.write_report(out_path, lang=lang)
    print(t("audit_saved") % saved)
    print(audit_report.build_report(lang=lang))
    return 0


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


def result_limit(header_lines, item_count, rows=None, cap=12):
    """Baris ringkasan hasil yang muat tanpa menggulung logo.

    Menu Advanced 23 item berkategori 27 baris + header
    berlogo + hasil Doctor 12 baris melebihi viewport, logo
    GIF hilang dari atas layar
    sesudah aksi. Batasi ringkasan ke ruang yang tersisa;
    baris terakhir (kesimpulan) tetap yang ditampilkan.
    """
    rows = _terminal_rows() if rows is None else max(12, int(rows))
    # header + item + kosong + judul hasil + prompt
    available = rows - int(header_lines) - int(item_count) - 4
    return max(0, min(int(cap), available))


def _summary_lines(text, limit=6):
    """Baris terakhir hasil aksi, untuk ditampilkan lagi di
    atas prompt supaya tidak tertutup redraw menu panjang."""
    lines = [line.rstrip() for line in str(text or "").splitlines()
             if line.strip()]
    return lines[-limit:]


# Aksi tanpa input di tengah jalan. Hasilnya ditangkap lalu
# ringkasannya tampil lagi tepat di atas prompt berikutnya.
_CAPTURE_ACTIONS = {"start", "status", "stop", "logs", "dashboard",
                    "audit", ""}


def main():
    # Update tertunda diterapkan in-place sebelum agent jalan.
    # Agent masih jalan berarti ditunda dengan pesan jelas.
    try:
        import update_checker
        applied = update_checker.apply_pending_update(
            Path(__file__).resolve().parent, lang=i18n.language())
        if applied.get("message"):
            print(applied["message"])
    except Exception as exc:
        print(t("update_failed") % exc)
    # Splash 2-3 detik, lalu menu muncul sendiri tanpa Enter.
    show_intro()
    agentctl.init_config()
    clear()
    # Satu tumpukan sesi untuk seluruh menu. Submenu mendorong
    # tingkat baru dan Kembali melepas satu tingkat ke induknya.
    stack = NavStack()
    last_result = []
    while True:
        # Sesi ditimpa di tempat: menu tidak dicetak memanjang
        # tiap putaran, tidak capek scroll.
        redraw_screen()
        info = show_header()
        items = info.get("menu_items") or menu_items()
        if last_result:
            limit = result_limit(info.get("header_lines") or 17,
                                 info.get("menu_lines") or len(items))
            shown = last_result[-limit:] if limit else []
            if shown:
                print()
                print(t("last_result"))
                for line in shown:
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
            elif action == "security":
                do_security(stack=stack)
            elif action == "approvals":
                do_approvals(stack=stack)
            elif action == "language":
                do_language(stack=stack)
            elif action == "guide":
                do_guide(stack=stack)
            elif action == "updates":
                if require_pro("priority_update"):
                    do_updates(force=True, stack=stack)
            elif action == "dev_patch":
                do_dev_patch(stack=stack)
            elif action == "playbooks":
                do_playbooks(stack=stack)
            elif action == "dashboard":
                do_dashboard()
            elif action == "audit":
                do_audit_report()
            elif action == "license":
                do_license(stack=stack)
            elif action == "doctor":
                do_doctor(stack=stack)
            elif action == "emergency":
                do_emergency()
            elif action == "profile":
                do_profile(stack=stack)
            elif action == "agents":
                do_agents(stack=stack)
            elif action == "terms":
                do_terms(stack=stack)
            elif action == "help":
                do_help(stack=stack)
            elif action in ("easy", "advanced"):
                do_mode(stack=stack)
            else:
                print(t("invalid"))
                next_step("next_choice")
        if capture:
            printed = buffer.getvalue()
            if action in ("logs", "audit"):
                # Output panjang memang perlu dibaca dan di-scroll.
                # Tampil penuh, tunggu Enter, baru menu ditimpa.
                print(printed, end="")
                if sys.stdout.isatty():
                    try:
                        input(t("press_enter_back"))
                    except (EOFError, KeyboardInterrupt):
                        pass
                last_result = []
            else:
                # Hasil singkat tidak dicetak memanjang; ringkasannya
                # tampil di atas prompt pada gambar ulang berikutnya.
                last_result = _summary_lines(printed, limit=12)
        if exit_result is not None:
            return exit_result


if __name__ == "__main__":
    raise SystemExit(main())
