![Avelo](assets/avelo-banner.png)

# Avelo

Remote control laptop Windows tim lewat Tailscale.
Screenshot, mouse, keyboard, shell, file, dan task queue dalam satu agent.
Tanpa installer. Tanpa GUI.

Versi 1.9.1. Sebelumnya bernama Agent Remote Controller.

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
- RBAC: role owner, operator, viewer, auditor
- Mode izin strict, balanced, free dari menu Settings
- Approval di menu CMD: Allow once, Always allow,
  Always allow forever, Deny

Klik teks OCR belum ada. Endpoint-nya menjawab 501.
Fitur itu menunggu mesin OCR offline yang bersih.

## Cara mulai

1. Pastikan Tailscale aktif di tailnet yang sama.
2. Unzip paket rilis ke folder mana pun.
3. Double-click `Start.bat`, klik Yes pada UAC.
4. Pilih `1. Start`. Pastikan status `RUNNING` dan `Admin: ya`.
5. Pilih `4. Pairing`, lalu pilih role token client.
   Beri kode pairing ke agent yang akan terhubung.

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
8. Settings
9. Approval

## Keamanan

- Bind hanya ke Tailscale atau localhost. Jangan expose ke internet.
- Semua endpoint butuh token. Aksi kontrol butuh session claim.
- Satu laptop, satu session aktif.
- Token client punya role dan scope `read`, `file`, `shell`, `gui`, `admin`.
- Viewer hanya status dan screenshot. Auditor hanya status, log, laporan.
- Operator mengendalikan GUI dan shell sesuai scope.
- Owner penuh, termasuk atur izin dan token.
- Mode balanced adalah bawaan: hijau bebas, kuning perlu approval,
  merah diblokir. Strict meminta approval untuk kuning dan merah.
  Free membebaskan aksi dalam scope, merah tetap diblokir.
- Approval diputuskan pemilik di menu `9. Approval`.
  Always allow berlaku selama agent jalan.
  Always allow forever tersimpan lokal sampai dicabut di `8. Settings`.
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
v1.9.0 terverifikasi di laptop Pasha, termasuk benchmark GUI umum.
v1.9.1 lulus tes otomatis di Linux.
Uji menu Settings dan Approval di Windows asli masih menunggu.
