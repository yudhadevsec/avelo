# Avelo di Sistem Operasi Lain

Windows adalah platform utama dan satu-satunya yang terverifikasi
penuh saat ini. Rencana platform lain, urut dari yang paling dekat:

## Linux (Debian, Arch, dan turunannya)

- Inti Python yang sama: pairing, lisensi, playbook, MCP, dashboard.
- Kontrol layar lewat X11/Wayland portal dan AT-SPI untuk pohon
  aksesibilitas, OCR sebagai cadangan.
- Paket: tarball dengan runtime, lalu .deb dan AUR bila stabil.
- Status: rencana, belum dibangun.

## macOS

- Inti yang sama, kontrol lewat Accessibility API dan Screen
  Recording permission yang disetujui pemilik.
- Paket aplikasi ditandatangani dan dinotarisasi sebelum rilis.
- Status: rencana, belum dibangun.

## Android

- Aplikasi pendamping: pairing, status agent, approval, emergency
  stop, dan notifikasi tugas. Kontrol penuh butuh Accessibility
  Service dengan izin eksplisit pemilik.
- Status: rencana, belum dibangun.

## iOS (opsional)

- Hanya pendamping: status, approval, emergency stop. Kontrol
  layar penuh tidak diizinkan platform.
- Status: opsional, belum dibangun.

Prinsipnya sama di semua platform: pemilik memasang sendiri,
pairing per perangkat, Level Akses dan Jenis Izin berlaku,
lisensi divalidasi server, dan Stop selalu tersedia.
