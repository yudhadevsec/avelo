# Custom Playbook

Custom playbook adalah file JSON atau YAML deklaratif, seperti
IaC, untuk tuning cara Avelo bekerja di aplikasi kamu. Kamu
menulis tujuan, elemen, jalur deteksi, dan bukti berhasil.
Avelo mengikuti playbook itu dan memverifikasi hasilnya.
Custom playbook yang valid menang atas playbook inti dengan id
sama.

Dokumentasi lengkap bahasa Inggris:
[CUSTOM-PLAYBOOKS.md](CUSTOM-PLAYBOOKS.md)

## Buat Dari Nol

1. Salin `custom-playbooks/example-notepad.yaml`.
2. Ubah `metadata.id`, `name`, `app`, kata kunci, dan langkah.
3. Validasi: `agentctl playbooks --validate my-playbook.yaml`
4. Impor: `agentctl playbooks --import my-playbook.yaml`
5. Cek: `agentctl playbooks --custom`

File juga boleh diedit langsung di folder `custom-playbooks/`
di sebelah Avelo, atau folder lain lewat
`AVELO_CUSTOM_PLAYBOOKS`. Menu: Advanced Mode, Playbook,
Custom playbook saya. Saat update, folder custom disalin ke
folder versi baru.

## Struktur

```yaml
apiVersion: avelo.dev/v1
kind: Playbook
metadata:
  id: my-app
  name: My App
  version: 1.0.0
  app: My App
spec:
  keywords: [my app, buka my app]
  detection_order: [ui_tree, ocr, region_screenshot]
  tuning:
    preferred_detection: ui_tree
    retry: 2
    timeout_seconds: 60
  steps:
    - id: open
      action: Open My App
      element: My App window
      detection: ui_tree
      evidence: Window title contains My App
  success_evidence: [Screenshot, OCR text]
  notes: Minta izin pemilik sebelum aksi merusak.
```

JSON memakai field yang sama. Contoh JSON ada di
`Playbook/examples/custom-playbook.json`, skema mesin di
`Playbook/playbook.schema.json`.

## Field Wajib Dan Opsional

Wajib: `apiVersion` selalu `avelo.dev/v1`, `kind` selalu
`Playbook`, `metadata.id` huruf kecil dan tanda hubung,
`metadata.name`, `metadata.version` format `x.y.z`,
`metadata.app`, `spec.detection_order`, `spec.steps` minimal
satu, `spec.success_evidence`. Tiap langkah wajib `id` unik,
`action`, `element`, `detection`, `evidence`.

Opsional: `description`, `author`, `aliases`, `keywords`,
`window_titles`, `launch`, `tuning`, `workflows`, `notes`.
Kata kunci menentukan kapan playbook dipilih dari tugas, pakai
kata yang benar-benar kamu ucapkan.

## Tuning Elemen Dan Jalur Deteksi

Jalur deteksi: `direct` untuk API, CLI, SSH, vmrun. `cdp`
untuk Chrome dan Edge lokal. `ui_tree` untuk tombol dan field
Windows. `ocr` untuk teks terlihat. `region_screenshot` dan
`screenshot` terakhir.

Aturan tuning: jalur paling andal taruh pertama, direct
mengalahkan GUI, UI tree mengalahkan OCR. Nama elemen persis
seperti di layar. Satu aksi per langkah. Bukti harus bisa
dicek mesin: judul jendela, teks OCR, keluaran perintah, file,
status tombol. `tuning.retry` 0 sampai 5,
`timeout_seconds` 1 sampai 600.

## Validasi Dan Impor

Validasi memeriksa skema, field wajib, id langkah unik, jalur
deteksi, batas tuning, dan menolak field rahasia. File tidak
valid ditampilkan beserta masalahnya dan tidak pernah dipakai.
Impor memvalidasi dulu, nama file tujuan dari `metadata.id`,
dan tidak menimpa tanpa `--overwrite`.

API pemilik dari laptop ini: `GET /playbooks/custom`,
`POST /playbooks/custom/validate`,
`POST /playbooks/custom/import`.

## Batas Izin Dan Bukti Berhasil

Playbook adalah panduan, bukan izin. Playbook tidak bisa
menaikkan Level Akses, mengubah Jenis Izin, menyetujui aksi
berisikonya sendiri, atau melewati persetujuan pemilik.
Jangan pernah menulis password, token, secret, API key, atau
OTP di playbook, validasi menolaknya.

`success_evidence` dan `evidence` tiap langkah adalah kontrak
selesai. Avelo memverifikasi screenshot, hash wilayah, teks
OCR, UI tree, atau keluaran perintah sebelum melaporkan
berhasil. Bukti lemah membuat tuning tidak berguna.

## Troubleshooting

| Masalah | Perbaikan |
|---|---|
| Playbook tidak valid | Jalankan `--validate`, perbaiki tiap masalah |
| Playbook tidak pernah dipilih | Tambah kata tugas ke `keywords` dan `aliases` |
| Playbook salah dipilih | Hapus kata kunci terlalu umum |
| YAML error | Pakai spasi, bukan tab. Kutip teks bertanda titik dua |
| Impor sudah ada | Pakai `--overwrite` hanya bila memang mengganti |
| Klik elemen salah | Teks elemen persis, utamakan `ui_tree`, lalu `ocr` |
| Selesai terlalu cepat | Perkuat `evidence` dan `success_evidence` |

YAML yang didukung: mapping, list, list of mapping, string
dikutip, inline list, komentar, block scalar. Anchor dan tag
ditolak. Ragu, pakai JSON.
