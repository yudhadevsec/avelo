[English](README.md) | [Bahasa Indonesia](README.id.md)

![Avelo](assets/avelo-banner.png)

# Avelo

Secure, flexible, lightweight autonomous remote agent.

Avelo membuat agent yang disetujui bisa mengendalikan laptop Windows
lewat Tailscale: screenshot, mouse, keyboard, shell, file, dan
task queue dalam satu agent. Tanpa installer. Tanpa GUI terpisah.
Python sudah termasuk di paket rilis.

Versi 1.9.7. Sebelumnya bernama Agent Remote Controller.

## Bekerja dengan agent kamu

![Muse](https://img.shields.io/badge/Claude-API%20%2F%20MCP-444444?style=flat-square)
![ChatGPT](https://img.shields.io/badge/ChatGPT-API%20%2F%20MCP-444444?style=flat-square)
![Gemini](https://img.shields.io/badge/Gemini-API%20%2F%20MCP-444444?style=flat-square)
![Hermes](https://img.shields.io/badge/Hermes-API%20%2F%20MCP-444444?style=flat-square)
![OpenClaw](https://img.shields.io/badge/OpenClaw-API%20%2F%20MCP-444444?style=flat-square)
![Muse AI](https://img.shields.io/badge/Muse%20AI-API%20%2F%20MCP-444444?style=flat-square)
![Dots GPT](https://img.shields.io/badge/Dots%20GPT-API%20%2F%20MCP-444444?style=flat-square)
![Grok](https://img.shields.io/badge/Grok-API%20%2F%20MCP-444444?style=flat-square)
![Claude Duet](https://img.shields.io/badge/Claude%20Duet-API%20%2F%20MCP-444444?style=flat-square)
![MCP clients](https://img.shields.io/badge/MCP%20clients-supported-444444?style=flat-square)

Avelo bisa dipakai banyak agent AI, bukan hanya satu. Muse,
ChatGPT, Gemini, Hermes, OpenClaw, Muse AI, Dots GPT, Grok,
Claude Duet, dan agent MCP atau API lain bisa memakai Avelo
lewat HTTP API atau adapter MCP di `avelo_mcp.py`. Agent hanya
perlu bisa memanggil tools atau membuat request HTTP.

Akses tetap di tangan pemilik laptop. Pemilik menjalankan Avelo,
menentukan Level Akses saat pairing, dan memberi kode pairing
sekali pakai ke agent yang terhubung. Agent menukar kode itu
menjadi token client miliknya. Level Akses, scope, Jenis Izin,
persetujuan, audit, dan verifier berlaku sama untuk semua agent.
Pemilik bisa menghentikan Avelo atau rotate token kapan saja.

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
- Notifikasi update dari GitHub Releases, dicek maksimal sehari
  sekali, menampilkan versi terpasang, versi terbaru, umur
  ketertinggalan versi terpasang, dan ringkasan yang baru dari
  catatan release, dengan Download, Nanti, dan Lewati versi ini. Digest
  SHA256 diverifikasi sebelum pasang, pasang butuh persetujuan
  pemilik, update diterapkan in-place di folder yang sama
  sesudah Stop dan buka menu lagi, cadangan satu zip rollback
- Playbook aplikasi di folder `Playbook/` repo, diunduh on-demand
  per tugas dan dicache lokal setelah verifikasi SHA256. Paket
  inti tetap ringan, hanya membawa katalog
- Peta navigasi per aplikasi: jalur berhasil tercepat dulu,
  fallback OCR bila elemen berubah
- Verifikasi visual: hash screenshot sebelum dan sesudah, teks
  target lewat OCR, retry maksimal 2, gagal jujur dengan bukti
- Dashboard pemilik hanya dari laptop ini, berisi status, versi,
  sesi, tim terhubung, dan keputusan izin dengan token pemilik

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

Klik dua kali `Start.bat`, lalu klik Yes di UAC. Splash planet
tampil sekitar 2,5 detik, lalu menu muncul sendiri. Tanpa Enter.

Easy Mode adalah bawaan. Menu tetap ringkas, nama saja.
Penjelasan ada di **Help**, sebelum Keluar:

 1. Start
 2. Status
 3. Stop
 4. Pairing
 5. Guide
 6. Dashboard Pemilik \u2605 PRO
 7. Lisensi
 8. Keamanan
 9. Bahasa / Language
10. Advanced Mode
11. Profil
12. Agent Terhubung
13. Syarat Penggunaan
14. Help
15. Keluar

Bila ada permintaan izin menunggu, Permintaan Izin tampil di
Easy Mode setelah Guide, sebelum Dashboard Pemilik.

Advanced Mode menjaga nomor 1 sampai 5 tetap sama, lalu
Permintaan Izin, Pengaturan Izin, Keamanan, Playbook,
Dashboard Pemilik, Cek Update, Laporan Audit, Lisensi,
Doctor, Emergency Stop, Logs, Rotate Token,
Bahasa / Language, Easy Mode, Profil, Agent Terhubung,
Syarat Penggunaan, Help, dan Keluar terakhir.

Header menampilkan `Account: Free`, `Account: Pro` ungu cerah,
atau `Account: Team` oranye cerah. Setelah aktivasi, bila server
lisensi mengirim nama pemilik, Avelo menyapa nama itu sesuai
waktu, misalnya "Selamat pagi, Yudha Pratama, siap automasi?"
Satu baris di bawah header menampilkan koneksi, Jenis Izin,
Mode Keamanan, dan izin menunggu.

Menu Pro ditandai \u2605 PRO ungu cerah. Label hilang setelah
fitur aktif. Bila Free memilihnya, muncul pesan khusus Pro
dengan langkah berikutnya. Proses lisensi dan update memakai
loading bar clean saat menunggu. Menunggu pairing berwarna
kuning dengan bar, berhasil hijau cerah bold. Menekan tombol
saat pairing menunggu meminta konfirmasi ganti kode baru atau
batalkan pairing, [y/N]. Error diakhiri baris Langkah
berikutnya. Submenu menampilkan breadcrumb, dan Kembali naik
satu tingkat dengan konteks utuh.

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

Peringatan: Full Access jalan tanpa approval, termasuk aksi
berisiko dan pengaturan izin. Berikan hanya ke agent yang
benar-benar kamu percaya. Cabut lewat Rotate Token atau Stop.
Memilih Full Access saat pairing menampilkan peringatan ini
dan meminta konfirmasi [y/N].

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
Peringatan: Selalu izinkan melewati approval untuk jenis aksi
ini berikutnya. Pilihan tetap juga berlaku setelah Avelo
dimulai lagi. Cabut di Pengaturan Izin.
Izin sementara hanya berlaku selama Avelo jalan.
Izin tetap tersimpan lokal sampai dicabut di Pengaturan Izin.
Tidak ada yang bisa menyetujui permintaannya sendiri.

## Mode Keamanan

Mode Keamanan mengatur filter konten layar. Terpisah dari
Level Akses dan Jenis Izin. Ubah di menu Keamanan di Easy
Mode atau Advanced Mode. Seimbang adalah bawaan.

| Mode Keamanan | Filter konten | Plan |
|---|---|---|
| Ketat | Filter prompt injection penuh | Semua Plan |
| Seimbang | Filter dasar dengan peringatan | Semua Plan |
| Bebas | Tanpa filter konten Avelo | Pro Plan dan Team Plan |

Mode Bebas butuh layar peringatan risiko dan konfirmasi
eksplisit. Full Access plus Bebas mendapat peringatan
paling keras. Mode tersimpan di profil lokal dan awet
setelah update. Turun ke Free Plan saat mode Bebas otomatis
kembali Seimbang.

Redaksi rahasia, audit log, emergency stop, Level Akses,
dan Jenis Izin tetap jalan di semua mode. Mode Bebas tidak
menaikkan izin sendiri. Kebijakan agent yang terhubung
tetap berlaku dan tidak bisa dimatikan dari menu ini.

## Guide: Ready to Set

Pilih `5. Guide`, atau jalankan `agentctl guide`.
Guide mengecek hak administrator, Tailscale, alamat dan port,
agent yang berjalan, firewall, pairing, Level Akses, Jenis Izin,
kesiapan OCR, dan kesiapan UI tree.
Tiap cek tampil lulus atau belum, lengkap dengan langkah perbaikan
bila belum lulus. Bila semua cek lulus, Guide menampilkan Ready to set.

Di menu, `[OK]` dan Ready to set hijau cerah dan bold,
peringatan kuning dan bold, cek yang belum lulus merah cerah dan bold.

## Live State

Live state membaca struktur layar lebih dulu. Screenshot
jalan terakhir. Snapshot berisi jendela aktif dan elemen
dengan ref, peran, nama, batas, dan pola aksi. Delta sejak
snapshot sebelumnya hanya mengirim yang berubah. Aksi
memakai `snapshot_id` dan `ref` dan direvalidasi sebelum
jalan, jadi elemen berubah berhenti sebagai `stale_ref`,
bukan klik buta. Nilai kolom password tidak pernah dibaca.

Urutan pengenalan: jalur langsung, UI Automation, CDP
Accessibility untuk browser opt-in, OCR daerah berubah,
Set-of-Mark, lalu screenshot wilayah dan penuh. Live state
fitur Pro Plan dan Team Plan. Status agent satu bahasa
untuk popup, dashboard, API, dan MCP: connecting, idle,
working, waiting_approval, done, failed.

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

## Update

Saat menu dibuka, Avelo mengecek GitHub Releases maksimal sehari
sekali. Versi yang lebih baru menampilkan versi terpasang,
versi terbaru, umur ketertinggalan versi terpasang dalam hari,
bulan, atau tahun, dan ringkasan yang baru dari catatan
release. Setelah itu tampil Download, Nanti, Lewati versi ini,
dan Pilih versi lain. Tukar versi menampilkan release lama dan
baru dari GitHub, menandai versi terpasang dan terbaru, memberi
peringatan jelas sebelum downgrade, dan bertanya y/N sebelum
download dan lagi sebelum pasang. Jawaban kosong berarti Tidak.
Download memverifikasi digest SHA256 dari
release sebelum apa pun dipasang. Pasang hanya setelah pemilik
menjawab ya, disiapkan di folder tersembunyi `.avelo-update`
di dalam folder instalasi yang sama. Stop Avelo, tutup menu,
lalu buka `Start.bat` lagi di folder yang sama: update
diterapkan in-place sebelum agent jalan. Tidak ada folder
versi baru. Config, lisensi, pairing, dan data pemilik tidak
pernah ditimpa. Versi sebelumnya disimpan sebagai satu zip
cadangan di `.avelo-update/backup.zip` untuk rollback. Agent
masih jalan berarti penerapan ditunda dengan pesan jelas.

Selama repo private, cek update butuh token baca GitHub dari
`AVELO_GITHUB_TOKEN` atau config update lokal di luar paket, di
`%LOCALAPPDATA%\Avelo\update.json` pada Windows dengan field
`github_token`. Tanpa token, cek gagal jujur dengan pesan
sederhana. Token tidak pernah ada di paket, cache, atau log.
`AVELO_NO_UPDATE_CHECK=1` mematikan cek saat menu dibuka.
Advanced Mode juga punya Cek Update untuk cek paksa, dan
`agentctl update --force` melakukan hal yang sama dari CLI.

Release dibangun GitHub Actions pada tag `v*`: tes jalan, runtime
bawaan dibangun, zip dan file SHA256 diterbitkan ke release.

## Playbook On-Demand

Playbook tinggal di repo GitHub di folder `Playbook/`, satu folder
per aplikasi: `01-VMware`, `02-Windows-Settings`,
`03-File-Explorer`, `04-Control-Panel`, `05-Chrome`, `06-Firefox`,
`07-Edge`, `08-Installer`, dan kit Pro `09-Cybersecurity`,
`10-DevOps`, serta `11-Office`. Setiap folder berisi
`playbook.json` dengan versi sendiri, langkah, elemen yang
dicari, jalur deteksi utama, workflow, dan bukti berhasil, plus
`README.md`.

Memasang Avelo tidak mengunduh semua playbook. Paket inti hanya
membawa `Playbook/catalog.json`, snapshot kecil berisi nama,
versi, hash SHA256, ukuran, aplikasi, dan kata kunci tugas tiap
playbook. Saat tugas datang, Avelo memilih playbook yang
dibutuhkan dari katalog, mengunduh hanya playbook itu dari repo
atau mirror, memverifikasi hash SHA256 dan ukurannya, lalu
menyimpannya di `playbooks-cache/`. Tugas berikutnya memakai
cache. Katalog diperbarui maksimal sehari sekali, dengan cache
atau snapshot bawaan sebagai cadangan offline. Bila laptop
offline dan playbook belum ada di cache, Avelo gagal jujur.
Langkah tidak ditebak.

Mirror bisa dipasang lewat `AVELO_PLAYBOOK_BASE_URL`, menunjuk
folder yang berisi `catalog.json` dan folder playbook. Akses repo
memakai token baca yang sama dengan cek update.

Instalasi 1.9.6 yang sudah ada menerima kit baru lewat
pembaruan katalog harian, tanpa zip baru. Hapus
`playbooks-cache/catalog.json` untuk memaksa pembaruan
sekarang. Kit membawa metadata `tier: pro`; client 1.9.6
belum menegakkannya, gate server-side menyusul bersama
server lisensi.

Playbook bisa diperkaya kapan saja tanpa rilis Avelo baru. Edit
foldernya, naikkan versinya, jalankan
`python scripts/build_playbook_catalog.py`, lalu commit. Belajar
otomatis tetap terpisah: keberhasilan terverifikasi jadi
kandidat, dan pemilik menyetujuinya di menu Playbook sebelum jadi
playbook lokal permanen.

Custom playbook adalah file JSON atau YAML deklaratif milikmu,
seperti IaC, di folder `custom-playbooks/` di sebelah Avelo.
Salin `custom-playbooks/example-notepad.yaml`, tuning elemen,
urutan deteksi, retry, dan timeout untuk aplikasimu, lalu
validasi dan impor:

```text
agentctl playbooks --validate my-playbook.yaml
agentctl playbooks --import my-playbook.yaml
agentctl playbooks --custom
```

Custom playbook valid menang atas playbook inti dengan id sama.
Validasi menolak field rahasia, dan playbook tidak bisa
menaikkan izin atau menyetujui aksi berisikonya sendiri.
Ringkasan format: [docs/CUSTOM-PLAYBOOKS.id.md](docs/CUSTOM-PLAYBOOKS.id.md).
Dokumentasi lengkap: [docs/CUSTOM-PLAYBOOKS.md](docs/CUSTOM-PLAYBOOKS.md).

CLI: `agentctl playbooks` menampilkan katalog dan status cache,
`agentctl playbooks vmware` mengunduh atau memakai ulang satu
playbook, dan `agentctl playbooks --task "nyalakan virtual
machine DC"` memilih berdasarkan tugas.

## Peta Navigasi dan Verifikasi Visual

Jalur menu yang berhasil dicatat per aplikasi di
`navigation-map.json`. Tugas berikutnya memakai jalur berhasil
tercepat dulu. Bila elemen berubah dan jalur lama gagal,
kegagalan dicatat dan fallback-nya adalah pencarian teks OCR,
lalu verifikasi visual.

Verifikasi visual membandingkan screenshot sebelum dan sesudah
lewat hash, membuktikan teks target dengan OCR, retry maksimal
2 kali, dan melaporkan gagal jujur dengan bukti bila layar tidak
berubah atau teks tidak ada.

Kata OCR pendek dapat perbaikan khusus. Dialog kecil Yes atau No
diperbesar 4x dan wilayah dialog tengah dicari. Kata persis
berdiri sendiri menang atas frasa, dan panah dropdown yang
terbaca huruf v, misalnya View v, tidak lagi mengalahkan View
berdiri sendiri dan bisa diklik bila jadi satu-satunya kandidat.

## Dashboard Pemilik

Advanced Mode, Dashboard Pemilik, membuka halaman lokal dari
agent di `http://127.0.0.1:8765/dashboard`. Isinya status,
versi, ringkasan multi laptop berisi laptop ini dan client
terhubung, sesi aktif, tim terhubung, tugas aktif, dan
permintaan izin. Setujui atau tolak butuh token pemilik yang diketik di
form, plus PIN bila dipasang. Halaman hanya jalan dari laptop
ini lewat loopback. Tidak pernah terekspos ke internet publik,
dan token tidak pernah masuk URL atau cookie.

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

## Performa

![Chart performa Avelo v1.9.7](assets/avelo-performance-v197.png)

Diukur di laptop Windows asli, Windows laptop.
v1.9.7 diukur 17 Desember 2026, v1.9.6 pada
15 Desember 2026. Angka jujur, termasuk kegagalan.
Setiap versi mendapat chart ini, dibuat ulang oleh
`scripts/benchmark_chart.py` hanya dari data terukur.
Chart v1.9.6 tetap ada di `assets/avelo-performance.png`.

Revalidasi targeted v1.9.7, sesi Windows final:

| Pemeriksaan | Hasil | Waktu |
|---|---|---|
| Klik Calculator Seven lewat ref | 10/10 lulus | median act server 1.820 ms |
| Waktu act, total server | rentang 1.468 sampai 2.219 ms | p95 2.125 ms |
| Counter revalidasi targeted | success 11, failed 0, full_detect 0 | 10 klik + 1 set_text |
| set_text Notepad | lulus, baca balik sama persis | termasuk counter di atas |
| Baca delta | 711 sampai 752 B di sesi-sesi 1.9.7 | v1.9.6: 722 B, bukan klaim lebih kecil |
| Doctor | 15/15, naik dari 14 cek di v1.9.6 | terbukti lebih awal di hari yang sama |

Median itu bukan 150 ms. Median act server 1.820 ms
dan p95 2.125 ms jauh di atas target 150 ms. Totalnya
mencakup revalidasi UI Automation segar dan cek settle
sinkron sebelum klik. Ini bukan klik buta dari cache,
dan bukan instan.

Build awal v1.9.7 di Windows gagal di jalur ini.
Revalidasi targeted tidak pernah berhasil: counter
success tetap 0. Klik awalnya gagal 10 dari 10 dengan
409 stale_ref dan nol klik, lalu sesudah perbaikan
fallback, klik lulus 10 dari 10 lewat fallback snapshot
penuh, dengan median act klien 3.884 ms termasuk
overhead proxy. Penyebabnya query targeted mencari di
pohon window_title yang jatuh ke Win32 dan tidak bisa
melihat elemen XAML. Perbaikannya menjalankan
revalidasi targeted di pohon UI Automation foreground
yang sama dengan snapshot, dengan pencocokan identitas
ketat. Sesudah itu counter mencapai success 11 dengan
failed 0 dan full_detect 0. Angka klien 3.884 ms dan
angka server 1.820 ms diukur dengan metode berbeda,
jadi bukan rasio speedup murni.

Doctor 15/15, stale_ref nol klik, dan audit bersih
terbukti lebih awal pada 17 Desember di build sebelum
perbaikan targeted. Ketiganya tidak diulang di sesi
targeted final.

Uji ulang live state v1.9.6:

| Pemeriksaan | Hasil | Waktu |
|---|---|---|
| Doctor | 10/10 | 2,19 detik |
| Snapshot Explorer | 98 elemen UIA, settled, 19.343 B | 2,70 detik |
| Snapshot Settings | 91 elemen, settled, 17.158 B | 2,81 detik |
| Snapshot Notepad | 39 elemen, settled, 8.151 B | 2,47 detik |
| Baca delta | 722 B | 2,35 detik |
| Wait settle | attempts 2 | 0,39 detik |
| OCR, tanpa daerah berubah | 0 elemen, alasan jelas | 1,34 detik |
| Klik ref | lulus | 2,79 detik |
| Snapshot lama | 409 stale_ref, nol klik | 0,92 detik |

Sebelum payload dipangkas, snapshot Explorer 34.386 B dan
delta 1.452 B. OCR region pertama 12,69 detik membaca 128
elemen seisi jendela. Uji ulang tidak ada daerah berubah
dan membaca 0 elemen. Kondisi berbeda, bukan klaim
kecepatan murni.

Benchmark pertama v1.9.6: 15 dari 16 lulus. Kegagalannya
snapshot lama mengklik elemen lain, sudah diperbaiki dan
terbukti stale_ref nol klik di uji ulang. Isi set_text sama
persis di Windows, tapi API memberi verify_failed palsu,
dua kali. Baca balik sekarang runtime id lebih dulu, lalu
sidik jari, akhiran newline editor ditoleransi. Sudah
diperbaiki di tes, dan baca balik set_text lulus di
Windows pada sesi v1.9.7 di atas.

Versi sebelumnya:

- Klik teks OCR v1.9.2 naik dari 5/10 ke 8/10 ke 9/10 ke
  10/10 percobaan pertama. Benchmark brutal: 13/15.
- Screenshot wilayah v1.9.1: 44% lebih cepat dan 88%
  lebih kecil dari screenshot penuh. GUI umum v1.9.1:
  77 aksi dalam 89,2 detik. Drag 1,4 sampai 1,6 detik.
- Benchmark 10 langkah v1.9.5: 10/10 di Windows asli.
- Suite tes: v1.9.5 264 lulus, v1.9.6 358 lulus,
  v1.9.7 374 lulus.

## Keamanan

- Bind hanya ke Tailscale atau localhost. Jangan expose Avelo ke internet.
- Semua endpoint butuh token. Aksi kontrol butuh session claim.
- Request dari tailnet ditandatangani HMAC-SHA256. Client
  resmi tidak mengirim token di kabel. Bearer hanya CLI
  pemilik dari loopback. Signing bukan enkripsi payload,
  itu tetap dari WireGuard Tailscale.
- Di Windows, file lisensi, token master, dan salt perangkat
  terenkripsi DPAPI untuk akun pemilik. Perubahan file inti
  terdeteksi saat start dan di Doctor, fitur Pro dan mode
  Bebas ditahan di build yang termodifikasi.
- Belum ada tanda tangan Authenticode, dan source Python
  terbaca. Reverse engineering masih mudah. Pertahanan Pro
  tetap di server lisensi.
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
- [RELEASE-NOTES-v1.9.7.md](RELEASE-NOTES-v1.9.7.md): rilis ini
- [RELEASE-NOTES-v1.9.6.md](RELEASE-NOTES-v1.9.6.md): rilis sebelumnya
- [Playbook/README.md](Playbook/README.md): playbook on-demand
- [LICENSE](LICENSE): Apache License 2.0

## Lisensi

Apache License 2.0. Copyright 2026 Yudha Pratama.
Lihat [LICENSE](LICENSE).

## v1.9.5

Doctor, Emergency Stop dengan Ctrl+Alt+Shift+E,
Set-of-Mark, wait_text, verifier batch, background job,
approval native, allowlist, prompt injection guard, MCP
lokal Doctor dan marks, dan client Trial Pro yang
diputuskan server. Team tetap satu key per anggota, shared
team playbooks, dan dashboard multi laptop. Menu clean,
English dan Indonesia, label bintang PRO ungu cerah dan
bintang TEAM oranye cerah yang hilang setelah aktif.

## v1.9.5

Free Plan, Pro Plan, Team Plan. Pairing One Session or
Permanent. Compact token-saving responses, dark customizable
dashboard, audit export MD/CSV/PDF, Terms menu, local
profiles, update check every 5 minutes by hash prefix.

## v1.9.6

Menu Keamanan: Ketat, Seimbang, dan Bebas tanpa filter
konten untuk Pro Plan dan Team Plan, dengan peringatan
risiko dan konfirmasi eksplisit. Indikator mode di header
menu, dashboard pemilik, dan popup status agent.

Menu Unduh Patch untuk semua pengguna: menu mengambil patch
resmi terbaru dari channel prerelease GitHub yudhadevsec/avelo
di antara release stabil, menampilkan tag, ukuran, dan
SHA256, minta konfirmasi sebelum unduh dan sebelum pasang,
memverifikasi SHA256, dan menyiapkan patch di folder yang
sama dengan config, lisensi, dan pairing dipertahankan. Stop,
tutup menu, buka `Start.bat` lagi untuk menerapkan in-place.
Patch yang tidak lebih baru dari yang terpasang tidak
ditawarkan lagi. Release stabil tetap lewat menu Update.

## v1.9.7

Kerja performa dengan cek keamanan tetap jalan. Ref dari
cache direvalidasi di data segar sebelum klik, tidak
pernah diklik buta. Adaptive settle, deteksi CDP dan UI
tree paralel dengan fallback OCR, cache UI tree, antrean
audit async, dan `GET /metrics/latency`. Doctor naik dari
14 ke 15 cek. Suite tes: 374 lulus. Di Windows asli, klik
targeted lulus 10/10 dengan counter success 11, median
act server 1.820 ms dan p95 2.125 ms, sesudah build awal
yang revalidasi targeted-nya tidak pernah berhasil dan
klik hanya lulus lewat fallback snapshot penuh.
