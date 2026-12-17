# Benchmark Windows Avelo 1.9.7

Tanggal: 17 Desember 2026, laptop Yudha Windows laptop, Windows 11, Team Plan.
Jalur: Connor VM lewat proxy runtime ke Tailscale the laptop Tailscale address. Angka waktu klien termasuk proxy, baseline request sederhana sekitar 600 ms. Angka server dari /metrics/latency lebih bersih.

## Pairing dan Doctor

- Pairing berhasil, role owner, versi 1.9.7.
- Doctor 15 dari 15 lulus. RAM agent 88,3 MB. Performance flags semua on.

## Snapshot dan delta

| Jendela | Waktu klien | Ukuran | Elemen | Settled |
|---|---:|---:|---:|---|
| Explorer Home | 3.038,9 ms | 10.449 B | 56 | ya |
| Settings | 4.517,7 ms | 17.075 B | 91 | ya |
| Notepad | 2.906,4 ms | 8.157 B | 39 | ya |
| Calculator | 2.212,7 ms | 10.058 B | 49 | ya |

Delta Explorer 721 B dalam 1.160,0 ms. Delta Settings 723 B dalam 1.213,9 ms. Delta Notepad 746 B dalam 1.253,0 ms.

Pembanding 1.9.6 tercatat: Explorer snapshot 19.343 B, delta 722 B, wait settle 390 ms, Doctor 14/14. Snapshot Explorer 1.9.7 lebih kecil pada jendela Home kali ini, delta setara, Doctor naik jadi 15 cek. Kondisi jendela tidak identik, jadi bukan klaim speedup snapshot.

## Bug ditemukan: klik ref dan set_text selalu stale_ref

Klik tombol Seven Calculator lewat ref gagal 10 dari 10 dengan HTTP 409 stale_ref, nol klik, display tetap 0. Counter: cache_hit 10, targeted_revalidate_success 0, targeted_revalidate_failed 10, full_detect 0. Revalidate server median 1.047 ms, p95 1.234 ms.

set_text Document Notepad juga gagal stale_ref. Counter akhir targeted failed 11.

Penyebab paling mungkin: jalur targeted dan snapshot penuh memberi runtime_id atau window_title berbeda untuk elemen yang sama, fingerprint beda, targeted tidak menemukan kandidat, lalu langsung stale tanpa fallback.

Perbaikan di pohon kerja sesudah uji: targeted yang tidak menemukan tepat satu kandidat jatuh ke snapshot penuh. Keputusan stale, ambiguous, dan klik tetap dari data segar penuh. Tes regresi ditambah, suite 373 passed. Perbaikan ini belum teruji di Windows, perlu zip uji baru dan pairing ulang.

## Wait dan stale

- Wait settled statis Calculator berhasil attempts 1, waktu klien 2.077,6 ms.
- Snapshot lama ditolak stale_ref dengan pesan snapshot bukan terakhir, nol klik.
- Ambiguous dan not_settled tidak terpicu aman pada sesi ini.

## Metrics server akhir

- Detection count 22, median 1.031 ms, p95 1.765 ms.
- Snapshot count 22, median 1.282 ms, p95 2.375 ms.
- Revalidate count 11, median 1.047 ms, p95 1.297 ms.
- Tree cache hits 5, misses 12, invalidations 6.
- Audit written 43, queued 0, errors 0, sync fallbacks 0. Audit endpoint terbaca dan mencatat state.read serta state.act stale_ref.
- Emergency stop tidak diuji.

## Kesimpulan

Belum layak rilis. Doctor, snapshot, delta, audit, dan metrics jalan. Aksi ref rusak di Windows nyata pada build zip pertama. Uji ulang wajib sesudah perbaikan fallback targeted, terutama klik berulang 10 kali dan set_text Notepad.

## Retest zip perbaikan, 17 Desember 2026 sore

Pairing berhasil, versi 1.9.7, Doctor 15/15. Snapshot Explorer 10.447 B 56 elemen, Settings 17.114 B 91 elemen, Notepad 6.051 B 28 elemen, Calculator 10.088 B 49 elemen. Delta Explorer 720 B, Settings 722 B, Notepad 718 B, setara 1.9.6 tercatat 722 B.

Klik dan set_text pada sesi ini gagal stale_ref karena kesalahan urutan uji: delta diambil sesudah snapshot, delta menerbitkan snapshot_id baru, ref lama menjadi bukan terakhir. Itu perilaku stale yang benar, nol klik, bukan bukti bug fingerprint. Alur benar snapshot lalu act langsung belum teruji karena token One Session dicabut saat release dan pairing code baru diperlukan.

Kesimpulan sementara: belum layak rilis sampai klik berulang 10 kali dan set_text lulus dengan alur snapshot lalu act langsung.

## Retest urutan benar, percobaan 17 Desember 2026 16.19 WIB

Pairing berhasil, versi 1.9.7, role owner, Doctor 15/15, RAM agent 104,9 MB. Delta 704 B. Metrics: snapshot server median 484 ms p95 2.141 ms, detection median 0 ms p95 1.719 ms, tree cache hits 29 misses 16, audit written 84 errors 0.

Klik dan set_text belum teruji pada percobaan ini karena bug script uji Connor: elemen snapshot memakai field label, script mencari name, jadi tombol Seven dan Document tidak ditemukan dan tidak ada act yang dikirim. Counter targeted dan full detect tetap 0, konsisten dengan tidak ada act. Ini bukan bukti bug Avelo dan bukan bukti perbaikan lulus.

Wait settled timeout 5.531 ms server dengan kondisi yang dikirim script, perlu dicek format kondisi yang benar pada uji berikut.

Kesimpulan: belum layak rilis. Butuh pairing code baru, lalu snapshot Calculator, act klik ref langsung 10 kali, snapshot Notepad, set_text langsung, tanpa delta di tengah.

## Retest field label, percobaan 17 Desember 2026 16.21 WIB

Pairing berhasil, versi 1.9.7, role owner, Doctor 15/15, RAM agent 104,0 MB, Team Plan. Script sudah mencari field label untuk tombol Seven dan Document, urutan snapshot lalu act langsung tanpa delta di tengah.

Hasilnya klik dan set_text tetap belum teruji: 10 snapshot Calculator berturut-turut mengembalikan elements kosong, jadi tombol Seven tidak ditemukan dan tidak ada act yang terkirim. Snapshot Notepad juga tidak memberi elemen Document. Counter targeted_revalidate_success, targeted_revalidate_failed, full_detect, cache_hit, dan cache_miss semua 0, konsisten dengan tidak ada act. Script tidak mencatat window dan count snapshot, jadi penyebab elements kosong belum terbukti: kandidatnya Calculator atau Notepad tidak menjadi foreground, jendela tertutup popup, atau snapshot membaca jendela lain. Ini bukan bukti bug klik Avelo dan bukan bukti perbaikan lulus.

Yang terbukti sesi ini: delta 750 B, audit written 104 queued 0 errors 0 sync_fallbacks 0, tree cache hits 41 misses 20 invalidations 13. Metrics server kumulatif: snapshot count 74 median 391 ms p95 2.063 ms, detection count 74 median 0 ms p95 1.515 ms. Wait settled timeout lagi, elapsed server 5.343 ms attempts 7, format kondisi wait perlu diverifikasi terhadap API sebelum uji berikut.

Kesimpulan: belum layak rilis. Uji berikut wajib mencatat window, count, settled, dan sample label tiap snapshot, mengaktifkan Calculator dan Notepad ke foreground secara eksplisit, berhenti dan screenshot bila elements kosong, lalu klik ref 10 kali dan set_text dengan urutan snapshot lalu act langsung.

## Retest foreground eksplisit, 17 Desember 2026 16.35 WIB

Pairing permanen berhasil, versi 1.9.7, Doctor 15/15, RAM agent 103,7 MB, Team Plan. Script mengaktifkan aplikasi lewat PowerShell, tetapi variabel PowerShell terpotong oleh shell sehingga AppActivate tidak jalan, dan Start-Process calc: membuka dialog OpenWith "Get an app to open this 'calc' link" karena asosiasi protokol calc tidak ada di laptop ini. Screenshot membuktikan dialog itu yang foreground. Akibatnya 10 snapshot Calculator membaca jendela OpenWith, count 0, settled true, labels kosong, tombol Seven tidak ditemukan, nol act. Snapshot Notepad juga membaca OpenWith count 0. Ini bukan bug klik Avelo, ini dialog Windows yang menghalangi dan cara launch yang salah.

Yang terbukti sesi ini: delta 711 B, audit written 124 queued 0 errors 0, tree cache hits 53 misses 26, snapshot server median 360 ms p95 2.031 ms, detection median 0 ms p95 1.500 ms, counter act tetap 0 karena tidak ada act. Wait settled timeout lagi 5.141 ms server.

Kesalahan script uji: token permanen hasil pairing tidak disimpan, jadi sesi tidak bisa dilanjutkan tanpa pairing code baru. Script perbaikan sudah disiapkan: tutup proses OpenWith, launch calc.exe dan notepad.exe langsung, AppActivate lewat EncodedCommand supaya variabel tidak terpotong, simpan token permanen ke file lokal aman.

Kesimpulan: belum layak rilis. Klik berulang 10 kali dan set_text masih belum terbukti. Butuh satu pairing code baru untuk menjalankan script perbaikan.

## Bukti Windows final, 17 Desember 2026 16.39 WIB

Pairing permanen berhasil, token disimpan hanya file sementara permission 600. Dialog OpenWith ditutup, calc.exe dan notepad.exe diluncurkan langsung, AppActivate lewat EncodedCommand. Field elemen yang benar adalah name, bukan label.

Klik Calculator tombol Seven: 10 dari 10 berhasil, display naik sampai 777.777.777. Waktu act klien termasuk proxy median 3.884,4 ms, p95 4.021,6 ms, min 3.569,3 ms. Snapshot klien sekitar 2,1 sampai 2,4 detik. Counter targeted_revalidate_success 0, targeted_revalidate_failed 12, full_detect 12, cache_hit 12. Artinya klik selamat lewat fallback snapshot penuh, jalur targeted belum pernah berhasil di Windows dan klaim speedup klik belum terbukti.

set_text Notepad berhasil, baca balik persis untuk nilai huruf kecil. Nilai campuran huruf besar sebelumnya berubah huruf pertama menjadi kecil oleh jalur ketik dan ditolak verify_failed dengan benar. Delta 752 B. Wait settled berhasil attempts 1. Snapshot lama ditolak stale_ref 409 nol klik. Doctor 15/15, RAM 105,5 MB. Audit written 174, errors 0, sync_fallbacks 0. Metrics server snapshot median 1.109 ms p95 1.813 ms, revalidate median 2.344 ms p95 2.765 ms, action median 453 ms.

Putusan: fungsi dan keselamatan lulus bukti Windows. Performa belum layak diklaim lebih cepat dan targeted revalidate masih rusak, jadi rilis sebagai performance upgrade belum layak sampai targeted berhasil atau klaim diturunkan jujur.

## Diagnosis targeted, 17 Desember 2026 16.42 WIB

Data nyata laptop Yudha: snapshot foreground Calculator memberi tombol Seven, automation_id num7Button, bounds 364,498,96,63. Query targeted lama name Seven, automation_id num7Button, dan kombinasi window_title Calculator semua count 0 source win32. Tree window_title Calculator hanya 20 elemen HWND, tanpa tombol XAML.

Penyebab terbukti: targeted lama memakai find_elements/get_tree(window_title) dari root semua jendela, gagal melihat elemen XAML, jatuh ke Win32. Snapshot memakai pohon foreground UIA. Bukan fingerprint runtime_id penyebab utama.

Perbaikan: targeted memakai live_tree foreground yang sama dengan snapshot, pencocokan identitas berjenjang ketat runtime_id, lalu automation_id+role+name+bounds persis, lalu name+role+bounds persis. Jendela beda, bounds beda, sumber win32, dan ambigu tidak diklik, jatuh ke snapshot penuh. Tes regresi targeted_matches ditambah. Suite penuh 374 passed, 1 warning.

Zip test3 SHA256 48e569f983713fc3a1ded32e7b0c08f365dd6899a9e5b23eab6b7ee6f0ba4b5f, ukuran 27.750.411 byte, 2.749 file. Retest Windows klik Calculator 10 kali wajib sesudah Yudha memasang test3 di folder terpisah dan pairing. Targeted success harus naik dan median p95 act diukur dari sesi itu. Sebelum bukti itu, putusan tetap belum rilis sebagai performance upgrade.

## Retest test3 harness, 17 Desember 2026 16.48 WIB

Pairing One Session berhasil, versi 1.9.7, role owner, Team Plan. Harness retest menjaga snapshot lalu act langsung tanpa delta dan tanpa request di tengah.

Klik Calculator tombol Seven 10 dari 10 berhasil. Semua klik cache_hit dan targeted_revalidate true. Counter sesudah: targeted_revalidate_success 11, targeted_revalidate_failed 0, full_detect 0, cache_hit 11, cache_miss 0. Angka 11 termasuk set_text. Waktu total act server per klik 1.468 sampai 2.219 ms, median 1.820 ms, p95 2.125 ms. Snapshot Calculator count 49 settled true. set_text Notepad berhasil, snapshot count 28 settled true.

Catatan jujur: waktu act masih di atas target Grok 150 ms karena total_ms mencakup revalidasi UIA penuh dan settle sinkron di Windows, bukan cache klik buta. Dibanding sesi fallback sebelumnya median act klien 3.884 ms, jalur targeted terbukti bekerja dan lebih ringan, tetapi angka absolut belum bisa disebut instan. Stale nol klik, Doctor 15/15, dan audit bersih sudah terbukti di sesi bukti final sebelumnya pada build yang sama kecuali perbaikan targeted. Sesi One Session dicabut sesudah release, jadi stale, Doctor, metrics latency penuh, dan audit tidak diulang di sesi test3 ini.

Putusan: targeted revalidate lulus bukti Windows. Layak lanjut ke persiapan rilis 1.9.7 sesudah satu cek akhir stale, Doctor, metrics, dan audit pada build test3, atau Yudha menerima bukti sesi sebelumnya untuk empat hal itu. Klaim performa harus jujur: targeted bekerja, median act server 1,82 detik, bukan di bawah 150 ms.
