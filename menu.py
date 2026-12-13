"""Menu CLI Avelo."""
from __future__ import annotations

import os
from types import SimpleNamespace

import agentctl

TITLE = "Avelo"


def clear():
    if os.name == "nt":
        os.system("cls")


def show_header():
    info = agentctl.header_info()
    print(TITLE)
    print()
    print("Status:", info["status"])
    if (info.get("probe") or {}).get("state") == "other":
        print("Port %d dipakai agent lama atau proses lain." % info["port"])
    print("Alamat: %s:%s" % (info["address"], info["port"]))
    print("Admin:", "ya" if info["admin"] else "tidak")
    print("Mode izin:", info.get("mode") or "balanced")
    pending = info.get("pending_approvals")
    if pending:
        print("Approval menunggu:", pending, "pilih 9. Approval")
    print()
    print("1. Start")
    print("2. Status")
    print("3. Stop")
    print("4. Pairing")
    print("5. Logs")
    print("6. Rotate Token")
    print("7. Keluar")
    print("8. Settings")
    print("9. Approval")
    print()
    print("Keluar menu menghentikan agent dan watchdog.")
    return info


def do_start():
    probe = agentctl.probe_status()
    stop_old = False
    if probe["state"] == "other":
        print("Port %d dipakai agent lama atau proses lain."
              % agentctl.configured_port())
        answer = input("Hentikan agent lama dulu? Ketik ya: ").strip().lower()
        if answer != "ya":
            print("Batal.")
            return
        stop_old = True
    agentctl.cmd_start(SimpleNamespace(timeout=20, stop_old=stop_old))


def do_pairing():
    print("Role token client:")
    print("1. operator: GUI dan shell sesuai scope")
    print("2. viewer: status dan screenshot saja")
    print("3. auditor: status, log, dan laporan saja")
    print("4. owner: penuh, atur izin dan token")
    choice = input("Pilih role 1-4 [1]: ").strip() or "1"
    roles = {"1": "operator", "2": "viewer", "3": "auditor", "4": "owner"}
    role = roles.get(choice)
    if not role:
        print("Pilihan tidak valid.")
        return
    agentctl.cmd_pair(SimpleNamespace(minutes=5, scopes="", role=role))


def do_rotate():
    answer = input("Ganti token? Token lama dan pairing lama hangus. Ketik ya: ")
    if answer.strip().lower() != "ya":
        print("Batal.")
        return
    agentctl.cmd_rotate(SimpleNamespace(yes=True))


def do_settings():
    while True:
        clear()
        print("Settings Avelo")
        print()
        data = agentctl.print_settings()
        print()
        print("1. Mode strict")
        print("2. Mode balanced")
        print("3. Mode free")
        print("4. Cabut satu always allow forever")
        print("5. Cabut semua always allow forever")
        print("6. Bersihkan always allow session")
        print("0. Kembali")
        choice = input("Pilih 0-6: ").strip()
        print()
        if choice == "0":
            return
        if choice in {"1", "2", "3"}:
            agentctl.set_permission_mode(
                {"1": "strict", "2": "balanced", "3": "free"}[choice])
        elif choice == "4":
            grants = data.get("always_allow_forever") or []
            if not grants:
                print("Tidak ada izin forever.")
            else:
                raw = input("Nomor izin yang dicabut: ").strip()
                try:
                    item = grants[int(raw) - 1]
                except (ValueError, IndexError):
                    print("Nomor tidak valid.")
                else:
                    agentctl.revoke_forever(item.get("role"),
                                            item.get("action_type"))
        elif choice == "5":
            answer = input("Cabut semua izin forever? Ketik ya: ")
            if answer.strip().lower() == "ya":
                agentctl.revoke_forever(all_grants=True)
            else:
                print("Batal.")
        elif choice == "6":
            agentctl.clear_session_grants()
        else:
            print("Pilihan tidak valid.")
        print()
        input("Enter untuk lanjut")


def do_approvals():
    approvals = agentctl.pending_approvals()
    if not approvals:
        print("Tidak ada approval menunggu.")
        return
    mode = agentctl.settings_data().get("mode")
    for item in approvals:
        print("Approval:", item.get("id"))
        print("Tugas:", item.get("task_goal") or item.get("task_id") or "-")
        print("Aksi:", str(item.get("action") or "")[:300])
        print("Jenis aksi:", item.get("action_type") or "-")
        print("Peminta:", item.get("requested_by"),
              "role:", item.get("role") or "operator")
        print("Mode:", item.get("mode") or mode,
              "sisa waktu:", int(item.get("remaining_seconds") or 0), "detik")
        print()
        print("1. Allow once")
        print("2. Always allow")
        print("3. Always allow forever")
        print("4. Deny")
        print("0. Lewati")
        if mode == "strict":
            print("Mode strict: always allow tidak tersedia, "
                  "pilihan 2 dan 3 ditolak agent.")
        choice = input("Pilih 0-4: ").strip()
        decisions = {"1": "allow_once", "2": "always_allow",
                     "3": "always_allow_forever", "4": "deny"}
        decision = decisions.get(choice)
        if not decision:
            print("Dilewati.")
            print()
            continue
        pin = input("PIN approval bila dipasang, kosong bila tidak: ").strip()
        agentctl.decide_approval(item.get("id"), decision, pin)
        print()


def main():
    agentctl.init_config()
    while True:
        clear()
        show_header()
        try:
            choice = input("Pilih 1-9: ").strip()
        except (EOFError, KeyboardInterrupt):
            choice = "7"
        print()
        if choice == "1":
            do_start()
        elif choice == "2":
            agentctl.cmd_status(SimpleNamespace())
        elif choice == "3":
            agentctl.cmd_stop(SimpleNamespace(timeout=10))
        elif choice == "4":
            do_pairing()
        elif choice == "5":
            agentctl.cmd_logs(SimpleNamespace(lines=50, audit=False))
        elif choice == "6":
            do_rotate()
        elif choice == "7":
            result = agentctl.cmd_stop(SimpleNamespace(timeout=10))
            if result == 0:
                print("Keluar. Folder agent sudah tidak dikunci proses helper.")
            else:
                print("Keluar, tapi folder agent mungkin masih dikunci proses di atas.")
            return result
        elif choice == "8":
            do_settings()
        elif choice == "9":
            do_approvals()
        else:
            print("Pilihan tidak valid.")
        print()
        try:
            input("Enter untuk lanjut")
        except (EOFError, KeyboardInterrupt):
            return agentctl.cmd_stop(SimpleNamespace(timeout=10))


if __name__ == "__main__":
    raise SystemExit(main())
