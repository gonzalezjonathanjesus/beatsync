"""Ventana translúcida de verdad: se ve el escritorio (o Ableton) desenfocado detrás de BeatSync.

- Mac: mac_glass.py: Liquid Glass (NSGlassEffectView, macOS 26+) o NSVisualEffectView oscuro.
- Windows 11 22H2 o más nuevo: el material Acrylic del sistema (DwmSetWindowAttribute
  DWMWA_SYSTEMBACKDROP_TYPE) con el marco extendido a toda la ventana; el formulario se pinta de
  negro (que el compositor toma como transparente) y WebView2 con fondo transparente.
- En cualquier otro caso (Windows 10, navegador, falla): sin translucidez; la interfaz usa su
  fondo propio. Nunca rompe la ventana.
"""
from __future__ import annotations

import sys

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMSBT_NONE = 1
DWMSBT_TRANSIENTWINDOW = 3          # Acrylic del sistema: deja ver las ventanas de atrás, pero con un tinte gris fuerte
ACCENT_ENABLE_BLURBEHIND = 3        # desenfoque puro (en Windows 11 22H2+ deja la ventana negra: no se usa)
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4 # Acrylic con tinte propio (experimental: en 24H2 la ventana queda negra)
ACRYLIC_TINT = 0x18100E0C           # AABBGGRR: alfa 0x18 (~10 %) sobre un gris azulado muy oscuro
WCA_ACCENT_POLICY = 19


def _blur_behind(hwnd: int) -> bool:
    """Desenfoque de lo que está detrás, sin el tinte del Acrylic (SetWindowCompositionAttribute)."""
    import ctypes
    from ctypes import wintypes

    class ACCENT_POLICY(ctypes.Structure):
        _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                    ("GradientColor", wintypes.DWORD), ("AnimationId", ctypes.c_int)]

    class WCA_DATA(ctypes.Structure):
        _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.c_void_p), ("SizeOfData", ctypes.c_size_t)]

    accent = ACCENT_POLICY(ACCENT_ENABLE_ACRYLICBLURBEHIND, 2, ACRYLIC_TINT, 0)
    data = WCA_DATA(WCA_ACCENT_POLICY, ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p), ctypes.sizeof(accent))
    fn = ctypes.windll.user32.SetWindowCompositionAttribute
    return bool(fn(wintypes.HWND(hwnd), ctypes.byref(data)))


# "acrylic" (por defecto): el material Acrylic del sistema, probado en Windows 11 24H2.
# "accent": Acrylic con tinte propio vía SetWindowCompositionAttribute; en 24H2 deja la ventana negra.
import os as _os
EFFECT = _os.environ.get("BEATSYNC_WINDOW_EFFECT", "acrylic")


def mode() -> str | None:
    if sys.platform == "darwin":
        return "mac"
    if sys.platform == "win32":
        try:
            if sys.getwindowsversion().build >= 22621:
                return "windows"
        except Exception:
            pass
    return None


def window_kwargs(theme_glass: bool) -> dict:
    """Argumentos extra para webview.create_window."""
    m = mode() if theme_glass else None
    if m == "mac":
        return {"transparent": True}      # el vidrio lo pone mac_glass (Liquid Glass o vibrancy oficial)
    if m == "windows":
        return {"background_color": "#000000"}
    return {}


def _find_webview2(control):
    for c in control.Controls:
        if type(c).__name__ == "WebView2" or c.GetType().Name == "WebView2":
            return c
        found = _find_webview2(c)
        if found is not None:
            return found
    return None


_errors: list[str] = []


def info() -> dict:
    """Qué material quedó (para mostrarlo en Ajustes)."""
    if mode() != "mac":
        return {}
    try:
        import mac_glass
        d = dict(mac_glass.last)
    except Exception as e:  # noqa: BLE001
        d = {"material": None, "error": f"{type(e).__name__}: {e}"}
    if _errors and not d.get("material"):
        d["error"] = _errors[-1]
    return d


def apply(window) -> bool:
    """Se llama cuando la ventana ya está visible. Devuelve True si quedó translúcida."""
    m = mode()
    try:
        if m == "mac":
            try:
                window.events.shown.wait(10)        # pywebview llama al inicio antes de mostrar la ventana
            except Exception:
                pass
            import mac_glass
            return mac_glass.apply(window.title)
        if m == "windows":
            return _apply_windows(window)
    except Exception as e:  # noqa: BLE001
        _errors.append(f"{type(e).__name__}: {e}")
        print("BeatSync: sin translucidez:", e)
    return False


def _apply_windows(window) -> bool:
    import ctypes
    from System import Action  # type: ignore  (pythonnet, viene con pywebview)
    from System.Drawing import Color  # type: ignore

    form = window.native
    result = {"ok": False, "err": None}

    def on_ui_thread():
        try:
            hwnd = int(str(form.Handle))
            dwm = ctypes.windll.dwmapi

            class MARGINS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]

            dark = ctypes.c_int(1)
            dwm.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark), 4)
            dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(-1, -1, -1, -1)))
            if EFFECT == "acrylic" or not _blur_behind(hwnd):
                backdrop = ctypes.c_int(DWMSBT_TRANSIENTWINDOW)
                hr = dwm.DwmSetWindowAttribute(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(backdrop), 4)
                if hr != 0:
                    raise OSError(f"DwmSetWindowAttribute devolvió {hr:#x}")
            form.BackColor = Color.Black
            wv = _find_webview2(form)
            if wv is None:
                raise RuntimeError("no encontré el WebView2")
            wv.DefaultBackgroundColor = Color.Transparent
            result["ok"] = True
        except Exception as e:  # noqa: BLE001
            result["err"] = e

    form.Invoke(Action(on_ui_thread))
    if result["err"]:
        raise result["err"]
    return result["ok"]
