"""Limpieza de las copias "(en grilla)" que hacían las versiones anteriores a la 4.1.

Solo toca archivos con ese sufijo exacto (y sus .asd de Ableton) y siempre los manda a la Papelera,
así que se pueden restaurar.
"""
import os
import re
import sys

import state as st
from core import DEFAULT_FOLDER

_COPY = re.compile(r" \(en grilla\)( \d+)?\.wav(\.asd)?$", re.IGNORECASE)


def _folders() -> list[str]:
    mem = st.load()
    seen, out = set(), []
    for f in list(mem.get("recent_folders") or []) + [DEFAULT_FOLDER]:
        k = os.path.normcase(os.path.abspath(f))
        if k not in seen and os.path.isdir(f):
            seen.add(k)
            out.append(f)
    return out


def scan() -> dict:
    files = []
    for folder in _folders():
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for n in names:
            if _COPY.search(n):
                p = os.path.join(folder, n)
                if os.path.isfile(p):
                    files.append(p)
    size = sum(os.path.getsize(p) for p in files)
    beats = [p for p in files if not p.lower().endswith(".asd")]
    return {"files": files, "count": len(beats), "bytes": size, "folders": _folders()}


def _recycle(paths: list[str]) -> list[str]:
    """Manda a la Papelera. Devuelve los que no pudo (p. ej. abiertos en Ableton)."""
    if sys.platform == "darwin":
        return _trash_mac(paths)
    if sys.platform != "win32":
        failed = []
        for p in paths:
            try:
                os.remove(p)
            except OSError:
                failed.append(p)
        return failed
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 4, 0x10, 0x40, 0x400
    failed = []
    for p in paths:   # de a uno: si uno está bloqueado, los demás igual se limpian
        op = SHFILEOPSTRUCTW(wFunc=FO_DELETE, pFrom=os.path.abspath(p) + "\0\0",
                             fFlags=FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI)
        if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) != 0 or os.path.exists(p):
            failed.append(p)
    return failed


def _trash_mac(paths: list[str]) -> list[str]:
    """Papelera del Mac (como "Trasladar a la papelera" del Finder: se puede usar "Devolver")."""
    failed = []
    try:
        from Foundation import NSFileManager, NSURL  # pyobjc, viene con pywebview en Mac
        fm = NSFileManager.defaultManager()
        for p in paths:
            ok, _url, _err = fm.trashItemAtURL_resultingItemURL_error_(NSURL.fileURLWithPath_(p), None, None)
            if not ok:
                failed.append(p)
        return failed
    except ImportError:
        pass
    trash = os.path.expanduser("~/.Trash")
    for p in paths:
        dest = os.path.join(trash, os.path.basename(p))
        n = 2
        while os.path.exists(dest):
            root, ext = os.path.splitext(os.path.basename(p))
            dest = os.path.join(trash, f"{root} {n}{ext}")
            n += 1
        try:
            os.rename(p, dest)
        except OSError:
            failed.append(p)
    return failed


def run() -> dict:
    found = scan()
    failed = _recycle(found["files"])
    done = [p for p in found["files"] if p not in failed]
    return {"moved": len([p for p in done if not p.lower().endswith(".asd")]),
            "locked": [os.path.basename(p) for p in failed if not p.lower().endswith(".asd")],
            "bytes": found["bytes"] - sum(os.path.getsize(p) for p in failed if os.path.exists(p))}
