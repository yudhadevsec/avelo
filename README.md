<p align="center">
  <img src="assets/avelo-banner.png" alt="Avelo" width="100%">
</p>

# Avelo

Secure, flexible, lightweight autonomous remote agent.

Avelo mengontrol laptop Windows dari jarak jauh lewat Tailscale dan HTTP API. Versi CLI, tanpa installer, tanpa GUI. Agent, script, atau aplikasi apa pun bisa memakainya selama berada di tailnet yang sama dan punya token yang sah.

## Fitur utama

- Status dan inventory laptop, cek jaringan
- Screenshot dan live view WebSocket `/live` (1 sampai 15 fps, frame dikirim saat layar berubah)
- Mouse, keyboard, batch action, dan klik elemen UI
- Accessibility tree Windows UI Automation, fallback Win32
- PowerShell sebagai administrator, buka aplikasi
- Lihat, unduh, dan unggah file di folder yang diizinkan
- Lihat dan hentikan proses, kontrol service Windows
- Task queue dengan status, heartbeat, checkpoint, dan laporan per task
- Client helper `connor_client.py` untuk script dan agent lain

## Mulai

1. Pastikan Tailscale aktif di tailnet yang sama.
2. Unzip paket rilis ke folder mana pun.
3. Double-click `Start.bat`, klik Yes pada UAC.
4. Pilih `1. Start`. Pastikan status `RUNNING` dan `Admin: ya`.
5. Pilih `4. Pairing`. Beri kode pairing ke agent yang akan terhubung.

Window menu harus tetap terbuka. Keluar dari menu menghentikan agent dan watchdog.

Menu: `1 Start`, `2 Status`, `3 Stop`, `4 Pairing`, `5 Logs`, `6 Rotate Token`, `7 Keluar`.

## Keamanan

- Semua aksi kontrol butuh token valid dan session aktif.
- Token client bisa dibatasi scope `read`, `file`, `shell`, `gui`, `admin`, dan bisa dihentikan darurat tanpa mematikan token lain.
- Policy hijau jalan, kuning perlu approval, merah diblokir.
- Approval terpisah dengan token approval dan PIN opsional. Agent tidak bisa approve tugasnya sendiri.
- Task tidak bisa `done` tanpa verifikasi lulus dan bukti.
- Aturan perangkat dibaca dari `device-rules.json`. Contoh ada di `device-rules.example.json`.

Detail aturan token dan akses ada di [SECURITY.md](SECURITY.md).

## Dokumen

- [API.md](API.md): API untuk agent dan script lain.
- [SECURITY.md](SECURITY.md): aturan token dan akses.
- [BUILD-RUNTIME.md](BUILD-RUNTIME.md): paket rilis.
- [CHANGELOG.md](CHANGELOG.md): riwayat versi.

## Versi

Terbaru v1.8.2. Paket `AgentRemoteController-CLI-v1.8.2.zip`, SHA256 `294f2f1dc1de8b0b40f27cabfc0d5f8363aef8ccb03d820d4fe9953c65a4737a`. Download dari halaman Releases.

Status uji: terverifikasi di laptop Yudha, Ihsan, dan Pasha. Laptop Intan dan Pedro belum dipasang. Test Linux v1.8.2 lulus, cleanup Stop/Keluar belum terverifikasi di Windows asli.
