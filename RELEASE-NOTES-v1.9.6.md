# Avelo v1.9.6

Live state dan layered recognition. Agent membaca struktur
layar lebih dulu. Screenshot jadi jalan terakhir.

- Snapshot elemen ringkas: jendela aktif, tombol, kolom,
  teks, fokus, daerah berubah, status settle. Nilai kolom
  password tidak pernah dibaca.
- Delta sejak snapshot sebelumnya. Perubahan kecil, kiriman
  kecil, token hemat.
- Aksi pada ref elemen dengan revalidasi. Elemen berubah
  berhenti sebagai `stale_ref`, jendela admin sebagai
  `blocked_elevated`, layar bergerak sebagai `not_settled`,
  kandidat ganda sebagai `ambiguous`. Tidak ada klik buta.
- Frame diff, OCR hanya daerah berubah, wait settle.
- Klik, klik kanan, klik dua kali, isi teks dengan
  verifikasi, pilih, centang, gulir ke elemen, fokus.
- CDP Accessibility opt-in: loopback, port acak, profil
  terisolasi. Set-of-Mark dari elemen terstruktur.
- Status agent satu bahasa untuk popup, dashboard, API,
  dan MCP: connecting, idle, working, waiting_approval,
  done, failed.
- API `GET /state`, `POST /state/act`, `POST /state/wait`,
  `GET /agent-state`. Live state fitur Pro Plan dan Team
  Plan. CLI `agentctl state`, `state-act`, `state-wait`,
  `agent-state`. MCP resource `avelo://state/current` dan
  tool `observe`, `act`, `wait_for`.

Menu Keamanan baru di Easy Mode dan Advanced Mode.

- Ketat: filter prompt injection penuh. Teks layar selalu
  data, bukan perintah.
- Seimbang: filter dasar dengan peringatan saat teks layar
  terlihat seperti perintah. Ini bawaan.
- Bebas: tanpa filter konten Avelo. Hanya Pro Plan dan
  Team Plan, dengan layar peringatan risiko dan konfirmasi
  eksplisit. Kombinasi Full Access plus Bebas mendapat
  peringatan paling keras.

Mode tersimpan di profil lokal di luar folder instalasi,
jadi awet setelah update. Turun ke Free Plan saat mode
Bebas otomatis kembali Seimbang. Admin Team bisa mengunci
mode anggota lewat `team_lock_security_mode` di profil.

Indikator mode tampil di header menu, dashboard pemilik,
dan popup status agent saat Bebas. Bebas tampil merah bold.

API: `GET /security-mode` dan `POST /security-mode` khusus
pemilik loopback. CLI: `agentctl security-mode` dan
`agentctl security-mode free` dengan konfirmasi.

Yang tidak bisa dimatikan di mode apa pun: redaksi
password, token, dan licence key, audit log, emergency
stop, Level Akses, dan Jenis Izin. Mode Bebas tidak
menaikkan izin sendiri. Kebijakan agent yang terhubung
tetap berlaku dan tidak bisa dimatikan dari menu ini.

Uji Windows asli pertama 15 Des 2026 menemukan bug live
state: /state jatuh ke daftar jendela win32, animasi popup
sendiri membuat layar tidak pernah settle, attempts wait
salah lapor, klik ref ditolak not_settled sebelum stale_ref,
dan OCR region membaca popup. Sudah diperbaiki: pohon UI
Automation jendela foreground, mask daerah popup di frame
diff, attempts dan elapsed wait jujur, stale_ref mendahului
not_settled, OCR jendela aktif, payload snapshot lebih
ringkas. Suite penuh 303 tes lulus di Linux.

Benchmark Windows asli kedua: 15 dari 16 lulus. Bug serius:
snapshot_id lama mengklik elemen lain, set_text Notepad
menempel sesudah isi lama tapi menjawab ok, payload Explorer
34.386 byte, OCR region 12,69 detik, settled false di layar
tenang. Sudah diperbaiki: ref hanya sah di snapshot terakhir,
snapshot lama wajib stale_ref tanpa klik, set_text wajib baca
balik sama persis, payload skenario tes 17.640 byte, OCR
maksimal 4 daerah dan 60 elemen satu lintasan, settle dari
frame kedua, revalidasi hanya sumber target.

Uji ulang Windows asli sesudah perbaikan kedua: Doctor
10/10, snapshot Explorer 98 elemen uia settled true
19.343 byte, Settings 91 elemen settled true, Notepad 39
elemen settled true, delta 722 byte, wait settle 390 ms,
OCR tanpa daerah berubah 0 elemen dengan alasan jelas,
klik ref sah lulus, snapshot lama 409 stale_ref nol klik.

Satu false alarm: isi set_text Notepad sama persis, API
menjawab verify_failed karena verifikasi membandingkan
nilai terpotong untuk payload. Diperbaiki: verifikasi
internal memakai nilai penuh, potongan hanya payload
keluar. Uji ulang berikutnya masih verify_failed: baca
balik exact nama+runtime tidak menemukan elemen. Diperbaiki:
runtime id lebih dulu, cadangan sidik jari, akhiran newline
editor ditoleransi, diagnosis aman. Suite penuh 311 tes lulus.

Diagram benchmark lawan versi sebelumnya ada di
assets/avelo-performance.png, dibuat scripts/benchmark_chart.py
dari angka terukur saja, sama seperti chart di README.

Belum teruji: uji ulang Windows untuk perbaikan set_text
terakhir, dan CDP browser asli.

Hardening kripto: request dari tailnet ditandatangani
HMAC-SHA256, token tidak dikirim client resmi di kabel,
Bearer hanya CLI pemilik dari loopback, body diubah dan
nonce replay ditolak 401. File lisensi, token master, dan
salt perangkat terenkripsi DPAPI di Windows, file lama
termigrasi. Integritas file inti dicek saat start dan di
Doctor, build termodifikasi menahan fitur Pro, live state,
dan mode Bebas. Doctor menambah cek signing, DPAPI,
integritas, dan transport. Suite penuh 327 tes lulus.
Belum ada Authenticode, source Python tetap terbaca,
reverse engineering masih mudah, enkripsi payload tetap
mengandalkan WireGuard Tailscale. Uji Windows berikutnya:
pairing baru, request signed dari client resmi, Doctor
kripto, migrasi lisensi dan token ke DPAPI.

Menu patch development: hanya tampil bila pemilik mengaktifkan
"dev_mode": true di app/config.json atau AVELO_DEV_MODE=1.
Menu mengambil prerelease GitHub terbaru, menampilkan tag,
ukuran, SHA256, konfirmasi sebelum unduh dan pasang,
verifikasi SHA256, patch disiapkan in-place di folder yang
sama, config, lisensi, pairing, dan data pemilik
dipertahankan, tanpa restart paksa. Tanpa dev_mode menu tidak ada. Build
pertama berisi menu ini dipasang manual sekali, patch
berikutnya lewat menu. Fix config: file BOM PowerShell terbaca,
kunci asing dipertahankan, config tidak terbaca tidak ditimpa
default. Suite penuh 339 tes lulus.

CDP browser asli 15 Des 2026: ANTARA News Terkini terbaca
100 elemen dalam 2,11 detik, tapi semua bounds nol dan klik
link ditolak no_bounds, karena Accessibility tree memang
tidak membawa bounds. Diperbaiki: bounds dari satu panggilan
DOMSnapshot untuk semua node, dikonversi dengan posisi
jendela, chrome browser, scroll, dan devicePixelRatio. Klik
ref web lewat Input CDP di koordinat viewport sesudah
scrollIntoView dan verifikasi titik tengah di dalam viewport,
jadi scaling Windows tidak menentukan klik. Aksi scroll baru
mengirim mouse wheel dan membuktikan scrollY berubah.
Elemen tanpa layout tetap bounds nol dan tidak diklik buta.
Isi iframe belum dibaca. Suite penuh 346 tes lulus. Uji
Windows berikutnya lewat menu Unduh Patch Development:
snapshot CDP bounds nyata, klik link berita, scroll.

Update in-place satu folder: update stabil, tukar versi, dan
patch development disiapkan di folder tersembunyi
.avelo-update di dalam instalasi yang sama. Stop Avelo, tutup
menu, buka Start.bat lagi di folder yang sama, update
diterapkan sebelum agent jalan. Tidak ada folder versi baru.
Config, lisensi, salt, pairing permanent, token, audit, dan
playbook pemilik tidak ditimpa. Versi sebelumnya satu zip
cadangan .avelo-update/backup.zip, diganti tiap update.
Update gagal di tengah memulihkan cadangan dan membersihkan
staging. File terkunci digeser jadi .avelo-old.

Menu Unduh Patch untuk semua pengguna di build final 1.9.6,
tanpa dev_mode. Patch resmi diambil dari channel prerelease
GitHub yudhadevsec/avelo di antara release stabil, tag,
ukuran, dan SHA256 tampil, konfirmasi sebelum unduh dan
pasang, hash salah ditolak, draft tidak dipilih. Patch
disiapkan in-place di folder yang sama, config, lisensi,
pairing, dan data pemilik dipertahankan, cadangan satu zip
untuk rollback, Stop lalu Start untuk menerapkan. Patch yang
tidak lebih baru dari yang terpasang dilaporkan sudah
terbaru dan tidak dipasang ulang. Playbook Kits
Cybersecurity, DevOps, dan Office ikut katalog 11 playbook
dan bisa diunduh instalasi 1.9.6 dari repo sesudah katalog
di-push, tanpa zip baru. Gate Pro kits belum server-side,
katalog repo publik bisa diunduh siapa saja saat ini.
