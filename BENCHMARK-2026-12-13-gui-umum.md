# Benchmark Avelo v1.9.1 GUI umum

Laptop Pasha, 13 Desember 2026. Role owner, mode free.
Klik manual GUI, tanpa console atau inspect.
Tidak ada pengaturan diubah, file dihapus, atau form disubmit.

| Tugas | Hasil | Aksi | Waktu batch |
|---|---|---:|---:|
| File Explorer, Documents, search iso, tutup | Berhasil, percobaan kedua | 23 | 21,2 detik |
| Drag jendela drag_path 4 titik | Berhasil percobaan pertama | 4 | 6,0 detik |
| Windows Settings, System, scroll, kembali, tutup | Berhasil | 12 | 12,6 detik |
| Control Panel, Clock and Region, kembali, tutup | Berhasil | 11 | 12,5 detik |
| Firefox search, buka hasil, scroll, tab Wazuh, tutup tab | Berhasil, fokus percobaan kedua | 27 | 36,9 detik |

Total 21 batch, 77 aksi, 89,2 detik waktu batch terukur.
Angka ini termasuk pemulihan fokus jendela, jadi sebanding jujur
dengan benchmark v1.9.0 yang 69 aksi dan 89,0 detik.

Screenshot wilayah 640x360 lawan layar penuh, 3 kali ukur:
- Layar penuh rata-rata 2.750 ms, 176.221 bytes
- Wilayah rata-rata 1.535 ms, 20.279 bytes
- Wilayah 44% lebih cepat dan 88% lebih kecil

Shell aman mode free owner tanpa approval:
- whoami berhasil, exit 0
- hostname berhasil, exit 0
- pending approvals tetap 0

Catatan:
- Klik awal Explorer mengenai Firefox di belakang jendela Avelo.
  Pemulihan lewat taskbar berhasil, lalu Documents dan search iso
  menemukan 28 item.
- Klik taskbar Firefox pertama tidak memberi fokus, percobaan kedua berhasil.
- Drag jendela berhasil percobaan pertama, durasi agent 1.642 ms.
- Bottleneck tetap jeda aplikasi, web, dan screenshot verifikasi.
  Aksi klik, tombol, dan teks selesai dalam milidetik.
- Session dilepas di akhir benchmark.
