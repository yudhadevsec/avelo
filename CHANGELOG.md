# Changelog

## 1.9.0

Produk berganti nama menjadi Avelo.
Nama sebelumnya: Agent Remote Controller.
Repo: `avelo`.

Baru:

- Aksi `drag_path` di batch: drag bertahap lewat titik singgah,
  dengan durasi dan jeda tahan. Tombol mouse selalu dilepas.
- Screenshot wilayah: `GET /screenshot?x=0&y=300&width=1280&height=500`.
  Header respons membawa wilayah dan ukuran layar penuh.
- Metrik per aksi di hasil batch dan laporan tugas:
  jumlah, waktu, retry, dan gagal per jenis aksi.
- Item tugas bisa dilanjutkan: status per item, bukti wajib untuk
  item `done`, titik lanjut di ringkasan item.
- Retry per aksi dibatasi maksimal 2 kali.
- MCP adapter `avelo_mcp.py`: status, claim, release, screenshot,
  batch, dan shell lewat MCP stdio.
- Client helper dapat `screenshot_region`, `shell`, dan helper item tugas.
- Token client dibaca dari `AVELO_TOKEN`.
  `AGENT_REMOTE_TOKEN` tetap diterima.

Belum ada:

- Klik teks OCR. Tidak ada mesin OCR offline tanpa installer
  terpisah di bundle ini. Endpoint `/ui/find-text` dan
  `/ui/click-text` menjawab 501. Turun ke v1.9.1.

Keamanan sama seperti 1.8.2: pairing, scoped token, policy,
approval, verifier, watchdog cleanup, shell tersembunyi.

## 1.8.2

- Stop dan Keluar membersihkan watchdog dan agent milik folder ini.
  Folder bisa dihapus setelah keluar.

## 1.8.1

- Helper Windows jalan tersembunyi, tanpa jendela console berulang.
- Endpoint success menerima alias `message` dan `detail`.

## 1.8.0

- Task queue, policy hijau kuning merah, approval, checkpoint,
  watchdog, verifier, laporan otomatis, scoped token, device rules.

## 1.7.0

- Live view WebSocket, batch action, accessibility tree,
  tunggu UI, client helper Python.

## 1.6.0

- Versi CLI pertama. Menu Start, Status, Stop, Pairing, Logs,
  Rotate Token, Keluar. Runtime Python dibundel di zip.
