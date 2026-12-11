# Agent Remote Controller by yudhadevsec

Kendalikan laptop Windows milik sendiri atau tim lewat Tailscale.
Cukup buka menu CLI.
Agent berjalan sebagai administrator dan memberi full control.

## Fitur

- Lihat status dan inventory laptop
- Ambil screenshot
- Gerakkan mouse dan keyboard
- Jalankan PowerShell sebagai administrator
- Buka aplikasi
- Kelola file di folder yang diizinkan
- Lihat proses dan service Windows
- Cek jaringan

## Cara pakai

1. Pastikan Tailscale aktif di tailnet yang sama.
2. Unzip paket rilis ke folder mana pun.
3. Double-click `Start.bat`, lalu klik Yes pada UAC.
4. Pilih `1. Start`. Pastikan status `RUNNING` dan `Admin: ya`.
5. Pilih `4. Pairing`. Beri kode pairing ke agent yang akan terhubung.

Window menu harus tetap terbuka.
Keluar dari menu akan menghentikan agent.

## Untuk agent lain

Tools ini tidak terikat Muse.
Agent lain, script, atau aplikasi bisa memakainya lewat HTTP API.
Syaratnya masuk tailnet yang sama dan punya token yang sah.

Baca [API.md](agent-remote-controller-cli/API.md) untuk cara pakainya.

## Keamanan

- Tiap laptop punya token sendiri.
- Jangan commit atau kirim token.
- Agent bind ke IP Tailscale, atau localhost bila Tailscale tidak terdeteksi.
- Satu laptop hanya bisa dikendalikan satu agent dalam satu waktu.
- Keluar dari menu untuk menghentikan agent.

Baca [SECURITY.md](agent-remote-controller-cli/SECURITY.md) sebelum memakai full control.

## Struktur repo

```text
agent-remote-controller-cli/
  Start.bat
  agent.py
  agentctl.py
  menu.py
  menu.ps1
  watchdog.py
  tests/
  README.md
  API.md
  SECURITY.md
  BUILD-RUNTIME.md
```

Dokumen utama:

- [README CLI](agent-remote-controller-cli/README.md)
- [API](agent-remote-controller-cli/API.md)
- [Keamanan](agent-remote-controller-cli/SECURITY.md)
- [Build runtime](agent-remote-controller-cli/BUILD-RUNTIME.md)

## Status uji

Sudah terverifikasi di laptop Yudha, Ihsan, dan Pasha.
Laptop Intan dan Pedro belum dipasang.

CLI v1.6 adalah versi yang dipakai sekarang.
Versi lama v1.4 dan v1.5 hanya arsip bila masih ada di repo.
