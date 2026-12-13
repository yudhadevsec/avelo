[English](README.md) | [Bahasa Indonesia](README.id.md)

![Avelo](assets/avelo-banner.png)

# Avelo

Secure, flexible, lightweight autonomous remote agent.

Avelo membuat agent yang disetujui bisa mengendalikan laptop Windows
lewat Tailscale: screenshot, mouse, keyboard, shell, file, dan
task queue dalam satu agent. Tanpa installer. Tanpa GUI terpisah.
Python sudah termasuk di paket rilis.

Versi 1.9.2. Sebelumnya bernama Agent Remote Controller.

## Fitur

- Status, inventory, proses, service, dan cek jaringan
- Screenshot layar penuh dan wilayah
- Mouse, keyboard, scroll, dan drag bertahap dengan `drag_path`
- Batch action dalam satu request, dengan metrik per aksi
- Live view lewat WebSocket dan tree Windows UI Automation
- PowerShell sebagai administrator, tanpa jendela console berulang
- File di folder yang diizinkan: lihat, unduh, dan unggah
- Task queue dengan policy hijau, kuning, dan merah, approval,
  verifier, dan laporan Markdown
- Item tugas yang bisa dilanjutkan setelah sesi berakhir
- Deteksi berlapis: CDP browser, UI tree, OCR teks, lalu
  screenshot wilayah. Setiap hasil melaporkan jalur yang dipakai
- Klik teks OCR dengan Windows.Media.Ocr bawaan Windows.
  Offline, tanpa installer terpisah dan tanpa unduh model
- Browser CDP di localhost untuk Chrome dan Edge
- Hash wilayah dan tunggu perubahan layar
- MCP adapter `avelo_mcp.py` untuk client MCP
- Level Akses saat pairing: siapa boleh apa
- Jenis Izin: kapan Avelo minta izin dulu
- Easy Mode untuk menu sederhana, Advanced Mode untuk semua pilihan
- Guide dengan cek kesiapan otomatis dan hasil Ready to set
- Pilihan bahasa antarmuka: English atau Indonesia
- Status RUNNING hijau cerah dan STOPPED merah cerah di menu.
  `NO_COLOR` dihormati
- Kode pairing dan timer hitung mundur dalam tabel rapi, keduanya bold.
  Timer berhenti saat kode dipakai, kedaluwarsa, atau tombol ditekan
- Splash logo planet singkat di tengah terminal, lalu logo kecil
  menetap di menu. Latar mengikuti warna terminal

## Syarat

- Windows 10 atau Windows 11
- Tailscale, di tailnet yang sama dengan agent yang terhubung
- Persetujuan administrator lewat UAC saat mulai
- Paket bahasa OCR Windows untuk klik teks OCR, bila belum terpasang

Python tidak perlu dipasang. Paket rilis sudah membawanya.

## Instalasi

1. Pastikan Tailscale aktif di tailnet yang sama.
2. Unzip paket rilis ke folder mana pun.
3. Double click `Start.bat`, lalu klik Yes pada prompt UAC.
4. Pilih `1. Start`. Pastikan status `RUNNING` dan `Admin: Ya`.
5. Pilih `5. Guide`. Bila semua cek lulus, tampil Ready to set.
6. Pilih `4. Pairing`, lalu tentukan Level Akses.
   Beri kode pairing ke agent yang akan terhubung.

Menu harus tetap terbuka. Keluar menghentikan Avelo.

## Pairing

Pemilik laptop memilih `4. Pairing` di menu dan menentukan
Level Akses. Kode berlaku 5 menit dan hanya bisa dipakai sekali.
Agent yang terhubung menukar kode itu menjadi token client miliknya.
Request redeem ada di [API.md](API.md).

Token master tidak pernah tampil di menu dan tidak pernah ditulis
ke log. Token client di laptop hanya disimpan sebagai hash.
Beri hanya kode pairing dan nama pemilik. Jangan pernah beri token.

## Menu

Easy Mode adalah bawaan:

1. Start
2. Status
3. Stop
4. Pairing
5. Guide
6. Bahasa / Language
7. Advanced Mode
8. Keluar

Bila ada permintaan izin menunggu, Permintaan Izin juga tampil
di Easy Mode, sebelum Bahasa / Language.

Advanced Mode menjaga nomor 1 sampai 5 tetap sama dan menambah:

6. Logs
7. Pengaturan Izin
8. Permintaan Izin
9. Rotate Token
10. Bahasa / Language
11. Easy Mode
12. Keluar

Keluar selalu terakhir. Mode yang dipilih tersimpan lokal.

## Bahasa

Pilih Bahasa / Language di menu, lalu English atau Indonesia.
Pilihan tersimpan lokal di `language.txt` dan berlaku untuk menu,
pairing, permintaan izin, dan label status.
`AVELO_LANGUAGE=en` atau `AVELO_LANGUAGE=id` menimpa pilihan tersimpan.
Tanpa pilihan tersimpan, Avelo mengikuti bahasa sistem,
lalu bawaan Indonesia.

## Level Akses

Level Akses ditentukan saat pairing. Ini menentukan siapa boleh apa.

| Level Akses | Boleh | Role internal |
|---|---|---|
| Full Access | Semua, termasuk pengaturan izin dan token | `owner` |
| Control | Mengendalikan layar dan menjalankan perintah, sesuai scope | `operator` |
| View Only | Hanya melihat status dan screenshot | `viewer` |
| Log Only | Hanya melihat status, log audit, dan laporan tugas | `auditor` |

Pairing lama tanpa role tetap Control dengan scope penuh,
jadi koneksi lama tidak putus.

## Jenis Izin

Jenis Izin menentukan kapan Avelo minta izin dulu.
Ini terpisah dari Level Akses.
Ubah di Advanced Mode lewat Pengaturan Izin.
Balanced adalah bawaan.

| Jenis Izin | Aksi biasa | Aksi berisiko | Aksi berbahaya |
|---|---|---|---|
| Strict | Langsung jalan | Minta izin dulu | Minta izin dulu |
| Balanced | Langsung jalan | Minta izin dulu | Ditolak |
| Free | Langsung jalan | Langsung jalan, sesuai scope | Ditolak |

Permintaan izin diputuskan pemilik laptop di menu Permintaan Izin:

- Izinkan sekali ini saja
- Selalu izinkan selama Avelo jalan
- Selalu izinkan, juga setelah Avelo dimulai lagi
- Tolak

Di Strict, dua pilihan Selalu izinkan tidak bisa dipakai.
Izin sementara hanya berlaku selama Avelo jalan.
Izin tetap tersimpan lokal sampai dicabut di Pengaturan Izin.
Tidak ada yang bisa menyetujui permintaannya sendiri.

## Guide: Ready to Set

Pilih `5. Guide`, atau jalankan `agentctl guide`.
Guide mengecek hak administrator, Tailscale, alamat dan port,
agent yang berjalan, firewall, pairing, Level Akses, Jenis Izin,
kesiapan OCR, dan kesiapan UI tree.
Tiap cek tampil lulus atau belum, lengkap dengan langkah perbaikan
bila belum lulus. Bila semua cek lulus, Guide menampilkan Ready to set.

Di menu, `[OK]` dan Ready to set hijau cerah dan bold,
peringatan kuning dan bold, cek yang belum lulus merah cerah dan bold.

## Deteksi dan OCR

Deteksi berjalan berlapis, dengan urutan ini:

1. CDP browser, untuk Chrome dan Edge dengan remote debugging di localhost
2. UI tree, lewat Windows UI Automation, dengan fallback Win32
3. OCR teks, lewat Windows.Media.Ocr bawaan Windows
4. Screenshot wilayah, lalu klik koordinat sebagai jalur terakhir

Setiap hasil melaporkan jalur yang dipakai dan percobaan tiap lapisan.
Kandidat ganda ditolak. Kata yang hanya terbaca di dalam frasa
lebih panjang, misalnya Video di Video singkat, tidak diklik.
Agent tidak menebak klik. Pilih occurrence atau persempit wilayah.

OCR berjalan lokal di laptop. Gambar wilayah tidak dikirim keluar.
Windows OCR tidak memberi skor keyakinan, jadi field `confidence`
selalu `null`. Bila OCR tidak tersedia, endpoint menjawab `501`
dengan alasan jelas.

CDP hanya dibaca dari localhost. Jangan expose port CDP.
Avelo tidak mengaktifkan CDP dan tidak mengubah cara browser dibuka.

## MCP

`avelo_mcp.py` adalah server MCP stdio yang membungkus HTTP API.
Tools: `avelo_status`, `avelo_claim`, `avelo_release`,
`avelo_screenshot`, `avelo_batch`, `avelo_find_smart`,
`avelo_click_smart`, dan `avelo_shell`.

```bash
AVELO_URL=http://100.x.x.x:8765 AVELO_TOKEN=<token> python avelo_mcp.py
```

Token tetap wajib. Session, Level Akses, scope, dan Jenis Izin
tetap berlaku di agent. Adapter tidak mencetak token.

## Benchmark

Diukur di laptop Windows asli, 13 Desember 2026. Angka jujur,
termasuk kegagalan:

- Klik teks OCR di laptop Yudha: 10 dari 10 target pada percobaan
  pertama, bahasa OCR en-GB. Run sebelumnya di jalur yang sama
  8 dari 10, lalu 9 dari 10, sebelum perbaikan akhir. Run pertama
  di laptop Pasha 5 dari 10, dan hasil itu yang mendorong perbaikan.
- Benchmark brutal di laptop Yudha, alur berbeda lintas Explorer,
  Chrome, dan Firefox: 13 dari 15 klik teks OCR yang terlihat pada
  percobaan pertama. Dua yang gagal: kata pendek Yes tidak ketemu,
  dan View kedua terbaca sebagai bagian frasa.
  Run berhenti lebih awal saat service restart, jadi Settings,
  Control Panel, Notepad, Calculator, dan pelepasan sesi yang bersih
  belum teruji di run itu.
- Screenshot wilayah di laptop Pasha pada v1.9.1: 44% lebih cepat
  dan 88% lebih kecil dari screenshot layar penuh.

## Keamanan

- Bind hanya ke Tailscale atau localhost. Jangan expose Avelo ke internet.
- Semua endpoint butuh token. Aksi kontrol butuh session claim.
- Satu laptop, satu session kontrol aktif.
- Pairing sekali pakai dan berlaku 5 menit.
- Pemilik bisa menghentikan Avelo kapan saja dari menu.
- Token tidak pernah dicetak dan tidak ditulis ke log.
- Anggap token sama seperti password administrator.
  Bila token bocor, pakai Rotate Token di Advanced Mode,
  lalu start dan pairing lagi.

Detail: [SECURITY.md](SECURITY.md).

## Dokumen

- [README.md](README.md): versi Inggris file ini
- [API.md](API.md): endpoint dan contoh request
- [CHANGELOG.md](CHANGELOG.md): perubahan tiap versi
- [SECURITY.md](SECURITY.md): aturan token dan akses
- [BUILD-RUNTIME.md](BUILD-RUNTIME.md): paket rilis
- [RELEASE-NOTES-v1.9.2.md](RELEASE-NOTES-v1.9.2.md): rilis ini
- [LICENSE](LICENSE): Apache License 2.0

## Lisensi

Apache License 2.0. Copyright 2026 Yudha Pratama.
Lihat [LICENSE](LICENSE).
