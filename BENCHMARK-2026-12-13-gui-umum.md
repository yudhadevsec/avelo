# Benchmark Avelo v1.9 GUI umum

Tanggal: 13 Desember 2026. Laptop Pasha, Windows 11, layar 1920x1080.
Klik manual GUI saja. Tanpa console, inspect, atau script DOM.
Tidak ada pengaturan yang diubah, file yang dihapus, atau form yang disubmit.

## Hasil

| Tugas | Hasil | Aksi batch | Waktu batch | Bukti |
|---|---|---:|---:|---|
| File Explorer: buka, Documents, search, tutup | Berhasil, search kedua | 17 | 23,4 detik | benchmark-avelo-v19-explorer-search-result.jpg |
| Drag jendela Explorer dengan drag_path 4 titik | Berhasil percobaan pertama | 2 | 4,0 detik | benchmark-avelo-v19-drag-after.jpg |
| Windows Settings: buka, System, scroll, kembali, tutup | Berhasil | 13 | 15,3 detik | benchmark-avelo-v19-settings-scroll.jpg |
| Control Panel: buka, Clock and Region, kembali, tutup | Berhasil | 11 | 13,2 detik | benchmark-avelo-v19-controlpanel-category.jpg |
| Firefox: buka, search AI security, buka hasil, scroll, tab baru search Wazuh, tutup tab | Berhasil | 22 | 33,1 detik | benchmark-avelo-v19-firefox-result-scroll.jpg |

Total 21 batch, 69 aksi, 89,0 detik waktu batch terukur dari sisi client.
Waktu itu termasuk jeda tunggu yang sengaja dipasang untuk aplikasi dan halaman web.
Metrik per aksi dari agent menunjukkan klik, tombol, dan teks selesai dalam hitungan milidetik.
Sisa waktu adalah jeda tunggu dan perjalanan request lewat Tailscale.

## Screenshot wilayah lawan layar penuh

Tiga kali ukur pada layar yang sama:

| Jenis | Rata-rata waktu | Rata-rata ukuran |
|---|---:|---:|
| Layar penuh 1920x1080 | 2.608 ms | 120.265 bytes |
| Wilayah 640x360 | 1.537 ms | 16.353 bytes |

Wilayah 640x360 sekitar 41 persen lebih cepat dan 86 persen lebih kecil.
Screenshot wilayah 1280x720 yang dipakai untuk verifikasi tugas rata-rata sekitar 2,3 detik.

## Catatan jujur

1. Search pertama di File Explorer gagal karena klik kotak search tidak memberi fokus teks.
   Percobaan kedua dengan Ctrl+E berhasil dan menemukan 4 hasil.
2. Drag jendela berhasil percobaan pertama dengan drag_path 4 titik singgah, durasi agent 1.749 ms.
   Di v1.8.2 drag matching jarak jauh sering gagal dan perlu relay manual antar baris.
3. Bottleneck terbesar bukan aksi agent, melainkan screenshot verifikasi dan jeda tunggu aplikasi.
   Screenshot wilayah memotong keduanya secara nyata.
4. Dibanding v1.8.2, v1.9 lebih cepat untuk verifikasi dan lebih andal untuk drag.
   Klik dan ketik sendiri tidak berubah banyak, karena memang sudah cepat.
5. Session dilepas di akhir. Agent tetap berjalan di laptop Pasha.
