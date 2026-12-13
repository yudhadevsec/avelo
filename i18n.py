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
        "updates": "Cek Update", "playbooks": "Playbook",
        "dashboard": "Dashboard Pemilik",
        "update_available": "Update Avelo %s tersedia.",
        "update_current_version": "Versi terpasang: %s",
        "update_latest_version": "Versi terbaru: %s",
        "update_whats_new": "Yang baru:",
        "update_behind": "Versi kamu tertinggal %s.",
        "update_download": "Download dan pasang",
        "update_later": "Nanti",
        "update_skip": "Lewati versi ini",
        "update_checking": "Mengecek update...",
        "update_none": "Avelo sudah versi terbaru.",
        "update_install_q": "Pasang update ke folder baru? Folder lama tetap ada untuk rollback. [y/N]: ",
        "update_installed": "Update terpasang di %s",
        "update_next": "Stop Avelo lama, lalu buka Start.bat di folder baru.",
        "update_failed": "Update gagal: %s",
        "dashboard_open": "Dashboard pemilik: %s",
        "dashboard_note": "Hanya dari laptop ini. Keputusan izin butuh token pemilik.",
        "dashboard_stopped": "Start Avelo dulu, lalu buka Dashboard Pemilik.",
        "playbook_list": "Playbook aplikasi inti",
        "playbook_candidates": "Kandidat playbook menunggu persetujuan",
        "playbook_none": "Tidak ada kandidat menunggu.",
        "playbook_approve_q": "Nomor kandidat yang disetujui, 0 untuk kembali: ",
        "playbook_approved": "Kandidat disetujui dan jadi playbook permanen.",
        "playbook_rejected": "Kandidat ditolak.",
        "done": "Selesai", "main_menu": "Menu Utama",
        "back_to": "Kembali ke %s",
        "confirm_yn": "Lanjut? [y/N]: ",
        "update_switch": "Pilih versi lain (lama atau baru)",
        "update_switch_title": "Tukar Versi Avelo",
        "update_switch_note": "Pilih versi dari GitHub Releases. Versi terpasang tidak ditimpa.",
        "update_version_current": "terpasang",
        "update_version_latest": "terbaru",
        "update_version_newer": "lebih baru",
        "update_version_older": "lebih lama",
        "update_version_same": "Versi itu sudah terpasang.",
        "update_downgrade_warn": "Peringatan: ini downgrade ke versi lebih lama. Fitur dan perbaikan versi sekarang bisa hilang. Folder versi sekarang tetap ada untuk rollback.",
        "update_download_q": "Download Avelo %s? [y/N]: ",
        "update_install_switch_q": "Pasang Avelo %s ke folder baru? Folder sekarang tetap ada untuk rollback. [y/N]: ",
        "update_no_versions": "Tidak ada versi release yang bisa dipilih.",
        "update_choose_version": "Pilih nomor versi, 0 untuk kembali: ",
        "update_published": "Release",
        "playbook_detail": "Lihat detail playbook",
        "playbook_candidates_menu": "Kandidat menunggu persetujuan",
        "playbook_choose": "Pilih nomor playbook, 0 untuk kembali: ",
        "playbook_app": "Aplikasi", "playbook_version": "Versi",
        "playbook_state": "Status", "playbook_cached": "tersimpan lokal",
        "playbook_on_demand": "diunduh saat dibutuhkan",
        "guide_title": "Guide",
        "playbook_custom": "Custom playbook saya",
        "playbook_import": "Impor custom playbook",
        "playbook_validate": "Validasi file playbook",
        "playbook_path_q": "Path file .yaml, .yml, atau .json: ",
        "playbook_valid": "Playbook valid",
        "playbook_invalid": "Playbook tidak valid",
        "playbook_imported": "Custom playbook diimpor",
        "playbook_custom_none": "Belum ada custom playbook.",
        "playbook_overwrite_q": "File sudah ada. Ganti? [y/N]: ",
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
        "updates": "Check for Updates", "playbooks": "Playbooks",
        "dashboard": "Owner Dashboard",
        "update_available": "Avelo update %s is available.",
        "update_current_version": "Current version: %s",
        "update_latest_version": "Latest version: %s",
        "update_whats_new": "What's new:",
        "update_behind": "Your version is %s behind.",
        "update_download": "Download and install",
        "update_later": "Later",
        "update_skip": "Skip this version",
        "update_checking": "Checking for updates...",
        "update_none": "Avelo is already up to date.",
        "update_install_q": "Install the update to a new folder? The old folder stays for rollback. [y/N]: ",
        "update_installed": "Update installed to %s",
        "update_next": "Stop the old Avelo, then open Start.bat in the new folder.",
        "update_failed": "Update failed: %s",
        "dashboard_open": "Owner dashboard: %s",
        "dashboard_note": "This laptop only. Permission decisions need the owner token.",
        "dashboard_stopped": "Start Avelo first, then open the Owner Dashboard.",
        "playbook_list": "Core application playbooks",
        "playbook_candidates": "Playbook candidates waiting for approval",
        "playbook_none": "No candidates waiting.",
        "playbook_approve_q": "Candidate number to approve, 0 to go back: ",
        "playbook_approved": "Candidate approved and saved as a permanent playbook.",
        "playbook_rejected": "Candidate rejected.",
        "done": "Done", "main_menu": "Main Menu",
        "back_to": "Back to %s",
        "confirm_yn": "Continue? [y/N]: ",
        "update_switch": "Choose another version (older or newer)",
        "update_switch_title": "Switch Avelo Version",
        "update_switch_note": "Choose a version from GitHub Releases. The installed version is not overwritten.",
        "update_version_current": "installed",
        "update_version_latest": "latest",
        "update_version_newer": "newer",
        "update_version_older": "older",
        "update_version_same": "That version is already installed.",
        "update_downgrade_warn": "Warning: this is a downgrade to an older version. Current features and fixes may be missing. The current folder stays for rollback.",
        "update_download_q": "Download Avelo %s? [y/N]: ",
        "update_install_switch_q": "Install Avelo %s to a new folder? The current folder stays for rollback. [y/N]: ",
        "update_no_versions": "No release version is available to choose.",
        "update_choose_version": "Choose a version number, 0 to go back: ",
        "update_published": "Released",
        "playbook_detail": "View playbook details",
        "playbook_candidates_menu": "Candidates waiting for approval",
        "playbook_choose": "Choose a playbook number, 0 to go back: ",
        "playbook_app": "Application", "playbook_version": "Version",
        "playbook_state": "State", "playbook_cached": "saved locally",
        "playbook_on_demand": "downloaded when needed",
        "guide_title": "Guide",
        "playbook_custom": "My custom playbooks",
        "playbook_import": "Import a custom playbook",
        "playbook_validate": "Validate a playbook file",
        "playbook_path_q": "Path to a .yaml, .yml, or .json file: ",
        "playbook_valid": "Playbook is valid",
        "playbook_invalid": "Playbook is not valid",
        "playbook_imported": "Custom playbook imported",
        "playbook_custom_none": "No custom playbooks yet.",
        "playbook_overwrite_q": "File already exists. Replace it? [y/N]: ",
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
