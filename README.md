# Agent Remote Controller by yudhadevsec

Remote laptop Windows lewat Tailscale.
Versi CLI. Tanpa installer. Tanpa GUI.

Agent ini tidak terikat Muse.
Agent lain, script, atau aplikasi apa pun bisa memakainya lewat HTTP API.
Syaratnya: masuk tailnet yang sama dan punya token yang sah.

## Fitur

- Status dan inventory laptop
- Screenshot
- Mouse dan keyboard
- PowerShell sebagai administrator
- Buka aplikasi
- Lihat, unduh, dan unggah file di folder yang diizinkan
- Lihat dan hentikan proses
- Lihat dan kontrol service Windows
- Cek jaringan

## Cara pakai

1. Pastikan Tailscale aktif di tailnet yang sama.
2. Unzip paket rilis ke folder mana pun.
3. Double-click `Start.bat`, klik Yes pada UAC.
4. Pilih `1. Start`. Pastikan status `RUNNING` dan `Admin: ya`.
5. Pilih `4. Pairing`. Beri kode pairing ke agent yang akan terhubung.

Window menu harus tetap terbuka.
Keluar dari menu akan menghentikan agent.

## Menu

1. Start
2. Status
3. Stop
4. Pairing
5. Logs
6. Rotate Token
7. Keluar

## Dokumen

- [API.md](API.md) untuk agent dan script lain.
- [SECURITY.md](SECURITY.md) untuk aturan token dan akses.
- [BUILD-RUNTIME.md](BUILD-RUNTIME.md) untuk paket rilis.

## Status uji

Sudah terverifikasi di laptop Yudha, Ihsan, dan Pasha.
Laptop Intan dan Pedro belum dipasang.

## Baru di v1.7.0

- Live view WebSocket `/live`, 1 sampai 15 fps, frame hanya dikirim saat layar berubah.
- Batch action satu request: mouse, keyboard, text, keys, wait, klik elemen UI.
- Accessibility tree Windows UI Automation, fallback Win32 bila UIA tidak tersedia.
- Tunggu UI otomatis di sisi agent: window, elemen, atau layar stabil.
- Client helper `connor_client.py` untuk script dan agent lain.

Live view dan semua aksi kontrol butuh token valid dan session aktif.
Detail ada di [API.md](API.md).
