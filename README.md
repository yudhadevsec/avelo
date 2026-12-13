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
Keluar dari menu akan menghentikan agent dan watchdog, lalu
memverifikasi tidak ada proses helper tersisa dari folder ini.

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

## Baru di v1.8.2

- Menu `3. Stop` dan `7. Keluar` menghentikan watchdog dulu, lalu agent,
  menunggu keduanya benar-benar mati, dan memverifikasi tidak ada proses
  helper tersisa dari folder ini. Folder agent jadi bisa dihapus setelah
  keluar. PID basi yang sudah dipakai proses lain tidak ikut dibunuh.

## Baru di v1.8.1

- Helper Windows jalan tersembunyi. Perintah `/shell`, PowerShell UI
  Automation, `netsh`, `taskkill`, dan proses anak watchdog tidak lagi
  memunculkan jendela console berulang. Menu utama yang dibuka pemilik
  tetap terlihat.
- Endpoint success menerima alias `message` untuk `title` dan `detail`
  untuk `evidence`.

## Fitur v1.8

- Task queue dengan status `queued`, `running`, `waiting_approval`, `done`,
  `failed`, dan `stopped`.
- Heartbeat dan live status: langkah aktif, waktu mulai, error terakhir,
  screenshot terakhir, dan deteksi heartbeat basi lebih dari 60 detik.
- Policy hijau, kuning, merah. Hijau jalan, kuning perlu approval, merah diblokir.
- Approval terpisah dengan token approval dan PIN opsional. Agent tidak bisa
  approve tugasnya sendiri. Approval kedaluwarsa otomatis.
- Checkpoint sebelum aksi berisiko dicatat di task.
- Watchdog mencoba satu recovery, lalu menghentikan task bila tetap basi.
- Task tidak bisa `done` tanpa verifikasi lulus dan bukti.
- Laporan otomatis per task: tujuan, berhasil, gagal, checkpoint, verifikasi,
  screenshot, risiko tersisa, dan langkah berikutnya.
- Token client bisa dibatasi scope `read`, `file`, `shell`, `gui`, `admin`.
  Token bisa dihentikan darurat tanpa mematikan token lain.
- Aturan perangkat dibaca dari `device-rules.json`. Contoh ada di
  `device-rules.example.json`.

API v1.7 tetap dipakai untuk kontrol laptop. Task queue v1.8 mencatat dan
memagari pekerjaan di atas API itu.

Status uji v1.8.2: test Linux lulus. Cleanup Stop/Keluar belum
terverifikasi di Windows asli sampai dites di laptop pemilik.

## Versi dan download

Lihat [CHANGELOG.md](CHANGELOG.md) dan halaman Releases. Versi terbaru v1.8.2, paket `AgentRemoteController-CLI-v1.8.2.zip`, SHA256 `294f2f1dc1de8b0b40f27cabfc0d5f8363aef8ccb03d820d4fe9953c65a4737a`.
