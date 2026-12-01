"""Modul sqlite3 untuk autograder di browser (Pyodide).

Pyodide di halaman ini tidak membawa _sqlite3 bawaan, jadi modul ini meniru
API sqlite3 Python (connect, cursor, execute, fetchone/fetchall, commit,
rollback, rowcount, lastrowid, error) di atas SQLite versi WebAssembly (sql.js).
File .db disimpan di filesystem Pyodide seperti biasa, dan perubahan baru
masuk ke file setelah commit(), sama seperti sqlite3 asli.
"""

import datetime as _dt
import json as _json
import os as _os
import re as _re

from js import SQLB as _B
from pyodide.ffi import to_js as _to_js

apilevel = "2.0"
paramstyle = "qmark"
threadsafety = 1
version = "2.6.0"
PARSE_DECLTYPES = 1
PARSE_COLNAMES = 2
SQLITE_OK = 0


class Warning(Exception):
    pass


class Error(Exception):
    pass


class InterfaceError(Error):
    pass


class DatabaseError(Error):
    pass


class DataError(DatabaseError):
    pass


class OperationalError(DatabaseError):
    pass


class IntegrityError(DatabaseError):
    pass


class InternalError(DatabaseError):
    pass


class ProgrammingError(DatabaseError):
    pass


class NotSupportedError(DatabaseError):
    pass


try:
    sqlite_version = str(_B.version())
except Exception:
    sqlite_version = "3.0.0"
sqlite_version_info = tuple(int(x) for x in sqlite_version.split(".")[:3])

_VERSI = {}          # path absolut -> nomor versi isi file


def _error_dari(pesan):
    pesan = str(pesan)
    if pesan.startswith("Error: "):
        pesan = pesan[7:]
    m = pesan.lower()
    if "constraint failed" in m or "datatype mismatch" in m:
        return IntegrityError(pesan)
    if "not an error" in m:
        return ProgrammingError(pesan)
    return OperationalError(pesan)


# ---------------------------------------------------------------- membaca teks SQL
def _tanpa_string(sql):
    """Teks SQL dengan isi string dan komentar diganti spasi (untuk menghitung ? dan ;)."""
    out, i, n = [], 0, len(sql)
    while i < n:
        c = sql[i]
        if c in ("'", '"', "`"):
            j = i + 1
            while j < n:
                if sql[j] == c:
                    if j + 1 < n and sql[j + 1] == c:
                        j += 2
                        continue
                    break
                j += 1
            out.append(" " * (j - i + 1))
            i = j + 1
        elif c == "[":
            j = sql.find("]", i + 1)
            j = n - 1 if j < 0 else j
            out.append(" " * (j - i + 1))
            i = j + 1
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(" " * (j - i))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _kata_awal(sql):
    m = _re.match(r"\s*(\w+)", _tanpa_string(sql))
    return m.group(1).upper() if m else ""


def _cek_satu_statement(sql):
    bersih = _tanpa_string(sql)
    k = bersih.find(";")
    if k >= 0 and bersih[k + 1:].replace(";", "").strip():
        raise ProgrammingError("You can only execute one statement at a time.")


def _siapkan_param(sql, parameters):
    bersih = _tanpa_string(sql)
    bernama = _re.findall(r"[:@$]([A-Za-z_]\w*)", bersih)
    if isinstance(parameters, dict):
        out = {}
        for nama in bernama:
            if nama not in parameters:
                raise ProgrammingError(f"You did not supply a value for binding parameter :{nama}.")
            out[":" + nama] = _nilai(parameters[nama], nama)
        return out
    if parameters is None:
        parameters = ()
    try:
        daftar = list(parameters)
    except TypeError:
        raise ProgrammingError("parameters are of unsupported type") from None
    jumlah = len(_re.findall(r"\?\d*", bersih)) + len(bernama)
    if jumlah != len(daftar):
        raise ProgrammingError(
            f"Incorrect number of bindings supplied. The current statement uses {jumlah}, and there are {len(daftar)} supplied."
        )
    return [_nilai(v, i + 1) for i, v in enumerate(daftar)]


def _nilai(v, posisi):
    if v is None or isinstance(v, (str, int, float)):
        if isinstance(v, int) and not isinstance(v, bool) and abs(v) > 2 ** 63 - 1:
            raise OverflowError("Python int too large to convert to SQLite INTEGER")
        return int(v) if isinstance(v, bool) else v
    if isinstance(v, (_dt.datetime, _dt.date)):
        return v.isoformat(" ") if isinstance(v, _dt.datetime) else v.isoformat()
    raise ProgrammingError(f"Error binding parameter {posisi}: type '{type(v).__name__}' is not supported")


def _ubah_sel(x):
    if isinstance(x, dict):
        if "f" in x:
            return float(x["f"])
        if "b" in x:
            return bytes(x["b"])
    return x


# ---------------------------------------------------------------- Row
class Row:
    def __init__(self, cursor, values):
        self._v = tuple(values)
        self._k = [d[0] for d in (cursor.description or ())]

    def keys(self):
        return list(self._k)

    def __getitem__(self, i):
        if isinstance(i, str):
            for k, v in zip(self._k, self._v):
                if k.lower() == i.lower():
                    return v
            raise IndexError("No item with that key")
        return self._v[i]

    def __len__(self):
        return len(self._v)

    def __iter__(self):
        return iter(self._v)

    def __eq__(self, other):
        return isinstance(other, Row) and self._k == other._k and self._v == other._v

    def __hash__(self):
        return hash((tuple(self._k), self._v))

    def __repr__(self):
        return f"<sqlite3.Row object at {hex(id(self))}>"


# ---------------------------------------------------------------- Cursor
class Cursor:
    arraysize = 1

    def __init__(self, connection):
        if not isinstance(connection, Connection):
            raise TypeError("argument 1 must be sqlite3.Connection")
        self.connection = connection
        self._rows = []
        self._i = 0
        self.rowcount = -1
        self.lastrowid = None
        self.description = None
        self.row_factory = None
        self._tutup = False

    def _cek(self):
        if self._tutup:
            raise ProgrammingError("Cannot operate on a closed cursor.")
        self.connection._cek_tutup()

    def execute(self, sql, parameters=(), /):
        self._cek()
        if not isinstance(sql, str):
            raise TypeError(f"execute() argument 1 must be str, not {type(sql).__name__}")
        _cek_satu_statement(sql)
        param = _siapkan_param(sql, parameters)
        jenis = _kata_awal(sql)
        res = self.connection._jalankan(sql, param, jenis)
        kolom = res.get("cols") or []
        self.description = tuple((c, None, None, None, None, None, None) for c in kolom) or None
        pabrik = self.row_factory or self.connection.row_factory
        baris = []
        for r in res.get("rows") or []:
            t = tuple(_ubah_sel(x) for x in r)
            baris.append(pabrik(self, t) if pabrik else t)
        self._rows, self._i = baris, 0
        if jenis in ("INSERT", "UPDATE", "DELETE", "REPLACE"):
            self.rowcount = int(res.get("changes", 0))
            self.connection.total_changes += self.rowcount
        else:
            self.rowcount = -1
        if jenis in ("INSERT", "REPLACE"):
            self.lastrowid = int(res.get("last", 0))
        return self

    def executemany(self, sql, seq_of_parameters, /):
        self._cek()
        jenis = _kata_awal(sql)
        if jenis not in ("INSERT", "UPDATE", "DELETE", "REPLACE"):
            raise ProgrammingError("executemany() can only execute DML statements.")
        total = 0
        for p in seq_of_parameters:
            self.execute(sql, p)
            total += max(self.rowcount, 0)
        self.rowcount = total
        self._rows, self._i = [], 0
        return self

    def executescript(self, sql_script, /):
        self._cek()
        self.connection._skrip(sql_script)
        self._rows, self._i = [], 0
        return self

    def fetchone(self):
        self._cek()
        if self._i < len(self._rows):
            r = self._rows[self._i]
            self._i += 1
            return r
        return None

    def fetchmany(self, size=None):
        self._cek()
        size = self.arraysize if size is None else size
        r = self._rows[self._i:self._i + size]
        self._i += len(r)
        return r

    def fetchall(self):
        self._cek()
        r = self._rows[self._i:]
        self._i = len(self._rows)
        return r

    def __iter__(self):
        return self

    def __next__(self):
        r = self.fetchone()
        if r is None:
            raise StopIteration
        return r

    def close(self):
        self._tutup = True

    def setinputsizes(self, sizes):
        pass

    def setoutputsize(self, size, column=None):
        pass


# ---------------------------------------------------------------- Connection
class Connection:
    def __init__(self, database, timeout=5.0, detect_types=0, isolation_level="", check_same_thread=True,
                 factory=None, cached_statements=128, uri=False, **kwargs):
        path = _os.fspath(database)
        if isinstance(path, bytes):
            path = path.decode()
        if uri and path.startswith("file:"):
            path = path[5:].split("?", 1)[0]
        self._memori = path in (":memory:", "")
        self._path = None if self._memori else _os.path.abspath(path)
        if not self._memori:
            folder = _os.path.dirname(self._path)
            if not _os.path.isdir(folder) or _os.path.isdir(self._path):
                raise OperationalError("unable to open database file")
            if not _os.path.exists(self._path):
                open(self._path, "wb").close()
        self._id = None
        self._versi = None
        self._tx = False
        self._tutup = False
        self.isolation_level = isolation_level
        self.row_factory = None
        self.text_factory = str
        self.total_changes = 0
        self._muat()

    # ---- isi file <-> sql.js
    def _muat(self):
        if self._id is not None:
            _B.close(self._id)
        data = None
        if not self._memori:
            with open(self._path, "rb") as f:
                isi = f.read()
            if isi:
                data = _to_js(isi)
        try:
            self._id = _B.open(data)
        except Exception as e:
            raise DatabaseError("file is not a database") from e
        self._versi = None if self._memori else _VERSI.get(self._path, 0)

    def _segarkan(self):
        if not self._memori and not self._tx and _VERSI.get(self._path, 0) != self._versi:
            self._muat()

    def _simpan(self):
        if self._memori:
            return
        isi = _B.exportDb(self._id).to_bytes()
        with open(self._path, "wb") as f:
            f.write(isi)
        _VERSI[self._path] = _VERSI.get(self._path, 0) + 1
        self._versi = _VERSI[self._path]

    def _exec(self, sql):
        e = str(_B.exec(self._id, sql))
        if e:
            raise _error_dari(e)

    def _cek_tutup(self):
        if self._tutup:
            raise ProgrammingError("Cannot operate on a closed database.")

    def _jalankan(self, sql, param, jenis):
        self._cek_tutup()
        if jenis in ("BEGIN",):
            if self._tx:
                raise OperationalError("cannot start a transaction within a transaction")
            self._segarkan()
            self._exec(sql)
            self._tx = True
            return {"cols": [], "rows": [], "changes": 0, "last": 0}
        if jenis in ("COMMIT", "END"):
            if self._tx:
                self._exec("COMMIT")
                self._tx = False
                self._simpan()
                return {"cols": [], "rows": [], "changes": 0, "last": 0}
            raise OperationalError("cannot commit - no transaction is active")
        if jenis == "ROLLBACK":
            if self._tx:
                self._exec("ROLLBACK")
                self._tx = False
                return {"cols": [], "rows": [], "changes": 0, "last": 0}
            raise OperationalError("cannot rollback - no transaction is active")
        if not self._tx:
            self._segarkan()
            if jenis in ("INSERT", "UPDATE", "DELETE", "REPLACE") and self.isolation_level is not None:
                self._exec("BEGIN")
                self._tx = True
        res = _json.loads(str(_B.run(self._id, sql, _json.dumps(param))))
        if "error" in res:
            raise _error_dari(res["error"])
        if not self._tx and jenis not in ("SELECT", "WITH", "VALUES", "EXPLAIN"):
            self._simpan()
        return res

    def _skrip(self, skrip):
        self._cek_tutup()
        if self._tx:
            self.commit()
        self._segarkan()
        self._exec(skrip)
        self._simpan()

    # ---- API publik
    @property
    def in_transaction(self):
        return self._tx

    def cursor(self, factory=Cursor):
        self._cek_tutup()
        return factory(self)

    def execute(self, sql, parameters=(), /):
        return self.cursor().execute(sql, parameters)

    def executemany(self, sql, parameters, /):
        return self.cursor().executemany(sql, parameters)

    def executescript(self, sql_script, /):
        return self.cursor().executescript(sql_script)

    def commit(self):
        self._cek_tutup()
        if self._tx:
            self._exec("COMMIT")
            self._tx = False
            self._simpan()

    def rollback(self):
        self._cek_tutup()
        if self._tx:
            self._exec("ROLLBACK")
            self._tx = False

    def close(self):
        if self._tutup:
            return
        if self._tx:
            try:
                self._exec("ROLLBACK")
            except Error:
                pass
            self._tx = False
        _B.close(self._id)
        self._tutup = True

    def create_function(self, *args, **kwargs):
        raise NotSupportedError("create_function() tidak didukung di autograder")

    def __enter__(self):
        self._cek_tutup()
        return self

    def __exit__(self, tipe, nilai, tb):
        if tipe is None:
            self.commit()
        else:
            try:
                self.rollback()
            except Error:
                pass
        return False


def connect(database, timeout=5.0, detect_types=0, isolation_level="", check_same_thread=True,
            factory=Connection, cached_statements=128, uri=False, **kwargs):
    return factory(database, timeout=timeout, detect_types=detect_types, isolation_level=isolation_level,
                   check_same_thread=check_same_thread, cached_statements=cached_statements, uri=uri)


def complete_statement(statement):
    return _tanpa_string(statement).rstrip().endswith(";")


def register_adapter(*args, **kwargs):
    pass


def register_converter(*args, **kwargs):
    pass


Binary = memoryview
