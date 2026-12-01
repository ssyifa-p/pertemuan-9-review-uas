# Pertemuan 9 · Latihan Review UAS · Pemrograman Komputer 2

Halaman statis untuk GitHub Pages. Kode praktikan dinilai di browser mereka sendiri (Pyodide + sql.js + tkinter tiruan), lalu tombol **Kumpulkan** menyimpan NPM, nama, kode, dan nilai ke Supabase. Tab **Rekap nilai** dipakai asisten untuk login, menilai ulang kode yang tersimpan, dan mengunduh CSV.

| File | Isi |
|---|---|
| `index.html` | Halaman praktikan dan rekap asisten |
| `grader.py` | Pengujian soal 1–5 (`VERSI` harus sama dengan `VERSI` di `index.html`) |
| `faketk.py` | tkinter tiruan untuk menilai soal 5 tanpa jendela |
| `sqlite3_shim.py` | modul `sqlite3` di atas sql.js |
| `config.js` | Project URL dan anon/publishable key Supabase |
| `supabase.sql` | Tabel `pengumpulan` dan `asisten` beserta Row Level Security |

## Menyiapkan Supabase

1. Buat project di Supabase.
2. SQL Editor → tempel isi `supabase.sql` → ganti `GANTI_DENGAN_EMAIL_ASISTEN` → Run.
3. Authentication → Users → Add user (email yang sama, beri password). Matikan pendaftaran publik di Authentication → Sign In / Providers → "Allow new users to sign up".
4. Isi `config.js` dengan Project URL dan anon/publishable key (Project Settings → API). Jangan pernah menaruh `service_role` / secret key di repo ini.

## Mengubah grader

Ubah `grader.py`, naikkan `VERSI` di `grader.py` dan `index.html` (nilai yang sama), lalu push. Rekap otomatis menilai ulang semua pengumpulan dengan versi baru.

Catatan: karena penilaian berjalan di browser, isi `grader.py` (termasuk data uji) bisa dibaca siapa saja yang membuka halaman ini. Nilai di rekap selalu dihitung ulang dari kode yang tersimpan, jadi nilai yang dikirim browser tidak dipakai mentah-mentah.
