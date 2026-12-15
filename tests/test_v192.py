import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import agent
import agentctl
import browser_cdp
import detection
import menu
import ocr_windows


def sample_ocr():
    return ocr_windows.parse_ocr_result({
        "text": "Simpan Batal\nSimpan",
        "language": "id-ID",
        "lines": [
            {"text": "Simpan Batal", "words": [
                {"text": "Simpan", "x": 20, "y": 10, "width": 80, "height": 20},
                {"text": "Batal", "x": 120, "y": 10, "width": 60, "height": 20},
            ]},
            {"text": "Simpan", "words": [
                {"text": "Simpan", "x": 20, "y": 60, "width": 80, "height": 20},
            ]},
        ],
    }, offset_x=100, offset_y=200, scale=2.0)


def test_version_192():
    assert agent.VERSION == "1.9.6"
    assert agentctl.VERSION == "1.9.6"


def test_ocr_parse_offset_and_scale():
    parsed = sample_ocr()
    assert parsed["language"] == "id-ID"
    assert len(parsed["words"]) == 3
    first = parsed["words"][0]
    # x 20/2+100, y 10/2+200, lebar 80/2, tinggi 20/2.
    assert first["rect"] == {"left": 110, "top": 205, "right": 150,
                             "bottom": 215, "width": 40, "height": 10}
    assert first["center"] == {"x": 130, "y": 210}
    assert first["confidence"] is None
    assert parsed["lines"][0]["text"] == "Simpan Batal"


def test_ocr_phrase_and_ambiguous():
    parsed = sample_ocr()
    phrase = ocr_windows.find_text(parsed, "simpan batal", exact=True)
    assert len(phrase) == 1
    assert phrase[0]["center"]["x"] == 150
    candidates = ocr_windows.find_text(parsed, "Simpan", exact=True)
    assert len(candidates) == 2
    # Simpan berdiri sendiri menang atas Simpan di baris Simpan Batal.
    assert ocr_windows.choose_candidate(
        candidates)["rect"]["top"] == 230
    # Dua kandidat sama kuat tetap ditolak sebagai ambiguitas.
    same = ocr_windows.parse_ocr_result({"lines": [
        {"text": "Simpan", "words": [
            {"text": "Simpan", "x": 10, "y": 10, "width": 80,
             "height": 20}]},
        {"text": "Simpan", "words": [
            {"text": "Simpan", "x": 10, "y": 200, "width": 80,
             "height": 20}]},
    ]})
    try:
        ocr_windows.choose_candidate(
            ocr_windows.find_text(same, "Simpan", exact=True))
    except ocr_windows.AmbiguousText as exc:
        assert len(exc.candidates) == 2
    else:
        raise AssertionError("kandidat ganda tidak ditolak")
    chosen = ocr_windows.choose_candidate(candidates, occurrence=2)
    assert chosen["rect"]["top"] == 230
    try:
        ocr_windows.choose_candidate(candidates, occurrence=3)
    except LookupError:
        pass
    else:
        raise AssertionError("occurrence di luar kandidat lolos")
    assert ocr_windows.find_text(parsed, "tidak ada") == []


def test_ocr_unavailable_on_linux():
    if ocr_windows.IS_WINDOWS:
        return
    status = ocr_windows.ocr_status()
    assert status["available"] is False
    assert status["engine"] == "windows.media.ocr"
    try:
        ocr_windows.recognize_png_bytes(b"png")
    except ocr_windows.OcrUnavailable as exc:
        assert "menebak" in str(exc)
    else:
        raise AssertionError("OCR Linux seharusnya tidak tersedia")


def match(name, x=10, y=10):
    return {"name": name, "text": name,
            "rect": {"left": x, "top": y, "right": x + 50, "bottom": y + 20,
                     "width": 50, "height": 20},
            "center": {"x": x + 25, "y": y + 10}, "source": "test"}


def test_layered_fallback_order_and_path():
    calls = []

    def cdp():
        calls.append("cdp")
        return {"active": False, "matches": [], "hint": "CDP belum aktif"}

    def ui():
        calls.append("ui")
        return {"matches": []}

    def ocr():
        calls.append("ocr")
        return {"matches": [match("Simpan")]}

    result = detection.layered_find(
        "Simpan", cdp_provider=cdp, ui_provider=ui, ocr_provider=ocr)
    assert calls == ["cdp", "ui", "ocr"]
    assert result["ok"] is True and result["path"] == "ocr"
    assert [a["layer"] for a in result["attempts"]] == ["cdp", "ui_tree", "ocr"]
    assert result["center"] == {"x": 35, "y": 20}


def test_layered_stops_at_first_hit_and_ambiguous():
    result = detection.layered_find(
        "Simpan",
        cdp_provider=lambda: {"active": True, "matches": [match("Simpan")]},
        ui_provider=lambda: (_ for _ in ()).throw(AssertionError("tidak boleh")),
        ocr_provider=lambda: (_ for _ in ()).throw(AssertionError("tidak boleh")))
    assert result["ok"] is True and result["path"] == "cdp"

    result = detection.layered_find(
        "Simpan",
        cdp_provider=lambda: {"active": False, "matches": []},
        ui_provider=lambda: {"matches": [match("Simpan"), match("Simpan", y=50)]},
        ocr_provider=lambda: {"matches": [match("Simpan")]})
    assert result["ok"] is False and result["ambiguous"] is True
    assert result["path"] == "ui_tree" and len(result["candidates"]) == 2

    result = detection.layered_find(
        "Simpan", occurrence=2,
        cdp_provider=lambda: {"active": False, "matches": []},
        ui_provider=lambda: {"matches": [match("Simpan"), match("Simpan", y=50)]})
    assert result["ok"] is True and result["match"]["center"]["y"] == 60


def test_cdp_inactive_and_tabs():
    def fail(url):
        raise OSError("connection refused")

    result = browser_cdp.detect_cdp(fetcher=fail)
    assert result["active"] is False
    assert result["checked_ports"] == list(browser_cdp.DEFAULT_PORTS)
    assert "--remote-debugging-port=9222" in result["hint"]
    assert "127.0.0.1" in result["hint"]

    tabs = browser_cdp.parse_tabs([
        {"id": "1", "title": "Contoh", "url": "https://example.test",
         "type": "page",
         "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/1"},
        {"id": "2", "title": "Worker", "url": "", "type": "worker",
         "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/2"},
        {"id": "3", "title": "Jauh", "url": "https://example.test",
         "type": "page",
         "webSocketDebuggerUrl": "ws://192.168.1.5:9222/devtools/page/3"},
    ], 9222)
    assert len(tabs) == 2
    assert tabs[0]["websocket_url"].startswith("ws://127.0.0.1")
    # Websocket bukan localhost dikosongkan, tidak pernah dihubungi.
    assert tabs[1]["websocket_url"] == ""


def test_cdp_websocket_frame_roundtrip():
    payload = json.dumps({"id": 1, "method": "Runtime.evaluate"}).encode()
    frame = browser_cdp.encode_frame(payload, mask_key=b"\x01\x02\x03\x04")
    opcode, decoded, used = browser_cdp.decode_frame(frame)
    assert opcode == 0x1 and decoded == payload and used == len(frame)
    big = b"x" * 300
    frame = browser_cdp.encode_frame(big, mask_key=b"abcd")
    opcode, decoded, used = browser_cdp.decode_frame(frame)
    assert decoded == big and used == len(frame)
    assert browser_cdp.decode_frame(b"\x81") is None


def test_cdp_elements_normalize():
    elements = browser_cdp.normalize_cdp_elements([{
        "name": "Simpan", "role": "button", "tag": "button",
        "automation_id": "save",
        "rect": {"left": 100, "top": 50, "right": 200, "bottom": 90},
        "enabled": True, "visible": True,
        "window_title": "Contoh", "url": "https://example.test",
    }])
    assert elements[0]["center"] == {"x": 150, "y": 70}
    assert elements[0]["source"] == "cdp"
    assert elements[0]["confidence"] is None


def test_region_hash_and_wait_change():
    frames = iter([
        (b"frame-a", {"x": 0, "y": 0, "width": 10, "height": 10}),
        (b"frame-a", {"x": 0, "y": 0, "width": 10, "height": 10}),
        (b"frame-b", {"x": 0, "y": 0, "width": 10, "height": 10}),
    ])
    result = agent.region_hash(capture=lambda quality, region: next(frames))
    assert result["hash"] == agent.frame_hash(b"frame-a")
    assert result["bytes"] == len(b"frame-a")

    hashes = iter([
        {"hash": "aaa", "region": {"x": 0}},
        {"hash": "aaa", "region": {"x": 0}},
        {"hash": "bbb", "region": {"x": 0}},
    ])
    now = [0.0]
    result = agent.wait_region_change(
        timeout_ms=5000, poll_ms=100,
        hash_provider=lambda: next(hashes),
        sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
        clock=lambda: now[0])
    assert result["changed"] is True and result["attempts"] == 3
    assert result["previous_hash"] == "aaa" and result["hash"] == "bbb"

    now = [0.0]
    result = agent.wait_region_change(
        previous_hash="aaa", timeout_ms=200, poll_ms=100,
        hash_provider=lambda: {"hash": "aaa", "region": {}},
        sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
        clock=lambda: now[0])
    assert result["changed"] is False and result["timeout"] is True


def ready_probes(**overrides):
    probes = {
        "admin": True,
        "tailscale_ip": "100.64.0.10",
        "probe": {"state": "running",
                  "data": {"version": "1.9.3", "port": 8765,
                           "bind_host": "100.64.0.10"}},
        "firewall": (True, "Aturan firewall Avelo ada."),
        "clients": [{"name": "Connor", "role": "operator"}],
        "mode": "balanced",
        "ocr": {"available": True, "language": "id-ID"},
        "ui": {"available": True},
    }
    probes.update(overrides)
    return probes


def test_guide_ready_to_set():
    result = agentctl.guide_checks(ready_probes())
    assert result["ready"] is True
    assert result["summary"] == "Ready to set"
    assert len(result["checks"]) == 10
    assert all(check["ok"] for check in result["checks"])
    names = [check["name"] for check in result["checks"]]
    assert names == ["Admin", "Tailscale", "Alamat",
                     "Avelo berjalan", "Firewall", "Pairing", "Level Akses",
                     "Jenis Izin", "Baca teks layar", "Baca tampilan"]


def test_guide_not_ready_with_fixes(capsys):
    result = agentctl.guide_checks(ready_probes(
        admin=False, tailscale_ip="", clients=[],
        ocr={"available": False, "reason": "Bahasa OCR belum terpasang."}))
    assert result["ready"] is False
    failed = {c["name"]: c for c in result["checks"] if not c["ok"]}
    assert "Admin" in failed and "Start.bat" in failed["Admin"]["fix"]
    assert "Tailscale" in failed and failed["Tailscale"]["fix"]
    assert "Pairing" in failed and "4. Pairing" in failed["Pairing"]["fix"]
    assert "Baca teks layar" in failed
    agentctl.print_guide(result)
    out = capsys.readouterr().out
    assert "Guide Avelo" in out and "BELUM" in out
    assert "Ready to set" not in out


def test_planet_intro_and_skip():
    assert any("Avelo" in line for frame in menu.PLANET_FRAMES for line in frame)
    out = io.StringIO()
    shown = menu.show_intro(out=out, sleep=lambda seconds: None,
                            key_pressed=lambda: False)
    assert shown is True and any(
        ch in out.getvalue() for ch in "▘▝▀▖▌▞▛▗▚▐▜▄▙▟█")
    out = io.StringIO()
    shown = menu.show_intro(out=out, sleep=lambda seconds: None,
                            key_pressed=lambda: True)
    assert shown is True and out.getvalue() == ""
    out = io.StringIO()
    assert menu.show_intro(out=out, enabled=False) is False
    assert out.getvalue() == ""


def test_batch_new_action_types_validate():
    normalized = agent.validate_batch_actions([
        {"type": "click_text", "text": "Simpan"},
        {"type": "find_smart", "text": "Simpan"},
        {"type": "click_smart", "text": "Simpan", "occurrence": 2},
    ])
    assert [item["type"] for item in normalized] == [
        "click_text", "find_smart", "click_smart"]


def test_license_apache():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in text and "Version 2.0" in text
    assert "Copyright 2026 Yudha Pratama" in text


def test_ocr_powershell_error_cleaning():
    clixml = (
        '#< CLIXML\n'
        '<Objs Version="1.1.0.1" xmlns="http://schemas.microsoft.com/powershell/2004/04">'
        '<S S="Error">Exception calling "Wait" with "1" argument(s): '
        '"One or more errors occurred."_x000D__x000A_</S>'
        '<S S="Error">At line:1 char:1_x000D__x000A_</S></Objs>')
    cleaned = ocr_windows.clean_powershell_error(clixml)
    assert "CLIXML" not in cleaned and "<S" not in cleaned
    assert "Exception calling" in cleaned
    assert ocr_windows.clean_powershell_error(
        "Preparing modules for first use.\nCompleted\n") == ""
    assert ocr_windows._extract_json(
        '#< CLIXML <Objs></Objs>\n{"available": true}') == {"available": True}


def test_ocr_script_async_pattern():
    script = ocr_windows.build_recognize_script()
    # Gambar lewat stream memori base64, bukan path file sementara.
    # GetFileFromPathAsync gagal di Windows Pasha: item tidak
    # ditemukan di path yang ditentukan.
    assert "InMemoryRandomAccessStream" in script
    assert "FromBase64String" in script
    assert "DataWriter" in script
    assert "DetachStream" in script
    assert "$stream.Seek(0)" in script
    assert "GetFileFromPath" not in script
    assert "StorageFile" not in script
    # GetAwaiter membuka exception asli, bukan AggregateException.
    assert "GetAwaiter().GetResult()" in script
    assert ".Wait(" not in script
    assert "New-OcrEngine" in script
    assert "AvailableRecognizerLanguages" in script
    assert "BitmapPixelFormat]::Bgra8" in script
    assert "$ProgressPreference='SilentlyContinue'" in script
    # Error bersih tanpa path lokal bocor.
    cleaned = ocr_windows.clean_powershell_error(
        r"Gagal membuka C:\Users\Pasha\AppData\Local\Temp\avelo-ocr.png sekarang")
    assert "Pasha" not in cleaned and "[path]" in cleaned


def test_region_flat_and_nested_same():
    nested = agent.ScreenHashRequest(
        region={"x": 0, "y": 0, "width": 640, "height": 360})
    flat = agent.ScreenHashRequest(x=0, y=0, width=640, height=360)
    assert nested.resolved_region() == flat.resolved_region()
    assert agent.ScreenHashRequest().resolved_region() is None
    assert agent.action_region(
        {"x": 1, "y": 2, "width": 3, "height": 4}) == {
            "x": 1, "y": 2, "width": 3, "height": 4}
    assert agent.FindTextRequest(
        text="Simpan", x=0, y=0, width=10, height=10
    ).resolved_region()["width"] == 10

    seen = []

    def capture(quality, region):
        seen.append(region)
        meta = agent.validate_region(
            region["x"], region["y"], region["width"], region["height"],
            {"width": 1920, "height": 1080})
        return b"frame", meta

    result = agent.region_hash(flat.resolved_region(), capture=capture)
    assert seen == [{"x": 0, "y": 0, "width": 640, "height": 360}]
    assert result["region"]["width"] == 640
    assert result["region"]["height"] == 360
    assert result["region"]["screen_width"] == 1920


def test_terminal_animation_gif_small_right_aligned():
    import terminal_animation
    assert terminal_animation.GIF_PATH.exists()
    assert terminal_animation.GIF_PATH.stat().st_size < 4_000_000
    frames = terminal_animation.load_frames(columns=36, terminal_columns=100)
    assert len(frames) == 48
    assert terminal_animation.MAX_COLUMNS == 96
    assert all(1 <= len(frame) <= 6 for frame in frames)
    assert all(line.startswith(" " * 64) for frame in frames for line in frame)
    assert "38;2;" in frames[0][0] and any(
        ch in frames[0][0] for ch in "▘▝▀▖▌▞▛▗▚▐▜▄▙▟█")
    out = io.StringIO()
    shown = terminal_animation.show_animation(
        out=out, sleep=lambda seconds: None, key_pressed=lambda: False,
        frames=frames[:2])
    assert shown is True and any(
        ch in out.getvalue() for ch in "▘▝▀▖▌▞▛▗▚▐▜▄▙▟█")
    out = io.StringIO()
    shown = terminal_animation.show_animation(
        out=out, sleep=lambda seconds: None, key_pressed=lambda: True,
        frames=frames[:2])
    assert shown is True and out.getvalue() == ""
    out = io.StringIO()
    assert terminal_animation.show_animation(out=out, enabled=False) is False
    assert out.getvalue() == ""


def test_ocr_dedup_line_and_word_same_place():
    # Benchmark Pasha: Pictures dan Wazuh kena 409 karena span
    # baris dan kata di dalamnya dihitung dua kandidat.
    parsed = ocr_windows.parse_ocr_result({
        "text": "Home Pictures\nSearch Wazuh news",
        "lines": [
            {"text": "Home Pictures", "words": [
                {"text": "Home", "x": 10, "y": 10, "width": 50, "height": 20},
                {"text": "Pictures", "x": 70, "y": 10, "width": 90, "height": 20},
            ]},
            {"text": "Search Wazuh news", "words": [
                {"text": "Search", "x": 10, "y": 50, "width": 70, "height": 20},
                {"text": "Wazuh", "x": 90, "y": 50, "width": 70, "height": 20},
                {"text": "news", "x": 170, "y": 50, "width": 50, "height": 20},
            ]},
        ],
    })
    pictures = ocr_windows.find_text(parsed, "Pictures")
    assert len(pictures) == 1
    assert pictures[0]["text"] == "Pictures"
    assert pictures[0]["center"] == {"x": 115, "y": 20}
    wazuh = ocr_windows.find_text(parsed, "Wazuh")
    assert len(wazuh) == 1
    assert wazuh[0]["text"] == "Wazuh"
    # Lokasi yang benar-benar berbeda tetap ambiguitas.
    two = ocr_windows.parse_ocr_result({
        "text": "Simpan\nSimpan",
        "lines": [
            {"text": "Simpan", "words": [
                {"text": "Simpan", "x": 10, "y": 10, "width": 80, "height": 20}]},
            {"text": "Simpan", "words": [
                {"text": "Simpan", "x": 10, "y": 200, "width": 80, "height": 20}]},
        ],
    })
    assert len(ocr_windows.find_text(two, "Simpan")) == 2


def test_ocr_tile_regions_cover_full_screen():
    tiles = ocr_windows.tile_regions(1920, 1080)
    assert len(tiles) == 4
    assert tiles[0] == {"x": 0, "y": 0, "width": 1280, "height": 720}
    assert max(t["x"] + t["width"] for t in tiles) == 1920
    assert max(t["y"] + t["height"] for t in tiles) == 1080
    # Tumpang tindih antar tile supaya kata di batas tetap utuh.
    assert tiles[1]["x"] < tiles[0]["x"] + tiles[0]["width"]
    assert ocr_windows.tile_regions(640, 360) == [
        {"x": 0, "y": 0, "width": 640, "height": 360}]


def _fake_parsed(text, x, y):
    return ocr_windows.parse_ocr_result({
        "text": text, "language": "en-US",
        "lines": [{"text": text, "words": [
            {"text": text, "x": 0, "y": 0, "width": 60, "height": 20}]}],
    }, offset_x=x, offset_y=y)


def test_ocr_full_screen_tiles_partial_error():
    from PIL import Image
    image = Image.new("RGB", (1920, 1080), (20, 20, 20))
    calls = []

    def recognizer(png, offset_x=0, offset_y=0, scale=1.0):
        calls.append((offset_x, offset_y, scale, len(png)))
        if offset_x == 0 and offset_y == 0:
            raise ocr_windows.OcrUnavailable("tile gelap gagal")
        if offset_x == 640 and offset_y == 360:
            return _fake_parsed("Berita", offset_x + 10, offset_y + 10)
        return _fake_parsed("Lain", offset_x, offset_y)

    parsed, info = ocr_windows.recognize_screen_image(
        image, query="Berita", recognizer=recognizer)
    candidates = ocr_windows.find_text(parsed, "Berita")
    assert len(candidates) == 1
    assert candidates[0]["center"]["x"] > 640
    assert info["tiles"] == 4
    assert info["attempts"][0]["ok_tiles"] == 3
    assert info["attempts"][0]["errors"]


def test_ocr_short_word_upscale_and_invert_fallback():
    from PIL import Image
    image = Image.new("RGB", (800, 600), (10, 10, 10))
    scales = []
    seen_sizes = []

    def recognizer(png, offset_x=0, offset_y=0, scale=1.0):
        scales.append(scale)
        seen_sizes.append(Image.open(io.BytesIO(png)).size)
        # Hanya varian terakhir, invert, yang menemukan Apps.
        if len(scales) < 3:
            return _fake_parsed("System", offset_x, offset_y)
        return _fake_parsed("Apps", offset_x + 30, offset_y + 40)

    parsed, info = ocr_windows.recognize_screen_image(
        image, query="Apps", recognizer=recognizer)
    candidates = ocr_windows.find_text(parsed, "Apps")
    assert len(candidates) == 1
    # Kata pendek diperbesar 3x di semua varian.
    assert scales == [3.0, 3.0, 3.0]
    assert seen_sizes[0] == (2400, 1800)
    assert [a["variant"] for a in info["attempts"]] == [
        "original", "contrast", "invert"]


def test_ocr_merge_tiles_dedup_overlap():
    first = _fake_parsed("Wazuh", 100, 100)
    second = _fake_parsed("Wazuh", 102, 101)
    other = _fake_parsed("Wazuh", 900, 700)
    merged = ocr_windows.merge_parsed([first, second, other])
    assert len(merged["words"]) == 2
    assert len(ocr_windows.find_text(merged, "Wazuh")) == 2


def test_ocr_exact_standalone_beats_longer_phrase():
    parsed = ocr_windows.parse_ocr_result({"lines": [
        {"text": "Video", "words": [{"text": "Video", "rect": {"left": 10, "top": 10, "width": 50, "height": 16}}]},
        {"text": "Video singkat", "words": [
            {"text": "Video", "rect": {"left": 200, "top": 10, "width": 50, "height": 16}},
            {"text": "singkat", "rect": {"left": 255, "top": 10, "width": 60, "height": 16}}]},
    ]})
    found = ocr_windows.find_text(parsed, "Video")
    chosen = ocr_windows.choose_candidate(found)
    assert chosen["center"]["x"] < 100
    assert chosen["score"] > 80


def test_ocr_fuzzy_one_letter_tab_word():
    parsed = ocr_windows.parse_ocr_result({"lines": [
        {"text": "Garnbar", "words": [{"text": "Garnbar", "rect": {"left": 10, "top": 10, "width": 60, "height": 16}}]},
    ]})
    found = ocr_windows.find_text(parsed, "Gambar")
    assert len(found) == 1 and found[0].get("fuzzy") is True


def test_menu_no_blank_pause_or_cls():
    import inspect, menu
    source = inspect.getsource(menu.main) + inspect.getsource(menu.do_settings)
    assert "Enter untuk lanjut" not in source
    assert 'os.system("cls")' not in inspect.getsource(menu.clear)
    assert "panel_lines" in inspect.getsource(menu.show_header)


def test_terminal_panel_and_sharper_render():
    import terminal_animation
    panel = terminal_animation.panel_lines(columns=40, terminal_columns=200, terminal_rows=60)
    assert panel and any(ch in "".join(panel)
                         for ch in "▘▝▀▖▌▞▛▗▚▐▜▄▙▟█")
    assert terminal_animation.MAX_COLUMNS == 96


def test_ocr_control_character_json_tolerated():
    # Halaman Gambar Google padat: OCR membaca karakter kontrol,
    # ConvertTo-Json menulisnya apa adanya di dalam string.
    raw = ('{"text": "Video\\x00\\x1f singkat", "language": "id-ID",'
           ' "lines": [{"text": "Video\\x0bsingkat", "words": ['
           '{"text": "Video\\x07", "x": 10, "y": 10,'
           ' "width": 50, "height": 16}]}]}')
    # Sisipkan karakter kontrol mentah seperti keluaran PowerShell.
    raw = raw.replace("\\x00", "\x00").replace("\\x1f", "\x1f")
    raw = raw.replace("\\x0b", "\x0b").replace("\\x07", "\x07")
    data = ocr_windows._extract_json(raw)
    parsed = ocr_windows.parse_ocr_result(data)
    assert parsed["words"][0]["text"] == "Video"
    assert "\x00" not in parsed["text"]
    # Escape CLIXML dan BOM juga dibersihkan.
    assert ocr_windows._extract_json(
        '\ufeff{"text": "a_x001F_b"}') == {"text": "a b"}
    assert "Clean-Text" in ocr_windows.build_recognize_script()
    try:
        ocr_windows._extract_json("{bukan json")
    except ocr_windows.OcrUnavailable as exc:
        assert "tidak dapat di-parse" in str(exc)
    else:
        raise AssertionError("JSON rusak seharusnya gagal jujur")


def _tab_row_ocr(include_standalone=True):
    # Koordinat realistis baris tab Google dari screenshot Yudha:
    # celah antar tab sekitar 30 piksel, celah Video singkat 6.
    words = [
        ("Semua", 370, 55), ("Gambar", 455, 65),
    ]
    if include_standalone:
        words.append(("Video", 550, 48))
    words += [("Shopping", 630, 75), ("Berita", 735, 50),
              ("Video", 815, 47), ("singkat", 868, 57),
              ("Lainnya", 955, 65)]
    return ocr_windows.parse_ocr_result({"lines": [{
        "text": " ".join(w[0] for w in words),
        "words": [{"text": text, "x": x, "y": 245,
                   "width": width, "height": 18}
                  for text, x, width in words]}]})


def test_ocr_video_tab_beats_video_singkat_realistic():
    found = ocr_windows.find_text(_tab_row_ocr(), "Video")
    assert len(found) == 2
    by_center = sorted(found, key=lambda c: c["center"]["x"])
    assert by_center[0]["standalone"] is True
    assert by_center[0]["score"] == 90
    assert by_center[1]["embedded"] is True
    assert by_center[1]["score"] == 45
    chosen = ocr_windows.choose_candidate(found)
    assert chosen["center"]["x"] == 574
    # Lapisan deteksi juga memilih pemenang jelas.
    result = detection.layered_find(
        "Video", cdp_provider=lambda: {"active": False, "matches": []},
        ui_provider=lambda: {"matches": []},
        ocr_provider=lambda: {"matches": found})
    assert result["ok"] is True
    assert result["center"]["x"] == 574


def test_ocr_video_only_in_phrase_refused():
    found = ocr_windows.find_text(
        _tab_row_ocr(include_standalone=False), "Video")
    assert len(found) == 1 and found[0]["embedded"] is True
    assert ocr_windows.embedded_only(found, "Video") is True
    try:
        ocr_windows.choose_candidate(found)
    except ocr_windows.AmbiguousText as exc:
        assert "frasa lebih panjang" in str(exc)
    else:
        raise AssertionError("klik Video singkat seharusnya ditolak")
    # Occurrence eksplisit tetap boleh.
    assert ocr_windows.choose_candidate(
        found, occurrence=1)["center"]["x"] == 838
    result = detection.layered_find(
        "Video", cdp_provider=lambda: {"active": False, "matches": []},
        ui_provider=lambda: {"matches": []},
        ocr_provider=lambda: {"matches": found})
    assert result["ok"] is False and result["ambiguous"] is True


def test_ocr_top_strip_finds_standalone_video():
    from PIL import Image
    image = Image.new("RGB", (1920, 1080), (20, 20, 20))
    modes = []

    def recognizer(png, offset_x=0, offset_y=0, scale=1.0):
        size = Image.open(io.BytesIO(png)).size
        modes.append((size, scale))
        if scale == 3.0:
            # Strip tab atas upscale: tab Video berdiri sendiri.
            return _tab_row_ocr(include_standalone=True)
        # Tile layar penuh hanya membaca Video singkat.
        return _tab_row_ocr(include_standalone=False)

    parsed, info = ocr_windows.recognize_screen_image(
        image, query="Video", recognizer=recognizer)
    assert "top_strip" in [a["mode"] for a in info["attempts"]]
    chosen = ocr_windows.choose_candidate(
        ocr_windows.find_text(parsed, "Video"))
    assert chosen["center"]["x"] == 574
    assert chosen["standalone"] is True


def test_ocr_tile_parse_failure_partial():
    from PIL import Image
    image = Image.new("RGB", (1920, 1080), (20, 20, 20))

    def recognizer(png, offset_x=0, offset_y=0, scale=1.0):
        if offset_x == 0 and offset_y == 0:
            # Tile gagal parse, misalnya JSON rusak tak tertolong.
            raise ocr_windows.OcrUnavailable(
                "Hasil OCR tidak dapat di-parse: rusak")
        if offset_x == 640 and offset_y == 360:
            return _fake_parsed("Berita", offset_x + 10, offset_y + 10)
        return _fake_parsed("Lain", offset_x, offset_y)

    parsed, info = ocr_windows.recognize_screen_image(
        image, query="Berita", recognizer=recognizer)
    assert len(ocr_windows.find_text(parsed, "Berita")) == 1
    assert info["attempts"][0]["ok_tiles"] == 3
    assert "tidak dapat di-parse" in info["attempts"][0]["errors"][0]


def test_animation_old_size_transparent_and_fit():
    import terminal_animation
    # Ukuran seperti dulu, bukan segede gaban.
    assert terminal_animation.MAX_COLUMNS == 96
    assert terminal_animation.PANEL_COLUMNS == 52
    assert terminal_animation.fit_columns(96, 160, 50) == 96
    assert terminal_animation.fit_columns(96, 80, 30) == 78
    assert terminal_animation.fit_columns(40, 80) == 40
    panel = terminal_animation.panel_lines(
        terminal_columns=200, terminal_rows=60)
    assert 1 <= len(panel) <= 9
    # Latar hitam transparan: tidak ada blok latar hitam.
    text = "".join(panel)
    assert "48;2;0;0;0" not in text
    assert "38;2;0;0;0" not in text
    assert sum(len(line) for line in panel) < 20000


def test_pairing_countdown_ticks_used_expired_key():
    now = [1000.0]
    states = iter([{"active": True}, {"active": True},
                   {"active": False}])
    out = io.StringIO()
    result = menu.pairing_countdown(
        expires_at=1300, out=out,
        sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
        key_pressed=lambda: False, clock=lambda: now[0],
        state_provider=lambda: next(states))
    text = out.getvalue()
    assert result == "used"
    assert "Menunggu pairing 5:00" in text
    assert "Menunggu pairing 4:59" in text
    assert "Pairing Berhasil" in text
    # Baris yang sama, tanpa clear dan tanpa blank.
    assert "\r" in text and "\033[2J" not in text

    out = io.StringIO()
    result = menu.pairing_countdown(
        expires_at=1000, out=out, sleep=lambda seconds: None,
        key_pressed=lambda: False, clock=lambda: 1000.0,
        state_provider=lambda: {"active": True})
    assert result == "expired" and "kedaluwarsa" in out.getvalue()

    out = io.StringIO()
    result = menu.pairing_countdown(
        expires_at=1300, out=out, sleep=lambda seconds: None,
        key_pressed=lambda: True, clock=lambda: 1000.0,
        state_provider=lambda: {"active": True})
    assert result == "key" and "Menunggu pairing" in out.getvalue()


def test_status_colors_and_no_color():
    running = agentctl.color_status("RUNNING", env={}, is_tty=True)
    assert running == "\033[1;38;2;0;230;118mRUNNING\033[0m"
    stopped = agentctl.color_status("STOPPED", env={}, is_tty=True)
    assert stopped == "\033[1;38;2;255;82;82mSTOPPED\033[0m"
    assert agentctl.color_status(
        "RUNNING", env={"NO_COLOR": "1"}, is_tty=True) == "RUNNING"
    assert agentctl.color_status(
        "STOPPED", env={"NO_COLOR": ""}, is_tty=True) == "STOPPED"
    assert agentctl.color_status(
        "RUNNING", env={"TERM": "dumb"}, is_tty=True) == "RUNNING"
    assert agentctl.color_status(
        "RUNNING", env={}, is_tty=False) == "RUNNING"


def test_plain_language_permission_labels(capsys):
    assert agentctl.role_plain("operator").startswith(
        "Control: boleh mengendalikan layar")
    assert "hanya boleh melihat" in agentctl.role_plain("viewer")
    assert "minta izin dulu" in agentctl.mode_plain("balanced")
    assert agentctl.action_plain("services.control") == \
        "mengatur layanan Windows"
    assert agentctl.action_plain("shell.run") == "menjalankan perintah"
    agentctl.print_settings()
    out = capsys.readouterr().out
    for text in ("Jenis Izin:", "Izin sementara", "Izin tetap",
                 "Terhubung:"):
        assert text in out
    for technical in ("always allow", "scope", "Token client"):
        assert technical not in out


def test_familiar_access_labels_and_jenis_izin():
    assert agentctl.role_label("owner") == "Full Access"
    assert agentctl.role_label("operator") == "Control"
    assert agentctl.role_label("viewer") == "View Only"
    assert agentctl.role_label("auditor") == "Log Only"
    assert agentctl.normalize_role("full-access") == "owner"
    assert agentctl.normalize_role("view-only") == "viewer"
    assert agentctl.mode_label("balanced") == "Balanced"
    for role in ("owner", "operator", "viewer", "auditor"):
        assert "Operator" not in agentctl.role_plain(role)
        assert "Viewer" not in agentctl.role_plain(role)
        assert "Auditor" not in agentctl.role_plain(role)


def test_guide_colors_bold():
    ok = agentctl.guide_status_label({"ok": True}, env={}, is_tty=True)
    assert ok == "\033[1;38;2;0;230;118m[OK]\033[0m"
    warn = agentctl.guide_status_label(
        {"ok": False, "level": "warn"}, env={}, is_tty=True)
    assert "255;193;7" in warn and "PERINGATAN" in warn
    fail = agentctl.guide_status_label({"ok": False}, env={}, is_tty=True)
    assert fail == "\033[1;38;2;255;82;82m[BELUM]\033[0m"
    assert agentctl.guide_status_label(
        {"ok": True}, env={"NO_COLOR": "1"}, is_tty=True) == "[OK]"


def test_pairing_box_bold_code():
    lines = agentctl.pairing_box("ABCD-1234", "owner", 5, "100.64.0.1:8765")
    text = "\n".join(lines)
    assert "Level Akses" in text and "Full Access" in text
    assert "A B C D - 1 2 3 4" in text
    assert lines[0].startswith("\u256d") and lines[-1].startswith("\u2570")
    assert "+---" not in text
    ascii_lines = agentctl.pairing_box(
        "ABCD-1234", "owner", 5, "100.64.0.1:8765", encoding="cp1252")
    assert ascii_lines[0].startswith("+")
    assert all(len(line) == len(lines[0]) or "\033[" in line
               for line in lines)


def test_easy_and_advanced_menu_items(monkeypatch):
    easy = [label for label, _ in menu.menu_items("easy")]
    assert easy == ["Start", "Status", "Stop", "Pairing", "Guide",
                    "Dashboard Pemilik \u2605 PRO", "Lisensi",
                    "Keamanan", "Unduh Patch",
                    "Bahasa / Language", "Advanced Mode", "Profil",
                    "Agent Terhubung", "Syarat Penggunaan", "Help",
                    "Keluar"]
    easy_pending = [label for label, _ in menu.menu_items("easy", pending=1)]
    assert "Permintaan Izin" in easy_pending
    advanced = [label for label, _ in menu.menu_items("advanced")]
    assert "Logs" in advanced and "Pengaturan Izin" in advanced
    assert advanced[-6:] == ["Easy Mode", "Profil", "Agent Terhubung", "Syarat Penggunaan", "Help", "Keluar"]
    assert "Bahasa / Language" in advanced
    # Nomor inti 1-5 sama di kedua mode, Keluar selalu terakhir.
    assert advanced[:5] == easy[:5]
    assert easy[-1] == "Keluar" and easy_pending[-1] == "Keluar"
    monkeypatch.setenv("AVELO_MENU_MODE", "advanced")
    assert menu.menu_mode() == "advanced"


def test_animation_two_half_seconds_in_place_no_scroll():
    import terminal_animation
    now = [0.0]
    out = io.StringIO()
    shown = terminal_animation.show_animation(
        out=out, sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
        key_pressed=lambda: False, clock=lambda: now[0],
        terminal_columns=120, terminal_rows=40)
    assert shown is True
    assert abs(now[0] - 2.5) < 0.01
    text = out.getvalue()
    # Splash di tengah layar alternatif, lalu hilang bersih.
    assert "\033[?1049h" in text and "\033[?1049l" in text
    assert "\033[13;1H" in text and " " * 12 + "\033[" in text
    assert "\033[?25l" in text and "\033[?25h" in text
    stats = terminal_animation.render_stats()
    assert stats["frames"] == 48 and stats["columns"] == 96
    assert stats["target_fps"] == 19 and stats["play_seconds"] == 2.5
    assert stats["render_seconds"] < 0.5
    # Panel menu animasi ringan sekitar 0,5 detik.
    now = [0.0]
    out = io.StringIO()
    assert terminal_animation.show_panel_animation(
        out=out, sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
        key_pressed=lambda: False, clock=lambda: now[0]) is True
    assert abs(now[0] - 0.5) < 0.01


def test_splash_centered_and_disappears():
    import terminal_animation
    now = [0.0]
    out = io.StringIO()
    frames = [["LOGO"], ["LOGO"]]
    shown = terminal_animation.show_animation(
        out=out, sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
        key_pressed=lambda: False, clock=lambda: now[0],
        terminal_columns=20, terminal_rows=10, frames=frames)
    text = out.getvalue()
    assert shown is True
    # Tengah: kolom (20-4)//2 = 8 spasi, baris (10-1)//2+1 = 5.
    assert "\033[5;1H\r" + " " * 8 + "LOGO" in text
    # Layar alternatif masuk lalu keluar, splash tidak menetap.
    assert text.index("\033[?1049h") < text.index("LOGO")
    assert text.rstrip().endswith("\033[?1049l")


def test_pairing_table_unicode_and_countdown_box():
    lines = agentctl.pairing_box("ABCD-1234", "owner", 5,
                                 "http://100.64.0.1:8765")
    assert all(len(line) == agentctl.BOX_WIDTH + 2
               for line in lines if "\033[" not in line)
    assert lines[0].endswith("\u256e") and lines[-1].endswith("\u256f")
    assert all(line.startswith("\u2502") for line in lines[1:-1])
    out = io.StringIO()
    result = menu.pairing_countdown(
        expires_at=1300, out=out, sleep=lambda seconds: None,
        key_pressed=lambda: True, clock=lambda: 1000.0,
        state_provider=lambda: {"active": True})
    text = out.getvalue()
    assert result == "key"
    assert "\u256d" in text and "\u2570" in text and "+---" not in text


def test_menu_labels_clean():
    import inspect
    source = inspect.getsource(menu)
    for technical in ("watchdog", "Mode Menu", "Cara Izin"):
        assert technical not in source
    import i18n
    assert i18n.t("exit_note", "id") == "Keluar menghentikan Avelo."
    assert i18n.t("exit_note", "en") == "Exit stops Avelo."
    assert i18n.t("cancel", "id") == "Batal"


def test_language_en_id(monkeypatch, tmp_path):
    import i18n
    import menu
    monkeypatch.setattr(i18n, "LANGUAGE_FILE", tmp_path / "language.txt")
    monkeypatch.delenv("AVELO_LANGUAGE", raising=False)
    assert i18n.set_language("en") == "en"
    assert i18n.language() == "en"
    assert (tmp_path / "language.txt").read_text().strip() == "en"
    labels = [label for label, _ in menu.menu_items("easy", 0)]
    assert labels[-1] == "Exit" and "Bahasa / Language" in labels
    assert agentctl.role_plain("owner").startswith("Full Access: everything")
    assert "Address" in "\n".join(
        agentctl.pairing_box("AB12-CD34", "owner", 5, "http://x"))
    assert i18n.set_language("id") == "id"
    labels = [label for label, _ in menu.menu_items("easy", 0)]
    assert labels[-1] == "Keluar"
    assert "Alamat" in "\n".join(
        agentctl.pairing_box("AB12-CD34", "owner", 5, "http://x"))
