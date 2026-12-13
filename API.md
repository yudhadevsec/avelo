# API Avelo

HTTP API biasa. Tidak terikat layanan tertentu.
Agent lain, script, dan aplikasi bisa memakainya.
Client MCP bisa memakai `avelo_mcp.py`, lihat bagian MCP adapter.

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
| GET | `/screenshot?quality=70` | Screenshot JPEG, bisa wilayah |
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

## v1.7.0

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

Tipe aksi: `mouse`, `drag_path`, `keyboard`, `text`, `keys`, `wait_ms`,
`wait_ui`, `click_element`, `set_value`, `invoke_element`.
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
`AVELO_TOKEN`. `AGENT_REMOTE_TOKEN` tetap diterima.

## Baru di v1.9.1

### RBAC

Token client punya `role` dan `scope`.
Pairing menentukan role:

```json
{"minutes":5,"role":"viewer"}
```

Role dan kemampuan:

| Role | Boleh |
|---|---|
| `viewer` | Status dan screenshot saja |
| `auditor` | Status, log audit `GET /audit`, laporan tugas |
| `operator` | GUI dan shell sesuai scope |
| `owner` | Penuh, atur izin dan token |

Scope bawaan viewer dan auditor adalah `read`.
Scope tidak boleh melewati batas role.
Token lama tanpa role tetap operator full scope.
Respons pairing dan `/status` membawa `role`.
`GET /tokens` membawa role tiap client, hanya untuk owner.

### Mode izin

Mode tersimpan lokal di `permissions.json`.
Bawaan: `balanced`.

| Mode | Hijau | Kuning | Merah |
|---|---|---|---|
| `strict` | Bebas | Approval | Approval |
| `balanced` | Bebas | Approval | Diblokir |
| `free` | Bebas | Bebas dalam scope | Diblokir |

Aksi kontrol langsung operator mengikuti mode ini:
mouse, keyboard, batch, klik UI, shell, launch aplikasi,
kill proses, kontrol service, upload file, stop agent.
Owner dengan token master bebas.

Bila perlu approval, respons `403`:

```json
{"detail":{"error":"approval_required","approval_id":"approval-...",
"mode":"balanced","role":"operator","action_type":"shell","level":"yellow"}}
```

Pemilik memutuskan di menu CMD `9. Approval`.
Setelah Allow once, coba aksi yang sama sekali lagi.
Always allow berlaku untuk role dan jenis aksi itu
selama agent berjalan.
Always allow forever tersimpan permanen sampai dicabut.
Di mode strict, always allow tidak tersedia.

### Settings dan approval lokal

| Method | Endpoint | Syarat |
|---|---|---|
| GET | `/settings` | Owner atau token admin |
| POST | `/settings/mode` | Loopback token master |
| POST | `/settings/revoke-forever` | Loopback token master |
| POST | `/settings/clear-session` | Loopback token master |
| GET | `/approvals/pending` | Loopback token master |
| POST | `/approvals/{id}/decide-local` | Loopback token master |
| GET | `/audit?limit=100` | Role auditor atau owner |

Ubah mode:

```json
{"mode":"strict"}
```

Cabut satu izin forever:

```json
{"role":"operator","action_type":"shell"}
```

Cabut semua: `{"all":true}`.

Keputusan approval lokal dari menu CMD:

```json
{"decision":"always_allow_forever","decided_by":"Owner","pin":""}
```

Nilai `decision`: `allow_once`, `always_allow`,
`always_allow_forever`, `deny`.
Bentuk lama `approved: true` dan `approved: false`
tetap diterima di endpoint decide biasa.
Tidak bisa menyetujui permintaan sendiri.
Approval kedaluwarsa tetap berlaku.
Semua keputusan dan perubahan setting masuk audit.

Menu CMD:

```text
8. Settings
9. Approval
```

Settings memilih mode, melihat dan mencabut izin forever,
membersihkan izin session, dan melihat role token client.
Approval menampilkan tugas, aksi, peminta, role, sisa waktu,
lalu pilihan Allow once, Always allow,
Always allow forever, Deny.

## Baru di v1.9.0

### Screenshot wilayah

```text
GET /screenshot?quality=70&x=0&y=300&width=1280&height=500
```

Tanpa `x`, `y`, `width`, `height`: layar penuh, seperti sebelumnya.
Wilayah dipotong ke batas layar. Wilayah kosong ditolak 400.
Header respons: `X-Screenshot-X`, `X-Screenshot-Y`,
`X-Screenshot-Width`, `X-Screenshot-Height`,
`X-Screen-Width`, `X-Screen-Height`.
Koordinat layar = koordinat gambar + X dan Y wilayah.

### Drag bertahap

Aksi `drag_path` di `POST /actions/batch`:

```json
{"type":"drag_path",
 "points":[[400,300],[400,420],[700,420],[700,300]],
 "duration_ms":900,"hold_start_ms":150,"hold_end_ms":250,"steps":40}
```

Titik 2 sampai 12, semua di dalam layar.
Durasi maks 30000 ms, jeda tahan maks 5000 ms, langkah maks 400.
Gerakan dibagi rata per ruas. Tombol mouse selalu dilepas,
termasuk saat error. Hasil berisi titik awal, titik akhir,
jumlah titik, dan durasi nyata.

### Metrik per aksi

Hasil batch membawa `metrics`: total waktu dan ringkasan per jenis
aksi berisi `count`, `ms`, `retries`, `failed`.
Aksi boleh membawa `retries` 0 sampai 2.
Bila batch membawa `task_id`, metrik dicatat ke tugas itu dan
muncul sebagai tabel di laporan tugas.
Metrik tidak berisi teks ketikan, isi layar, atau token.

### Item tugas

Buat tugas dengan daftar item, atau pasang lewat endpoint item:

| Method | Endpoint | Isi |
|---|---|---|
| POST | `/tasks/{id}/items` | Pasang daftar item |
| POST | `/tasks/{id}/items/{item_id}` | Ubah status item |
| POST | `/tasks/{id}/metrics` | Catat metrik ke tugas |

Status item: `pending`, `running`, `done`, `failed`, `skipped`.
Item `done` wajib punya `evidence`.
Detail tugas membawa `items_summary`: sisa item dan item berikutnya.
Item `done` tidak diulang saat tugas dilanjutkan.
Tugas tidak bisa `complete` selama masih ada item belum selesai.

```json
{"items":[{"id":"q1","label":"Soal 1"},{"id":"q2","label":"Soal 2"}]}
```

```json
{"status":"done","evidence":"screenshot-q1.jpg"}
```

### Klik teks OCR

`POST /ui/find-text` dan `POST /ui/click-text` ada, tetapi
menjawab 501 di v1.9.1. Tidak ada mesin OCR offline tanpa installer
terpisah di bundle ini. Fitur menunggu mesin OCR offline yang bersih.
Pakai screenshot wilayah dan klik koordinat, atau klik elemen UI.

### MCP adapter

`avelo_mcp.py` adalah server MCP stdio yang membungkus API ini.
Tools: `avelo_status`, `avelo_claim`, `avelo_release`,
`avelo_screenshot`, `avelo_batch`, `avelo_shell`.

```bash
AVELO_URL=http://100.x.x.x:8765 AVELO_TOKEN=<token> python avelo_mcp.py
```

Token tetap wajib. Session dan scope token tetap berlaku di agent.
Adapter tidak mencetak token.

## v1.8.2

Menu `3. Stop` dan `7. Keluar` menghentikan watchdog dan agent milik
folder ini, menunggu keduanya mati, lalu memverifikasi tidak ada proses
helper tersisa. Bila masih ada sisa, menu menyebut role dan PID-nya.

## v1.8.1

Perintah `/shell` dan helper Windows lain jalan tanpa jendela console.
Menu utama pemilik tetap terlihat. Endpoint success menerima
`{"message": "...", "evidence": "..."}` dan alias `detail` untuk
`evidence`, selain bentuk `title` dan `evidence`.

## Fitur v1.8

### Task queue

| Method | Endpoint | Isi |
|---|---|---|
| POST | `/tasks` | Buat task baru, status awal `queued` |
| GET | `/tasks` | Daftar task, bisa filter `?status=running` |
| GET | `/tasks/live-status` | Task aktif, antrean, hitungan status, heartbeat basi |
| GET | `/tasks/{id}` | Detail task |
| POST | `/tasks/{id}/start` | Mulai task |
| POST | `/tasks/{id}/heartbeat` | Langkah aktif, error, screenshot, timeout step |
| POST | `/tasks/{id}/success` | Catat keberhasilan dan bukti |
| POST | `/tasks/{id}/failure` | Catat kegagalan dan penyebab |
| POST | `/tasks/{id}/checkpoint` | Catat snapshot atau backup sebelum aksi berisiko |
| POST | `/tasks/{id}/verify` | Kirim hasil verifikasi dan bukti |
| POST | `/tasks/{id}/complete` | Selesaikan task, wajib verifikasi lulus |
| POST | `/tasks/{id}/fail` | Tandai task gagal |
| POST | `/tasks/{id}/stop` | Hentikan task, butuh scope admin |
| GET | `/tasks/{id}/report` | Laporan task dalam Markdown |
| POST | `/tasks/watchdog/check` | Jalankan cek watchdog manual, butuh scope admin |
| GET | `/device-rules` | Aturan perangkat yang dimuat |

Contoh buat task:

```json
{
  "goal": "Install Wazuh agent DC",
  "target": "WS1-DC",
  "timeout_seconds": 1800,
  "completion_condition": "dc-vlan50 Active di Wazuh manager",
  "checkpoint_hook": "snapshot before-wazuh-agent",
  "screenshot_before": "before.jpg"
}
```

Heartbeat:

```json
{"active_step":"Install MSI","screenshot":"install.jpg","step_timeout_seconds":600}
```

Verifikasi:

```json
{"passed":true,"evidence":"dc-vlan50 Active","method":"agent_control -l"}
```

Tanpa verifikasi lulus dan bukti, `/complete` ditolak.

### Policy dan approval

Minta approval untuk aksi kuning:

```json
{
  "action": {"type":"services.control","command":"restart service WazuhSvc"},
  "requested_by": "Connor",
  "expires_in_seconds": 900
}
```

Endpoint: `POST /tasks/{id}/approvals`

- Hijau: respons `approval_required: false`.
- Kuning: task masuk `waiting_approval`.
- Merah: ditolak `403`.

Pemilik mengambil approval token dari laptop ini:

```text
POST /approvals/{approval_id}/token
Authorization: Bearer <token master>
```

Endpoint ini hanya menerima loopback dan token master.
Executor tidak menerima approval token dari endpoint request approval.

Keputusan approval:

```json
{
  "approval_token": "<token approval>",
  "approved": true,
  "decided_by": "Owner",
  "pin": "<pin bila dipasang>"
}
```

Endpoint: `POST /approvals/{approval_id}/decide`

Nama `decided_by` tidak boleh sama dengan peminta.
PIN dipasang pemilik dari laptop ini lewat `POST /approval/pin`
dengan token master. PIN hanya disimpan sebagai hash dengan salt.

### Scope token dan emergency stop

Pairing bisa membatasi scope:

```json
{"minutes":5,"scopes":["read","gui"]}
```

Scope yang dikenal: `read`, `file`, `shell`, `gui`, `admin`.
Scope `admin` mencakup semua. Pairing lama tanpa scope tetap full scope.

| Method | Endpoint | Isi |
|---|---|---|
| GET | `/tokens` | Daftar token client tanpa hash, butuh scope admin |
| POST | `/tokens/{client_id}/emergency-stop` | Matikan satu token client, butuh scope admin |

### Aturan perangkat

Salin `device-rules.example.json` menjadi `device-rules.json`, lalu sesuaikan.
Aturan dimuat ke task baru dan laporan akhir.
