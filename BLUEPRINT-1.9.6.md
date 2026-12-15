# Blueprint Avelo 1.9.6

Tema: dari screenshot ke layered recognition dengan live state.
Agent membaca struktur layar lebih dulu. Screenshot jadi jalan terakhir,
bukan langkah pertama.

Status dokumen: rencana build 1.9.6. Menu Keamanan sudah terbangun.
Live state sudah terbangun di kode dan teruji di Linux dengan
provider palsu: snapshot, delta, ref dan revalidasi, frame diff,
wait settle, aksi terstruktur, OCR daerah berubah, CDP
Accessibility opt-in, Set-of-Mark, agent state, API, CLI, MCP.
Uji Windows asli pertama 15 Des 2026 di laptop Yudha: pairing,
menu Keamanan Bebas dengan lisensi Team, Doctor, popup, guard
Bebas, gate CDP, dan delta terbukti jalan. Live state gagal di
empat hal: elemen /state jatuh ke daftar jendela win32 dengan
judul jendela salah, animasi popup sendiri membuat settled
selalu false, wait settle melaporkan attempts 1, dan klik ref
ditolak not_settled mendahului stale_ref. OCR region ikut
membaca popup. Perbaikan sesudah uji itu: pohon UIA jendela
foreground sebagai sumber utama, daerah popup dimask dari frame
diff, attempts wait jujur, urutan error stale_ref lebih dulu,
not_settled hanya untuk daerah target, OCR membaca jendela aktif
bukan popup, payload snapshot dipangkas. Perbaikan itu teruji
di Linux dengan provider palsu, 303 tes lulus.

Benchmark Windows asli kedua 15 Des 2026: 15 dari 16 lulus.
State Explorer sumber uia 136 elemen settled true, klik ref
jalan, wait settle ok, delta 1.452 byte, CDP gate benar.
Bug serius ketemu: aksi dengan snapshot_id lama mengklik
elemen lain karena ref lama masih diterima dari history.
set_text Notepad menempel sesudah isi lama tapi menjawab ok.
Payload Explorer 34.386 byte, OCR region 12,69 detik membaca
hampir seluruh jendela, settled false di Settings dan Notepad
yang tenang. Perbaikan sesudah benchmark: ref hanya sah di
snapshot terakhir yang diterbitkan, snapshot lama atau tidak
dikenal wajib stale_ref tanpa klik, batch terikat sidik jari
asal. set_text wajib baca balik sama persis, kosong atau beda
gagal jujur. Payload dipangkas, skenario tes 300 elemen
17.640 byte untuk 100 elemen. OCR hanya daerah berubah,
maksimal 4 daerah dan 60 elemen, satu lintasan tanpa tiling,
daerah kosong tidak OCR jendela penuh. Settle diputuskan frame
kedua sesaat sesudah frame pertama. Revalidasi hanya sumber
target, pencarian UIA dari jendela foreground dulu. Perbaikan
ini belum teruji ulang di Windows asli. CDP browser asli juga
belum. Angka target di dokumen ini adalah target uji, bukan
klaim hasil.

## 1. Perubahan besar

Cara lama:

1. Ambil screenshot penuh.
2. Agent menebak posisi elemen dari gambar.
3. Klik koordinat.
4. Screenshot lagi untuk memastikan.

Cara 1.9.6:

1. Avelo membaca struktur layar secara lokal.
2. Agent menerima snapshot teks ringkas: jendela aktif, elemen, teks,
   fokus, dan perubahan terakhir.
3. Agent memilih elemen dari daftar, bukan menebak koordinat.
4. Avelo menjalankan aksi pada elemen itu dan memverifikasi hasilnya.
5. Screenshot hanya untuk verifikasi akhir, kegagalan, atau layar yang
   tidak punya struktur.

Hasil yang dicari: lebih cepat, token jauh lebih hemat, klik lebih
tepat, dan agent tahu layar berubah apa tanpa foto ulang.

## 2. Layered recognition

Urutan pengenalan, dari paling murah dan paling tepat:

1. Jalur langsung. API resmi, SSH, WinRM, vmrun, atau konektor aplikasi.
   Tanpa GUI kalau memang tidak perlu GUI.
2. Live state native. Windows UI Automation membaca pohon elemen
   aplikasi: tombol, kolom isian, teks, menu, status aktif atau mati.
3. Live state browser. CDP Accessibility dan DOMSnapshot untuk
   Chromium, Electron, dan WebView2 yang diaktifkan pemilik.
4. OCR region berubah. Windows.Media.Ocr hanya membaca daerah layar
   yang berubah atau daerah kandidat, bukan layar penuh.
5. Set-of-Mark. Elemen yang sudah diketahui diberi nomor di atas
   potongan gambar. Agent memilih nomor, bukan koordinat bebas.
6. Screenshot region, lalu screenshot penuh. Jalan terakhir untuk
   canvas, game, gambar, dan aplikasi tanpa struktur.

Setiap hasil pengenalan membawa sumbernya: direct, uia, cdp, ocr,
mark, atau screenshot. Agent dan audit tahu aksi diambil dari bukti apa.

## 3. Live state

### Snapshot

Satu snapshot berisi:

- `snapshot_id` naik terus, dan waktu ambil.
- Jendela aktif: judul, nama proses, batas jendela.
- Elemen: `ref`, peran, nama, automation id, batas posisi, aktif atau
  mati, terlihat atau tersembunyi, pola aksi yang didukung
  (klik, isi teks, pilih, buka tutup, gulir).
- Elemen yang sedang fokus.
- Daerah layar yang berubah sejak snapshot sebelumnya.
- Status settle: layar sudah tenang atau masih bergerak.

Batas snapshot: kedalaman pohon, jumlah elemen, dan waktu ambil dibatasi
per aplikasi. Aplikasi yang hang tidak boleh memblokir agent. Snapshot
yang lambat dibatalkan dan dilaporkan, bukan ditunggu tanpa batas.

### Delta

Agent tidak menerima snapshot penuh tiap langkah. Agent menerima delta:

- Elemen baru, elemen hilang, elemen berubah nama atau status.
- Fokus berpindah.
- Jendela aktif berganti.
- Daerah berubah dan perkiraan besar perubahan.

Snapshot penuh hanya saat sesi mulai, agent meminta, atau delta tidak
cukup untuk memastikan keadaan.

### Ref elemen dan revalidasi

Setiap elemen punya `ref` yang hanya berlaku untuk snapshot itu.
Aksi wajib membawa `snapshot_id` dan `ref`. Sebelum aksi jalan, Avelo
memeriksa ulang:

- Elemen masih ada.
- Nama dan posisinya masih sama.
- Jendela aktif masih sama.
- Elemen tidak tertutup jendela lain.
- Target bukan jendela admin yang tidak bisa disentuh agent biasa.

Kalau berubah, aksi berhenti dengan error jelas, bukan klik buta:

- `stale_ref`: elemen sudah berubah atau hilang.
- `blocked_elevated`: target jendela admin.
- `not_settled`: layar masih bergerak.
- `ambiguous`: kandidat lebih dari satu dan tidak bisa dipastikan.

### Frame diff dan wait settle

Avelo membandingkan frame secara lokal dengan tile hash dan ambang
perubahan. Kursor, jam, dan animasi berulang disaring supaya tidak
dianggap perubahan penting.

- Daerah berubah menginvalidasi elemen dan hasil OCR di daerah itu.
- OCR dan Set-of-Mark hanya jalan ulang di daerah berubah.
- Wait settle menunggu layar tenang dalam jendela singkat, dengan batas
  waktu maksimum. Agent bertindak di atas layar yang sudah tenang.
- Verifikasi sesudah aksi memakai diff yang sama: berubah sesuai
  harapan, atau elemen target berubah status.

Desktop Duplication dengan dirty rect dan move rect adalah jalur Rust
2.0. Di 1.9.6 Python, tile hash dari capture yang sudah ada.

### Wait kondisi

Agent bisa menunggu kondisi, bukan tidur buta:

- Tunggu elemen muncul atau hilang.
- Tunggu teks muncul.
- Tunggu jendela aktif berganti.
- Tunggu layar settle.
- Batas waktu jelas, timeout dilaporkan apa adanya.

## 4. Aksi terstruktur

Aksi utama 1.9.6 bekerja pada elemen, bukan koordinat:

- Klik, klik kanan, klik dua kali pada ref.
- Isi teks pada kolom, dengan verifikasi nilai sesudahnya.
- Pilih item, centang, buka dan tutup menu.
- Gulir sampai elemen terlihat.
- Fokus ke elemen.
- Batch aksi dengan verifikasi tiap langkah, melanjutkan pola batch
  verifier 1.9.5.

Koordinat tetap ada sebagai fallback terakhir, dengan bukti region
screenshot dan verifikasi sesudah klik.

## 5. Agent state

Status agent satu bahasa untuk popup, dashboard, API, dan MCP:

- `connecting`: agent sedang menyambung.
- `idle`: tersambung, menunggu tugas.
- `working`: sedang menjalankan langkah, dengan deskripsi singkat.
- `waiting_approval`: menunggu izin pemilik.
- `done`: tugas selesai.
- `failed`: tugas gagal, dengan sebab singkat.

Popup kecil atas tengah dan dashboard membaca status yang sama.
Deskripsi langkah berubah real time mengikuti aksi: membaca layar,
mengklik elemen, mengetik, menunggu layar tenang, memverifikasi.
Agent juga bisa mengirim deskripsi sendiri lewat heartbeat.

LiveKit, kalau dipakai nanti, hanya membawa ringkasan status saat
berubah. Isi layar dan rahasia tidak pernah masuk atribut LiveKit.

## 6. API, CLI, dan MCP

API baru mengikuti pola yang sudah ada, token dan izin yang sama:

- `GET /state`: snapshot ringkas atau delta sejak snapshot tertentu.
- `POST /state/act`: aksi pada ref dengan `snapshot_id`.
- `POST /state/wait`: tunggu kondisi atau settle.
- `GET /agent-state`: status agent saat ini.

CLI `agentctl` mendapat perintah padanannya untuk pemilik lokal.

MCP adapter mendapat:

- Resource `avelo://state/current` untuk live state yang bisa dibaca
  dan dilanggan perubahannya.
- Tool `observe`, `act`, dan `wait_for`.
- Tool lama tetap jalan. MCP adalah pintu masuk, bukan kemampuan baru.
  Level Akses, Jenis Izin, approval, dan audit tetap berlaku penuh.

## 7. Token dan performa

- Snapshot dan delta teks ringkas menggantikan screenshot per langkah.
- Respons dipadatkan: field kosong dibuang, teks panjang dipotong,
  rahasia diredaksi, hanya perubahan yang dikirim.
- Screenshot region lebih dulu daripada penuh. Penuh hanya verifikasi
  akhir atau kegagalan.
- Target uji, bukan klaim: tugas GUI umum selesai tanpa screenshot
  penuh di tengah langkah, token per tugas turun dibanding 1.9.5 pada
  benchmark yang sama, dan waktu per langkah turun karena tidak ada
  foto dan tebak koordinat berulang.
- Benchmark pembanding memakai tugas yang sama dengan benchmark
  10 langkah 1.9.5, di laptop Windows asli, angka sebelum dan sesudah
  dicatat apa adanya.

## 8. Menu Keamanan

Sudah terbangun di 1.9.6:

- Ketat: filter prompt injection penuh. Teks layar ditandai data,
  bukan perintah.
- Seimbang: bawaan. Filter dasar, peringatan saat teks layar terlihat
  seperti perintah.
- Bebas: tanpa filter konten Avelo. Hanya Pro dan Team, peringatan
  risiko dan konfirmasi eksplisit sebelum aktif, indikator merah di
  header menu, dashboard, dan popup.
- Free Plan: Ketat dan Seimbang saja. Bebas terkunci label Pro.
- Turun tier ke Free saat Bebas: otomatis kembali Seimbang.
- Admin Team bisa mengunci mode anggota.
- Perubahan mode tercatat di audit log. Endpoint ubah mode hanya
  pemilik lokal.

## 9. Keamanan

Yang tidak bisa dimatikan di mode apa pun, termasuk Bebas:

- Redaksi password, token, dan licence key dari log, state, dan
  metadata screenshot.
- Audit log dan emergency stop.
- Level Akses dan Jenis Izin pilihan pemilik. Mode Bebas tidak
  menaikkan izin sendiri.
- Allowlist izin aplikasi, perintah, domain, dan tool. Itu izin
  pemilik, bukan filter konten.

Kontrol live state:

- Teks dari layar, OCR, dan halaman web adalah data. Di mode Ketat dan
  Seimbang, guard menandainya. Di mode Bebas, Avelo berhenti
  memfilter atas pilihan pemilik, tetapi kebijakan agent yang
  terhubung tetap berlaku dan tidak bisa dimatikan dari menu Avelo.
- Kolom password tidak pernah dibaca nilainya ke snapshot. Elemen
  password ditandai, isinya tidak dikirim.
- CDP hanya untuk browser yang diluncurkan atau diaktifkan Avelo,
  bind loopback, port acak per sesi, profil terisolasi, port mati saat
  sesi selesai. Tidak pernah membuka port debug ke jaringan.
- MCP lokal stdio sebagai bawaan. HTTP lokal hanya dengan autentikasi,
  validasi Origin, dan bind localhost.
- Jendela admin terdeteksi dan dilaporkan `blocked_elevated`. Agent
  tidak berjalan selalu admin dan tidak melewati UAC.
- Layar UAC dan layar kunci adalah batas keras. Avelo melapor, bukan
  mencoba menembus.
- Aksi berisiko tetap mengikuti Jenis Izin dan approval, kecuali
  Full Access yang memang dipilih pemilik dengan peringatan risiko.
- Snapshot dan delta tidak menyimpan isi layar ke disk secara bawaan.
  Audit mencatat aksi dan hasilnya, bukan isi layar.

## 10. Pembagian Plan

- Free Plan: remote dasar, screenshot, mouse dan keyboard, pairing
  satu laptop, playbook inti, mode Keamanan Ketat dan Seimbang.
- Pro Plan: live state penuh, layered recognition, OCR teks, CDP
  browser, Set-of-Mark, mode Bebas, custom playbook, dashboard,
  update prioritas, audit lengkap, MCP adapter, multi laptop.
- Team Plan: semua Pro, shared team playbook, kunci mode Keamanan
  anggota, satu key per anggota, dashboard multi laptop.

Nilai Pro tetap hidup di server lisensi: playbook Pro dan update hanya
turun dengan token lisensi sah, token bertanda tangan dan terikat
perangkat, bisa dicabut.

## 11. Yang tidak masuk 1.9.6

- Notch gaya Nusa dan logo agent dinamis. Menunggu Rust 2.0.
- Multi agent penuh. Fondasi status dan izin sudah ada, orkestrasi
  menyusul.
- Desktop Duplication, OCR ONNX terbundel, dan binary tunggal.
  Jalur Rust 2.0.
- Remote MCP HTTPS untuk Gemini. Pekerjaan server Ghifari, fitur Pro.
- Linux, macOS, Android, iOS. Rencana platform sudah tertulis,
  Windows satu-satunya yang teruji.
- LiveKit sebagai transport utama. Agent state disiapkan supaya bisa
  dipetakan, integrasi menyusul kalau memang dibutuhkan.

## 12. Urutan build

1. Menu Keamanan. Selesai, belum push.
2. Skema snapshot dan delta, ref elemen, error terstruktur. Selesai.
3. Live state UI Automation dengan batas node dan timeout. Selesai di kode, belum teruji Windows asli.
4. Frame diff tile hash, invalidasi daerah, wait settle. Selesai.
5. Aksi terstruktur pada ref dengan revalidasi dan verifikasi. Selesai di kode, belum teruji Windows asli.
6. OCR hanya daerah berubah. Selesai di kode, belum teruji Windows asli.
7. CDP Accessibility opt-in untuk browser Avelo. Selesai di kode, belum teruji browser asli.
8. Set-of-Mark dari elemen terstruktur, adaptif, bukan bawaan. Selesai.
9. Agent state untuk popup dan dashboard. Selesai.
10. API, CLI, dan MCP resource state. Selesai.
11. Benchmark pembanding lawan 1.9.5 di Windows asli, angka dicatat
    apa adanya, termasuk yang gagal.
12. Uji manual jalur pengguna: install, pairing, aktivasi lisensi,
    mode Bebas, tugas GUI nyata, stop dan exit bersih.
13. Push dan release hanya atas persetujuan Yudha.

## 13. Syarat selesai

1.9.6 dianggap selesai kalau:

- Tugas benchmark GUI umum jalan lewat live state tanpa screenshot
  penuh per langkah.
- Klik elemen dari ref terverifikasi di aplikasi Windows asli,
  termasuk kasus elemen berubah yang berhenti sebagai `stale_ref`.
- OCR daerah berubah dan CDP browser teruji, atau dilaporkan jujur
  sebagai belum teruji.
- Mode Keamanan tiga mode teruji di Windows asli dengan lisensi asli.
- Seluruh suite tes lulus, secret scan zip bersih, hash dicatat.
- Yang belum teruji ditulis apa adanya. Tidak ada klaim aman atau
  cepat tanpa bukti.

## 14. Hasil uji ulang Windows dan diagram benchmark

Uji ulang 15 Des 2026 di laptop DESKTOP-3BNK6TC: Doctor
10/10 dalam 2,19 detik. Snapshot Explorer 98 elemen uia,
settled true, 19.343 byte, 2,70 detik. Settings 91 elemen,
settled true, 17.158 byte, 2,81 detik. Notepad 39 elemen,
settled true, 8.151 byte, 2,47 detik. Delta 722 byte.
Wait settle 390 ms attempts 2. OCR tanpa daerah berubah
1,34 detik, 0 elemen, alasan no_changed_region. Klik ref
sah 2,79 detik. Snapshot lama 409 stale_ref nol klik dalam
0,92 detik, bug benchmark pertama tertutup di Windows asli.

set_text isi akhir sama persis, tapi API memberi
verify_failed palsu. Sebab: verifikasi membandingkan nilai
terpotong untuk payload. Perbaikan: verifikasi internal
memakai nilai penuh _value_full, potongan hanya payload
keluar, bentuk terpotong saja bukan bukti. Terbukti di tes
regresi, suite penuh 311 lulus. Uji ulang berikutnya isi
sama persis masih verify_failed: baca balik mengikat nama
dan runtime id sekaligus secara exact, elemen tidak ketemu.
Perbaikan: runtime id lebih dulu, cadangan sidik jari nama
peran bounds jendela, akhiran newline editor ditoleransi,
diagnosis aman di error. Uji ulang Windows masih menunggu.

Diagram benchmark clean dan clear lawan versi sebelumnya
dibuat di assets/avelo-performance.png oleh
scripts/benchmark_chart.py, data tertulis di script supaya
tiap versi tinggal ganti angka terukur. Panel waktu,
payload, sebelum lawan sesudah, dan akurasi antar versi.
Catatan kaki jujur soal set_text dan beda kondisi OCR.

## 15. Hardening kripto

Request tailnet signed HMAC-SHA256 atas method, path,
timestamp, nonce, dan hash body. Token tidak dikirim client
resmi, Bearer hanya loopback pemilik, replay dan body diubah
ditolak 401 tercatat audit tanpa nilai rahasia. Pairing redeem
tetap tanpa tanda tangan karena client belum punya token.
Record client lama tetap bisa signed, pairing ulang sesudah
upgrade menyimpan kunci signing terenkripsi DPAPI dan hash
token domain-separated.

DPAPI Windows mengenkripsi file lisensi, token master, dan
salt perangkat terikat akun pemilik, file lama termigrasi.
Non-Windows fallback file terbatasi izin dan Doctor
melaporkannya jujur.

Integritas manifest dicek saat start dan Doctor. File inti
berubah tampil di menu dan audit, fitur Pro, live state, dan
mode Bebas ditahan sampai paket resmi dipasang ulang. Remote
dasar pemilik, Stop, dan Exit tetap jalan.

Bytecode saja tidak dipaksakan: dekompilasi tetap mudah dan
jalur install, update, menu berisiko rusak tanpa bukti.
Source tetap terbaca, belum Authenticode, enkripsi payload
tetap WireGuard Tailscale. Suite penuh 327 lulus.

## 16. Menu patch development dan fix config

Menu Download Patch Development / Unduh Patch Development
hanya tampil bila config dev_mode true atau AVELO_DEV_MODE=1.
Release publik tanpa flag tidak punya menu itu sama sekali.
Sumber: GitHub prerelease yudhadevsec/avelo, channel terpisah
dari release stabil. Tag, ukuran, SHA256 tampil, konfirmasi
pemilik sebelum unduh dan sebelum pasang, SHA256 dari digest
asset atau file checksum asset, hash salah ditolak. Pasang
memakai install_update in-place di folder yang sama, config,
lisensi, clients, pairing, token, audit, salt dipertahankan,
cadangan satu zip rollback, instruksi Stop lalu buka menu
lagi, tanpa restart paksa. Build pertama berisi menu ini dipasang manual sekali.

Menerbitkan patch berikutnya, hanya atas keputusan Yudha:
python scripts/publish_dev_patch.py --tag v1.9.6-dev.1
Script build zip, menulis checksum, lalu gh release create
--prerelease. Tanpa token di file, autentikasi gh CLI mesin
penerbit. Dry run: tambah --dry-run.

Fix config 15 Des 2026: load_config dan read_json toleran BOM
utf-8-sig, kunci asing dipertahankan, init_config tidak
menimpa config yang tidak terbaca dengan default. cdp_opt_in
dan dev_mode di DEFAULT_CONFIG dan config.example.json.
Suite penuh 339 lulus.

## 17. Bounds dan klik elemen web CDP

Uji Windows asli 15 Des 2026, Chrome CDP loopback 9222,
ANTARA News Terkini: state cdp 2,11 detik, 100 elemen,
23.340 byte, settled true, scroll mouse terkirim. Bug:
semua bounds nol, klik link 501 no_bounds. Sebab:
Accessibility tree tidak membawa bounds, cdp_ax_elements
hanya meneruskan bounds kosong.

Perbaikan: accessibility_tree mengisi bounds dari satu
panggilan DOMSnapshot.captureSnapshot untuk semua node,
dipetakan backendNodeId, bukan getBoxModel per elemen.
Bounds dokumen dikurangi scroll jadi viewport, lalu posisi
jendela, chrome browser, dan devicePixelRatio jadi bounds
layar untuk marks dan delta. Klik ref web tidak memakai
koordinat layar: DOM.scrollIntoViewIfNeeded, box model,
verifikasi titik tengah di dalam viewport, lalu
Input.dispatchMouseEvent. Scaling Windows tidak menentukan
klik. Aksi scroll baru: mouseWheel di tengah viewport,
scrollY sebelum dan sesudah dibuktikan berubah. Elemen
tanpa layout tetap bounds nol dan ditolak no_bounds.
Stale snapshot CDP tetap stale_ref nol klik. Isi iframe
belum dibaca, dokumen utama saja. Suite penuh 346 lulus.
Asset patch development siap terbit di dist sebagai
Avelo-v1.9.6-dev.1.zip plus checksum, belum diterbitkan.
Uji Windows lewat menu Unduh Patch Development sesudah
prerelease terbit atas keputusan Yudha.

## 18. Update in-place satu folder

Kejadian 15 Des 2026: menu patch memasang dev.2 ke folder
bersarang Videos\1.9.6\Avelo-v1.9.6-dev.2. Yudha menolak dua
folder. Sekarang install_update hanya menyiapkan staging
tersembunyi .avelo-update/staging plus pending.json di folder
instalasi yang sama, sesudah SHA256 dan konfirmasi pemilik.
Menu saat dibuka menerapkan sebelum agent jalan. Agent masih
jalan dari agent.pid berarti ditunda jujur. File terkunci
Windows digeser jadi .avelo-old lalu file baru masuk, sisa
dibersihkan start berikutnya. Config termasuk dev_mode dan
cdp_opt_in, lisensi, salt, clients/pairing permanent, token,
audit, dan playbook pemilik tidak pernah ditimpa zip.
Rollback satu zip .avelo-update/backup.zip diganti tiap
update, bukan folder instalasi kedua. Gagal di tengah
memulihkan cadangan, staging dibersihkan, pesan jelas. Cara
pulih manual ada di Help menu Update. Berlaku sama untuk
update stabil, tukar versi, dan patch development.

## 19. Menu patch production dan Playbook Kits final

Keputusan Yudha 15 Des 2026: menu patch dibuka untuk semua
pengguna di 1.9.6 final sebelum dikirim ke temannya. Nama
menu Unduh Patch / Download Patch, tampil di Easy dan
Advanced tanpa dev_mode, Help EN/ID ikut. Config dev_mode
tetap ada untuk kompatibilitas config lama, tidak lagi
menjadi syarat menu dan tidak mengaktifkan CDP atau Bebas.

Channel patch adalah prerelease GitHub resmi yudhadevsec/avelo
di antara release stabil. Draft tidak dipilih, asset zip dan
checksum dipilih dari release itu, SHA256 diverifikasi, hash
salah ditolak, konfirmasi pemilik sebelum unduh dan pasang,
in-place satu folder Stop lalu Start, config, lisensi,
pairing, dan data pemilik dipertahankan, rollback cadangan
satu zip. Urutan patch: 1.9.6-dev.3 di atas 1.9.6 stabil.
Penanda app/build-version.txt mencatat patch terpasang,
patch yang tidak lebih baru dilaporkan sudah terbaru dan
tidak dipasang ulang. Release stabil lebih baru tetap lewat
menu Update.

Playbook Kits Cybersecurity, DevOps, dan Office ikut build
final, katalog 11 playbook di zip. Instalasi 1.9.6 yang sudah
jalan mengunduh kits dari katalog repo sesudah push, tanpa
zip baru. Gate Pro kits belum server-side, katalog publik
bisa diunduh siapa saja sampai server lisensi menegakkannya.
