# Benchmark GUI Agent Remote Controller v1.8.2

Tanggal: 13 Desember 2026
Perangkat: laptop Pasha, Firefox, quiz CCNA 1 v7 Practice Final, 58 soal.

## Hasil

- Selesai: 58 dari 58 soal.
- Skor situs: 57 dari 58 benar, 98,28%.
- Akurasi eksekusi klik: 58 dari 58 jawaban terpilih sesuai daftar yang dipakai dan terverifikasi screenshot. Satu soal salah berasal dari kunci jawaban yang dipakai, bukan klik yang meleset.
- Waktu tercatat situs: 57 menit 26 detik.
- Rata-rata: sekitar 59 detik per soal.
- Metode: klik manual radio/checkbox, scroll bertahap, screenshot verifikasi, drag matching. Tanpa console, inspect, atau script DOM, sesuai pilihan Yudha.

## Yang terbukti

- Claim session, batch mouse/keyboard, scroll, dan screenshot stabil untuk sesi GUI panjang.
- Shell tersembunyi v1.8.2 tidak mengganggu layar saat kerja GUI.
- Drag matching bisa berhasil, tetapi drag jarak jauh sering gagal atau mendarat di baris tengah. Relay bertahap antar baris kosong adalah workaround yang berhasil.

## Bottleneck

1. Loop screenshot penuh, baca posisi, klik, screenshot verifikasi untuk hampir tiap soal.
2. Koordinat ditebak dari gambar, bukan dari elemen UI. UI tree Firefox jatuh ke fallback Win32 dan tidak menemukan elemen halaman.
3. Drag belum punya kontrol jalur, durasi, dan titik singgah yang cukup.
4. Tidak ada metrik per aksi, jadi waktu habis di klik, scroll, screenshot, atau drag belum terukur rinci.
5. Tidak ada state pengerjaan yang bisa dilanjutkan otomatis bila sesi putus di tengah.

## Prioritas update mendatang

### P0

- API drag dengan jalur bertahap: titik awal, titik singgah, titik akhir, durasi, dan jeda tahan sebelum lepas.
- Screenshot wilayah layar, bukan selalu layar penuh, supaya baca posisi lebih cepat dan ringan.
- Klik berdasarkan teks elemen dengan OCR lokal di agent, dengan koordinat hasil OCR dikembalikan sebagai bukti.
- Metrik per aksi di laporan tugas: jumlah klik, scroll, drag, screenshot, retry, dan waktu tiap tahap.

### P1

- Aksesibilitas Firefox yang benar lewat UI Automation, supaya elemen halaman bisa dicari dan diklik berdasarkan nama.
- Live view lebih cepat untuk verifikasi visual tanpa screenshot penuh berulang.
- Deteksi layout keyboard dan DPI/scaling sebelum mengetik atau klik koordinat.

### P2

- State tugas yang bisa dilanjutkan: daftar item, status tiap item, bukti screenshot, dan titik lanjut bila sesi putus.
- Kebijakan retry terbatas per aksi, lalu berhenti dan lapor, bukan mencoba tanpa batas.

## Kesimpulan

v1.8.2 layak untuk kerja GUI nyata dan sesi panjang. Kelemahan utamanya bukan stabilitas, melainkan kecepatan dan ketepatan elemen: masih bergantung pada screenshot penuh dan koordinat gambar. Perbaikan terbesar berikutnya adalah drag bertahap, screenshot wilayah, klik teks OCR, dan metrik per aksi.
