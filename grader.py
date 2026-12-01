"""Autograder latihan review UAS Pemrograman Komputer 2 (Soal 1-5).

Dipakai di halaman web (Pyodide) dan bisa dijalankan langsung:

    python grader.py s1 bioskop.py
    python grader.py s4 db_perpus.py main.py -v

Yang dinilai perilakunya: grader memanggil class dan fungsi praktikan dengan
data uji milik grader (bukan data di lembar soal), lalu memeriksa hasilnya.
"""

import ast
import builtins
import copy
import importlib
import io
import json
import os
import re
import runpy
import shutil
import sqlite3
import sys
import tempfile
import time

VERSI = "2026-12-01"
LINE_LIMIT = 300_000

SOAL = {
    "s1": {"judul": "OOP: Sistem Bioskop", "file": ["bioskop.py"], "modul": "bioskop"},
    "s2": {"judul": "Functional Programming: Laporan Kedai Kopi", "file": ["kopi_fp.py"], "modul": "kopi_fp"},
    "s3": {"judul": "Algoritma & Exception: Statistik Nilai", "file": ["statistik_nilai.py"], "modul": "statistik_nilai"},
    "s4": {"judul": "Database & Modul: Perpustakaan", "file": ["db_perpus.py", "main.py"], "modul": "db_perpus"},
    "s5": {"judul": "Tkinter: Kasir Mini", "file": ["kasir.py"], "modul": "kasir"},
}

_connect_asli = sqlite3.connect
_DIR_GRADER = os.path.dirname(os.path.abspath(__file__))
if _DIR_GRADER not in sys.path:
    sys.path.append(_DIR_GRADER)           # supaya faketk.py (satu folder dengan grader) bisa di-import


# ================================================================ menjalankan kode praktikan
class _Stop(BaseException):
    pass


class LoopTerlalu(_Stop):
    pass


class InputHabis(_Stop):
    pass


_HENTIKAN = [None]


def _tolak_input(*args, **kwargs):
    raise EOFError("input() dipanggil saat grader tidak menyediakan input")


class _Tangkap(io.TextIOBase):
    def __init__(self):
        self.isi = ""

    def write(self, s):
        if _HENTIKAN[0] is not None:
            raise _HENTIKAN[0]
        if len(self.isi) < 200_000:
            self.isi += s
        return len(s)


def _ringkas_error(e, nama_file):
    nama = type(e).__name__
    tb = e.__traceback__
    baris = None
    while tb is not None:
        f = os.path.basename(tb.tb_frame.f_code.co_filename)
        if f in nama_file:
            baris = (f, tb.tb_lineno)
        tb = tb.tb_next
    lokasi = f" ({baris[0]} baris {baris[1]})" if baris else ""
    return f"{nama}: {e}{lokasi}"


def _jalankan(fn, tangkap, nama_file=(), masukan=None):
    """Menjalankan fn dengan batas baris. Mengembalikan (status, nilai, pesan).

    masukan: list teks untuk input(); kalau habis, program dihentikan (InputHabis)."""
    hitung = [0]
    _HENTIKAN[0] = None

    def tracer(frame, event, arg):
        if _HENTIKAN[0] is not None:
            raise _HENTIKAN[0]
        if event == "line":
            hitung[0] += 1
            if hitung[0] > LINE_LIMIT:
                _HENTIKAN[0] = LoopTerlalu()
                raise _HENTIKAN[0]
        return tracer

    if masukan is None:
        inp = _tolak_input
    else:
        antre = masukan                    # list yang sama: pemanggil bisa melihat sisa input

        def inp(prompt=""):
            tangkap.write(str(prompt))
            if not antre:
                _HENTIKAN[0] = InputHabis("input() dipanggil lagi padahal input dari grader sudah habis")
                raise _HENTIKAN[0]
            t = antre.pop(0)
            tangkap.write(t + "\n")
            return t

    stdout_asli, sleep_asli, input_asli = sys.stdout, time.sleep, builtins.input
    sys.stdout = tangkap
    time.sleep = lambda *_a, **_k: None
    builtins.input = inp
    sys.settrace(tracer)
    try:
        return "ok", fn(), ""
    except SystemExit:
        return "ok", None, ""
    except LoopTerlalu:
        return "loop", None, "berjalan terlalu lama (kemungkinan infinite loop)"
    except InputHabis as e:
        return "input", None, str(e)
    except _Stop as e:
        return "loop", None, str(e)
    except BaseException as e:
        return "crash", None, _ringkas_error(e, nama_file)
    finally:
        sys.settrace(None)
        _HENTIKAN[0] = None
        sys.stdout = stdout_asli
        time.sleep = sleep_asli
        builtins.input = input_asli


def _potong(t, n=70):
    t = str(t).replace("\n", " ⏎ ")
    return t if len(t) <= n else t[: n - 1] + "…"


class Lab:
    """Folder sementara berisi file praktikan. Dipakai sebagai `with Lab(files, modul) as lab:`."""

    def __init__(self, files, modul, pasang_tk=False):
        self.files = files
        self.modul_nama = modul
        self.pasang_tk = pasang_tk
        self.log = []
        self.tangkap = _Tangkap()
        self.koneksi = []
        self.modul = None
        self.status_impor = None
        self._lepas_tk = None

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix="uji_")
        for nama, isi in self.files.items():
            if isi is not None:
                with open(os.path.join(self.dir, nama), "w", encoding="utf-8") as f:
                    f.write(isi)
        self.cwd_asli = os.getcwd()
        os.chdir(self.dir)
        sys.path.insert(0, self.dir)
        self._bersihkan_modul()
        importlib.invalidate_caches()

        def _connect(*a, **k):
            c = _connect_asli(*a, **k)
            self.koneksi.append(c)
            return c

        sqlite3.connect = _connect
        if self.pasang_tk:
            import faketk
            self._lepas_tk = faketk.pasang()
        return self

    def _bersihkan_modul(self):
        for nama in self.files:
            sys.modules.pop(nama[:-3], None)

    def __exit__(self, *exc):
        self.akhiri_program()
        for c in self.koneksi:
            try:
                c.close()
            except Exception:
                pass
        sqlite3.connect = _connect_asli
        if self._lepas_tk:
            self._lepas_tk()
        self._bersihkan_modul()
        try:
            sys.path.remove(self.dir)
        except ValueError:
            pass
        os.chdir(self.cwd_asli)
        shutil.rmtree(self.dir, ignore_errors=True)
        return False

    def catat(self, baris):
        self.log.append(baris)

    def transkrip(self):
        out = list(self.log)
        if self.tangkap.isi.strip():
            out += ["", "Output print():", self.tangkap.isi.rstrip()[-1500:]]
        return "\n".join(out)

    def jalan(self, fn, masukan=None):
        return _jalankan(fn, self.tangkap, tuple(self.files), masukan)

    def impor(self, nama=None):
        nama = nama or self.modul_nama
        if self.files.get(nama + ".py") is None:
            self.status_impor = ("crash", None, f"File {nama}.py tidak ada")
            self.catat(f"(!) File {nama}.py tidak ditemukan")
            return None
        st = self.jalan(lambda: importlib.import_module(nama))
        if nama == self.modul_nama:
            self.status_impor = st
        if st[0] == "ok":
            self.catat(f"import {nama} ✓")
            if nama == self.modul_nama:
                self.modul = st[1]
            return st[1]
        self.catat(f"(!) import {nama} gagal: {st[2]}")
        return None

    def jalankan_sebagai_main(self, nama_file, masukan=None):
        path = os.path.join(self.dir, nama_file)
        st = self.jalan(lambda: runpy.run_path(path, run_name="__main__"), masukan)
        self.catat(f"python {nama_file} → " + ("selesai ✓" if st[0] == "ok" else f"(!) {st[2]}"))
        return st

    def panggil(self, label, fn, *args):
        st = self.jalan(lambda: fn(*args))
        arg = ", ".join(_potong(repr(a), 40) for a in args)
        if st[0] == "ok":
            self.catat(f"{label}({arg}) → {_potong(repr(st[1]), 90)}")
        else:
            self.catat(f"{label}({arg}) → (!) {st[2]}")
        return st

    def akhiri_program(self):
        """Seperti program selesai: perubahan database yang belum di-commit dibatalkan."""
        for c in self.koneksi:
            try:
                c.rollback()
            except Exception:
                pass


def _hasil(kode, judul, bobot, skor, catatan, transkrip=""):
    skor = max(0, min(bobot, round(skor)))
    return {"kode": kode, "judul": judul, "bobot": bobot, "skor": skor,
            "catatan": "; ".join(c for c in catatan if c), "transkrip": transkrip}


def _gagal(st, label):
    if st[0] == "loop":
        return f"{label} {st[2]}"
    if st[0] == "input":
        return f"{label}: {st[2]}"
    return f"{label} error: {_potong(st[2], 150)}"


def _parse(src):
    try:
        return ast.parse(src or "")
    except SyntaxError:
        return None


def _cari_def(tree, nama):
    if tree is None:
        return None
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == nama:
            return n
    return None


def _ada_guard_main(tree):
    if tree is None:
        return False
    for n in tree.body:
        if isinstance(n, ast.If) and isinstance(n.test, ast.Compare):
            teks = ast.dump(n.test)
            if "__name__" in teks and "__main__" in teks:
                return True
    return False


def _modul_ada(lab, cat):
    nama = lab.modul_nama + ".py"
    if lab.files.get(nama) is None:
        cat.append(f"File {nama} kosong atau tidak ada")
        return False
    if lab.modul is None:
        lab.impor()
    if lab.modul is None:
        cat.append(f"{nama} tidak bisa dijalankan: {_potong(lab.status_impor[2], 150)}")
        return False
    return True


# ================================================================ SOAL 1: OOP Bioskop
def _s1_kelas(lab, cat):
    k = {}
    for nama in ("Penonton", "Jadwal", "Studio", "Bioskop"):
        c = getattr(lab.modul, nama, None)
        if isinstance(c, type):
            k[nama] = c
        else:
            cat.append(f"Class {nama} belum ada")
    return k


def _s1_buat(lab, k, nama, *args):
    st = lab.panggil(nama, k[nama], *args)
    return st[1] if st[0] == "ok" else None


def _s1_contoh(lab, k):
    """Bioskop berisi data uji milik grader. Mengembalikan (bioskop, studio, jadwal) atau None."""
    try:
        b = k["Bioskop"]("Cinema Uji")
        s1, s2 = k["Studio"]("Studio A"), k["Studio"]("Studio B")
        b.tambah_studio(s1)
        b.tambah_studio(s2)
        j1, j2, j3 = k["Jadwal"]("Film Satu", "10.15", 3), k["Jadwal"]("Film Dua", "12.45", 2), k["Jadwal"]("Film Tiga", "20.30", 2)
        b.tambah_jadwal("Studio A", j1)
        b.tambah_jadwal("Studio A", j2)
        b.tambah_jadwal("Studio B", j3)
        for n in ("Rina", "Tono", "Yuni"):
            j1.tambah_penonton(k["Penonton"](n))
        j2.tambah_penonton(k["Penonton"]("Wawan"))
        return b
    except Exception:
        return None


def s1_kelas_atribut(files):
    judul, bobot = "Class dan atribut (list dibuat di __init__)", 8
    skor, cat = 0, []
    with Lab(files, "bioskop") as lab:
        if not _modul_ada(lab, cat):
            return _hasil("1a", judul, bobot, 0, cat, lab.transkrip())
        k = _s1_kelas(lab, cat)
        if "Penonton" in k:
            p = _s1_buat(lab, k, "Penonton", "Andi")
            if p is not None and getattr(p, "nama", None) == "Andi":
                skor += 2
                cat.append("Penonton.nama ✓")
            else:
                cat.append("Penonton(\"Andi\") harus punya atribut nama = \"Andi\"")
        for nama, args, attrs, daftar in (("Jadwal", ("Film X", "13.00", 3), {"film": "Film X", "jam": "13.00", "kapasitas": 3}, "penonton"),
                                          ("Studio", ("Studio 1",), {"nama": "Studio 1"}, "jadwal"),
                                          ("Bioskop", ("Teazzi Cinema",), {"nama": "Teazzi Cinema"}, "studio")):
            if nama not in k:
                continue
            a, b = _s1_buat(lab, k, nama, *args), _s1_buat(lab, k, nama, *args)
            if a is None:
                cat.append(f"{nama}{args!r} gagal dibuat")
                continue
            salah = [f"{at}" for at, v in attrs.items() if getattr(a, at, None) != v]
            lst = getattr(a, daftar, None)
            if not salah and isinstance(lst, list) and lst == []:
                skor += 1
                cat.append(f"{nama}: atribut {', '.join(attrs)} dan {daftar} = [] ✓")
            elif salah:
                cat.append(f"{nama}: atribut {', '.join(salah)} belum ada atau isinya salah")
            else:
                cat.append(f"{nama}.{daftar} harus list kosong [] saat objek baru dibuat")
            if isinstance(lst, list) and b is not None:
                if getattr(b, daftar, None) is not lst:
                    skor += 1
                    cat.append(f"Setiap objek {nama} punya list {daftar} sendiri ✓")
                else:
                    cat.append(f"Semua objek {nama} memakai list {daftar} yang sama: pindahkan self.{daftar} = [] ke dalam __init__")
        return _hasil("1a", judul, bobot, skor, cat, lab.transkrip())


def s1_studio_jadwal(files):
    judul, bobot = "Tambah studio, cari studio, tambah jadwal ke studio tertentu", 8
    skor, cat = 0, []
    with Lab(files, "bioskop") as lab:
        if not _modul_ada(lab, cat):
            return _hasil("1b", judul, bobot, 0, cat, lab.transkrip())
        k = _s1_kelas(lab, cat)
        if len(k) < 4:
            return _hasil("1b", judul, bobot, 0, cat, lab.transkrip())
        b = _s1_buat(lab, k, "Bioskop", "Cinema Uji")
        sa, sb = _s1_buat(lab, k, "Studio", "Studio A"), _s1_buat(lab, k, "Studio", "Studio B")
        if None in (b, sa, sb):
            cat.append("Objek Bioskop/Studio gagal dibuat")
            return _hasil("1b", judul, bobot, 0, cat, lab.transkrip())
        ts = getattr(b, "tambah_studio", None)
        if not callable(ts):
            cat.append("Method tambah_studio(studio) belum ada di Bioskop")
            return _hasil("1b", judul, bobot, 0, cat, lab.transkrip())
        st1 = lab.panggil("bioskop.tambah_studio", ts, sa)
        st2 = lab.panggil("bioskop.tambah_studio", ts, sb)
        if st1[0] == "ok" and st2[0] == "ok" and getattr(b, "studio", None) == [sa, sb]:
            skor += 2
            cat.append("tambah_studio() menambah ke bioskop.studio sesuai urutan ✓")
        elif st1[0] != "ok":
            cat.append(_gagal(st1, "tambah_studio()"))
        else:
            cat.append("Setelah tambah_studio(A) lalu (B), bioskop.studio harus berisi [A, B]")

        cari = getattr(b, "cari_studio", None)
        if callable(cari):
            st = lab.panggil("bioskop.cari_studio", cari, "Studio B")
            ketemu = st[0] == "ok" and st[1] is sb
            if ketemu:
                skor += 1
                cat.append("cari_studio(\"Studio B\") mengembalikan objek studionya ✓")
            else:
                cat.append("cari_studio(\"Studio B\") harus mengembalikan objek Studio B" if st[0] == "ok" else _gagal(st, "cari_studio()"))
            st = lab.panggil("bioskop.cari_studio", cari, "Studio 9")
            # Kasus "tidak ada → None" baru dihitung kalau kasus yang ada sudah ketemu (method kosong juga return None).
            if not ketemu:
                pass
            elif st[0] == "ok" and st[1] is None:
                skor += 1
                cat.append("cari_studio(\"Studio 9\") → None ✓")
            else:
                cat.append("cari_studio() untuk nama yang tidak ada harus return None" if st[0] == "ok" else _gagal(st, "cari_studio()"))
        else:
            cat.append("Method cari_studio(nama) belum ada di Bioskop")

        tj = getattr(b, "tambah_jadwal", None)
        if callable(tj):
            j = _s1_buat(lab, k, "Jadwal", "Film Uji", "16.00", 2)
            st = lab.panggil("bioskop.tambah_jadwal", tj, "Studio B", j)
            if st[0] == "ok" and j in getattr(sb, "jadwal", []) and j not in getattr(sa, "jadwal", []):
                skor += 2
                cat.append("tambah_jadwal(\"Studio B\", jadwal) masuk ke Studio B saja ✓")
                if st[1] is True:
                    skor += 1
                    cat.append("dan return True ✓")
                else:
                    cat.append(f"tambah_jadwal() yang berhasil harus return True, ternyata {st[1]!r}")
            elif st[0] != "ok":
                cat.append(_gagal(st, "tambah_jadwal()"))
            else:
                cat.append("Jadwal tidak masuk ke studio yang namanya diberikan")
            jx = _s1_buat(lab, k, "Jadwal", "Film X", "10.00", 5)
            st = lab.panggil("bioskop.tambah_jadwal", tj, "Studio 9", jx)
            semua = getattr(sa, "jadwal", []) + getattr(sb, "jadwal", [])
            if st[0] == "ok" and st[1] is False and jx not in semua:
                skor += 1
                cat.append("Studio yang tidak ada: tidak error, return False ✓")
            elif st[0] != "ok":
                cat.append(_gagal(st, "tambah_jadwal() ke studio yang tidak ada"))
            else:
                cat.append(f"tambah_jadwal() ke studio yang tidak ada harus return False tanpa menambah apa pun (return {st[1]!r})")
        else:
            cat.append("Method tambah_jadwal(nama_studio, jadwal) belum ada di Bioskop")
        return _hasil("1b", judul, bobot, skor, cat, lab.transkrip())


def s1_penonton(files):
    judul, bobot = "Tambah penonton dan tolak kalau jadwal penuh", 6
    skor, cat = 0, []
    with Lab(files, "bioskop") as lab:
        if not _modul_ada(lab, cat):
            return _hasil("1c", judul, bobot, 0, cat, lab.transkrip())
        k = _s1_kelas(lab, cat)
        if "Jadwal" not in k or "Penonton" not in k:
            return _hasil("1c", judul, bobot, 0, cat, lab.transkrip())
        j = _s1_buat(lab, k, "Jadwal", "Film Uji", "19.00", 2)
        tp = getattr(j, "tambah_penonton", None)
        if not callable(tp):
            cat.append("Method tambah_penonton(penonton) belum ada di Jadwal")
            return _hasil("1c", judul, bobot, 0, cat, lab.transkrip())
        pe, pf, pg = k["Penonton"]("Eka"), k["Penonton"]("Fajar"), k["Penonton"]("Gita")
        r1, r2 = lab.panggil("jadwal.tambah_penonton", tp, pe), lab.panggil("jadwal.tambah_penonton", tp, pf)
        if r1[0] == "ok" and r2[0] == "ok" and r1[1] is True and r2[1] is True and len(getattr(j, "penonton", [])) == 2:
            skor += 2
            cat.append("Dua penonton pertama masuk dan return True ✓")
        elif r1[0] != "ok":
            cat.append(_gagal(r1, "tambah_penonton()"))
        else:
            cat.append(f"Penonton yang masuk harus return True dan bertambah di jadwal.penonton (return {r1[1]!r}, {r2[1]!r})")
        r3 = lab.panggil("jadwal.tambah_penonton", tp, pg)
        if r3[0] == "ok" and r3[1] is False:
            skor += 2
            cat.append("Penonton ketiga (kapasitas 2) ditolak, return False ✓")
        elif r3[0] != "ok":
            cat.append(_gagal(r3, "tambah_penonton() saat penuh"))
        else:
            cat.append(f"Saat penuh, tambah_penonton() harus return False (ternyata {r3[1]!r})")
        isi = getattr(j, "penonton", None)
        if isinstance(isi, list) and len(isi) == 2 and pg not in isi:
            skor += 2
            cat.append("Isi penonton tetap 2 orang ✓")
        else:
            cat.append(f"Setelah ditolak, jadwal.penonton harus tetap 2 orang (ada {len(isi) if isinstance(isi, list) else '?'})")
        return _hasil("1c", judul, bobot, skor, cat, lab.transkrip())


def s1_tampilkan(files):
    judul, bobot = "tampilkan(): bioskop → studio → jadwal (terisi/kapasitas) → penonton", 6
    skor, cat = 0, []
    with Lab(files, "bioskop") as lab:
        if not _modul_ada(lab, cat):
            return _hasil("1d", judul, bobot, 0, cat, lab.transkrip())
        k = _s1_kelas(lab, cat)
        if len(k) < 4:
            return _hasil("1d", judul, bobot, 0, cat, lab.transkrip())
        st = lab.jalan(lambda: _s1_contoh(lab, k))
        b = st[1] if st[0] == "ok" else None
        if b is None or not callable(getattr(b, "tampilkan", None)):
            cat.append("Bioskop uji gagal disusun (cek tambah_studio, tambah_jadwal, tambah_penonton) atau method tampilkan() belum ada")
            return _hasil("1d", judul, bobot, 0, cat, lab.transkrip())
        lab.catat("Disiapkan: Cinema Uji → Studio A (Film Satu 10.15 kap 3: Rina, Tono, Yuni; Film Dua 12.45 kap 2: Wawan), Studio B (Film Tiga 20.30 kap 2)")
        awal = len(lab.tangkap.isi)
        st = lab.panggil("bioskop.tampilkan", b.tampilkan)
        out = lab.tangkap.isi[awal:]
        if st[0] != "ok":
            cat.append(_gagal(st, "tampilkan()"))
            return _hasil("1d", judul, bobot, 0, cat, lab.transkrip())
        if isinstance(st[1], str) and not out.strip():
            out = st[1]
            cat.append("(tampilkan() me-return teks; diterima, tapi sebaiknya langsung print)")
        cek = [
            ("nama bioskop", ["Cinema Uji"]),
            ("nama studio", ["Studio A", "Studio B"]),
            ("film dan jam", ["Film Satu", "10.15", "Film Dua", "12.45", "Film Tiga", "20.30"]),
            ("terisi/kapasitas", ["3/3", "1/2", "0/2"]),
            ("nama penonton", ["Rina", "Tono", "Yuni", "Wawan"]),
        ]
        for label, kata in cek:
            kurang = [w for w in kata if w not in out]
            if not kurang:
                skor += 1
                cat.append(f"Menampilkan {label} ✓")
            else:
                cat.append(f"Belum menampilkan {label}: {', '.join(kurang)}")
        pos = [out.find(w) for w in ("Studio A", "10.15", "Studio B", "20.30")]
        if all(p >= 0 for p in pos) and pos == sorted(pos):
            skor += 1
            cat.append("Urutan bertingkat studio → jadwal ✓")
        else:
            cat.append("Jadwal harus tampil di bawah studionya masing-masing")
        return _hasil("1d", judul, bobot, skor, cat, lab.transkrip())


def s1_program(files):
    judul, bobot = "Program utama di blok if __name__ == \"__main__\" dan berjalan", 2
    skor, cat = 0, []
    src = files.get("bioskop.py")
    tree = _parse(src)
    if tree is None:
        cat.append("bioskop.py kosong atau ada SyntaxError")
        return _hasil("1e", judul, bobot, 0, cat)
    guard = _ada_guard_main(tree)
    with Lab(files, "bioskop") as lab:
        st = lab.jalankan_sebagai_main("bioskop.py")
        jalan = st[0] == "ok" and bool(lab.tangkap.isi.strip())
        if jalan:
            skor += 1
            cat.append("python bioskop.py berjalan tanpa error ✓")
        elif st[0] == "ok":
            cat.append("python bioskop.py berjalan tapi tidak menampilkan apa pun")
        else:
            cat.append(_gagal(st, "python bioskop.py"))
        # Poin blok guard baru dihitung kalau program utamanya benar-benar menampilkan sesuatu,
        # supaya template yang belum diisi tidak langsung dapat poin.
        if guard and jalan:
            skor += 1
            cat.append("Program utama ada di blok if __name__ == \"__main__\" ✓")
        elif guard:
            cat.append("Blok if __name__ == \"__main__\" sudah ada; poinnya dihitung setelah program utama menampilkan hasil")
        else:
            cat.append("Letakkan program utama di dalam if __name__ == \"__main__\":")
        return _hasil("1e", judul, bobot, skor, cat, lab.transkrip())


# ================================================================ SOAL 2: Functional Programming
DATA_UJI = [
    {"menu": "Es Teh", "kategori": "Non-Kopi", "harga": 8000, "status": "selesai"},
    {"menu": "Latte", "kategori": "Kopi", "harga": 27000, "status": "batal"},
    {"menu": "Espresso", "kategori": "Kopi", "harga": 15000, "status": "selesai"},
    {"menu": "Donat", "kategori": "Makanan", "harga": 12000, "status": "selesai"},
    {"menu": "Mocha", "kategori": "Kopi", "harga": 30000, "status": "selesai"},
    {"menu": "Roti Bakar", "kategori": "Makanan", "harga": 10000, "status": "batal"},
]
DATA_SOAL = [
    {"menu": "Kopi Susu", "kategori": "Kopi", "harga": 22000, "status": "selesai"},
    {"menu": "Americano", "kategori": "Kopi", "harga": 18000, "status": "selesai"},
    {"menu": "Matcha Latte", "kategori": "Non-Kopi", "harga": 25000, "status": "batal"},
    {"menu": "Croissant", "kategori": "Makanan", "harga": 20000, "status": "selesai"},
    {"menu": "Kopi Susu", "kategori": "Kopi", "harga": 22000, "status": "batal"},
    {"menu": "Cokelat", "kategori": "Non-Kopi", "harga": 23000, "status": "selesai"},
]


def _ref(data, fungsi, *args):
    return fungsi(copy.deepcopy(data), *args)


def _ref_total(d):
    return sum(p["harga"] for p in d if p["status"] == "selesai")


def _ref_menu(d, k):
    return [p["menu"] for p in d if p["kategori"] == k and p["status"] == "selesai"]


def _ref_batal(d):
    return sum(1 for p in d if p["status"] == "batal")


def _gaya_fp(tree, nama, wajib):
    """(tanpa_loop, kurang) untuk fungsi nama: tanpa for/while, dan fungsi bawaan wajib yang belum dipakai."""
    f = _cari_def(tree, nama)
    if f is None:
        return None, wajib
    tanpa_loop = not any(isinstance(n, (ast.For, ast.While, ast.AsyncFor)) for n in ast.walk(f))
    dipakai = {n.func.id for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    return tanpa_loop, [w for w in wajib if w not in dipakai]


def _s2_fungsi(lab, nama, cat):
    f = getattr(lab.modul, nama, None)
    if not callable(f):
        cat.append(f"Fungsi {nama}() belum ada")
        return None
    return f


def _s2_bagian(files, kode, judul, nama, uji, wajib):
    """Bagian A dan B: hasil benar di 2 data (2+1) dan gaya fungsional (1+1)."""
    skor, cat = 0, []
    with Lab(files, "kopi_fp") as lab:
        if not _modul_ada(lab, cat):
            return _hasil(kode, judul, 5, 0, cat, lab.transkrip())
        f = _s2_fungsi(lab, nama, cat)
        if f is None:
            return _hasil(kode, judul, 5, 0, cat, lab.transkrip())
        for data, label, poin in ((DATA_UJI, "data uji grader", 2), (DATA_SOAL, "data di lembar soal", 1)):
            args, harap = uji(data)
            asli = copy.deepcopy(data)
            masuk = copy.deepcopy(data)
            st = lab.panggil(nama, f, masuk, *args)
            if st[0] != "ok":
                cat.append(_gagal(st, f"{nama}()"))
            elif masuk != asli:
                cat.append(f"{nama}() mengubah data yang dikirim (mutasi)")
            elif st[1] == harap or (isinstance(st[1], tuple) and list(st[1]) == harap):
                skor += poin
                cat.append(f"Hasil benar untuk {label} ✓")
            else:
                cat.append(f"Untuk {label} hasilnya harus {harap!r}, ternyata {_potong(repr(st[1]), 60)}")
        if skor == 0:
            cat.append("Gaya fungsional (tanpa for, memakai " + ", ".join(wajib) + ") dinilai setelah hasilnya benar")
            return _hasil(kode, judul, 5, skor, cat, lab.transkrip())
        tanpa_loop, kurang = _gaya_fp(_parse(files.get("kopi_fp.py")), nama, wajib)
        if tanpa_loop:
            skor += 1
            cat.append("Tanpa for/while ✓")
        elif tanpa_loop is False:
            cat.append(f"{nama}() masih memakai for/while")
        if not kurang:
            skor += 1
            cat.append(f"Memakai {', '.join(wajib)} ✓")
        else:
            cat.append(f"Belum memakai {', '.join(kurang)}")
        return _hasil(kode, judul, 5, skor, cat, lab.transkrip())


def s2_a(files):
    return _s2_bagian(files, "2A", "A. total_selesai(daftar) dengan filter, map, sum", "total_selesai",
                      lambda d: ((), _ref_total(d)), ["filter", "map", "sum"])


def s2_b(files):
    return _s2_bagian(files, "2B", "B. menu_per_kategori(daftar, kategori) dengan filter dan map", "menu_per_kategori",
                      lambda d: (("Kopi",), _ref_menu(d, "Kopi")), ["filter", "map"])


def s2_c(files):
    judul, bobot = "C. beri_promo(daftar, persen) tanpa mutasi", 5
    skor, cat = 0, []
    with Lab(files, "kopi_fp") as lab:
        if not _modul_ada(lab, cat):
            return _hasil("2C", judul, bobot, 0, cat, lab.transkrip())
        f = _s2_fungsi(lab, "beri_promo", cat)
        if f is None:
            return _hasil("2C", judul, bobot, 0, cat, lab.transkrip())
        data = copy.deepcopy(DATA_UJI)
        asli = copy.deepcopy(DATA_UJI)
        st = lab.panggil("beri_promo", f, data, 20)
        if st[0] != "ok":
            cat.append(_gagal(st, "beri_promo()"))
            return _hasil("2C", judul, bobot, 0, cat, lab.transkrip())
        hasil = st[1]
        harap = [p["harga"] * 80 // 100 for p in asli]
        try:
            dapat = [p["harga"] for p in hasil]
        except Exception:
            dapat = None
        if dapat is not None and len(dapat) == len(harap) and all(abs(a - b) <= 1 for a, b in zip(dapat, harap)):
            skor += 2
            cat.append("Harga hasil promo 20% benar ✓")
        else:
            cat.append(f"Harga hasil promo 20% harus {harap}, ternyata {_potong(repr(dapat if dapat is not None else hasil), 60)}")
        if dapat is None or len(dapat) != len(harap):
            cat.append("Cek mutasi dan list baru dilakukan setelah beri_promo() mengembalikan list pesanan")
            return _hasil("2C", judul, bobot, skor, cat, lab.transkrip())
        if data == asli:
            skor += 2
            cat.append("Data asli tidak berubah ✓")
        else:
            cat.append("Data asli ikut berubah: buat dict baru dengan .copy() sebelum mengubah harga")
        if isinstance(hasil, list) and hasil is not data and not any(any(h is p for p in data) for h in hasil):
            skor += 1
            cat.append("Mengembalikan list dan dict baru ✓")
        else:
            cat.append("beri_promo() harus mengembalikan list baru berisi dict baru")
        return _hasil("2C", judul, bobot, skor, cat, lab.transkrip())


def s2_d(files):
    judul, bobot = "D. hitung_batal(daftar) sebagai pure function", 5
    skor, cat = 0, []
    tree = _parse(files.get("kopi_fp.py"))
    with Lab(files, "kopi_fp") as lab:
        if not _modul_ada(lab, cat):
            return _hasil("2D", judul, bobot, 0, cat, lab.transkrip())
        f = _s2_fungsi(lab, "hitung_batal", cat)
        if f is None:
            return _hasil("2D", judul, bobot, 0, cat, lab.transkrip())
        benar = 0
        hasil_pertama = None
        for data in (DATA_UJI, DATA_SOAL):
            st = lab.panggil("hitung_batal", f, copy.deepcopy(data))
            if st[0] == "ok" and st[1] == _ref_batal(data):
                benar += 1
            elif st[0] != "ok":
                cat.append(_gagal(st, "hitung_batal()"))
            if hasil_pertama is None and st[0] == "ok":
                hasil_pertama = st[1]
        if benar == 2:
            skor += 2
            cat.append("Jumlah batal benar untuk dua data ✓")
        elif benar:
            skor += 1
            cat.append("Jumlah batal baru benar untuk salah satu data")
        else:
            cat.append(f"Jumlah batal di data uji harus {_ref_batal(DATA_UJI)}")
            cat.append("Sifat pure function (hasil konsisten, tanpa global) dinilai setelah jumlahnya benar")
            return _hasil("2D", judul, bobot, skor, cat, lab.transkrip())
        st2 = lab.panggil("hitung_batal", f, copy.deepcopy(DATA_UJI))
        if st2[0] == "ok" and hasil_pertama is not None and st2[1] == hasil_pertama:
            skor += 1
            cat.append("Dipanggil dua kali, hasilnya sama ✓")
        else:
            cat.append("Dipanggil dua kali dengan data yang sama, hasilnya berbeda")
        fd = _cari_def(tree, "hitung_batal")
        global_mod = set()
        if tree is not None:
            for n in tree.body:
                if isinstance(n, ast.Assign):
                    global_mod |= {t.id for t in n.targets if isinstance(t, ast.Name)}
        param = {a.arg for a in fd.args.args} if fd else set()
        pakai_global = fd is not None and any(isinstance(n, ast.Global) for n in ast.walk(fd))
        luar = sorted({n.id for n in ast.walk(fd) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                       and n.id in global_mod and n.id not in param}) if fd else []
        if fd is not None and not pakai_global and not luar:
            skor += 2
            cat.append("Tanpa global dan tanpa memakai variabel di luar fungsi ✓")
        elif pakai_global:
            cat.append("Masih ada keyword global di hitung_batal()")
        elif luar:
            cat.append(f"hitung_batal() masih memakai variabel di luar fungsi: {', '.join(luar)}. Pakai parameter daftar")
        return _hasil("2D", judul, bobot, skor, cat, lab.transkrip())


# ================================================================ SOAL 3: Statistik Nilai
UJI3 = [
    ([70, 55, 92, 55, 60, 81, 70], {"terbesar": 92, "terkecil": 55, "rata_rata": 69.0,
                                    "lulus": [70, 92, 60, 81, 70], "unik": [70, 55, 92, 60, 81]}),
    ([45, 100, 59, 100, 88], {"terbesar": 100, "terkecil": 45, "rata_rata": 78.4,
                              "lulus": [100, 100, 88], "unik": [45, 100, 59, 88]}),
]


def s3_hitung(files):
    judul, bobot = "Fungsi terbesar, terkecil, rata_rata, lulus, unik (return hasil)", 5
    skor, cat = 0, []
    with Lab(files, "statistik_nilai") as lab:
        if not _modul_ada(lab, cat):
            return _hasil("3a", judul, bobot, 0, cat, lab.transkrip())
        for nama in ("terbesar", "terkecil", "rata_rata", "lulus", "unik"):
            f = getattr(lab.modul, nama, None)
            if not callable(f):
                cat.append(f"Fungsi {nama}() belum ada")
                continue
            ok = True
            for data, harap in UJI3:
                masuk = list(data)
                st = lab.panggil(nama, f, masuk)
                h = harap[nama]
                if st[0] != "ok":
                    cat.append(_gagal(st, f"{nama}()"))
                    ok = False
                    break
                dapat = list(st[1]) if isinstance(st[1], tuple) else st[1]
                if nama == "rata_rata":
                    sama = isinstance(dapat, (int, float)) and abs(dapat - h) < 0.051
                else:
                    sama = dapat == h
                if not sama:
                    pesan = f"{nama}({data}) harus {h!r}, ternyata {_potong(repr(st[1]), 50)}"
                    if st[1] is None:
                        pesan += " (pakai return, bukan print)"
                    if nama == "unik" and isinstance(dapat, list) and sorted(dapat) == sorted(h):
                        pesan += " (urutannya harus sesuai urutan muncul)"
                    cat.append(pesan)
                    ok = False
                    break
                if masuk != data:
                    cat.append(f"{nama}() mengubah list yang dikirim")
                    ok = False
                    break
            if ok:
                skor += 1
                cat.append(f"{nama}() ✓")
        return _hasil("3a", judul, bobot, skor, cat, lab.transkrip())


def s3_baca(files):
    judul, bobot = "baca_nilai(teks): ubah teks jadi list int, ValueError kalau salah", 4
    skor, cat = 0, []
    with Lab(files, "statistik_nilai") as lab:
        if not _modul_ada(lab, cat):
            return _hasil("3b", judul, bobot, 0, cat, lab.transkrip())
        f = getattr(lab.modul, "baca_nilai", None)
        if not callable(f):
            cat.append("Fungsi baca_nilai(teks) belum ada")
            return _hasil("3b", judul, bobot, 0, cat, lab.transkrip())
        st = lab.panggil("baca_nilai", f, "80 75  90 45")
        if st[0] == "ok" and list(st[1] or []) == [80, 75, 90, 45]:
            skor += 1
            cat.append("\"80 75  90 45\" → [80, 75, 90, 45] ✓")
        else:
            cat.append("baca_nilai(\"80 75  90 45\") harus [80, 75, 90, 45]" if st[0] == "ok" else _gagal(st, "baca_nilai()"))
        for teks, label in (("delapan puluh", "teks bukan angka"), ("", "input kosong"), ("80 x 90", "ada satu nilai bukan angka")):
            st = lab.panggil("baca_nilai", f, teks)
            if st[0] == "crash" and st[2].startswith("ValueError"):
                skor += 1
                cat.append(f"{label} → ValueError ✓")
            elif st[0] == "ok":
                cat.append(f"{label} ({teks!r}) harus menimbulkan ValueError, ternyata return {_potong(repr(st[1]), 40)}")
            else:
                cat.append(f"{label} harus menimbulkan ValueError, ternyata {_potong(st[2], 60)}")
        return _hasil("3b", judul, bobot, skor, cat, lab.transkrip())


def s3_main(files):
    judul, bobot = "main(): try-except ValueError, ulangi input, finally", 6
    skor, cat = 0, []
    tree = _parse(files.get("statistik_nilai.py"))
    with Lab(files, "statistik_nilai") as lab:
        if not _modul_ada(lab, cat):
            return _hasil("3c", judul, bobot, 0, cat, lab.transkrip())
        f = getattr(lab.modul, "main", None)
        if not callable(f):
            cat.append("Fungsi main() belum ada")
        else:
            masukan = ["delapan puluh", "", "80 75 90 45 80 60 100"]
            lab.catat("Input dari grader: " + " | ".join(repr(m) for m in masukan))
            awal = len(lab.tangkap.isi)
            sisa = list(masukan)
            st = lab.jalan(f, masukan=sisa)
            out = lab.tangkap.isi[awal:]
            if st[0] == "ok" and sisa:
                lab.catat(f"(!) main() selesai padahal masih ada {len(sisa)} input yang belum diminta")
                cat.append("main() berhenti setelah input salah: ulangi permintaan input sampai benar (while True + break)")
            elif st[0] == "ok":
                lab.catat("main() selesai ✓")
                skor += 2
                cat.append("Dua input salah ditolak, input ketiga diproses, program selesai ✓")
                if all(w in out for w in ("100", "45", "75.7")):
                    skor += 1
                    cat.append("Laporan menampilkan terbesar, terkecil, dan rata-rata ✓")
                else:
                    cat.append("Laporan untuk \"80 75 90 45 80 60 100\" harus memuat 100, 45, dan 75.7")
            elif st[0] == "input":
                lab.catat("(!) " + st[2])
                cat.append("main() terus meminta input setelah input yang benar, atau tidak berhenti setelah menampilkan laporan")
            else:
                lab.catat("(!) main() " + st[2])
                cat.append(_gagal(st, "main()") + " (input salah harus ditangkap, bukan membuat program berhenti)")
        fm = _cari_def(tree, "main")
        handlers = [n for n in ast.walk(fm)] if fm else []
        tangkap_value = any(isinstance(n, ast.ExceptHandler) and n.type is not None and "ValueError" in ast.dump(n.type) for n in handlers)
        except_kosong = any(isinstance(n, ast.ExceptHandler) and n.type is None for n in handlers)
        ada_finally = any(isinstance(n, ast.Try) and n.finalbody for n in handlers)
        if tangkap_value:
            skor += 2
            cat.append("Memakai except ValueError ✓")
        elif except_kosong:
            cat.append("Pakai except ValueError, bukan except: tanpa nama error")
        else:
            cat.append("main() belum memakai try-except ValueError")
        if ada_finally:
            skor += 1
            cat.append("Ada blok finally ✓")
        else:
            cat.append("Tambahkan blok finally untuk mencetak garis pemisah")
        return _hasil("3c", judul, bobot, skor, cat, lab.transkrip())


# ================================================================ SOAL 4: Database Perpustakaan
SKEMA4 = """CREATE TABLE buku (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    judul   TEXT NOT NULL,
    penulis TEXT NOT NULL,
    stok    INTEGER NOT NULL
)"""
SEED4 = [("Laskar Pelangi", "Andrea Hirata", 2), ("Bumi", "Tere Liye", 0),
         ("Hujan", "Tere Liye", 3), ("Sang Pemimpi", "Andrea Hirata", 1)]
SEED4_ID = [(i + 1,) + r for i, r in enumerate(SEED4)]
DB4 = "perpus.db"

_SQL_DI_STRING = re.compile(
    r"\bSELECT\b[\s\S]+\bFROM\b|\bINSERT\s+INTO\b|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b|\bCREATE\s+TABLE\b", re.I)


def _string_konstan(tree):
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            yield n.value
        elif isinstance(n, ast.JoinedStr):
            yield "".join(v.value for v in n.values if isinstance(v, ast.Constant) and isinstance(v.value, str))


def _execute_tidak_aman(src):
    tree = _parse(src)
    if tree is None:
        return []
    temuan = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("execute", "executemany") and n.args:
            a = n.args[0]
            buruk = False
            if isinstance(a, ast.JoinedStr) and any(isinstance(v, ast.FormattedValue) for v in a.values):
                buruk = True
            elif isinstance(a, ast.BinOp) and isinstance(a.op, ast.Mod):
                buruk = True
            elif isinstance(a, ast.BinOp) and isinstance(a.op, ast.Add):
                bagian = [a]
                while bagian:
                    b = bagian.pop()
                    if isinstance(b, ast.BinOp) and isinstance(b.op, ast.Add):
                        bagian += [b.left, b.right]
                    elif not (isinstance(b, ast.Constant) and isinstance(b.value, str)):
                        buruk = True
            elif isinstance(a, ast.Call) and isinstance(a.func, ast.Attribute) and a.func.attr == "format":
                buruk = True
            if buruk:
                temuan.append(n.lineno)
    return temuan


class Lab4(Lab):
    def __init__(self, files, seed=None):
        super().__init__(files, "db_perpus")
        self.seed = seed

    def __enter__(self):
        super().__enter__()
        if self.seed is not None:
            self.isi_ulang()
        return self

    def isi_ulang(self):
        p = os.path.join(self.dir, DB4)
        if os.path.exists(p):
            os.remove(p)
        c = _connect_asli(p)
        c.execute(SKEMA4)
        c.executemany("INSERT INTO buku (judul, penulis, stok) VALUES (?, ?, ?)", self.seed)
        c.commit()
        c.close()
        self.catat(f"Disiapkan: {DB4} dengan tabel buku berisi {len(self.seed)} baris" if self.seed else f"Disiapkan: {DB4} dengan tabel buku kosong")

    def query(self, sql, params=()):
        self.akhiri_program()
        p = os.path.join(self.dir, DB4)
        if not os.path.exists(p):
            return None
        c = _connect_asli(p)
        try:
            return c.execute(sql, params).fetchall()
        except sqlite3.Error:
            return None
        finally:
            c.close()

    def isi(self):
        return self.query("SELECT id, judul, penulis, stok FROM buku ORDER BY id")

    def fungsi(self, nama, cat):
        f = getattr(self.modul, nama, None) if self.modul else None
        if not callable(f):
            cat.append(f"Fungsi {nama}() belum ada di db_perpus.py")
            return None
        return f


def _tuple_list(x):
    if not isinstance(x, (list, tuple)):
        return None
    try:
        return [tuple(r) for r in x]
    except TypeError:
        return None


def s4_struktur(files):
    judul, bobot = "Struktur: main.py memanggil db_perpus.py tanpa menulis SQL", 4
    skor, cat = 0, []
    tree = _parse(files.get("main.py"))
    if files.get("main.py") is None:
        cat.append("main.py kosong atau tidak ada")
        return _hasil("4a", judul, bobot, 0, cat)
    if tree is None:
        cat.append("main.py ada SyntaxError")
        return _hasil("4a", judul, bobot, 0, cat)
    impor = any((isinstance(n, ast.Import) and any(a.name == "db_perpus" for a in n.names)) or
                (isinstance(n, ast.ImportFrom) and n.module == "db_perpus") for n in ast.walk(tree))
    # Struktur baru dinilai kalau main.py benar-benar memakai modulnya: minimal 3 fungsi db_perpus berbeda dipanggil.
    pohon_db = _parse(files.get("db_perpus.py"))
    fungsi_db = {n.name for n in pohon_db.body if isinstance(n, ast.FunctionDef)} if pohon_db else set()
    dipanggil = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            nm = n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id if isinstance(n.func, ast.Name) else None
            if nm in fungsi_db and nm != "koneksi":
                dipanggil.add(nm)
    if impor and len(dipanggil) < 3:
        cat.append(f"main.py baru memanggil {len(dipanggil)} fungsi db_perpus ({', '.join(sorted(dipanggil)) or '-'}); "
                   "struktur dinilai setelah program utama memakai minimal 3 fungsi (mis. buat_tabel, tambah_buku, lihat_buku)")
        return _hasil("4a", judul, bobot, 0, cat)
    if impor:
        skor += 2
        cat.append("main.py meng-import db_perpus ✓")
    else:
        cat.append("main.py belum meng-import db_perpus (import db_perpus as db)")
    sql = [s for s in _string_konstan(tree) if _SQL_DI_STRING.search(s)]
    pakai_sqlite = any(isinstance(n, ast.Import) and any(a.name == "sqlite3" for a in n.names) for n in ast.walk(tree))
    if not sql and not pakai_sqlite:
        skor += 2
        cat.append("Tidak ada SQL di main.py ✓")
    else:
        cat.append("main.py masih berisi SQL/sqlite3: pindahkan ke db_perpus.py")
    return _hasil("4a", judul, bobot, skor, cat)


def s4_crud(files):
    judul, bobot = "CRUD db_perpus.py: tabel, tambah, lihat, cari, ubah, hapus, query aman", 8
    skor, cat = 0, []
    with Lab4(files) as lab:
        if not _modul_ada(lab, cat):
            return _hasil("4b", judul, bobot, 0, cat, lab.transkrip())
        nama_db = getattr(lab.modul, "NAMA_DB", None)
        if nama_db != DB4:
            cat.append(f"NAMA_DB harus \"{DB4}\" (ternyata {nama_db!r})")
        f = lab.fungsi("buat_tabel", cat)
        if f:
            st = lab.panggil("buat_tabel", f)
            kol = lab.query("PRAGMA table_info(buku)")
            if st[0] == "ok" and kol and [k[1] for k in kol] == ["id", "judul", "penulis", "stok"]:
                skor += 1
                cat.append("buat_tabel() membuat tabel buku (id, judul, penulis, stok) ✓")
            elif st[0] != "ok":
                cat.append(_gagal(st, "buat_tabel()"))
            else:
                cat.append("Tabel buku belum ada di perpus.db atau kolomnya bukan id, judul, penulis, stok" +
                           (" (lupa commit?)" if not kol else ""))
            st = lab.panggil("buat_tabel (kedua kali)", f)
            if st[0] != "ok":
                cat.append("buat_tabel() error saat dipanggil kedua kali: pakai CREATE TABLE IF NOT EXISTS")

    def segar():
        return Lab4(files, seed=SEED4)

    with segar() as lab:
        if lab.impor() is None:
            return _hasil("4b", judul, bobot, skor, cat, lab.transkrip())
        log = []
        f = lab.fungsi("tambah_buku", cat)
        if f:
            st = lab.panggil("tambah_buku", f, "Negeri 5 Menara", "Ahmad Fuadi", 4)
            isi = lab.isi() or []
            if st[0] == "ok" and isi[-1:] == [(5, "Negeri 5 Menara", "Ahmad Fuadi", 4)]:
                skor += 1
                cat.append("tambah_buku() tersimpan permanen ✓")
            elif st[0] != "ok":
                cat.append(_gagal(st, "tambah_buku()"))
            else:
                cat.append("Buku baru tidak tersimpan setelah program selesai: tambahkan conn.commit()")
        log.append(lab.transkrip())
    with segar() as lab:
        lab.impor()
        f = lab.fungsi("lihat_buku", cat)
        if f:
            st = lab.panggil("lihat_buku", f)
            if st[0] == "ok" and _tuple_list(st[1]) == SEED4_ID:
                skor += 1
                cat.append("lihat_buku() → list tuple (id, judul, penulis, stok) ✓")
            else:
                cat.append(_gagal(st, "lihat_buku()") if st[0] != "ok" else "lihat_buku() harus mengembalikan semua baris (fetchall), bukan print")
        f1, f2 = lab.fungsi("cari_penulis", cat), lab.fungsi("stok_habis", cat)
        ok = 0
        if f1:
            st = lab.panggil("cari_penulis", f1, "Tere Liye")
            if st[0] == "ok" and _tuple_list(st[1]) == [("Bumi", 0), ("Hujan", 3)]:
                ok += 1
            else:
                cat.append("cari_penulis(\"Tere Liye\") harus [('Bumi', 0), ('Hujan', 3)]" if st[0] == "ok" else _gagal(st, "cari_penulis()"))
        if f2:
            st = lab.panggil("stok_habis", f2)
            if st[0] == "ok" and _tuple_list(st[1]) == [("Bumi",)]:
                ok += 1
            else:
                cat.append("stok_habis() harus [('Bumi',)]" if st[0] == "ok" else _gagal(st, "stok_habis()"))
        if ok == 2:
            skor += 1
            cat.append("cari_penulis() dan stok_habis() ✓")
        f = lab.fungsi("ambil_stok", cat)
        if f:
            a, b = lab.panggil("ambil_stok", f, 3), lab.panggil("ambil_stok", f, 99)
            if a[0] == b[0] == "ok" and a[1] == 3 and b[1] is None:
                skor += 1
                cat.append("ambil_stok(3) → 3 dan ambil_stok(99) → None ✓")
            else:
                cat.append("ambil_stok(id) harus angka stoknya, atau None kalau id tidak ada" if a[0] == "ok" else _gagal(a, "ambil_stok()"))
        log.append(lab.transkrip())
    with segar() as lab:
        lab.impor()
        f = lab.fungsi("ubah_stok", cat)
        if f:
            st = lab.panggil("ubah_stok", f, 1, 7)
            st0 = lab.panggil("ubah_stok", f, 99, 1)
            isi = lab.isi() or []
            harap = [(1, "Laskar Pelangi", "Andrea Hirata", 7)] + SEED4_ID[1:]
            if st[0] == "ok" and st[1] == 1 and st0[1] == 0 and isi == harap:
                skor += 1
                cat.append("ubah_stok() hanya mengubah id yang diminta, tersimpan, return rowcount ✓")
            elif st[0] != "ok":
                cat.append(_gagal(st, "ubah_stok()"))
            elif isi != harap:
                cat.append("Isi tabel setelah ubah_stok(1, 7) salah: cek WHERE id = ? dan commit()")
            else:
                cat.append(f"ubah_stok() harus return cursor.rowcount (dapat {st[1]!r} dan {st0[1]!r})")
        log.append(lab.transkrip())
    with segar() as lab:
        lab.impor()
        f = lab.fungsi("hapus_buku", cat)
        if f:
            st = lab.panggil("hapus_buku", f, 4)
            isi = lab.isi() or []
            if st[0] == "ok" and st[1] == 1 and isi == SEED4_ID[:3]:
                skor += 1
                cat.append("hapus_buku() hanya menghapus id yang diminta, tersimpan, return rowcount ✓")
            elif st[0] != "ok":
                cat.append(_gagal(st, "hapus_buku()"))
            elif isi != SEED4_ID[:3]:
                cat.append("Isi tabel setelah hapus_buku(4) salah: cek WHERE id = ? dan commit()")
            else:
                cat.append(f"hapus_buku() harus return cursor.rowcount (dapat {st[1]!r})")
        f = getattr(lab.modul, "cari_penulis", None)
        baris = _execute_tidak_aman(files.get("db_perpus.py"))
        if callable(f) and not baris:
            st = lab.panggil("cari_penulis", f, "x' OR '1'='1")
            if st[0] == "ok" and _tuple_list(st[1]) == []:
                skor += 1
                cat.append("Query aman: nilai lewat ? dan tuple ✓")
            else:
                cat.append("cari_penulis(\"x' OR '1'='1\") harus [] (query bisa disusupi)")
        elif baris:
            cat.append("SQL disusun dengan f-string/format/+ di baris " + ", ".join(map(str, baris)) + ": ganti dengan ? dan tuple")
        log.append(lab.transkrip())
    return _hasil("4b", judul, bobot, skor, cat, "\n\n".join(log))


def s4_pinjam(files):
    judul, bobot = "pinjam(id_buku) di main.py dengan keyword global", 4
    skor, cat = 0, []
    with Lab4(files, seed=SEED4) as lab:
        if files.get("main.py") is None:
            cat.append("main.py kosong atau tidak ada")
            return _hasil("4c", judul, bobot, 0, cat)
        m = lab.impor("main")
        if m is None:
            cat.append("main.py tidak bisa di-import: " + _potong(lab.log[-1], 120))
            return _hasil("4c", judul, bobot, 0, cat, lab.transkrip())
        lab.isi_ulang()
        f = getattr(m, "pinjam", None)
        if not callable(f):
            cat.append("Fungsi pinjam(id_buku) belum ada di main.py")
            return _hasil("4c", judul, bobot, 0, cat, lab.transkrip())
        awal = getattr(m, "total_peminjaman", None)
        lab.catat(f"total_peminjaman awal = {awal!r}")
        st = lab.panggil("main.pinjam", f, 3)
        stok = lab.query("SELECT stok FROM buku WHERE id = 3")
        total = getattr(m, "total_peminjaman", None)
        lab.catat(f"stok id 3 = {stok}, total_peminjaman = {total!r}")
        berhasil = st[0] == "ok" and st[1] is True and stok == [(2,)] and isinstance(awal, int) and total == awal + 1
        # Poin "mulai dari 0" baru dihitung kalau pinjam() benar-benar menaikkan total.
        if awal == 0 and berhasil:
            skor += 1
            cat.append("total_peminjaman mulai dari 0 ✓")
        elif awal != 0:
            cat.append(f"Variabel global total_peminjaman harus 0 saat main.py di-import (ternyata {awal!r}). Program utama taruh di if __name__ == \"__main__\":")
        if berhasil:
            skor += 2
            cat.append("pinjam(3): return True, stok 3 → 2, total_peminjaman naik 1 ✓")
        elif st[0] == "crash" and "UnboundLocalError" in st[2]:
            cat.append("UnboundLocalError: tambahkan global total_peminjaman di dalam pinjam()")
        elif st[0] != "ok":
            cat.append(_gagal(st, "pinjam()"))
        else:
            cat.append(f"pinjam(3) harus return True, mengurangi stok jadi 2, dan menaikkan total (return {st[1]!r}, stok {stok}, total {total!r})")
        if not berhasil:
            cat.append("Kasus stok habis dan id tidak ada dinilai setelah pinjam(3) berhasil")
            return _hasil("4c", judul, bobot, skor, cat, lab.transkrip())
        sebelum = getattr(m, "total_peminjaman", None)
        a, b = lab.panggil("main.pinjam", f, 2), lab.panggil("main.pinjam", f, 99)
        if a[0] == b[0] == "ok" and a[1] is False and b[1] is False and getattr(m, "total_peminjaman", None) == sebelum \
                and lab.query("SELECT stok FROM buku WHERE id = 2") == [(0,)]:
            skor += 1
            cat.append("Stok habis dan id tidak ada → False, tidak ada yang berubah ✓")
        else:
            cat.append("pinjam() untuk stok habis (id 2) dan id 99 harus return False tanpa mengubah stok/total")
        return _hasil("4c", judul, bobot, skor, cat, lab.transkrip())


def s4_guard(files):
    judul, bobot = "if __name__ == \"__main__\" di db_perpus.py (import tidak menjalankan kode uji)", 2
    skor, cat = 0, []
    with Lab4(files) as lab:
        m = lab.impor()
        # Guard baru dinilai kalau modulnya sudah berfungsi: buat_tabel() benar-benar membuat tabel buku.
        if m is not None and callable(getattr(m, "buat_tabel", None)):
            lab.jalan(m.buat_tabel)
            ada_tabel = lab.query("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'buku'")
        else:
            ada_tabel = None
        if not ada_tabel:
            cat.append("Guard dinilai setelah buat_tabel() di db_perpus.py membuat tabel buku")
            return _hasil("4d", judul, bobot, 0, cat, lab.transkrip())
    if _ada_guard_main(_parse(files.get("db_perpus.py"))):
        skor += 1
        cat.append("Ada blok if __name__ == \"__main__\" ✓")
    else:
        cat.append("Tambahkan blok if __name__ == \"__main__\": untuk kode uji di db_perpus.py")
    with Lab4(files) as lab:
        if lab.impor() is not None:
            if not lab.tangkap.isi.strip() and not os.path.exists(os.path.join(lab.dir, DB4)):
                skor += 1
                cat.append("import db_perpus tidak mencetak atau membuat apa pun ✓")
            else:
                cat.append("import db_perpus masih menjalankan kode (print/membuat database)")
        else:
            cat.append("db_perpus.py tidak bisa di-import")
        return _hasil("4d", judul, bobot, skor, cat, lab.transkrip())


def s4_output(files):
    judul, bobot = "python main.py: output sesuai contoh", 2
    skor, cat = 0, []
    with Lab4(files) as lab:
        if files.get("main.py") is None:
            cat.append("main.py kosong atau tidak ada")
            return _hasil("4e", judul, bobot, 0, cat)
        st = lab.jalankan_sebagai_main("main.py")
        out = lab.tangkap.isi
        if st[0] != "ok":
            cat.append(_gagal(st, "python main.py"))
        for pola, teks in ((r"Total peminjaman\s*:?\s*2\b", "Total peminjaman: 2"), (r"Sisa buku\s*:?\s*3\b", "Sisa buku: 3")):
            if re.search(pola, out, re.I):
                skor += 1
                cat.append(f"\"{teks}\" ✓")
            else:
                cat.append(f"Output belum memuat \"{teks}\"")
        return _hasil("4e", judul, bobot, skor, cat, lab.transkrip())


# ================================================================ SOAL 5: Tkinter Kasir Mini
class _Event:
    def __init__(self, widget):
        self.widget = widget
        self.keysym = "Return"
        self.char = "\r"
        self.x = self.y = 0


def _s5_siapkan(lab, cat):
    """Mengembalikan dict widget penting, atau None."""
    import faketk as ft
    if not _modul_ada(lab, cat):
        return None
    cls = getattr(lab.modul, "AppKasir", None)
    if not isinstance(cls, type):
        cat.append("Class AppKasir belum ada di kasir.py")
        return None
    ft.REG.reset()
    root = ft.Tk()
    st = lab.panggil("AppKasir", cls, root)
    if st[0] != "ok":
        cat.append(_gagal(st, "AppKasir(root)"))
        return None
    w = [x for x in ft.REG.widgets if x is not root]
    entri = [x for x in w if isinstance(x, ft.Entry)]
    tombol = [x for x in w if isinstance(x, ft.Button)]
    listbox = [x for x in w if isinstance(x, ft.Listbox)]
    label = [x for x in w if isinstance(x, ft.Label)]
    cari_t = lambda kata: next((b for b in tombol if kata in str(b.cget("text")).lower()), None)
    total = next((l for l in label if str(l.cget("text")).strip().lower().startswith("total")), None)
    return {"ft": ft, "app": st[1], "root": root, "widgets": w, "entri": entri, "tambah": cari_t("tambah"),
            "hapus": cari_t("hapus"), "listbox": listbox[0] if listbox else None, "total": total,
            "pesan_awal": list(ft.REG.pesan)}


def _isi(e, teks):
    e.delete(0, "end")
    e.insert(0, teks)


def _klik(lab, tombol, label):
    cmd = tombol.cget("command")
    if not callable(cmd):
        lab.catat(f"(!) klik {label}: command tombol berisi {cmd!r}")
        return ("crash", None, f"command tombol {label} berisi {cmd!r}, bukan fungsi")
    st = lab.jalan(cmd)
    lab.catat(f"klik {label} → " + ("ok" if st[0] == "ok" else f"(!) {st[2]}"))
    return st


def _items(lb):
    return list(lb.get(0, "end")) if lb is not None else []


def _cocok_item(teks, menu, harga):
    pola = re.escape(menu) + r"\s*-\s*Rp\s?" + re.escape(f"{harga:,}").replace(",", "[.,]?")
    return re.fullmatch(pola, str(teks).strip(), re.I) is not None


def _cocok_total(lbl, harga):
    t = str(lbl.cget("text")) if lbl is not None else ""
    return re.fullmatch(r"Total\s*:\s*Rp\s?" + re.escape(f"{harga:,}").replace(",", "[.,]?"), t.strip(), re.I) is not None


def s5_tampilan(files):
    judul, bobot = "Jendela dan widget (class AppKasir, satu layout manager)", 4
    skor, cat = 0, []
    with Lab(files, "kasir", pasang_tk=True) as lab:
        d = _s5_siapkan(lab, cat)
        if d is None:
            return _hasil("5a", judul, bobot, 0, cat, lab.transkrip())
        # Template sudah berisi class, judul, dan geometry; poin baru dihitung setelah sebagian besar widget dibuat.
        jenis_ada = sum([len(d["entri"]) >= 2, d["tambah"] is not None, d["hapus"] is not None,
                         d["listbox"] is not None, d["total"] is not None])
        if jenis_ada < 3:
            cat.append(f"Baru {jenis_ada} dari 5 jenis widget yang dibuat (2 Entry, tombol Tambah, tombol Hapus, Listbox, "
                       "Label Total); tampilan dinilai setelah minimal 3 ada")
            return _hasil("5a", judul, bobot, 0, cat, lab.transkrip())
        skor += 1
        cat.append("AppKasir(root) berhasil dibuat ✓")
        r = d["root"]
        if r.title().strip().lower() == "kasir mini" and r._geometry:
            skor += 1
            cat.append("Judul \"Kasir Mini\" dan geometry ✓")
        else:
            cat.append(f"Judul jendela harus \"Kasir Mini\" dan geometry() diatur (judul {r.title()!r}, geometry {r._geometry!r})")
        kurang = []
        if len(d["entri"]) < 2:
            kurang.append("2 Entry")
        if d["tambah"] is None:
            kurang.append("Button \"Tambah\"")
        if d["hapus"] is None:
            kurang.append("Button \"Hapus\"")
        if d["listbox"] is None:
            kurang.append("Listbox")
        if d["total"] is None:
            kurang.append("Label berawalan \"Total\"")
        if not kurang:
            skor += 1
            cat.append("Ada 2 Entry, tombol Tambah & Hapus, Listbox, Label Total ✓")
        else:
            cat.append("Widget belum lengkap: " + ", ".join(kurang))
        campur = [p for p in [d["root"]] + d["widgets"] if {"pack", "grid"} <= p._managers]
        tanpa = [x for x in d["widgets"] if x._gm is None and x._jenis in ("Entry", "Button", "Listbox", "Label")]
        if not campur and not tanpa:
            skor += 1
            cat.append("Satu layout manager per parent, semua widget ditempatkan ✓")
        elif campur:
            cat.append("pack() dan grid() dipakai bersamaan di parent yang sama (di tkinter asli ini error)")
        else:
            cat.append(f"{len(tanpa)} widget belum di-pack/grid/place, jadi tidak tampil")
        return _hasil("5a", judul, bobot, skor, cat, lab.transkrip())


def s5_tambah_hapus(files):
    judul, bobot = "Tambah dan hapus item, total selalu benar", 5
    skor, cat = 0, []
    with Lab(files, "kasir", pasang_tk=True) as lab:
        d = _s5_siapkan(lab, cat)
        if d is None or len(d["entri"]) < 2 or not d["tambah"] or not d["listbox"]:
            cat.append("Perlu 2 Entry, tombol Tambah, dan Listbox untuk diuji")
            return _hasil("5b", judul, bobot, 0, cat, lab.transkrip() if d is not None else "")
        em, eh, lb = d["entri"][0], d["entri"][1], d["listbox"]
        for menu, harga in (("Kopi Susu", 22000), ("Croissant", 20000)):
            _isi(em, menu)
            _isi(eh, str(harga))
            lab.catat(f"isi Entry menu = {menu!r}, harga = {str(harga)!r}")
            st = _klik(lab, d["tambah"], "Tambah")
            if st[0] != "ok":
                cat.append(_gagal(st, "Klik Tambah"))
                return _hasil("5b", judul, bobot, 0, cat, lab.transkrip())
            if menu == "Kopi Susu":
                kosong = em.get() == "" and eh.get() == ""
        it = _items(lb)
        lab.catat(f"Isi Listbox: {it!r}; label: {d['total'].cget('text') if d['total'] else None!r}")
        if len(it) == 2 and _cocok_item(it[0], "Kopi Susu", 22000) and _cocok_item(it[1], "Croissant", 20000):
            skor += 1
            cat.append("Item masuk dengan format \"Kopi Susu - Rp22000\" ✓")
        else:
            cat.append(f"Listbox harus berisi ['Kopi Susu - Rp22000', 'Croissant - Rp20000'], ternyata {_potong(repr(it), 70)}")
        if kosong:
            skor += 1
            cat.append("Kedua Entry dikosongkan setelah Tambah ✓")
        else:
            cat.append("Setelah Tambah, Entry menu dan harga harus dikosongkan")
        if _cocok_total(d["total"], 42000):
            skor += 1
            cat.append("Total: Rp42000 ✓")
        else:
            cat.append(f"Label total harus \"Total: Rp42000\", ternyata {d['total'].cget('text') if d['total'] else None!r}")
        if d["hapus"] is None:
            cat.append("Tombol Hapus belum ada")
            return _hasil("5b", judul, bobot, skor, cat, lab.transkrip())
        lb.selection_clear(0, "end")
        lb.selection_set(0)
        lab.catat("pilih item pertama di Listbox")
        st = _klik(lab, d["hapus"], "Hapus")
        it = _items(lb)
        if st[0] == "ok" and len(it) == 1 and _cocok_item(it[0], "Croissant", 20000):
            skor += 1
            cat.append("Hapus menghapus item yang dipilih ✓")
        else:
            cat.append(_gagal(st, "Klik Hapus") if st[0] != "ok" else f"Setelah menghapus item pertama, Listbox harus ['Croissant - Rp20000'], ternyata {_potong(repr(it), 60)}")
        if st[0] == "ok" and _cocok_total(d["total"], 20000):
            skor += 1
            cat.append("Total ikut berkurang jadi Rp20000 ✓")
        else:
            cat.append(f"Setelah hapus, label total harus \"Total: Rp20000\", ternyata {d['total'].cget('text') if d['total'] else None!r}")
        return _hasil("5b", judul, bobot, skor, cat, lab.transkrip())


def s5_error(files):
    judul, bobot = "messagebox untuk menu kosong, harga bukan angka, hapus tanpa pilihan", 4
    skor, cat = 0, []
    with Lab(files, "kasir", pasang_tk=True) as lab:
        d = _s5_siapkan(lab, cat)
        if d is None or len(d["entri"]) < 2 or not d["tambah"] or not d["listbox"]:
            cat.append("Perlu 2 Entry, tombol Tambah, dan Listbox untuk diuji")
            return _hasil("5c", judul, bobot, 0, cat, lab.transkrip() if d is not None else "")
        ft, em, eh, lb = d["ft"], d["entri"][0], d["entri"][1], d["listbox"]

        def coba(menu, harga, label):
            _isi(em, menu)
            _isi(eh, harga)
            n_pesan, n_item = len(ft.REG.pesan), lb.size()
            lab.catat(f"isi Entry menu = {menu!r}, harga = {harga!r}")
            st = _klik(lab, d["tambah"], "Tambah")
            baru = ft.REG.pesan[n_pesan:]
            if baru:
                lab.catat(f"messagebox.{baru[0][0]}({baru[0][1]!r}, {baru[0][2]!r})")
            return st, bool(baru), lb.size() == n_item

        st, ada, tetap = coba("", "5000", "menu kosong")
        if st[0] == "ok" and ada and tetap:
            skor += 1
            cat.append("Menu kosong → messagebox, tidak ditambahkan ✓")
        else:
            cat.append("Menu kosong harus memunculkan messagebox dan tidak menambah item" if st[0] == "ok" else _gagal(st, "Tambah dengan menu kosong"))
        st, ada, tetap = coba("Teh", "abc", "harga bukan angka")
        if st[0] == "ok" and tetap:
            skor += 1
            cat.append("Harga \"abc\" tidak membuat program error dan tidak ditambahkan ✓")
        else:
            cat.append("Harga \"abc\" membuat program error: tangkap dengan try-except ValueError" if st[0] != "ok" else "Harga \"abc\" tidak boleh ditambahkan")
        if st[0] == "ok" and ada:
            skor += 1
            cat.append("Harga bukan angka → messagebox ✓")
        else:
            cat.append("Harga bukan angka harus memunculkan messagebox.showerror")
        if d["hapus"] is not None:
            lb.selection_clear(0, "end")
            n_pesan, n_item = len(ft.REG.pesan), lb.size()
            lab.catat("klik Hapus tanpa memilih item")
            st = _klik(lab, d["hapus"], "Hapus")
            if st[0] == "ok" and len(ft.REG.pesan) > n_pesan and lb.size() == n_item:
                skor += 1
                cat.append("Hapus tanpa pilihan → messagebox ✓")
            else:
                cat.append("Hapus tanpa memilih item harus memunculkan messagebox, bukan error" if st[0] == "ok" else _gagal(st, "Hapus tanpa pilihan"))
        return _hasil("5c", judul, bobot, skor, cat, lab.transkrip())


def s5_event(files):
    judul, bobot = "Enter = klik Tambah (bind), command tanpa kurung", 2
    skor, cat = 0, []
    with Lab(files, "kasir", pasang_tk=True) as lab:
        d = _s5_siapkan(lab, cat)
        if d is None:
            return _hasil("5d", judul, bobot, 0, cat, "")
        if d["pesan_awal"] or (d["tambah"] is not None and not callable(d["tambah"].cget("command"))):
            cat.append("Ada fungsi yang langsung jalan saat jendela dibuat: tulis command=self.tambah (tanpa kurung)")
        elif d["tambah"] is not None:
            skor += 1
            cat.append("command tombol berupa fungsi, tidak langsung dijalankan ✓")
        ft = d["ft"]
        b = [x for x in ft.REG.binds if x[1] in ("<Return>", "<KP_Enter>", "<Key-Return>")]
        if not b:
            cat.append("Belum ada bind(\"<Return>\", ...)")
        elif len(d["entri"]) >= 2 and d["listbox"] is not None:
            _isi(d["entri"][0], "Es Teh")
            _isi(d["entri"][1], "8000")
            n = d["listbox"].size()
            w, _, fn = b[-1]
            st = lab.jalan(lambda: fn(_Event(w)))
            lab.catat("tekan Enter → " + ("ok" if st[0] == "ok" else f"(!) {st[2]}"))
            if st[0] == "ok" and d["listbox"].size() == n + 1:
                skor += 1
                cat.append("Tekan Enter menambah item ✓")
            elif st[0] != "ok":
                cat.append(_gagal(st, "Tekan Enter") + " (fungsi yang di-bind menerima satu argumen event)")
            else:
                cat.append("Tekan Enter belum menambah item")
        return _hasil("5d", judul, bobot, skor, cat, lab.transkrip())


# ================================================================ titik masuk
RUBRIK = {
    "s1": [("1a", s1_kelas_atribut, 8), ("1b", s1_studio_jadwal, 8), ("1c", s1_penonton, 6), ("1d", s1_tampilkan, 6), ("1e", s1_program, 2)],
    "s2": [("2A", s2_a, 5), ("2B", s2_b, 5), ("2C", s2_c, 5), ("2D", s2_d, 5)],
    "s3": [("3a", s3_hitung, 5), ("3b", s3_baca, 4), ("3c", s3_main, 6)],
    "s4": [("4a", s4_struktur, 4), ("4b", s4_crud, 8), ("4c", s4_pinjam, 4), ("4d", s4_guard, 2), ("4e", s4_output, 2)],
    "s5": [("5a", s5_tampilan, 4), ("5b", s5_tambah_hapus, 5), ("5c", s5_error, 4), ("5d", s5_event, 2)],
}


def nilai(soal, files):
    """soal: 's1'..'s5'; files: dict nama_file -> isi. Mengembalikan dict hasil."""
    info = SOAL[soal]
    files = {k: (v if v and v.strip() else None) for k, v in files.items() if k in info["file"]}
    for f in info["file"]:
        files.setdefault(f, None)
    hasil = []
    for kode, fn, bobot in RUBRIK[soal]:
        try:
            hasil.append(fn(files))
        except Exception as e:        # bug grader: jangan sampai seluruh penilaian gagal
            hasil.append(_hasil(kode, kode, bobot, 0, [f"Grader error: {type(e).__name__}: {e}"]))
    maks = sum(b for _, _, b in RUBRIK[soal])
    return {"soal": soal, "judul": info["judul"], "total": sum(h["skor"] for h in hasil), "maks": maks,
            "versi": VERSI, "tes": hasil}


def nilai_json(soal, files_json):
    return json.dumps(nilai(soal, json.loads(files_json)))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    soal = sys.argv[1]
    berkas = {}
    for p in sys.argv[2:]:
        if p.endswith(".py"):
            with open(p, encoding="utf-8") as f:
                berkas[os.path.basename(p)] = f.read()
    r = nilai(soal, berkas)
    for t in r["tes"]:
        print(f"{t['kode']:>3} {t['skor']:>2}/{t['bobot']:<2} {t['catatan']}")
    print(f"TOTAL {r['total']}/{r['maks']}")
    if "-v" in sys.argv:
        for t in r["tes"]:
            print(f"\n===== {t['kode']} =====\n{t['transkrip']}")
