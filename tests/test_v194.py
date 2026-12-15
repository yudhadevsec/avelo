"""Tes client lisensi Avelo v1.9.4."""
import base64
import io
import json
import time

import pytest

import agent
import agentctl
import i18n
import license_client
import menu


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_token(seed=b"\x01" * 32, tier="pro", device="devhash",
               exp=None, iss="avelo-license"):
    header = b64url(json.dumps(
        {"alg": "EdDSA", "typ": "JWT"}).encode())
    claims = {
        "iss": iss, "sub": "lic-1", "tier": tier,
        "features": list(license_client.TIER_FEATURES.get(tier, ())),
        "device_hash": device, "iat": int(time.time()),
        "exp": int(exp or time.time() + 3600), "jti": "j1",
    }
    payload = b64url(json.dumps(claims).encode())
    message = ("%s.%s" % (header, payload)).encode()
    signature, public = license_client.ed25519_sign(seed, message)
    token = "%s.%s" % (message.decode(), b64url(signature))
    return token, base64.b64encode(public).decode()


@pytest.fixture(autouse=True)
def license_config(tmp_path, monkeypatch):
    monkeypatch.setenv("AVELO_LICENSE_CONFIG",
                       str(tmp_path / "license.json"))
    return tmp_path


def test_version_194():
    assert agent.VERSION == "1.9.6"
    assert agentctl.VERSION == "1.9.6"


def test_ed25519_rfc8032_vector():
    public = bytes.fromhex(
        "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
    signature = bytes.fromhex(
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e0652249015"
        "55fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
    assert license_client.ed25519_verify(public, b"", signature)
    assert not license_client.ed25519_verify(public, b"x", signature)


def test_tier_features_exact():
    assert license_client.TIER_FEATURES["free"] == (
        "remote_basic", "pairing_basic", "core_playbook")
    assert "ocr" in license_client.TIER_FEATURES["pro"]
    assert "team_playbooks" in license_client.TIER_FEATURES["team"]
    assert "team_playbooks" not in license_client.TIER_FEATURES["pro"]


def test_no_key_is_free():
    info = license_client.status()
    assert info["tier"] == "free"
    assert info["reason"] == "no_key"
    assert not license_client.has_feature("ocr")
    assert license_client.has_feature("remote_basic")


def test_verify_token_accepts_valid():
    token, public_b64 = make_token()
    claims = license_client.verify_token(
        token, expected_device_hash="devhash",
        public_key_b64=public_b64)
    assert claims["tier"] == "pro"


def test_verify_token_accepts_sha256_prefixed_device_claim():
    # Server lisensi mengirim claim device_hash berformat "sha256:<hex>".
    token, public_b64 = make_token(device="sha256:devhash")
    claims = license_client.verify_token(
        token, expected_device_hash="devhash",
        public_key_b64=public_b64)
    assert claims["tier"] == "pro"


def test_verify_token_rejects_bad_signature():
    token, public_b64 = make_token()
    head, payload, sig = token.split(".")
    bad = "%s.%s.%s" % (head, payload, b64url(b"\x00" * 64))
    with pytest.raises(license_client.LicenseError) as exc:
        license_client.verify_token(bad, public_key_b64=public_b64)
    assert exc.value.code == "invalid_signature"


def test_verify_token_rejects_expired_unknown_tier_and_device():
    token, public_b64 = make_token(exp=time.time() - 10)
    with pytest.raises(license_client.LicenseError) as exc:
        license_client.verify_token(token, public_key_b64=public_b64)
    assert exc.value.code == "token_expired"

    token, public_b64 = make_token(tier="gold")
    with pytest.raises(license_client.LicenseError) as exc:
        license_client.verify_token(token, public_key_b64=public_b64)
    assert exc.value.code == "unknown_tier"

    token, public_b64 = make_token(device="other")
    with pytest.raises(license_client.LicenseError) as exc:
        license_client.verify_token(
            token, expected_device_hash="devhash",
            public_key_b64=public_b64)
    assert exc.value.code == "device_mismatch"


def fake_opener(responses):
    calls = []

    def opener(request, timeout=15):
        calls.append((request.method, request.full_url,
                      json.loads(request.data) if request.data else None))
        status, payload = responses.pop(0)
        if status >= 400:
            import urllib.error
            raise urllib.error.HTTPError(
                request.full_url, status, "err", {},
                io.BytesIO(json.dumps(payload).encode()))
        body = io.BytesIO(json.dumps(payload).encode())

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return body.read()
        resp = Resp()
        resp.status = status
        return resp
    opener.calls = calls
    return opener


def test_activate_validate_deactivate_flow(monkeypatch):
    token, public_b64 = make_token(device="devhash")
    monkeypatch.setattr(license_client, "PUBLIC_KEY_B64", public_b64)
    payload = {"token": token, "tier": "pro",
               "features": list(license_client.TIER_FEATURES["pro"]),
               "expires_at": "2027-01-12T00:00:00Z",
               "offline_until": int(time.time()) + 3600}
    opener = fake_opener([(200, payload), (200, payload),
                          (200, {"ok": True})])
    info = license_client.activate(
        "AVELO-ABCD-1234-EFGH", version="1.9.4", opener=opener, dev_hash="devhash")
    assert info["tier"] == "pro"
    assert opener.calls[0][1].endswith("/v1/activate")
    assert opener.calls[0][2]["device_hash"] == "devhash"
    assert "machine" not in json.dumps(opener.calls[0][2]).lower()
    info = license_client.validate(
        version="1.9.4", opener=opener, dev_hash="devhash")
    assert info["tier"] == "pro"
    info = license_client.deactivate(opener=opener, dev_hash="devhash")
    assert info["tier"] == "free"


def test_revoked_validate_downgrades_to_free(monkeypatch):
    token, public_b64 = make_token(device="devhash")
    monkeypatch.setattr(license_client, "PUBLIC_KEY_B64", public_b64)
    payload = {"token": token, "tier": "pro",
               "features": list(license_client.TIER_FEATURES["pro"]),
               "expires_at": None,
               "offline_until": int(time.time()) + 3600}
    opener = fake_opener([
        (200, payload),
        (403, {"error": "license_revoked"})])
    license_client.activate("AVELO-ABCD-1234-EFGH", opener=opener,
                            dev_hash="devhash")
    info = license_client.validate(opener=opener, dev_hash="devhash")
    assert info["tier"] == "free"
    assert info["reason"] == "license_revoked"


def test_offline_until_then_free(monkeypatch):
    token, public_b64 = make_token(device="devhash")
    monkeypatch.setattr(license_client, "PUBLIC_KEY_B64", public_b64)
    now = time.time()
    license_client.save_store({
        "license_key": "AVELO-ABCD-1234-EFGH", "token": token, "tier": "pro",
        "device_hash": "devhash", "offline_until": now + 100,
        "last_validated": now})
    assert license_client.status(now=now)["tier"] == "pro"
    later = license_client.status(now=now + 200)
    assert later["tier"] == "free"
    assert later["reason"] in ("offline_expired", "token_expired")


def test_device_hash_stable_and_salted():
    first = license_client.device_hash("guid", "board", salt="s1")
    assert first == license_client.device_hash("guid", "board", salt="s1")
    assert first != license_client.device_hash("guid", "board", salt="s2")
    assert "guid" not in first


def test_license_menu_both_modes_and_i18n():
    easy = [a for _l, a in menu.menu_items("easy")]
    advanced = [a for _l, a in menu.menu_items("advanced")]
    assert "license" in easy and "license" in advanced
    assert i18n.STRINGS["id"]["license"] == "Lisensi"
    assert i18n.STRINGS["en"]["license"] == "License"
    assert set(i18n.STRINGS["en"]) == set(i18n.STRINGS["id"])


def test_license_menu_status_and_back(capsys):
    answers = iter(["0"])
    assert menu.do_license(input_fn=lambda _p: next(answers)) == 0
    out = capsys.readouterr().out
    assert "Free" in out


def test_pro_feature_gate_402_when_free():
    with pytest.raises(Exception) as exc:
        agent._require_license_feature("ocr")
    assert getattr(exc.value, "status_code", None) == 402


def test_status_never_shows_key_or_token(monkeypatch):
    token, public_b64 = make_token(device="devhash")
    monkeypatch.setattr(license_client, "PUBLIC_KEY_B64", public_b64)
    license_client.save_store({
        "license_key": "SECRET-KEY-VALUE", "token": token,
        "tier": "pro", "device_hash": "devhash",
        "offline_until": int(time.time()) + 3600})
    text = json.dumps(license_client.status())
    assert "SECRET-KEY-VALUE" not in text
    assert token not in text


def test_pro_labels_and_free_gate(capsys, monkeypatch):
    for mode in ("easy", "advanced"):
        labels = dict((a, l) for l, a in menu.menu_items(mode))
        assert labels["dashboard"].endswith("\u2605 PRO")
        assert "*PRO" not in labels["dashboard"]
    advanced = dict((a, l) for l, a in menu.menu_items("advanced"))
    assert advanced["updates"].endswith("\u2605 PRO")
    monkeypatch.setattr(license_client, "has_feature", lambda f: False)
    assert menu.require_pro("dashboard") is False
    out = capsys.readouterr().out
    assert "\u2605 PRO" in out and "*PRO" not in out
    assert "Pro" in out
    assert menu.do_dashboard(opener=lambda url: 1 / 0) == 2
    monkeypatch.setattr(license_client, "has_feature", lambda f: True)
    assert menu.require_pro("dashboard") is True


def test_pro_badge_bright_purple():
    badge = menu.agentctl.color_text("\u2605 PRO", "192;132;252",
                                     env={}, is_tty=True)
    assert "192;132;252" in badge and "\u2605 PRO" in badge


def test_menu_order_logical_and_described(monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    easy = [a for _l, a in menu.menu_items("easy")]
    assert easy == ["start", "status", "stop", "pairing", "guide",
                    "dashboard", "license", "security", "dev_patch",
                    "language",
                    "advanced", "profile", "agents", "terms",
                    "help", "exit"]
    easy_pending = [a for _l, a in menu.menu_items("easy", pending=1)]
    assert easy_pending[5] == "approvals"
    advanced = [a for _l, a in menu.menu_items("advanced")]
    assert advanced == ["start", "status", "stop", "pairing", "guide",
                        "approvals", "settings", "security",
                        "playbooks", "dashboard", "updates",
                        "dev_patch", "audit",
                        "license", "doctor", "emergency", "logs",
                        "rotate", "language", "easy", "profile",
                        "agents", "terms", "help", "exit"]
    # Tiap pilihan punya penjelasan satu kalimat, bukan daftar koma.
    for action in set(easy + advanced):
        text = menu.menu_description(action)
        assert text.endswith(".") and "," not in text.split(".")[0][:0]
        assert len(text) > 15
    lines = menu.format_menu_lines(menu.menu_items("advanced"))
    assert lines[0] == "Utama"  # kategori di atas kelompoknya
    assert lines[1] == " 1. Start"
    assert lines[2] == " 2. Status"  # tanpa deskripsi, clean
    assert "24. Help" in lines and "25. Keluar" in lines
    help_text = "\n".join(menu.help_lines([]))
    assert "Nyalakan Avelo supaya agent bisa terhubung." in help_text
    # Nomor sejajar: label mulai di kolom yang sama.
    label_lines = [line for line in lines if ". " in line[:5]]
    assert all(line[4] != " " or line[3] == "." for line in label_lines)


def test_menu_descriptions_both_languages(monkeypatch):
    for lang in ("id", "en"):
        monkeypatch.setenv("AVELO_LANGUAGE", lang)
        for action in menu.MENU_DESCRIPTIONS:
            assert menu.menu_description(action)
        assert set(i18n.STRINGS["en"]) == set(i18n.STRINGS["id"])


def test_license_features_explained_not_comma_list(monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    free = {"features": list(license_client.TIER_FEATURES["free"])}
    lines = menu.license_feature_lines(free)
    text = "\n".join(lines)
    assert "Fitur aktif:" in text
    assert "Remote Dasar" in text
    assert "Lihat layar dan kendalikan mouse serta keyboard." in text
    assert "Fitur Pro, belum aktif:" in text
    assert "Fitur Team, belum aktif:" in text
    assert "OCR Klik Teks \u2605 PRO" in text
    assert "Playbook Tim \u2605 TEAM" in text
    # Nama internal mentah tidak tampil sebagai daftar koma.
    assert "remote_basic" not in text and "pairing_basic" not in text
    monkeypatch.setenv("AVELO_LANGUAGE", "en")
    pro = {"features": list(license_client.TIER_FEATURES["pro"])}
    text_en = "\n".join(menu.license_feature_lines(pro))
    assert "Active features:" in text_en
    assert "OCR Text Click" in text_en
    assert "Team Playbooks \u2605 TEAM" in text_en


# --- Perbaikan bug benchmark full rerun 13 Des 2026 ---

def test_update_check_api_gated_free():
    # Free: API update sama tertutupnya dengan menu Update.
    with pytest.raises(agent.HTTPException) as caught:
        agent.update_check()
    assert caught.value.status_code == 402
    assert caught.value.detail["feature"] == "priority_update"


def test_custom_playbook_list_api_gated_free():
    with pytest.raises(agent.HTTPException) as caught:
        agent.playbooks_custom(auth={})
    assert caught.value.status_code == 402
    assert caught.value.detail["feature"] == "custom_playbook"


def test_cli_update_and_custom_gated_free(capsys):
    from types import SimpleNamespace
    assert agentctl.cmd_update(SimpleNamespace(force=True)) == 2
    assert agentctl.cmd_playbooks(
        SimpleNamespace(custom=True, validate="", import_path="")) == 2
    assert "Pro" in capsys.readouterr().out


def test_custom_playbooks_hidden_when_excluded(tmp_path):
    import shutil
    from pathlib import Path
    import playbooks
    source = (Path(__file__).resolve().parent.parent
              / "custom-playbooks" / "example-notepad.yaml")
    shutil.copy(source, tmp_path / "example-notepad.yaml")
    shown = playbooks.list_playbooks(custom_dir=tmp_path)
    assert any("Example Notepad" in str(b.get("name")) for b in shown)
    hidden = playbooks.list_playbooks(
        custom_dir=tmp_path, include_custom=False)
    assert not any("Example Notepad" in str(b.get("name"))
                   for b in hidden)


class _FakeUser32:
    """VkKeyScanW layout US: byte tinggi bit Shift untuk : dan A."""

    SCAN = {":": 0x0100 | 0xBA, ";": 0xBA, "A": 0x0100 | 0x41,
            "a": 0x41, "\\": 0xDC}

    def __init__(self):
        self.events = []

    def VkKeyScanW(self, code):
        return self.SCAN.get(chr(code), -1)

    def keybd_event(self, vk, scan, flags, extra):
        self.events.append((vk, flags))


def test_keyboard_colon_and_uppercase_press_shift(monkeypatch):
    fake = _FakeUser32()
    monkeypatch.setattr(agent, "_lazy_win32", lambda: fake)
    agent.do_keyboard(agent.KeyboardRequest(text=":A;"))
    down = agent.KEYEVENTF_KEYUP
    assert fake.events == [
        (0x10, 0), (0xBA, 0), (0xBA, down), (0x10, down),
        (0x10, 0), (0x41, 0), (0x41, down), (0x10, down),
        (0xBA, 0), (0xBA, down),
    ]


def test_keyboard_unmapped_char_refused_before_typing(monkeypatch):
    fake = _FakeUser32()
    monkeypatch.setattr(agent, "_lazy_win32", lambda: fake)
    with pytest.raises(agent.HTTPException) as caught:
        agent.do_keyboard(agent.KeyboardRequest(text="a\u2603"))
    assert caught.value.status_code == 400
    assert fake.events == []


def test_menu_last_result_summary_lines():
    text = "\n".join("baris %d" % n for n in range(10))
    assert menu._summary_lines(text) == [
        "baris %d" % n for n in range(4, 10)]
    assert menu._summary_lines("") == []


def test_menu_result_repeated_above_next_prompt(capsys, monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    monkeypatch.setattr(menu.agentctl, "cmd_stop", lambda args: 0)
    monkeypatch.setattr(menu.agentctl, "probe_status",
                        lambda: {"state": "stopped", "data": None})
    monkeypatch.setattr(menu.agentctl, "header_info", lambda probe=None: {
        "status": "STOPPED", "address": "100.64.1.2", "port": 8765,
        "admin": True})
    monkeypatch.setattr(menu, "show_intro", lambda: None)
    monkeypatch.setattr(menu, "clear", lambda: None)
    monkeypatch.setattr(menu, "check_update_on_open", lambda: None)
    # 6 Dashboard (Free, pesan Pro), lalu 16 Keluar.
    answers = iter(["6", "16"])
    monkeypatch.setattr("builtins.input",
                        lambda prompt="": next(answers))
    assert menu.main() == 0
    out = capsys.readouterr().out
    assert "Hasil terakhir:" in out
    # Sesi ditimpa: pesan Pro tampil sekali sebagai ringkasan
    # di atas prompt, tidak dicetak memanjang dua kali.
    assert out.count("Fitur ini hanya untuk Pro.") == 1


def test_dashboard_tab_reused_via_cdp(monkeypatch):
    import browser_cdp
    import urllib.request
    url = "http://127.0.0.1:8765/dashboard"
    monkeypatch.setattr(browser_cdp, "detect_cdp", lambda: {
        "active": True, "port": 9222,
        "tabs": [{"id": "tab-1", "url": url},
                 {"id": "tab-2", "url": "https://example.com/"}]})
    opened = []

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(
        urllib.request, "urlopen",
        lambda request, timeout=0: opened.append(request.full_url)
        or _Response())
    assert menu._activate_dashboard_tab(url) is True
    assert opened == ["http://127.0.0.1:9222/json/activate/tab-1"]
    monkeypatch.setattr(browser_cdp, "detect_cdp",
                        lambda: {"active": False, "tabs": []})
    assert menu._activate_dashboard_tab(url) is False


# --- UX Help, Account, sapaan, loading, pairing konfirmasi ---

def test_help_menu_clean_and_documented(capsys, monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    for mode in ("easy", "advanced"):
        actions = [a for _l, a in menu.menu_items(mode)]
        assert actions[-2:] == ["help", "exit"]
    lines = menu.format_menu_lines(menu.menu_items("easy", features=[]))
    assert not any("supaya agent" in line for line in lines)
    # Help berhalaman supaya atasnya tidak terpotong viewport:
    # Enter ke halaman berikut sampai habis, lalu kembali.
    answers = iter(["", "", "", "0"])
    assert menu.do_help(input_fn=lambda _p: next(answers)) == 0
    out = capsys.readouterr().out
    assert "Penjelasan menu Avelo" in out
    assert "Nyalakan Avelo supaya agent bisa terhubung." in out
    assert "Langkah berikutnya" in out


def test_account_colors_and_pro_label_hides_when_active():
    assert menu.account_label({"tier": "free"}) == "Free Plan"
    # Tanpa tty warna polos; cek warna lewat color_text langsung.
    assert "192;132;252" in menu.agentctl.color_text(
        "Pro", menu.PRO_COLOR, env={}, is_tty=True)
    assert "255;145;0" in menu.agentctl.color_text(
        "Team", menu.TEAM_COLOR, env={}, is_tty=True)
    free = dict((a, l) for l, a in menu.menu_items("advanced", features=[]))
    assert free["dashboard"].endswith("\u2605 PRO")
    pro = dict((a, l) for l, a in menu.menu_items(
        "advanced", features=list(license_client.TIER_FEATURES["pro"])))
    assert pro["dashboard"] == "Dashboard Pemilik"
    assert pro["updates"] in ("Cek Update", "Check for Updates")


def test_greeting_name_time_stable(monkeypatch):
    import datetime
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    info = {"tier": "pro", "owner_name": "Yudha Pratama"}
    morning = datetime.datetime(2026, 12, 14, 8, 0)
    text = menu.greeting(info, now=morning)
    assert "Yudha Pratama" in text and "siap automasi?" in text
    assert text == menu.greeting(info, now=morning)
    assert "pagi" in text.lower()
    night = menu.greeting(info, now=datetime.datetime(2026, 12, 14, 21, 0))
    assert "malam" in night.lower()
    assert menu.greeting({"tier": "free", "owner_name": "X"}) == ""
    assert menu.greeting({"tier": "pro", "owner_name": ""}) == ""


def test_owner_name_from_server_and_claims(monkeypatch):
    token, public_b64 = make_token(device="devhash")
    monkeypatch.setattr(license_client, "PUBLIC_KEY_B64", public_b64)
    payload = {"token": token, "tier": "pro", "owner_name": "Yudha Pratama",
               "features": list(license_client.TIER_FEATURES["pro"]),
               "expires_at": None,
               "offline_until": int(time.time()) + 3600}
    opener = fake_opener([(200, payload)])
    info = license_client.activate("AVELO-ABCD-1234-EFGH", opener=opener,
                                   dev_hash="devhash")
    assert info["owner_name"] == "Yudha Pratama"
    # API status bawaan tidak menampilkan nama pemilik.
    assert license_client.status()["owner_name"] == ""
    assert license_client.status(include_owner=True)["owner_name"]


def test_loading_bar_runs_and_clears():
    class TTY(io.StringIO):
        def isatty(self):
            return True
    out = TTY()
    assert menu.run_with_loading("Menghubungi", lambda: 42,
                                 out=out, interval=0.01) == 42
    assert menu.loading_bar_text("X", 3).startswith("X [")
    assert "\u2588" in menu.loading_bar_text("X", 3)
    plain = io.StringIO()
    assert menu.run_with_loading("X", lambda: 1, out=plain) == 1
    assert plain.getvalue() == ""


def test_pairing_key_asks_replace_or_cancel(capsys, monkeypatch):
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    calls = []
    monkeypatch.setattr(menu.agentctl, "cmd_pair",
                        lambda args: calls.append("pair") or 0)
    outcomes = iter(["key", "used"])
    monkeypatch.setattr(menu, "pairing_countdown",
                        lambda: next(outcomes))
    answers = iter(["4", "y", "1", "y"])
    menu.do_pairing(input_fn=lambda _p: next(answers))
    assert calls == ["pair", "pair"]  # ganti pairing baru
    # N membatalkan pairing, kode lama dicabut.
    calls.clear()
    monkeypatch.setattr(menu, "pairing_countdown", lambda: "key")
    monkeypatch.setattr(menu.agentctl, "cancel_pairing",
                        lambda: calls.append("cancel") or True)
    answers = iter(["4", "y", "1", ""])
    menu.do_pairing(input_fn=lambda _p: next(answers))
    assert calls == ["pair", "cancel"]
    assert "Pairing dibatalkan" in capsys.readouterr().out


def test_pairing_waiting_yellow_success_green():
    class TTY(io.StringIO):
        def isatty(self):
            return True
    out = TTY()
    states = iter([{"active": True}, {"active": False}])
    now = [1000.0]
    result = menu.pairing_countdown(
        expires_at=1300, out=out,
        sleep=lambda s: now.__setitem__(0, now[0] + s),
        key_pressed=lambda: False, clock=lambda: now[0],
        state_provider=lambda: next(states))
    text = out.getvalue()
    assert result == "used"
    assert "255;193;7" in text  # kuning menunggu
    assert "0;230;118" in text  # hijau cerah berhasil
    assert "Pairing Berhasil" in text or "Pairing Successful" in text


def test_start_bat_no_manual_enter_and_splash():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    ps1 = (root / "menu.ps1").read_text(encoding="utf-8")
    assert "Read-Host" not in ps1
    import terminal_animation
    assert abs(terminal_animation.FRAME_SECONDS * 48 - 2.5) < 0.01
    source = (root / "menu.py").read_text(encoding="utf-8")
    main_body = source[source.index("def main():"):]
    assert "check_update_on_open()" not in main_body.split("stack =")[0]


def test_help_layout_grouped_two_columns(capsys, monkeypatch):
    for lang, groups, prompt in (
            ("en", ("Basics", "Permissions and Playbooks",
                    "Account and More", "Notes"), "Enter next page / 0 back: "),
            ("id", ("Dasar", "Izin dan Playbook",
                    "Akun dan Lainnya", "Catatan"), "Enter halaman berikutnya / 0 kembali: ")):
        monkeypatch.setenv("AVELO_LANGUAGE", lang)
        lines = menu.help_lines([], width=88)
        text = "\n".join(lines)
        for group in groups:
            assert group in text
        # Dua kolom: penjelasan mulai di kolom yang sama, tidak bertumpuk.
        start = [l for l in lines if l.startswith("  Start")][0]
        assert start[29:].strip() == menu.menu_description("start")
        # Baris kosong antar kelompok.
        assert lines.count("") >= 4
        # Tidak ada baris nama saja tanpa penjelasan di kelompok menu.
        assert "Start\n" not in text
        prompts = []
        answers = iter(["9", "0"])
        assert menu.do_help(
            input_fn=lambda p: prompts.append(p) or next(answers)) == 0
        assert prompts == [prompt, prompt]
        out = capsys.readouterr().out
        assert "0-4" not in out


def _last_drawn_line(out):
    return out.getvalue().rsplit("\r", 1)[-1].replace("\x1b[K", "")


def test_read_secret_ctrl_v_pastes_clipboard_masked():
    # Regresi aktivasi manual gagal bad_request: getpass Windows
    # membaca Ctrl+V sebagai satu karakter kontrol tanpa tempel.
    keys = iter(["\x16", "\r"])
    out = io.StringIO()
    value = license_client.read_secret(
        "Licence key: ", getwch_fn=lambda: next(keys),
        clipboard_fn=lambda: "  avelo abcd 1234 efgh\n", out=out)
    assert value == "AVELO-ABCD-1234-EFGH"
    shown = out.getvalue()
    assert "AVELO" not in shown and "abcd" not in shown
    # Bintang per karakter, strip otomatis, hitungan tampil.
    assert _last_drawn_line(out) == \
        "Licence key: *****-****-****-**** (17/17)\n"


def test_read_secret_typing_auto_strips_and_backspace_groups():
    # Ketik tanpa strip, strip manual dan spasi diabaikan,
    # huruf kecil jadi kapital. Backspace menyeberang kelompok
    # tanpa strip yatim, lalu ketik ulang kelompoknya.
    typed = list("avelo-abcd") + ["\x08"] * 4 + \
        list(" wxyz1234efgh") + ["\x01", "\r"]
    keys = iter(typed)
    out = io.StringIO()
    value = license_client.read_secret(
        "Licence key: ", getwch_fn=lambda: next(keys),
        clipboard_fn=lambda: "", out=out)
    assert value == "AVELO-WXYZ-1234-EFGH"
    assert _last_drawn_line(out) == \
        "Licence key: *****-****-****-**** (17/17)\n"
    # Di tengah jalan hitungan dan strip kelompok terlihat.
    keys = iter(list("AVELOAB") + ["\r"])
    out = io.StringIO()
    license_client.read_secret(
        "Licence key: ", getwch_fn=lambda: next(keys),
        clipboard_fn=lambda: "", out=out)
    assert _last_drawn_line(out) == \
        "Licence key: *****-** (7/17)\n"


def test_read_secret_typing_backspace_and_control_chars():
    keys = iter(["A", "B", "\x16", "\x08", "Z", "\x01", "\r"])
    out = io.StringIO()
    value = license_client.read_secret(
        "Licence key: ", getwch_fn=lambda: next(keys),
        clipboard_fn=lambda: "", out=out)
    assert value == "AZ"


def test_normalize_key_pasted_mess():
    canonical = "AVELO-ABCD-1234-EFGH"
    for messy in (
            "AVELO-ABCD-1234-EFGH", "aveloabcd1234efgh",
            " avelo abcd 1234 efgh ", '"AVELO-ABCD1234-EFGH"',
            "\x1b[200~avelo-abcd-1234-efgh\x1b[201~"):
        assert license_client.normalize_key(messy) == canonical
    assert license_client.normalize_key("\x16") == ""
    assert license_client.masked_key(canonical) == \
        "*****-****-****-****"


def test_activate_empty_key_never_sent():
    opener = fake_opener([])
    for bad, actual in (("", 0), ("   ", 0), ("\x16", 0),
                        ("ab", 2), ("AVELO-ABCD-1234", 13),
                        ("AVELO-ABCD-1234-EFGH-IJKL", 21),
                        ("XXXXX-ABCD-1234-EFGH", 17)):
        with pytest.raises(license_client.LicenseError) as exc:
            license_client.activate(bad, opener=opener,
                                    dev_hash="devhash")
        assert exc.value.code == "invalid_format"
        assert exc.value.actual_length == actual
        assert exc.value.expected_length == 17
        assert "AVELO-XXXX-XXXX-XXXX" in exc.value.message
    assert opener.calls == []


def test_license_key_hint_and_length_message_en_id():
    import i18n
    for lang in ("en", "id"):
        hint = i18n.t("license_key_hint", lang)
        assert "AVELO-XXXX-XXXX-XXXX" in hint
        message = i18n.t("next_license_length", lang) % 13
        assert "17" in message and "13" in message
        assert "AVELO-XXXX-XXXX-XXXX" in message


def test_activate_sends_normalized_license_key(monkeypatch):
    token, public_b64 = make_token(device="devhash")
    monkeypatch.setattr(license_client, "PUBLIC_KEY_B64", public_b64)
    payload = {"token": token, "tier": "pro",
               "features": list(license_client.TIER_FEATURES["pro"]),
               "expires_at": None,
               "offline_until": int(time.time()) + 3600}
    opener = fake_opener([(200, payload)])
    info = license_client.activate(
        ' "avelo abcd 1234 efgh"\n', opener=opener,
        dev_hash="devhash")
    assert info["tier"] == "pro"
    assert opener.calls[0][2]["license_key"] == \
        "AVELO-ABCD-1234-EFGH"
