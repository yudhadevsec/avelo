# Keamanan

Agent ini memberi full control ke laptop.
Anggap token sama seperti password administrator.

## Aturan utama

- Hanya pasang di laptop sendiri atau laptop tim yang setuju.
- Hanya pakai lewat Tailscale.
- Jangan buka port agent ke internet publik.
- Jangan commit token, config, pairing, atau log.
- Jangan kirim token master ke chat atau grup.

## Token dan pairing

Tiap laptop membuat token master sendiri.
Token tersimpan lokal dan tidak ditampilkan di menu.

Untuk agent lain, pakai menu `4. Pairing`.
Kode pairing berlaku 5 menit dan sekali pakai.
Hasil pairing adalah token client untuk agent itu.
Di laptop, token client hanya disimpan sebagai hash.

Bila token bocor, pilih `6. Rotate Token`.
Token lama dan semua pairing lama langsung hangus.
Setelah rotate, pilih `1. Start` dan pairing ulang.

## Akses jaringan

Agent bind ke IP Tailscale bila terdeteksi.
Bila tidak terdeteksi, agent hanya jalan di localhost.
Bind ke `0.0.0.0` ditolak secara bawaan.

Saat Start sebagai administrator, menu membuat firewall rule.
Rule hanya menerima TCP port agent dari jaringan Tailscale.
Config `allowed_ips` bisa dipakai untuk membatasi IP client lagi.

Percobaan token gagal dibatasi.
IP di luar allowlist ditolak.

## Admin dan session

`Start.bat` meminta UAC.
Agent jalan sebagai administrator agar bisa full control.
Itu juga berarti agent yang terhubung bisa mengubah sistem.

Satu laptop hanya punya satu session kontrol.
Agent lain mendapat respons `409` saat session sedang dipakai.
Session lepas setelah selesai atau 10 menit tidak aktif.

Setiap request harus membawa:

```text
X-Agent-Name: NamaAgent
X-Agent-Task: Tugas yang jelas
```

Nama dan tugas dipakai untuk audit.

## Log

Aksi penting ditulis ke `audit.jsonl`.
Session ditulis ke `sessions.jsonl`.
Log agent ditulis ke `agent.log` dan `startup.log`.

Log bisa berisi nama file, perintah shell, dan alamat IP.
Jangan commit atau kirim log tanpa dicek dulu.

## Stop

Cara paling cepat:

- Pilih `3. Stop`, atau
- Pilih `7. Keluar`, atau
- Tutup window menu.

Setelah stop, agent tidak bisa diakses lagi.
Nyalakan lagi hanya saat memang dibutuhkan.

## Live view dan UI automation v1.7.0

- Live view `/live` hanya untuk token valid dan session aktif.
- Input mouse, keyboard, dan batch lewat live juga butuh session aktif yang sama.
- Tetap hanya lewat Tailscale. Jangan expose port agent ke internet publik.
- Pairing tetap cara aman memberi akses: kode 5 menit, sekali pakai,
  token client hanya disimpan sebagai hash di laptop.
- Audit batch hanya mencatat jumlah dan tipe aksi. Isi teks dan value tidak ditulis ke audit.
- Accessibility tree bisa berisi nama window dan label UI. Anggap sama sensitifnya dengan screenshot.
- Value elemen password tidak dikembalikan oleh API UI.

## Task, policy, dan approval

Helper Windows jalan tersembunyi agar tidak mengganggu pemilik. Menu utama
tetap terlihat, token tetap tidak dicetak, dan audit log tetap mencatat aksi.

- Aksi hijau boleh jalan. Aksi kuning perlu approval. Aksi merah diblokir.
- Approval memakai token approval terpisah. Di disk hanya hash token yang disimpan.
- PIN approval opsional. PIN tidak disimpan plaintext, hanya hash dengan salt.
- Nama agent peminta tidak boleh menjadi nama penentu approval.
- Approval token hanya bisa diambil pemilik dari laptop ini dengan token master.
- Approval punya batas waktu. Lewat batas, approval kedaluwarsa.
- Token client punya role `owner`, `operator`, `viewer`, `auditor`
  dan scope `read`, `file`, `shell`, `gui`, `admin`.
  Viewer hanya status dan screenshot.
  Auditor hanya status, log audit, dan laporan tugas.
  Pairing lama tanpa role tetap operator full scope agar tidak putus.
- Mode izin `strict`, `balanced` bawaan, dan `free` tersimpan lokal
  di `permissions.json`. Jangan commit file itu.
  Strict meminta approval untuk kuning dan merah.
  Balanced memblokir merah. Free tetap memblokir merah.
- Approval diputuskan pemilik di menu CMD.
  Always allow hanya selama agent jalan.
  Always allow forever tersimpan sampai dicabut di menu Settings.
- Ubah mode dan cabut izin hanya dari laptop ini atau menu lokal,
  bukan dari client remote.
- Emergency stop mematikan satu token client dan session miliknya.
  Token lain tetap jalan.
- `tasks.json` dan `device-rules.json` adalah data lokal. Jangan commit.
  Laporan task bisa berisi target, bukti, dan nama screenshot. Cek sebelum kirim.
- Task tidak bisa selesai tanpa verifikasi dan bukti. Executor sukses saja tidak cukup.

Stop dan Keluar hanya menghentikan agent/watchdog yang command line-nya menunjuk folder ini. PID basi milik proses lain tidak dibunuh.
