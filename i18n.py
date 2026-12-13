"""Bahasa antarmuka Avelo: English dan Indonesia.

Pilihan tersimpan lokal di language.txt. Urutan: AVELO_LANGUAGE,
file tersimpan, bahasa sistem, lalu Indonesia.
"""
from __future__ import annotations

import locale
import os
from pathlib import Path

LANGUAGE_FILE = Path(__file__).resolve().parent / "language.txt"
LANGUAGES = ("en", "id")

STRINGS = {
    "id": {
        "address": "Alamat", "admin": "Admin", "yes": "Ya", "no": "Tidak",
        "permission_type": "Jenis Izin", "mode": "Mode",
        "pending": "Permintaan izin menunggu",
        "exit_note": "Keluar menghentikan Avelo.",
        "choose": "Pilih 1-%d: ", "invalid": "Pilihan tidak valid.",
        "cancelled": "Batal.", "exit": "Keluar", "settings": "Pengaturan Izin",
        "approvals": "Permintaan Izin", "language": "Bahasa",
        "port_other": "Port %d dipakai program lain.",
        "stop_old_q": "Hentikan program lama dulu? Ketik ya: ",
        "yes_word": "ya",
        "pairing_who": "Siapa boleh apa?", "cancel": "Batal",
        "choose_0_4": "Pilih 0-4 [1]: ",
        "rotate_q": "Ganti token? Pairing lama hangus. Ketik ya: ",
        "revoke_one": "Cabut satu izin tetap",
        "revoke_all": "Cabut semua izin tetap",
        "clear_session": "Hapus izin sementara sesi ini",
        "back": "Kembali", "choose_0_6": "Pilih 0-6: ",
        "no_permanent": "Tidak ada izin tetap.",
        "revoke_number": "Nomor izin yang dicabut: ",
        "invalid_number": "Nomor tidak valid.",
        "revoke_all_q": "Cabut semua izin tetap? Ketik ya: ",
        "no_pending": "Tidak ada permintaan izin menunggu.",
        "request_title": "Ada permintaan izin.", "task": "Tugas",
        "requested": "Yang diminta", "for": "Untuk",
        "requested_by": "Diminta oleh", "time_left": "Sisa waktu",
        "seconds": "detik",
        "allow_once": "Izinkan sekali ini saja",
        "allow_session": "Selalu izinkan selama Avelo jalan",
        "allow_forever": "Selalu izinkan, juga setelah Avelo dimulai lagi",
        "deny": "Tolak", "skip": "Lewati dulu",
        "strict_note": "Pilihan 2 dan 3 tidak bisa dipakai saat Strict.",
        "choose_0_4_plain": "Pilih 0-4: ", "skipped": "Dilewati.",
        "pin_q": "PIN bila dipasang, kosongkan bila tidak ada: ",
        "now_mode": "Sekarang %s Mode.",
        "exit_done": "Keluar.",
        "exit_warn": "Keluar. Avelo mungkin belum berhenti penuh, cek di atas.",
        "pairing_expired": "Kode pairing kedaluwarsa.",
        "pairing_used": "Kode pairing sudah dipakai.",
        "timer_stopped": "Timer berhenti, kode tetap berlaku.",
        "time_remaining": "Sisa waktu: %d:%02d",
        "language_saved": "Bahasa: %s",
    },
    "en": {
        "address": "Address", "admin": "Admin", "yes": "Yes", "no": "No",
        "permission_type": "Permission Type", "mode": "Mode",
        "pending": "Pending permission requests",
        "exit_note": "Exit stops Avelo.",
        "choose": "Choose 1-%d: ", "invalid": "Invalid choice.",
        "cancelled": "Cancelled.", "exit": "Exit",
        "settings": "Permission Settings",
        "approvals": "Permission Requests", "language": "Language",
        "port_other": "Port %d is used by another program.",
        "stop_old_q": "Stop the old program first? Type yes: ",
        "yes_word": "yes",
        "pairing_who": "Who may do what?", "cancel": "Cancel",
        "choose_0_4": "Choose 0-4 [1]: ",
        "rotate_q": "Replace the token? Old pairings stop working. Type yes: ",
        "revoke_one": "Revoke one permanent permission",
        "revoke_all": "Revoke all permanent permissions",
        "clear_session": "Clear temporary permissions for this session",
        "back": "Back", "choose_0_6": "Choose 0-6: ",
        "no_permanent": "No permanent permissions.",
        "revoke_number": "Permission number to revoke: ",
        "invalid_number": "Invalid number.",
        "revoke_all_q": "Revoke all permanent permissions? Type yes: ",
        "no_pending": "No pending permission requests.",
        "request_title": "A permission request arrived.", "task": "Task",
        "requested": "Requested", "for": "For",
        "requested_by": "Requested by", "time_left": "Time left",
        "seconds": "seconds",
        "allow_once": "Allow this once",
        "allow_session": "Always allow while Avelo runs",
        "allow_forever": "Always allow, also after Avelo restarts",
        "deny": "Deny", "skip": "Skip for now",
        "strict_note": "Options 2 and 3 are unavailable in Strict.",
        "choose_0_4_plain": "Choose 0-4: ", "skipped": "Skipped.",
        "pin_q": "PIN if set, leave empty if none: ",
        "now_mode": "Now in %s Mode.",
        "exit_done": "Exit.",
        "exit_warn": "Exit. Avelo may not have stopped fully, check above.",
        "pairing_expired": "Pairing code expired.",
        "pairing_used": "Pairing code already used.",
        "timer_stopped": "Timer stopped, code stays valid.",
        "time_remaining": "Time left: %d:%02d",
        "language_saved": "Language: %s",
    },
}


def _system_language():
    for value in (os.environ.get("LANG", ""), os.environ.get("LC_ALL", ""),
                  locale.getdefaultlocale()[0] or ""):
        value = value.lower()
        if value.startswith("en"):
            return "en"
        if value.startswith(("id", "in")):
            return "id"
    return None


def language():
    env = os.environ.get("AVELO_LANGUAGE", "").strip().lower()
    if env in LANGUAGES:
        return env
    try:
        saved = LANGUAGE_FILE.read_text(encoding="utf-8").strip().lower()
    except OSError:
        saved = ""
    if saved in LANGUAGES:
        return saved
    return _system_language() or "id"


def set_language(code):
    code = "en" if str(code).strip().lower() == "en" else "id"
    os.environ["AVELO_LANGUAGE"] = code
    try:
        LANGUAGE_FILE.write_text(code + "\n", encoding="utf-8")
    except OSError:
        pass
    return code


def t(key, lang=None):
    lang = lang or language()
    return STRINGS.get(lang, STRINGS["id"]).get(key, STRINGS["id"][key])


def language_name(code=None):
    return "English" if (code or language()) == "en" else "Indonesia"
