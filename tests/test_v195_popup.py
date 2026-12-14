"""30 persen terakhir v1.9.5: popup kotak kecil, animasi done,
GIF splash/menu masuk paket, tampilan sesi ditimpa."""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agentctl
import avelo_core
import menu
import terminal_animation
from scripts import build_release


def test_popup_logo_avelo_only_small_file():
    # Logo Avelo saja untuk sekarang; logo agent dinamis 2.0.
    path = avelo_core.avelo_popup_logo_path()
    assert path is not None and path.exists()
    assert path.name == "avelo-popup.png"
    assert path.stat().st_size < 60_000
    from PIL import Image
    assert max(Image.open(path).size) <= 144
    names = {build_release.zip_name(p.relative_to(build_release.ROOT))
             for p in build_release.collect_files()}
    assert "assets/avelo-popup.png" in names
    assert "assets/agent-logos/muse.png" not in names
    assert "assets/avelo-notch.png" not in names


def test_popup_done_shows_once_then_closes():
    tracker = avelo_core.AgentTracker()
    tracker.update("Connor", "Meta", "Muse", "uji popup", now=1000.0)
    rows, is_done = avelo_core.popup_rows(tracker.snapshot(now=1000.0),
                                          now=1000.0)
    assert rows and is_done is False
    assert "uji popup" in avelo_core.popup_lines(
        tracker.snapshot(now=1000.0))[0]
    tracker.finish("Connor", now=1005.0)
    rows, is_done = avelo_core.popup_rows(tracker.snapshot(now=1005.0),
                                          now=1005.0)
    assert rows and is_done is True
    # Selesai tidak menetap: lewat jendela done, popup kosong
    # dan menutup sendiri, bukan jalan terus.
    rows, is_done = avelo_core.popup_rows(tracker.snapshot(now=1020.0),
                                          now=1020.0)
    assert rows == [] and is_done is False


def test_popup_drag_position_in_profile(tmp_path):
    path = tmp_path / "profiles.json"
    # Posisi notch lama diabaikan: popup kotak pertama selalu
    # kecil di atas tengah, bukan di tempat notch terakhir.
    profile = avelo_core.upsert_profile(
        {"name": "Yudha", "popup": True, "notch_x": 120, "notch_y": 340},
        path=path)
    assert profile["popup_x"] is None and profile["popup_y"] is None
    assert "notch_x" not in profile and "notch_y" not in profile
    # Posisi popup hasil drag tersimpan dan dipakai lagi.
    profile = avelo_core.upsert_profile(
        dict(profile, popup_x=120, popup_y=340), path=path)
    assert profile["popup_x"] == 120 and profile["popup_y"] == 340
    assert avelo_core.active_profile(path)["popup_x"] == 120
    popup = avelo_core.TrackerPopup(enabled=False, position=(120, 340))
    assert popup.start() is False  # mati berarti tidak muncul


def test_gif_ships_in_zip_and_path_resolves():
    assert terminal_animation.GIF_PATH.exists()
    assert terminal_animation.GIF_PATH.name == "avelo-planet-animated.gif"
    assert terminal_animation.FRAMES_PATH.exists()
    names = {build_release.zip_name(p.relative_to(build_release.ROOT))
             for p in build_release.collect_files()}
    assert "assets/avelo-planet-animated.gif" in names
    assert "assets/avelo-planet-frames.json.gz" in names
    assert "assets/avelo-popup.png" in names
    # Splash dan panel menu benar-benar dari GIF, bukan ASCII.
    frames = terminal_animation.load_frames(columns=36)
    assert len(frames) > 1 and any(frames)
    assert terminal_animation.panel_lines(
        terminal_columns=100, terminal_rows=40)


def test_session_redraw_overwrites_not_prints():
    class Tty(io.StringIO):
        def isatty(self):
            return True

    out = Tty()
    assert menu.redraw_screen(out=out) is True
    assert out.getvalue() == "\033[H\033[2J"
    plain = io.StringIO()
    assert menu.redraw_screen(out=plain) is False
    assert plain.getvalue() == ""


def test_help_paginates_so_top_not_clipped(capsys, monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "en")
    lines = menu.help_lines([], width=88)
    pages = menu.help_pages(lines, rows=50)
    # Satu halaman muat viewport 50 baris bersama nav dan prompt.
    assert len(pages) >= 2
    assert all(len(page) <= 42 for page in pages)
    assert [line for page in pages for line in page] == lines
    answers = iter(["", "0"])
    assert menu.do_help(input_fn=lambda _p: next(answers), rows=50) == 0
    out = capsys.readouterr().out
    # Halaman pertama memuat breadcrumb, intro, kelompok pertama.
    assert "Main Menu > Help" in out
    assert "Avelo menu guide" in out and "Basics" in out
    assert "Page 1/" in out and "Page 2/" in out


def test_result_limit_keeps_logo_on_screen():
    # Advanced berkategori: header 15 + 27 baris menu, viewport 50.
    limit = menu.result_limit(15, 27, rows=50)
    assert 15 + 27 + 2 + limit + 1 <= 50
    assert limit >= 3  # kesimpulan Doctor tetap tampil
    # Easy Mode ruang lebih lega, batas cap 12.
    assert menu.result_limit(17, 10, rows=50) == 12
    # Terminal sangat pendek: hasil dikorbankan, logo tetap.
    assert menu.result_limit(15, 27, rows=30) == 0


def test_panel_safe_block_chars_for_windows_console():
    # Hanya blok setengah aman; kuadran tampil kotak tanya di
    # font konsol Windows asli, jadi tidak boleh muncul.
    panel = terminal_animation.panel_lines(
        terminal_columns=100, terminal_rows=50)
    text = "".join(panel)
    assert len(panel) <= 8
    visible = {ch for ch in text if not ch.isspace()
               and ch not in "\033[;0123456789m"}
    assert visible <= terminal_animation.SAFE_BLOCK_CHARS
    assert "\u2580" in text or "\u2588" in text
    frames = terminal_animation.load_frames()
    assert len(frames) == 48
    assert terminal_animation._frames_safe(frames)
    panel_frames = terminal_animation.load_panel_frames()
    assert terminal_animation._frames_safe(panel_frames)


def test_ram_labelled_by_process():
    import agentctl
    import dashboard
    result = agentctl.doctor_checks()
    ram = [c for c in result["checks"] if c["name"] == "RAM"][0]
    assert ram["detail"].startswith("menu: ")
    assert ram["detail"].endswith("MB")
    html = dashboard.render_dashboard(
        {"status": "RUNNING", "version": "1.9.5", "plan": "Team Plan",
         "tier": "team", "ram_mb": 86.6, "ram_process": "agent",
         "approvals": [], "tasks": {"active": 0}, "laptops": [],
         "team": [], "agents": [], "session": {}}, lang="en")
    assert "RAM agent: 86.6 MB" in html


def test_popup_box_layout_activity_dynamic():
    tracker = avelo_core.AgentTracker()
    tracker.update("Connor", "Meta", "Muse Spark", "uji popup",
                   now=1000.0, activity="starting")
    rows = avelo_core.popup_display_rows(
        tracker.snapshot(now=1000.0), lang="id", now=1000.0)
    assert len(rows) == 1
    row = rows[0]
    assert row["logo"] == "avelo"          # logo Avelo saja
    assert row["name"] == "Connor \u00b7 Meta"
    assert row["detail"] == "Memulai sesi"
    assert row["done"] is False
    # Aktivitas real-time mengganti keterangan saat itu juga.
    tracker.update_activity("Connor", "click", now=1001.0)
    row = avelo_core.popup_display_rows(
        tracker.snapshot(now=1001.0), lang="id", now=1001.0)[0]
    assert row["detail"] == "Mengklik layar"
    tracker.update_activity("Connor", "Membuka VMware", now=1002.0)
    row = avelo_core.popup_display_rows(
        tracker.snapshot(now=1002.0), lang="en", now=1002.0)[0]
    assert row["detail"] == "Membuka VMware"  # teks bebas agent
    # Aksi audit memetakan ke keterangan singkat.
    assert avelo_core.activity_for_action("mouse") == "click"
    assert avelo_core.activity_for_action("keyboard") == "type"
    assert avelo_core.activity_for_action("shell") == "shell"
    assert avelo_core.activity_for_action("session.release") == ""
    tracker.finish("Connor", now=1005.0)
    rows = avelo_core.popup_display_rows(
        tracker.snapshot(now=1005.0), lang="id", now=1005.0)
    assert rows[0]["done"] is True
    assert "Selesai" in rows[0]["detail"]
    # Sesudah done, aktivitas tidak memunculkan popup lagi.
    assert tracker.update_activity("Connor", "click", now=1006.0) is None
    # Lama selesai: popup kosong, menutup sendiri.
    assert avelo_core.popup_display_rows(
        tracker.snapshot(now=1020.0), lang="id", now=1020.0) == []
    # Keterangan panjang dipotong rapi, popup tetap kecil.
    tracker.update("Claude", "Anthropic", "", "x" * 200, now=2000.0)
    row = avelo_core.popup_display_rows(
        tracker.snapshot(now=2000.0), now=2000.0)[0]
    assert len(row["detail"]) <= 42 and row["logo"] == "avelo"


def test_popup_small_center_top_snap_and_loading_squares():
    # Popup kecil di atas tengah, bukan notch lebar.
    width = avelo_core.POPUP_WIDTH
    assert width <= 288
    assert avelo_core.popup_default_position(1920) == (
        (1920 - width) // 2, avelo_core.POPUP_TOP)
    assert avelo_core.popup_default_position(800)[1] == avelo_core.POPUP_TOP
    rows = [{"name": "Connor \u00b7 Meta", "detail": "Mengklik layar"}]
    content_w = avelo_core.popup_content_width(rows)
    assert avelo_core.POPUP_MIN_WIDTH <= content_w <= 288
    long_rows = [{"name": "x" * 28, "detail": "y" * 42}]
    assert avelo_core.popup_content_width(long_rows) <= \
        avelo_core.POPUP_MAX_WIDTH
    # Kotak loading terisi satu-satu, done semua hijau.
    assert avelo_core.loading_squares(0) == (False,) * 10
    assert avelo_core.loading_squares(3)[:4] == (True, True, True, False)
    assert all(avelo_core.loading_squares(0, done=True))
    # Dekat tepi atas + dekat tengah: kembali pas tengah.
    home_x, home_y = avelo_core.popup_default_position(1920)
    assert avelo_core.popup_snap(home_x + 20, 12, 1920) == (home_x, home_y)
    assert avelo_core.popup_snap(100, 5, 1920) == (100, home_y)
    assert avelo_core.popup_snap(100, 400, 1920) == (100, 400)
    # Mati dari profil: tidak muncul sama sekali.
    assert avelo_core.TrackerPopup(enabled=False).start() is False


def test_menu_categories_advanced_and_easy(monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    lines = menu.format_menu_lines(
        menu.menu_items("advanced", features=[]), mode="advanced")
    # 23 item + 4 kategori, nomor pilihan tidak berubah.
    assert len(lines) == 27
    for title in ("Utama", "Izin dan Kerja", "Akun dan Sistem",
                  "Lainnya"):
        assert title in lines
    assert lines.index("Utama") < lines.index(" 1. Start")
    assert lines.index("Izin dan Kerja") < lines.index(
        " 6. Permintaan Izin")
    assert lines.index("Akun dan Sistem") < lines.index("10. Cek Update \u2605 PRO") \
        or "10. Cek Update" in " ".join(lines)
    assert lines[-1] == "23. Keluar"
    monkeypatch.setenv("AVELO_LANGUAGE", "en")
    lines_en = menu.format_menu_lines(
        menu.menu_items("advanced", features=[]), mode="advanced")
    for title in ("Main", "Permissions and Work",
                  "Account and System", "More"):
        assert title in lines_en
    easy = menu.format_menu_lines(
        menu.menu_items("easy", features=[]), mode="easy")
    assert len(easy) == 17  # 14 item + 3 kategori
    assert "Work and Account" in easy


def test_help_warning_not_split_and_last_footer(capsys, monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "en")
    blocks = menu.help_blocks([], width=88)
    pages = menu.paginate_blocks(blocks, rows=50)
    assert len(pages) == 2
    # Peringatan utuh di halaman terakhir, tidak terbelah.
    last = "\n".join(pages[-1])
    assert "Full Access" in last and "Rotate Token or Stop" in last
    assert "Always Allow" in last and "Permission" in last
    assert "Full Access" not in "\n".join(pages[0])
    prompts = []
    answers = iter(["", ""])
    assert menu.do_help(
        input_fn=lambda p: (prompts.append(p), next(answers))[1],
        rows=50) == 0
    out = capsys.readouterr().out
    assert "Page 1/2. Enter: next page, 0: back." in out
    assert "Page 2/2. Enter or 0: back." in out
    assert "Page 2/2. Enter: next page" not in out
    assert prompts[0].startswith("Enter next page")
    assert prompts[1].startswith("Enter / 0 back")


def test_doctor_menu_full_paged_result(capsys, monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "en")
    prompts = []
    answers = iter(["", "", "", ""])
    # Terminal pendek: hasil Doctor lengkap berhalaman, cek awal
    # dan kesimpulan sama-sama tampil, tidak terpotong ringkasan.
    menu.do_doctor(
        input_fn=lambda p: (prompts.append(p), next(answers))[1],
        rows=20)
    out = capsys.readouterr().out
    assert "Main Menu > Doctor" in out
    assert "Doctor Avelo" in out
    assert "Admin:" in out and "Local MCP:" in out
    assert "MCP lokal" not in out and "Siap." not in out
    assert "Account:" in out
    assert "Enter or 0: back." in out
    assert prompts[-1].startswith("Enter / 0 back")


def test_doctor_ok_green_bold_through_menu_buffer(monkeypatch):
    """Regresi Windows asli: [OK] Doctor putih, Guide hijau.

    Doctor menangkap output ke StringIO untuk paging; warna
    harus diputuskan dari terminal asli, bukan buffer.
    """
    monkeypatch.setenv("AVELO_LANGUAGE", "en")
    monkeypatch.delenv("NO_COLOR", raising=False)

    class TtyBuffer(io.StringIO):
        def isatty(self):
            return True

    stream = TtyBuffer()
    monkeypatch.setattr(sys, "stdout", stream)
    answers = iter(["", "", "", ""])
    menu.do_doctor(input_fn=lambda _p: next(answers), rows=20)
    out = stream.getvalue()
    assert "\033[1;38;2;0;230;118m[OK]\033[0m" in out
    assert "Local MCP:" in out and "MCP lokal" not in out
    assert "Siap." not in out


def test_doctor_firewall_and_mcp_follow_language(monkeypatch):
    """Firewall dan MCP Doctor ikut bahasa EN/ID terpilih."""
    from types import SimpleNamespace

    def runner(_cmd):
        return SimpleNamespace(returncode=0,
                               stdout="Avelo 8765", stderr="")

    real_name = agentctl.os.name
    for lang, ready, mcp in (("en", "Ready.", "Local MCP"),
                             ("id", "Siap.", "MCP lokal")):
        monkeypatch.setenv("AVELO_LANGUAGE", lang)
        # os.name nt hanya untuk cabang firewall; doctor_checks
        # memakai Path.home yang rusak bila os.name dipalsukan.
        monkeypatch.setattr(agentctl.os, "name", "nt")
        firewall = agentctl.firewall_rule_ok(8765, runner=runner)
        monkeypatch.setattr(agentctl.os, "name", real_name)
        assert firewall == (True, ready)
        probes = {"admin": True, "tailscale_ip": "100.1.2.3",
                  "probe": {"state": "running",
                            "data": {"version": "1.9.5", "port": 8765,
                                     "bind_host": "100.1.2.3"}},
                  "firewall": firewall,
                  "clients": [{"role": "owner"}], "mode": "balanced",
                  "ocr": {"available": True, "language": "en"},
                  "ui": {"available": True}}
        names = [c["name"]
                 for c in agentctl.doctor_checks(probes)["checks"]]
        assert mcp in names
    # Cabang bukan Windows juga ikut bahasa.
    monkeypatch.setattr(agentctl.os, "name", "posix")
    monkeypatch.setenv("AVELO_LANGUAGE", "en")
    assert agentctl.firewall_rule_ok() == (
        False, "Can only be checked on Windows.")
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    assert agentctl.firewall_rule_ok() == (
        False, "Hanya bisa dicek di Windows.")


def test_help_warning_yellow_bold(monkeypatch):
    """Regresi Windows asli: peringatan Help putih, harus kuning."""
    monkeypatch.delenv("NO_COLOR", raising=False)
    yellow = "\033[1;38;2;255;193;7m"
    for lang in ("en", "id"):
        monkeypatch.setenv("AVELO_LANGUAGE", lang)
        blocks = menu.help_blocks([], width=88, is_tty=True)
        for label in ("Full Access", "Always Allow"):
            block = next(b for b in blocks
                         if label in "\n".join(b))
            assert block and all(
                line.startswith(yellow) for line in block), (
                lang, label, block)
        pairing = next(b for b in blocks
                       if "Pairing" in "\n".join(b)
                       and "Full Access" not in "\n".join(b))
        assert yellow not in "\n".join(pairing)
    # Bukan terminal: tetap polos, tanpa escape.
    plain = "\n".join(menu.help_lines([], width=88, is_tty=False))
    assert "\033[" not in plain and "Full Access" in plain
