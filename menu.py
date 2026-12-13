"""Menu CLI Agent Remote Controller by yudhadevsec."""
from __future__ import annotations

import os
from types import SimpleNamespace

import agentctl

TITLE = "Agent Remote Controller by yudhadevsec"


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
    print()
    print("1. Start")
    print("2. Status")
    print("3. Stop")
    print("4. Pairing")
    print("5. Logs")
    print("6. Rotate Token")
    print("7. Keluar")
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


def do_rotate():
    answer = input("Ganti token? Token lama dan pairing lama hangus. Ketik ya: ")
    if answer.strip().lower() != "ya":
        print("Batal.")
        return
    agentctl.cmd_rotate(SimpleNamespace(yes=True))


def main():
    agentctl.init_config()
    while True:
        clear()
        show_header()
        try:
            choice = input("Pilih 1-7: ").strip()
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
            agentctl.cmd_pair(SimpleNamespace(minutes=5))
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
        else:
            print("Pilihan tidak valid.")
        print()
        try:
            input("Enter untuk lanjut")
        except (EOFError, KeyboardInterrupt):
            return agentctl.cmd_stop(SimpleNamespace(timeout=10))


if __name__ == "__main__":
    raise SystemExit(main())
