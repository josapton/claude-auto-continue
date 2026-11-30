# Claude Auto Continue

Utilitas lokal untuk memantau Claude Desktop dan mencoba menekan tombol **Continue** ketika pemberitahuan batas penggunaan terlihat dan tombolnya aktif. Skrip terus berjalan setelah klik, tetapi menahan klik berulang sampai pemberitahuan hilang.

Skrip hanya berinteraksi dengan antarmuka desktop: tidak memakai API Claude, tidak mengirim pesan baru, dan tidak melewati batas penggunaan. Claude tetap menentukan kapan penggunaan tersedia kembali. Setelah Continue ditekan, Claude dapat melanjutkan pekerjaan percakapan, jadi gunakan hanya untuk percakapan yang memang ingin diteruskan.

## Dukungan platform

| Platform | Skrip | Metode aksesibilitas |
| --- | --- | --- |
| Windows | `AutoContinue.ps1` | Windows UI Automation |
| macOS | `auto_continue.py` | AppleScript / System Events |
| Linux | `auto_continue.py` | AT-SPI |

`auto_continue.py` saat ini **tidak mendukung Windows**. Aksesibilitas Claude Desktop dapat berbeda berdasarkan versi aplikasi dan sistem desktop. Jika pemberitahuan atau tombol tidak diekspos oleh aksesibilitas, skrip tidak akan menemukan kontrol yang cocok.

## Windows

1. Buka Claude Desktop dan biarkan percakapan yang dijeda tetap terbuka.
2. Buka PowerShell di folder proyek ini.
3. Jalankan:

   ```powershell
   .\AutoContinue.ps1
   ```

Jika kebijakan eksekusi PowerShell memblokir skrip, jalankan hanya untuk proses tersebut:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\AutoContinue.ps1
```

Pemeriksaan berjalan setiap 30 detik. Hentikan dengan `Ctrl+C`. Atur interval, misalnya menjadi 60 detik, menggunakan `-CheckIntervalSeconds 60`. Jalankan satu pemeriksaan dengan `-Once`; gunakan `-Once -WhatIf` untuk pemeriksaan tanpa klik.

## macOS

1. Buka Claude Desktop dan biarkan percakapan yang dijeda tetap terbuka.
2. Beri aplikasi terminal yang digunakan (misalnya Terminal atau iTerm) izin **Accessibility** dan **Automation** di **System Settings → Privacy & Security**. macOS mungkin meminta izin saat pemeriksaan pertama.
3. Dari folder proyek, jalankan:

   ```sh
   python3 auto_continue.py
   ```

Pemeriksaan berjalan setiap 30 detik dan dapat dihentikan dengan `Ctrl+C`.

## Linux

Skrip menggunakan AT-SPI. Pada Debian/Ubuntu, pasang dependensinya dengan:

```sh
sudo apt install python3-pyatspi gir1.2-atspi-2.0
```

Pastikan Claude Desktop dan terminal berjalan pada sesi desktop grafis yang sama, lalu jalankan:

```sh
python3 auto_continue.py
```

Jika distribusi Anda tidak menyediakan nama paket tersebut, pasang binding Python AT-SPI sesuai dokumentasi distribusi. Dukungan juga bergantung pada desktop dan sesi grafis yang digunakan.

## Opsi macOS dan Linux

```sh
python3 auto_continue.py --once
python3 auto_continue.py --dry-run
python3 auto_continue.py --interval 60
```

- `--once`: lakukan satu pemeriksaan lalu keluar.
- `--dry-run`: laporkan tombol aktif yang cocok tanpa mengekliknya.
- `--interval 60`: periksa setiap 60 detik (nilai yang diterima: 1–3600).
- `--verbose`: tampilkan detail masalah saat membaca pohon aksesibilitas.

## Batasan dan status pengujian

- Skrip memerlukan Claude Desktop tetap terbuka; sesi terkunci, komputer tertidur, atau perubahan antarmuka dapat mencegah pemeriksaan/klik.
- Skrip hanya mengeklik tombol **Continue** yang cocok dan aktif. Jika tombol nonaktif atau ada beberapa kandidat, skrip tidak mengekliknya.
- Pada Windows, sintaks PowerShell dan pemeriksaan aman telah dijalankan; klik nyata belum diverifikasi.
- Python telah diperiksa sintaksnya dan alur Linux diuji dengan simulasi AT-SPI di Windows. Backend macOS dan Linux belum diuji pada sistem operasi aslinya.

Lihat [LICENSE](./LICENSE) untuk ketentuan penggunaan.
