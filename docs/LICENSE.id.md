# Lisensi Avelo

Avelo jalan tanpa key sebagai **Free**. Licence key membuka
**Pro** atau **Team** lewat server lisensi di
`https://licenseavelo.tamadev.biz.id`.

## Tier

Free, tanpa key:

- Remote Dasar. Lihat layar dan kendalikan mouse serta keyboard.
- Pairing Dasar. Hubungkan agent dengan kode sekali pakai.
- Playbook Inti. Panduan bawaan aplikasi umum, diunduh saat
  dibutuhkan.

Pro menambah:

- OCR Klik Teks. Temukan teks di layar, lalu klik teks itu.
- Deteksi Berlapis. Cari elemen lewat UI tree, OCR, lalu
  screenshot wilayah.
- Custom Playbook. Buat, validasi, dan impor playbook sendiri.
- Dashboard Pemilik. Pantau status, tugas, dan izin dari halaman
  lokal.
- Update Prioritas. Cek update dan tukar versi langsung dari
  menu.
- Audit Akses Penuh. Catatan lengkap aksi agent dan keputusan
  izin.

Team menambah Playbook Tim, untuk berbagi playbook kerja tim.
Team memakai satu key per anggota, terikat ke laptop anggota
itu. Bila server mengirim nama tim, nama anggota, seat, dan
seat terpakai serta total, menu Lisensi menampilkannya.
Playbook bersama ada di `team-playbooks/`, atau folder yang
ditunjuk `AVELO_TEAM_PLAYBOOKS` bila tim berbagi satu folder.

Menu Lisensi menampilkan tiap fitur aktif dengan penjelasannya.
Fitur Pro yang belum aktif berlabel bintang PRO ungu cerah,
fitur Team berlabel bintang TEAM oranye cerah. Label hilang
setelah fitur aktif.

Trial tester adalah Pro 30 hari di satu laptop. Setelah trial,
atau bila key dicabut, Avelo turun ke Free. Data dan pairing
tidak dihapus.

## Aktivasi

Buka menu **Lisensi** di Easy Mode atau Advanced Mode, pilih
**Masukkan licence key**, lalu tempel key. Formatnya
`AVELO-XXXX-XXXX-XXXX`. Tempel atau ketik dengan atau tanpa
strip, ber-spasi, huruf kecil atau besar: strip muncul otomatis
antar kelompok, satu bintang tampil per karakter dengan hitungan
seperti `(17/17)`, dan isi key tidak pernah ditampilkan. Panjang
yang salah ditolak lokal dengan hitungan yang masuk, tidak ada
yang terkirim. Atau jalankan:

```text
agentctl license activate
```

Key terikat ke laptop ini. Key yang sama di laptop lain ditolak.
Pakai **Lepas ikatan laptop ini** di menu Lisensi, atau
`agentctl license deactivate`, sebelum memindahkan key.

## Cara kerja

- Avelo hanya mengirim hash identitas laptop, bukan data mesin
  mentah.
- Server memberi token bertanda tangan. Avelo memverifikasi tanda
  tangan lokal dengan public key bawaan dan menolak signature
  salah, token kedaluwarsa, tier tidak dikenal, atau token laptop
  lain.
- Avelo validasi online saat start dan berkala. Offline, Pro
  tetap jalan sampai tanggal offline di menu Lisensi, lalu turun
  ke Free sampai bisa validasi online lagi.
- Key dan token disimpan di folder config pengguna
  (`%LOCALAPPDATA%\Avelo\license.json` di Windows), di luar folder
  instalasi, jadi tidak tertimpa update zip.
- Key dan token tidak pernah ditampilkan di menu, status, atau log.

## Cek status

```text
agentctl license
```

Menu Lisensi menampilkan tier, fitur, masa berlaku, tanggal
offline, dan laptop terikat.
Header menampilkan Account Free, Pro ungu cerah, atau Team oranye cerah. Menu Pro ditandai ★ PRO dan label hilang setelah aktif. Bila Free memilihnya, Avelo menampilkan pesan khusus Pro dan langkah berikutnya. Bila server mengirim nama pemilik, menu menyapa nama itu setelah aktivasi. Nama tetap lokal dan tidak ada di status lisensi API.

Trial Pro: menu Lisensi pilihan 4, atau
`agentctl license trial --email kamu@example.com`.
Client mengirim email dan device hash ke `POST /v1/trial`.
Server memutuskan satu trial per device dan email. Tidak
ada timer lokal. Bila server belum menyediakan trial,
client melaporkan `trial_unavailable` dengan jujur.
