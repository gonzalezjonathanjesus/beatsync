"""
Abre BeatSync como ventana de escritorio.
  1) pywebview (ventana nativa; arrastrar archivos da la ruta real)
  2) Edge/Chrome en modo app (ventana sin barra de navegador)
  3) el navegador por defecto
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import webbrowser

import paths
import server
import state as st

TITLE = "BeatSync"
SIZE = (560, 860)


def _window_color() -> str:
    """Color de la ventana mientras carga, igual al fondo del diseño elegido."""
    try:
        import state as st
        return "#121214" if st.load().get("ui_theme", "glass") == "classic" else "#0b0a0d"
    except Exception:
        return "#0b0a0d"


def _browser_app_cmd(url):
    cands = []
    if sys.platform == "win32":
        pf = [os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
              os.environ.get("PROGRAMFILES", r"C:\Program Files"), os.environ.get("LOCALAPPDATA", "")]
        for base in pf:
            cands += [os.path.join(base, r"Microsoft\Edge\Application\msedge.exe"),
                      os.path.join(base, r"Google\Chrome\Application\chrome.exe")]
    elif sys.platform == "darwin":
        cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    else:
        cands += [shutil.which(n) or "" for n in ("google-chrome", "chromium", "microsoft-edge")]
    for exe in cands:
        if exe and os.path.isfile(exe):
            profile = os.path.join(os.path.dirname(st.STATE_PATH), "ventana")
            return [exe, f"--app={url}", f"--window-size={SIZE[0]},{SIZE[1]}",
                    f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check"]
    return None


def _win_app_id():
    """Que Windows agrupe la ventana como 'BeatSync' (con su ícono) y no como Python."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TheSurrealRecords.BeatSync")
    except Exception:
        pass


def _win_set_icon(title=TITLE):
    """Pone el ícono de BeatSync en la ventana y la barra de tareas (corriendo desde el código,
    Windows mostraría el de Python)."""
    if sys.platform != "win32" or not os.path.isfile(paths.ICON_ICO):
        return
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = wintypes.HWND
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                      ctypes.c_int, ctypes.c_int, wintypes.UINT]
        user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        # solo ventanas de este proceso (la carpeta 'BeatSync' abierta en el Explorador tiene el mismo título)
        pid = os.getpid()
        found = []
        EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(h, _lp):
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(owner))
            if owner.value == pid and user32.IsWindowVisible(h):
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(h, buf, 256)
                if buf.value == title:
                    found.append(h)
            return True
        hwnd = None
        for _ in range(60):
            found.clear()
            user32.EnumWindows(EnumProc(cb), 0)
            if found:
                hwnd = found[0]
                break
            time.sleep(0.1)
        if not hwnd:
            return
        IMAGE_ICON, LR_LOADFROMFILE, WM_SETICON = 1, 0x10, 0x80
        big = user32.LoadImageW(None, paths.ICON_ICO, IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
        small = user32.LoadImageW(None, paths.ICON_ICO, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        if big:
            user32.SendMessageW(hwnd, WM_SETICON, 1, big)
        if small:
            user32.SendMessageW(hwnd, WM_SETICON, 0, small)
    except Exception as e:  # noqa: BLE001
        print("BeatSync: no pude poner el ícono:", e)


def _desktop_dir():
    try:
        import ctypes
        from ctypes import wintypes
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:  # escritorio
            return buf.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def ensure_dev_shortcut():
    """Corriendo desde la carpeta (sin instalador): crea una vez el acceso directo del escritorio
    con el ícono. La versión instalada lo crea el instalador."""
    if sys.platform != "win32" or paths.FROZEN:
        return
    mem = st.load()
    if mem.get("dev_shortcut_done"):
        return
    try:
        exe_dir = os.path.dirname(sys.executable)
        pyw = os.path.join(exe_dir, "pythonw.exe")
        target = pyw if os.path.isfile(pyw) else sys.executable
        script = os.path.join(paths.HERE, "beatsync.py")
        lnk = os.path.join(_desktop_dir(), "BeatSync.lnk")
        ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:BS_LNK);"
              "$s.TargetPath=$env:BS_TARGET;$s.Arguments=[char]34+$env:BS_SCRIPT+[char]34;"
              "$s.WorkingDirectory=$env:BS_DIR;$s.IconLocation=$env:BS_ICON;"
              "$s.Description='BeatSync para Ableton Live';$s.Save()")
        env = dict(os.environ, BS_LNK=lnk, BS_TARGET=target, BS_SCRIPT=script, BS_DIR=paths.HERE,
                   BS_ICON=paths.ICON_ICO + ",0")
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       env=env, capture_output=True, creationflags=paths.NO_WINDOW, timeout=20)
        if os.path.exists(lnk):
            mem["dev_shortcut_done"] = True
            st.save(mem)
    except Exception as e:  # noqa: BLE001
        print("BeatSync: no pude crear el acceso directo:", e)


def run(initial=None):
    _win_app_id()
    import threading
    threading.Thread(target=ensure_dev_shortcut, daemon=True).start()
    url, backend, _httpd = server.start()
    if initial:
        try:
            backend.source(initial) if os.path.isfile(initial) else None
        except Exception:
            pass
        if not os.path.isfile(initial):
            url += "?link=" + __import__("urllib.parse").parse.quote(initial)

    try:
        import webview  # type: ignore
        from webview.dom import DOMEventHandler  # type: ignore
    except Exception:
        webview = None

    if webview is not None:
        import translucency
        # la ventana abre siempre lista para ser transparente (aunque esté en Sólida), así cambiar a Glass
        # se ve bien al instante; en Sólida la interfaz pinta su propio fondo opaco encima
        extra = {"background_color": _window_color(), **translucency.window_kwargs(True)}
        backend.translucent = bool(translucency.mode())                # el HTML se sirve ya transparente
        window = webview.create_window(TITLE, url, width=SIZE[0], height=SIZE[1], min_size=(460, 640), **extra)
        backend.native = window

        def on_drop(e):
            files = (e.get("dataTransfer") or {}).get("files") or []
            for f in files:
                path = f.get("pywebviewFullPath")
                if path:
                    try:
                        backend.source(path)
                    except Exception as ex:  # noqa: BLE001
                        print("BeatSync:", ex)
                    break

        def bind(win):
            _win_set_icon()
            if backend.translucent and not translucency.apply(win):
                backend.translucent = False                                 # plan B: el fondo propio de la interfaz
                win.evaluate_js("window.winTranslucent = false; document.documentElement.classList.remove('translucent', 'mac')")
            if os.environ.get("BEATSYNC_GLASS_PAGE") == "off":    # diagnóstico: solo el material nativo
                win.evaluate_js("document.querySelector('.ambient').style.display='none'")
            if os.environ.get("BEATSYNC_DEBUG_GLASS"):
                time.sleep(2)
                print("[glass] clases de la página:", win.evaluate_js("document.documentElement.className"),
                      "| fondo body:", win.evaluate_js("getComputedStyle(document.body).backgroundColor"),
                      "| fondo html:", win.evaluate_js("getComputedStyle(document.documentElement).backgroundColor"),
                      "| translucency:", translucency.info(), flush=True)
            win.dom.document.events.dragover += DOMEventHandler(lambda e: None, True, True, debounce=500)
            win.dom.document.events.drop += DOMEventHandler(on_drop, True, True)

        webview.start(bind, window)
        return

    cmd = _browser_app_cmd(url)
    print(f"BeatSync abierto en {url}  (cerrá esta ventana para salir)")
    if cmd:
        proc = subprocess.Popen(cmd)
        proc.wait()
        time.sleep(0.5)
    else:
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
