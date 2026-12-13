# Build runtime

Paket rilis berisi folder `runtime/`.
Isinya Python 3.12.8 Windows x86-64 dan dependency dari `requirements.txt`.
Pengguna tidak perlu install Python.

Folder `runtime/` tidak disimpan di Git.
Ukurannya besar dan isinya biner.

## Cara build

1. Ambil MSI resmi Python 3.12.8 dari python.org: `core`, `exe`, `lib`, `tcltk`.
2. Ekstrak MSI menjadi satu folder `runtime/`.
3. Masukkan dependency wheel ke `runtime/Lib/site-packages`.
4. Letakkan `runtime/` di samping `Start.bat`.
5. Zip folder CLI sebagai paket rilis.

## Cek paket

Sebelum rilis, pastikan:

- `runtime/python.exe` dan `runtime/pythonw.exe` ada.
- Dependency di `requirements.txt` bisa diimpor.
- `Start.bat` membuka menu.
- Start menghasilkan status `RUNNING` dan `Admin: ya`.
- Stop dan Keluar benar-benar menghentikan agent.

Jangan masukkan `runtime/`, `dist/`, token, config, pairing, state, pid,
atau log ke Git.
