# API

Agent ini memakai HTTP API biasa.
Tidak terikat Muse atau layanan tertentu.
Agent lain, script, dan aplikasi bisa memakainya.

Syarat:

- Berada di tailnet yang sama.
- Punya token hasil pairing atau token master yang sah.
- Mengirim nama agent dan tugas di header.

## Alamat

```text
http://<tailscale-ip>:8765
```

Contoh di dokumen ini memakai `100.x.x.x`.
Ganti dengan alamat Tailscale laptop tujuan.

## Header

```text
Authorization: Bearer <token>
X-Agent-Name: NamaAgent
X-Agent-Task: Tugas yang sedang dikerjakan
```

Token tidak boleh ditulis di repo, log, atau chat umum.

## Pairing

Pemilik laptop memilih `4. Pairing` di menu.
Kode berlaku 5 menit dan hanya bisa dipakai sekali.

Tukar kode menjadi token client:

```bash
curl -X POST http://100.x.x.x:8765/pair/redeem \
  -H "Content-Type: application/json" \
  -d '{"code":"ABCD-EFGH","client_name":"NamaAgent"}'
```

Respons berisi `token`.
Simpan token itu di tempat aman.
Token client tidak bisa membuat kode pairing baru.

## Session

Satu laptop hanya bisa dikendalikan satu agent dalam satu waktu.

Claim session sebelum mengubah laptop:

```bash
curl -X POST http://100.x.x.x:8765/session/claim \
  -H "Authorization: Bearer <token>" \
  -H "X-Agent-Name: NamaAgent" \
  -H "X-Agent-Task: Cek lab" \
  -H "Content-Type: application/json" \
  -d '{"agent":"NamaAgent","task":"Cek lab"}'
```

Bila laptop sedang dipakai agent lain, responsnya `409`.
Tunggu session selesai. Jangan memaksa.

Kirim heartbeat untuk tugas yang lama:

```json
{"agent":"NamaAgent"}
```

Endpoint: `POST /session/heartbeat`

Lepas session setelah selesai:

```json
{"agent":"NamaAgent","reason":"Tugas selesai"}
```

Endpoint: `POST /session/release`

Session lepas otomatis setelah 10 menit tidak aktif.

## Endpoint baca

Endpoint ini butuh token, tetapi tidak butuh session.

| Method | Endpoint | Isi |
|---|---|---|
| GET | `/health` | Versi, hostname, admin, uptime |
| GET | `/status` | Status agent, layar, alamat, session |
| GET | `/inventory` | OS, CPU, RAM, disk, service, proses VM |
| GET | `/processes?limit=100` | Daftar proses |
| GET | `/services?limit=100` | Daftar service |
| GET | `/screenshot?quality=70` | Screenshot JPEG |
| GET | `/sessions` | Session aktif dan riwayat singkat |
| GET | `/update-check` | Cek versi lokal |
| GET | `/files?path=<path>` | Isi folder yang diizinkan |
| GET | `/files/download?path=<path>` | Unduh file |
| POST | `/network/diagnose` | Cek IP, DNS, ping, dan TCP |

Contoh cek jaringan:

```json
{"target":"192.168.80.10","port":53}
```

`target` dan `port` boleh dikosongkan.
Tanpa target, respons hanya berisi info jaringan laptop.

Folder file bawaan: Documents, Downloads, dan Desktop.
Path di luar folder yang diizinkan ditolak.

## Endpoint kontrol

Endpoint ini butuh token dan session aktif.

| Method | Endpoint | Isi |
|---|---|---|
| POST | `/mouse` | Gerak, klik, scroll, drag |
| POST | `/keyboard` | Ketik teks atau tombol |
| POST | `/shell` | Jalankan PowerShell |
| POST | `/apps/launch` | Buka aplikasi |
| POST | `/processes/kill` | Hentikan proses |
| POST | `/services/control` | Start, stop, restart service |
| POST | `/files/upload?path=<folder>` | Unggah file, maks 50 MB |
| POST | `/agent/stop` | Hentikan agent |

### Mouse

Gerak saja:

```json
{"x":960,"y":540}
```

Klik kiri:

```json
{"x":960,"y":540,"click":"left"}
```

Nilai `click`: `left`, `right`, `middle`, atau `double`.

Scroll:

```json
{"scroll":-3}
```

Drag dari titik awal ke titik akhir:

```json
{"x":400,"y":300,"drag_x":800,"drag_y":300}
```

### Keyboard

Ketik teks:

```json
{"text":"File Explorer"}
```

Tekan tombol:

```json
{"keys":["enter"]}
```

Kombinasi tombol:

```json
{"keys":["ctrl","s"]}
```

Tombol khusus yang didukung:
`enter`, `tab`, `esc`, `escape`, `space`, `backspace`, `delete`,
`up`, `down`, `left`, `right`, `home`, `end`, `pageup`, `pagedown`,
`insert`, `f1` sampai `f12`, `ctrl`, `alt`, `shift`, dan `win`.
Satu huruf atau angka juga bisa dipakai, misalnya `a` atau `1`.

### Shell

```json
{"command":"Get-ComputerInfo | Select-Object CsName,OsName","timeout":30}
```

`timeout` dalam detik, dari 1 sampai 300.
Output dibatasi 20.000 karakter.
Beberapa perintah rusak yang jelas diblokir, tetapi shell tetap full control.
Pakai hanya untuk tugas yang disetujui pemilik laptop.

### Aplikasi, proses, dan service

Buka aplikasi:

```json
{"name":"notepad.exe","args":""}
```

Hentikan proses:

```json
{"pid":1234}
```

Kontrol service:

```json
{"name":"Spooler","action":"restart"}
```

Nilai `action`: `start`, `stop`, atau `restart`.

### Upload file

```bash
curl -X POST "http://100.x.x.x:8765/files/upload?path=C:/Users/Nama/Downloads" \
  -H "Authorization: Bearer <token>" \
  -H "X-Agent-Name: NamaAgent" \
  -H "X-Agent-Task: Unggah file lab" \
  -F "file=@contoh.txt"
```

Folder tujuan harus ada di folder yang diizinkan.

## Contoh Python

```python
import requests

base = "http://100.x.x.x:8765"
headers = {
    "Authorization": "Bearer <token>",
    "X-Agent-Name": "NamaAgent",
    "X-Agent-Task": "Cek status laptop",
}

status = requests.get(base + "/status", headers=headers, timeout=10)
status.raise_for_status()
print(status.json()["hostname"], status.json()["is_admin"])
```

Untuk kontrol, claim session dulu, lakukan aksi, lalu release.

## Baru di v1.7.0

### Live view WebSocket

```text
ws://100.x.x.x:8765/live?fps=8&quality=55&agent=NamaAgent
```

- `fps`: 1 sampai 15, bawaan 8.
- `quality`: 10 sampai 95, bawaan 55.
- Token dari header `Authorization: Bearer <token>` atau query `token` untuk kompatibilitas.
- Live view hanya jalan bila token valid dan session aktif milik agent yang sama.
- Server kirim JSON `hello`, lalu pasangan JSON `frame_meta` dan binary JPEG.
- Frame hanya dikirim saat hash layar berubah. JSON `heartbeat` dikirim tiap 5 detik.
- Client boleh kirim `{"type":"ping"}`, `{"type":"mouse",...}`,
  `{"type":"keyboard",...}`, atau batch di bawah.

```json
{"type":"batch","stop_on_error":true,"actions":[
  {"type":"click_element","name_contains":"Apply"},
  {"type":"wait_ui","screen_stable_ms":500,"timeout_ms":5000}
]}
```

### Batch action

Endpoint: `POST /actions/batch`. Butuh token dan session aktif.

```json
{
  "stop_on_error": true,
  "actions": [
    {"type":"click_element","name_contains":"Subnet mask"},
    {"type":"keys","keys":["ctrl","a"]},
    {"type":"text","value":"255.255.255.224"},
    {"type":"click_element","name_contains":"Apply"},
    {"type":"wait_ui","screen_stable_ms":500,"timeout_ms":5000}
  ]
}
```

Tipe aksi: `mouse`, `keyboard`, `text`, `keys`, `wait_ms`, `wait_ui`,
`click_element`, `set_value`, `invoke_element`.
Hasil berisi status tiap aksi. Audit hanya mencatat jumlah dan tipe aksi,
bukan isi teks yang diketik.

### Accessibility tree

Semua endpoint UI butuh token dan session aktif.

| Method | Endpoint | Isi |
|---|---|---|
| GET | `/ui/tree?max_depth=6&max_elements=500&window_title=` | Tree elemen UI |
| POST | `/ui/find` | Cari elemen by name, automation_id, role, class, window |
| POST | `/ui/click` | Klik elemen hasil find, koordinat dihitung internal agent |
| POST | `/ui/set-value` | Isi value elemen, misalnya field teks |
| POST | `/ui/invoke` | Invoke tombol atau elemen yang mendukung InvokePattern |
| POST | `/ui/wait` | Tunggu window, elemen, atau layar stabil |

Contoh cari dan klik tombol:

```json
{"name_contains":"Apply","window_title":"Virtual Network Editor"}
```

Contoh set value:

```json
{"name_contains":"Subnet mask","value":"255.255.255.224"}
```

Contoh tunggu UI:

```json
{"window_title_contains":"Virtual Network Editor","timeout_ms":10000}
```

```json
{"element_name_contains":"Apply","timeout_ms":10000,"poll_ms":250}
```

```json
{"screen_stable_ms":500,"timeout_ms":10000}
```

Element berisi `id`, `name`, `role`, `class_name`, `automation_id`, `rect`,
`center`, `enabled`, `visible`, `value`, `depth`, dan `window_title`.
Value password tidak dikembalikan.

Jalur utama memakai Windows UI Automation bawaan Windows.
Bila UIA gagal atau tree kosong, agent memakai fallback Win32
`EnumWindows` dan `EnumChildWindows`. Fallback hanya melihat control HWND
klasik. Aplikasi XAML, Electron, dan canvas bisa tidak terlihat lengkap;
untuk itu screenshot dan koordinat tetap jadi fallback terakhir.

### Client helper Python

File `connor_client.py` menyediakan `connect`, `claim`, `screenshot`,
`live_frames`, `batch`, `ui_tree`, `find`, `click_element`, `set_value`,
`invoke_element`, dan `wait_ui`. Token dibaca dari argumen atau environment
`AGENT_REMOTE_TOKEN`.
