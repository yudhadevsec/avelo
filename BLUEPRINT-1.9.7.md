# Blueprint Avelo 1.9.7

Tema: performance upgrade dari prompt Grok, dengan koreksi
keamanan. Targetnya langkah GUI lebih cepat tanpa mengorbankan
ketepatan klik, izin pemilik, dan bukti audit.

Status dokumen: rencana build 1.9.7. Belum push, belum rilis.
Push dan rilis hanya atas persetujuan Yudha.

## 1. Prinsip

1. Cepat boleh, klik buta tidak. Cache hanya mempercepat
   pencarian kandidat, bukan memberi izin klik.
2. Keputusan keamanan tidak di-cache. Izin diperiksa ulang di
   tiap request.
3. Verifikasi hasil boleh async, aksi berikutnya yang bergantung
   pada hasil itu tidak boleh mendahului verifikasi.
4. Semua jalur cepat punya fallback ke jalur 1.9.6 yang terbukti.
5. Angka performa hanya dari benchmark terukur. Target bukan klaim.

## 2. Optimistic cache

Cache elemen dari snapshot terakhir dipakai untuk menyiapkan
kandidat ref lebih awal, misalnya saat agent masih menyusun
langkah berikutnya.

Aturan keras:

- Ref lama tidak pernah diklik langsung dari cache.
- Sebelum klik, revalidasi wajib lulus semua: fingerprint elemen
  sama, bounds masih sama dalam toleransi kecil, jendela aktif
  sama, dan daerah target settled.
- Fingerprint minimal: peran, nama, automation id atau backend
  node id, dan sumber pengenalan.
- Satu saja beda atau tidak bisa dipastikan: buang kandidat,
  ambil snapshot baru, jawab `stale_ref` bila ref memang sudah
  tidak sah. Nol klik pada elemen yang berubah.
- Cache terikat `snapshot_id` terakhir yang diterbitkan, sama
  seperti aturan 1.9.6. Snapshot lama tetap ditolak.
- Isi cache tidak menyimpan nilai kolom password, token, atau
  isi layar ke disk.

Hasil yang dicari: hemat waktu pencarian ulang saat layar tidak
berubah, tanpa membuka celah klik elemen lain.

## 3. Async verify

- Verifikasi sesudah aksi jalan async hanya untuk memastikan
  hasil aksi itu: elemen berubah status, teks sama persis,
  jendela berganti, atau daerah target berubah sesuai harapan.
- Async verify tidak menjalankan aksi baru, tidak mengklik, dan
  tidak mengubah izin.
- Respons aksi membedakan status terkirim dan status
  terverifikasi. Klaim berhasil hanya sesudah verifikasi lulus.
- Langkah berikutnya yang bergantung pada hasil wajib menunggu
  verifikasi selesai. Langkah yang tidak bergantung boleh lanjut.
- Timeout atau hasil beda dilaporkan jujur sebagai
  `verify_failed` atau `verify_timeout`, bukan ok.
- Hasil verifikasi tercatat di audit dengan id aksi yang sama.

## 4. Adaptive settle

Wait settle menyesuaikan perilaku layar, bukan tidur tetap.

- Layar tenang: settle cepat sesudah frame pembanding stabil.
- Layar bergerak: interval cek memanjang bertahap sampai batas
  maksimum, supaya tidak membakar CPU.
- Animasi berulang, kursor, jam, dan popup Avelo sendiri tetap
  disaring seperti 1.9.6.
- Keputusan settled tetap per daerah target untuk klik ref.
  Daerah lain yang bergerak tidak memblokir target yang tenang.
- Batas waktu maksimum tetap ada. Lewat batas: `not_settled`,
  bukan klik paksa.
- Parameter adaptif tercatat di metrics: lama settle, jumlah
  percobaan, dan sebab belum settle.

## 5. Parallel detect

- Deteksi CDP dan UI Automation jalan paralel bila keduanya
  relevan, misalnya browser Chromium dengan jendela native.
- Hasil pertama yang sah dan lengkap dipakai. Hasil lain
  dibatalkan atau dibuang, tidak dicampur tanpa asal yang jelas.
- Prioritas sumber tetap jelas: jalur langsung, lalu CDP untuk
  isi web, UI Automation untuk jendela native.
- OCR hanya fallback bila CDP dan UI Automation tidak memberi
  elemen yang cukup. OCR tetap hanya daerah berubah, dengan
  batas daerah dan elemen seperti 1.9.6.
- Screenshot tetap jalan terakhir.
- Timeout per jalur tetap berlaku. Satu jalur hang tidak boleh
  memblokir jalur lain atau agent.
- Sumber hasil tetap dicatat: direct, cdp, uia, ocr, mark, atau
  screenshot.

## 6. UI tree cache

- Pohon UI Automation terakhir di-cache di memori untuk snapshot
  dan delta berikutnya.
- Invalidasi wajib saat: frame diff menyentuh daerah elemen,
  jendela aktif berganti, refresh diminta agent atau pemilik,
  atau umur cache melewati batas maksimum.
- Elemen di daerah berubah selalu dibaca ulang. Elemen di luar
  daerah berubah boleh dipakai ulang sesudah revalidasi ref.
- Cache dibuang saat sesi selesai, emergency stop, atau aplikasi
  target tertutup.
- Batas jumlah elemen, kedalaman, dan ukuran cache tetap berlaku
  supaya memori tidak tumbuh tanpa batas.

## 7. Hot path request

Yang boleh di-cache hanya hasil parse `clients.json`, berdasar
mtime dan size file. File berubah berarti parse ulang.

Yang tidak pernah di-cache:

- Keputusan izin apa pun.
- Verifikasi HMAC dan nonce. Keduanya diperiksa tiap request,
  termasuk replay dan hash body.
- RBAC dan Level Akses. Diperiksa tiap request.
- Jenis Izin dan approval. Diperiksa tiap request.
- Status emergency stop, lisensi, dan mode Keamanan saat aksi
  membutuhkannya.

Alasan: client yang dicabut, izin yang diturunkan, atau nonce
yang dipakai ulang harus langsung ditolak, bukan menunggu cache
kedaluwarsa.

## 8. Async audit queue

- Penulisan audit masuk antrean async supaya hot path tidak
  menunggu disk.
- Urutan kejadian dipertahankan. Tiap entri membawa id aksi dan
  waktu kejadian, bukan hanya waktu tulis.
- Flush wajib saat shutdown bersih dan saat emergency stop.
  Proses tidak keluar sebelum antrean kosong atau batas flush
  tercapai dan kegagalannya dilaporkan.
- Antrean penuh: fallback sinkron. Request menunggu tulis audit
  selesai, bukan membuang entri.
- Entri audit tidak pernah dibuang diam diam. Gagal tulis
  dilaporkan ke log dan Doctor.
- Redaksi rahasia tetap jalan sebelum entri masuk antrean.

## 9. Metrics latency

Metrics lokal untuk membuktikan cepat atau tidak, tanpa isi layar
dan tanpa rahasia:

- Latency per tahap: deteksi CDP, deteksi UI Automation, OCR,
  settle, revalidasi ref, aksi, verifikasi, dan total request.
- Ringkasan p50 dan p95 per tahap selama sesi.
- Counter: cache hit dan miss, invalidasi cache, `stale_ref`,
  `not_settled`, fallback OCR, fallback audit sinkron, dan
  verifikasi gagal atau timeout.
- Metrics bisa dibaca Doctor dan laporan benchmark. Metrics
  tidak dikirim ke server tanpa persetujuan pemilik.

## 10. Feature flags

Tiga flag lingkungan untuk uji A/B dan rollback cepat tanpa
build ulang:

- `AVELO_OPTIMISTIC`: optimistic cache dan revalidasi ref.
- `AVELO_ADAPTIVE_SETTLE`: adaptive settle.
- `AVELO_PARALLEL_DETECT`: deteksi CDP dan UI Automation paralel.

Aturan flag:

- Nilai `0` atau `false` mematikan fitur dan kembali ke jalur
  1.9.6 untuk fitur itu.
- Nilai tidak dikenal: pakai bawaan, catat peringatan di Doctor.
- Flag tidak bisa menaikkan izin, mematikan HMAC, nonce, RBAC,
  Jenis Izin, audit, redaksi, atau emergency stop.
- Status flag tampil di Doctor supaya benchmark bisa
  dibandingkan dengan kondisi yang jelas.

## 11. Doctor 1.9.7

Doctor melaporkan versi 1.9.7 dan memeriksa:

- Status tiga feature flag di atas.
- Cache elemen dan UI tree: ukuran, umur, hit, miss, invalidasi.
- Antrean audit: panjang antrean, flush terakhir, fallback
  sinkron terakhir, dan gagal tulis.
- Metrics latency p50 dan p95 per tahap.
- Parse cache `clients.json`: mtime, size, dan parse ulang
  terakhir, tanpa menampilkan isi rahasia.
- Pemeriksaan 1.9.6 tetap jalan: integritas, lisensi, CDP
  loopback, DPAPI atau fallback-nya, dan emergency stop.

Doctor melaporkan apa adanya. Fitur mati karena flag ditulis
mati, bukan dianggap sehat.

## 12. Yang tidak berubah

- Layered recognition 1.9.6: jalur langsung, UI Automation, CDP
  opt-in, OCR daerah berubah, Set-of-Mark, screenshot terakhir.
- Menu Keamanan Ketat, Seimbang, Bebas dengan aturan plan yang
  sama. Bebas tetap tidak mematikan redaksi, audit, emergency
  stop, Level Akses, Jenis Izin, dan allowlist.
- HMAC-SHA256, nonce anti replay, DPAPI, dan integritas manifest.
- CDP hanya loopback, port acak per sesi, profil terisolasi.
- Pembagian Free, Pro, Team. Nilai Pro tetap ditegakkan server
  lisensi, bukan hanya kunci lokal.
- Update in-place satu folder dan menu Unduh Patch.

## 13. Urutan build

1. Metrics latency per tahap, supaya tiap langkah berikutnya
   terukur sebelum dan sesudah.
2. Parse cache `clients.json` berdasar mtime dan size, dengan tes
   pencabutan client dan perubahan izin langsung berlaku.
3. Async audit queue dengan flush shutdown dan emergency, plus
   fallback sinkron saat penuh.
4. UI tree cache dengan invalidasi frame diff, refresh, dan umur.
5. Optimistic cache dengan revalidasi fingerprint, bounds,
   jendela, dan settled. Tes wajib: elemen berubah berarti nol
   klik.
6. Adaptive settle dengan batas maksimum dan metrics.
7. Parallel detect CDP dan UI Automation, OCR tetap fallback.
8. Async verify hanya hasil, dengan penanda terverifikasi yang
   jujur.
9. Feature flags dan Doctor 1.9.7.
10. Benchmark lawan 1.9.6 di Windows asli, tugas yang sama, flag
    nyala dan mati, angka dicatat apa adanya termasuk gagal.
11. Uji manual jalur pengguna: install, pairing, lisensi, tugas
    GUI nyata, emergency stop, shutdown bersih.
12. Push dan rilis hanya atas persetujuan Yudha.

## 14. Syarat selesai

1.9.7 dianggap selesai kalau:

- Benchmark Windows asli menunjukkan waktu per langkah turun
  dibanding 1.9.6 pada tugas yang sama, atau dilaporkan jujur
  bila tidak turun.
- Tes keamanan lulus: ref berubah nol klik, client dicabut
  langsung ditolak, nonce replay ditolak, izin turun langsung
  berlaku, audit tidak hilang saat shutdown dan emergency stop.
- Antrean audit penuh terbukti fallback sinkron tanpa entri
  hilang.
- Tiga flag terbukti bisa mematikan fiturnya dan kembali ke
  jalur 1.9.6.
- Doctor menampilkan versi 1.9.7, status flag, cache, antrean
  audit, dan metrics dengan benar.
- Seluruh suite tes lulus, secret scan bersih, hash dicatat
  bila paket dibuat.
- Yang belum teruji ditulis apa adanya. Tidak ada klaim aman
  atau cepat tanpa bukti.
