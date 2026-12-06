"""Portapapeles del sistema, para el menú del clic derecho de la interfaz.

La ventana de BeatSync no tiene el menú contextual del navegador, y leer el portapapeles desde la
página pide permisos que WebView2/WebKit no conceden; lo hace Python directo con el sistema.
"""
from __future__ import annotations

import subprocess
import sys

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


def _win():
    import ctypes
    from ctypes import wintypes
    u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
    u32.GetClipboardData.restype = wintypes.HANDLE
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalAlloc.restype = wintypes.HGLOBAL
    u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    return ctypes, u32, k32


def _open(u32):
    import time
    for _ in range(10):            # otra app puede tenerlo abierto un instante
        if u32.OpenClipboard(None):
            return True
        time.sleep(0.02)
    return False


def get_text() -> str:
    if sys.platform == "win32":
        ctypes, u32, k32 = _win()
        if not _open(u32):
            return ""
        try:
            h = u32.GetClipboardData(CF_UNICODETEXT)
            if not h:
                return ""
            p = k32.GlobalLock(h)
            try:
                return ctypes.wstring_at(p) if p else ""
            finally:
                k32.GlobalUnlock(h)
        finally:
            u32.CloseClipboard()
    if sys.platform == "darwin":
        return subprocess.run(["pbpaste"], capture_output=True, text=True).stdout
    try:
        import tkinter
        r = tkinter.Tk(); r.withdraw()
        try:
            return r.clipboard_get()
        finally:
            r.destroy()
    except Exception:
        return ""


def set_text(text: str) -> bool:
    if sys.platform == "win32":
        ctypes, u32, k32 = _win()
        data = (text + "\0").encode("utf-16-le")
        h = k32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        p = k32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        k32.GlobalUnlock(h)
        if not _open(u32):
            return False
        try:
            u32.EmptyClipboard()
            return bool(u32.SetClipboardData(CF_UNICODETEXT, h))
        finally:
            u32.CloseClipboard()
    if sys.platform == "darwin":
        return subprocess.run(["pbcopy"], input=text, text=True).returncode == 0
    return False
