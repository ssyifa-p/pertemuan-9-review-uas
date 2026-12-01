"""tkinter tiruan untuk autograder Soal 5 (Kasir Mini).

Pyodide di browser tidak bisa membuka jendela, jadi grader memasang modul ini
sebagai `tkinter` selama penilaian. Setiap widget yang dibuat dicatat di REG,
sehingga grader bisa mengisi Entry, mengklik Button (memanggil command-nya),
memilih item Listbox, dan membaca teks Label, persis seperti pengguna.
Perilaku dasarnya meniru tkinter asli (indeks "end", Entry.get/insert/delete,
Listbox.curselection, Label.config/cget, StringVar, pack/grid/place).
"""

import sys
import types


class TclError(Exception):
    pass


class _Registry:
    def __init__(self):
        self.reset()

    def reset(self):
        self.widgets = []
        self.binds = []
        self.pesan = []          # (jenis, judul, isi) dari messagebox
        self.roots = []


REG = _Registry()

END = "end"
INSERT = "insert"
ANCHOR = "anchor"
ACTIVE = "active"


def _idx(i, n, insert_pos=None):
    if isinstance(i, str):
        s = i.strip().lower()
        if s in ("end", "insert", "anchor", "active"):
            return n if s != "insert" or insert_pos is None else insert_pos
        if s.isdigit():
            return int(s)
        if "." in s:                       # indeks Text, mis. "1.0"
            return 0 if s in ("1.0", "0.0") else n
        raise TclError(f'bad index "{i}"')
    if isinstance(i, int):
        return max(0, min(int(i), n))
    raise TclError(f'bad index "{i}"')


# ---------------------------------------------------------------- variabel
class Variable:
    _default = ""

    def __init__(self, master=None, value=None, name=None):
        self._v = self._default if value is None else value
        self._watch = []

    def set(self, value):
        self._v = value
        for w in list(self._watch):
            try:
                w()
            except Exception:
                pass

    def get(self):
        return self._v

    def trace_add(self, mode, cb):
        self._watch.append(lambda: cb("", "", mode))
        return "trace"

    def trace(self, *a, **k):
        return "trace"


class StringVar(Variable):
    _default = ""

    def get(self):
        return str(self._v)


class IntVar(Variable):
    _default = 0

    def get(self):
        v = self._v
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, int):
            return v
        try:
            return int(str(v).strip())
        except ValueError:
            try:
                return int(float(str(v).strip()))
            except ValueError:
                raise TclError(f'expected integer but got "{v}"')


class DoubleVar(Variable):
    _default = 0.0

    def get(self):
        try:
            return float(str(self._v).strip())
        except ValueError:
            raise TclError(f'expected floating-point number but got "{self._v}"')


class BooleanVar(Variable):
    _default = False

    def get(self):
        v = self._v
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "on")
        return bool(v)


# ---------------------------------------------------------------- widget dasar
class Misc:
    _jenis = "Widget"

    def __init__(self, master=None, cnf=None, **kw):
        if cnf:
            kw = {**cnf, **kw}
        self.master = master
        self.kw = dict(kw)
        self.children = {}
        self._managers = set()
        self._gm = None
        self._destroyed = False
        REG.widgets.append(self)
        var = kw.get("textvariable")
        if isinstance(var, Variable):
            var._watch.append(lambda: None)

    # konfigurasi
    def configure(self, cnf=None, **kw):
        if cnf:
            kw = {**cnf, **kw}
        if not kw:
            return dict(self.kw)
        self.kw.update(kw)

    config = configure

    def cget(self, key):
        if key == "text" and isinstance(self.kw.get("textvariable"), Variable):
            return self.kw["textvariable"].get()
        return self.kw.get(key, "")

    def __setitem__(self, key, value):
        self.configure(**{key: value})

    def __getitem__(self, key):
        return self.cget(key)

    def keys(self):
        return list(self.kw)

    # geometry manager
    def _atur(self, nama):
        self._gm = nama
        if isinstance(self.master, Misc):
            self.master._managers.add(nama)
        return None

    def pack(self, cnf=None, **kw):
        return self._atur("pack")

    def grid(self, cnf=None, **kw):
        return self._atur("grid")

    def place(self, cnf=None, **kw):
        return self._atur("place")

    pack_configure = pack
    grid_configure = grid
    place_configure = place

    def pack_forget(self):
        self._gm = None

    grid_forget = grid_remove = place_forget = pack_forget

    # event
    def bind(self, sequence=None, func=None, add=None):
        if sequence is not None and func is not None:
            REG.binds.append((self, sequence, func))
        return "bind"

    def bind_all(self, sequence=None, func=None, add=None):
        return self.bind(sequence, func, add)

    def unbind(self, sequence, funcid=None):
        REG.binds[:] = [b for b in REG.binds if not (b[0] is self and b[1] == sequence)]

    def after(self, ms, func=None, *args):
        return "after#1"

    def after_cancel(self, _id):
        pass

    def destroy(self):
        self._destroyed = True

    def winfo_children(self):
        return [w for w in REG.widgets if w.master is self]

    def winfo_exists(self):
        return not self._destroyed

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None          # method lain (focus, update, ...) dianggap tidak melakukan apa-apa


class Tk(Misc):
    _jenis = "Tk"

    def __init__(self, *a, **kw):
        super().__init__(None)
        self._title = "tk"
        self._geometry = None
        REG.roots.append(self)

    def title(self, string=None):
        if string is None:
            return self._title
        self._title = str(string)

    wm_title = title

    def geometry(self, newGeometry=None):
        if newGeometry is None:
            return self._geometry or "200x200+0+0"
        self._geometry = str(newGeometry)

    wm_geometry = geometry

    def mainloop(self, n=0):
        pass

    def quit(self):
        pass


class Toplevel(Tk):
    _jenis = "Toplevel"

    def __init__(self, master=None, cnf=None, **kw):
        Misc.__init__(self, master, cnf, **kw)
        self._title = "toplevel"
        self._geometry = None


class Frame(Misc):
    _jenis = "Frame"


class LabelFrame(Frame):
    _jenis = "LabelFrame"


class Label(Misc):
    _jenis = "Label"


class Message(Label):
    _jenis = "Message"


class Button(Misc):
    _jenis = "Button"

    def invoke(self):
        cmd = self.kw.get("command")
        if callable(cmd):
            return cmd()
        return None


class Checkbutton(Button):
    _jenis = "Checkbutton"


class Radiobutton(Button):
    _jenis = "Radiobutton"


class Scrollbar(Misc):
    _jenis = "Scrollbar"

    def set(self, *a):
        pass


class Canvas(Misc):
    _jenis = "Canvas"


class Scale(Misc):
    _jenis = "Scale"


class Entry(Misc):
    _jenis = "Entry"

    def __init__(self, master=None, cnf=None, **kw):
        super().__init__(master, cnf, **kw)
        self._val = ""

    def _var(self):
        v = self.kw.get("textvariable")
        return v if isinstance(v, Variable) else None

    def _ambil(self):
        v = self._var()
        return str(v.get()) if v is not None else self._val

    def _simpan(self, s):
        v = self._var()
        if v is not None:
            v.set(s)
        else:
            self._val = s

    def get(self):
        return self._ambil()

    def insert(self, index, string):
        s = self._ambil()
        i = _idx(index, len(s))
        self._simpan(s[:i] + str(string) + s[i:])

    def delete(self, first, last=None):
        s = self._ambil()
        a = _idx(first, len(s))
        b = a + 1 if last is None else _idx(last, len(s))
        self._simpan(s[:a] + s[b:])


class Spinbox(Entry):
    _jenis = "Spinbox"


class Text(Misc):
    _jenis = "Text"

    def __init__(self, master=None, cnf=None, **kw):
        super().__init__(master, cnf, **kw)
        self._val = ""

    def get(self, index1="1.0", index2=None):
        return self._val + "\n"

    def insert(self, index, chars, *args):
        self._val = self._val + str(chars) if _idx(index, len(self._val)) else str(chars) + self._val

    def delete(self, index1, index2=None):
        self._val = ""


class Listbox(Misc):
    _jenis = "Listbox"

    def __init__(self, master=None, cnf=None, **kw):
        super().__init__(master, cnf, **kw)
        self._items = []
        self._sel = set()
        lv = kw.get("listvariable")
        if isinstance(lv, Variable) and isinstance(lv.get(), (list, tuple)):
            self._items = [str(x) for x in lv.get()]

    def size(self):
        return len(self._items)

    def insert(self, index, *elements):
        i = _idx(index, len(self._items))
        for k, e in enumerate(elements):
            self._items.insert(i + k, str(e) if not isinstance(e, str) else e)
        self._sel = set()

    def delete(self, first, last=None):
        n = len(self._items)
        a = _idx(first, n)
        b = a if last is None else _idx(last, n) if not (isinstance(last, str) and last.lower() == "end") else n - 1
        if a >= n:
            return
        del self._items[a:b + 1]
        self._sel = set()

    def get(self, first, last=None):
        n = len(self._items)
        a = _idx(first, n)
        if last is None:
            return self._items[a] if 0 <= a < n else ""
        b = n - 1 if isinstance(last, str) and last.lower() == "end" else _idx(last, n)
        return tuple(self._items[a:b + 1])

    def curselection(self):
        return tuple(sorted(i for i in self._sel if i < len(self._items)))

    def selection_set(self, first, last=None):
        n = len(self._items)
        a = _idx(first, n)
        b = a if last is None else (n - 1 if isinstance(last, str) and last.lower() == "end" else _idx(last, n))
        for i in range(a, b + 1):
            if i < n:
                self._sel.add(i)

    select_set = selection_set

    def selection_clear(self, first=0, last=None):
        self._sel = set()

    select_clear = selection_clear

    def selection_includes(self, index):
        return _idx(index, len(self._items)) in self._sel

    def index(self, index):
        return _idx(index, len(self._items))


class Menu(Misc):
    _jenis = "Menu"

    def add_command(self, cnf=None, **kw):
        pass

    def add_cascade(self, cnf=None, **kw):
        pass

    def add_separator(self, cnf=None, **kw):
        pass


class OptionMenu(Button):
    _jenis = "OptionMenu"

    def __init__(self, master, variable, value, *values, **kw):
        super().__init__(master, **kw)


class PhotoImage:
    def __init__(self, *a, **k):
        pass


# ---------------------------------------------------------------- submodul
def _pesan(jenis):
    def f(title=None, message=None, **kw):
        REG.pesan.append((jenis, str(title or ""), str(message if message is not None else kw.get("detail", ""))))
        return True if jenis.startswith("ask") else "ok"
    return f


class _Combobox(Entry):
    _jenis = "Combobox"

    def current(self, newindex=None):
        vals = list(self.kw.get("values") or [])
        if newindex is None:
            return vals.index(self.get()) if self.get() in vals else -1
        self._simpan(str(vals[newindex]))


class _Treeview(Misc):
    _jenis = "Treeview"

    def __init__(self, master=None, **kw):
        super().__init__(master, **kw)
        self._rows = {}
        self._n = 0
        self._sel = ()

    def insert(self, parent, index, iid=None, **kw):
        self._n += 1
        iid = iid or f"I{self._n:03d}"
        self._rows[iid] = kw
        return iid

    def delete(self, *items):
        for i in items:
            self._rows.pop(i, None)

    def get_children(self, item=None):
        return tuple(self._rows)

    def item(self, item, option=None, **kw):
        d = self._rows.get(item, {})
        if kw:
            d.update(kw)
        return d.get(option) if option else d

    def selection(self):
        return self._sel

    def heading(self, *a, **k):
        pass

    def column(self, *a, **k):
        pass


class _Style:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: None


def pasang():
    """Pasang tkinter tiruan di sys.modules. Mengembalikan fungsi untuk melepasnya."""
    simpan = {k: sys.modules.get(k) for k in ("tkinter", "tkinter.messagebox", "tkinter.ttk", "tkinter.constants",
                                              "tkinter.filedialog", "tkinter.simpledialog", "tkinter.font", "_tkinter")}
    tk = types.ModuleType("tkinter")
    nama_publik = {
        "TclError": TclError, "END": END, "INSERT": INSERT, "ANCHOR": ANCHOR, "ACTIVE": ACTIVE,
        "Variable": Variable, "StringVar": StringVar, "IntVar": IntVar, "DoubleVar": DoubleVar, "BooleanVar": BooleanVar,
        "Misc": Misc, "Widget": Misc, "Tk": Tk, "Toplevel": Toplevel, "Frame": Frame, "LabelFrame": LabelFrame,
        "Label": Label, "Message": Message, "Button": Button, "Checkbutton": Checkbutton, "Radiobutton": Radiobutton,
        "Scrollbar": Scrollbar, "Canvas": Canvas, "Scale": Scale, "Entry": Entry, "Spinbox": Spinbox, "Text": Text,
        "Listbox": Listbox, "Menu": Menu, "OptionMenu": OptionMenu, "PhotoImage": PhotoImage,
    }
    konst = {k: k.lower() for k in ("LEFT", "RIGHT", "TOP", "BOTTOM", "BOTH", "X", "Y", "NONE", "CENTER", "NORMAL",
                                     "DISABLED", "HIDDEN", "SINGLE", "BROWSE", "MULTIPLE", "EXTENDED", "WORD", "CHAR",
                                     "HORIZONTAL", "VERTICAL", "RIDGE", "GROOVE", "SUNKEN", "RAISED", "FLAT", "SOLID")}
    konst.update({"N": "n", "S": "s", "E": "e", "W": "w", "NE": "ne", "NW": "nw", "SE": "se", "SW": "sw",
                  "NS": "ns", "EW": "ew", "NSEW": "nsew", "YES": 1, "NO": 0, "TRUE": 1, "FALSE": 0, "SEL": "sel"})
    for k, v in {**nama_publik, **konst}.items():
        setattr(tk, k, v)
    const = types.ModuleType("tkinter.constants")
    for k, v in konst.items():
        setattr(const, k, v)
    const.END, const.INSERT = END, INSERT

    mb = types.ModuleType("tkinter.messagebox")
    for j in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askquestion", "askretrycancel", "askyesnocancel"):
        setattr(mb, j, _pesan(j))

    ttk = types.ModuleType("tkinter.ttk")
    for k in ("Frame", "LabelFrame", "Label", "Button", "Checkbutton", "Radiobutton", "Scrollbar", "Entry", "Spinbox",
              "Scale", "Menu"):
        setattr(ttk, k, nama_publik[k])
    ttk.Combobox = _Combobox
    ttk.Treeview = _Treeview
    ttk.Style = _Style
    ttk.Progressbar = type("Progressbar", (Misc,), {"_jenis": "Progressbar", "step": lambda self, *a: None,
                                                    "start": lambda self, *a: None, "stop": lambda self: None})
    ttk.Separator = type("Separator", (Misc,), {"_jenis": "Separator"})
    ttk.Notebook = type("Notebook", (Misc,), {"_jenis": "Notebook", "add": lambda self, *a, **k: None})

    fd = types.ModuleType("tkinter.filedialog")
    fd.askopenfilename = fd.asksaveasfilename = fd.askdirectory = lambda *a, **k: ""
    sd = types.ModuleType("tkinter.simpledialog")
    sd.askstring = sd.askinteger = sd.askfloat = lambda *a, **k: None
    font = types.ModuleType("tkinter.font")
    font.Font = _Style

    tk.messagebox, tk.ttk, tk.constants, tk.filedialog, tk.simpledialog, tk.font = mb, ttk, const, fd, sd, font
    sys.modules.update({"tkinter": tk, "tkinter.messagebox": mb, "tkinter.ttk": ttk, "tkinter.constants": const,
                        "tkinter.filedialog": fd, "tkinter.simpledialog": sd, "tkinter.font": font})
    REG.reset()

    def lepas():
        for k, v in simpan.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    return lepas
