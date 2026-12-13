![Avelo](assets/avelo-banner.png)

# Avelo

Remote control laptop Windows tim lewat Tailscale.
Screenshot, mouse, keyboard, shell, file, dan task queue dalam satu agent.
Tanpa installer. Tanpa GUI.

Versi 1.9.0. Sebelumnya bernama Agent Remote Controller.

## Fitur

- Status, inventory, proses, service, dan cek jaringan
- Screenshot layar penuh dan wilayah
- Mouse, keyboard, scroll, drag bertahap `drag_path`
- Batch action satu request, dengan metrik per aksi
- Live view WebSocket dan accessibility tree Windows UI Automation
- PowerShell sebagai administrator, tanpa jendela console berulang
- File di folder yang diizinkan: lihat, unduh, unggah
- Task queue: policy hijau kuning merah, approval, verifier, laporan
- Item tugas bisa dilanjutkan setelah sesi putus
- MCP adapter `avelo_mcp.py` untuk client MCP

Klik teks OCR belum ada di v1.9. Endpoint-nya menjawab 501.
Fitur itu turun ke v1.9.1.

## Cara mulai

1. Pastikan Tailscale aktif di tailnet yang sama.
2. Unzip paket rilis ke folder mana pun.
3. Double-click `Start.bat`, klik Yes pada UAC.
4. Pilih `1. Start`. Pastikan status `RUNNING` dan `Admin: ya`.
5. Pilih `4. Pairing`. Beri kode pairing ke agent yang akan terhubung.

Menu harus tetap terbuka.
Keluar dari menu menghentikan agent dan watchdog,
lalu memverifikasi tidak ada proses helper tersisa.

## Menu

1. Start
2. Status
3. Stop
4. Pairing
5. Logs
6. Rotate Token
7. Keluar

## Keamanan

- Bind hanya ke Tailscale atau localhost. Jangan expose ke internet.
- Semua endpoint butuh token. Aksi kontrol butuh session claim.
- Satu laptop, satu session aktif.
- Token client bisa dibatasi scope `read`, `file`, `shell`, `gui`, `admin`.
- Pairing sekali pakai, berlaku 5 menit.
- Pemilik bisa stop agent kapan saja dari menu.
- Token tidak pernah dicetak dan tidak ditulis ke log.

Detail: [SECURITY.md](SECURITY.md).

## Dokumen

- [API.md](API.md): endpoint dan contoh request.
- [CHANGELOG.md](CHANGELOG.md): perubahan tiap versi.
- [SECURITY.md](SECURITY.md): aturan token dan akses.
- [BUILD-RUNTIME.md](BUILD-RUNTIME.md): paket rilis.

## Status uji

Terverifikasi di laptop Yudha, Ihsan, dan Pasha pada versi sebelumnya.
v1.9.0 lulus tes otomatis di Linux.
Uji drag dan benchmark ulang di Windows asli masih menunggu.
