"""Dónde está cada cosa, tanto corriendo desde el código como instalado (PyInstaller).

  RES_DIR   recursos del programa (interfaz, config por defecto, script de Ableton) — solo lectura
  BIN_DIR   ejecutables auxiliares que viajan con el programa (yt-dlp, deno)
  DATA_DIR  datos del usuario: %APPDATA%\\BeatSync o ~/Library/Application Support/BeatSync
"""
from __future__ import annotations

import copy
import json
import os
import sys

APP_NAME = "BeatSync"
VERSION = "4.2.0-beta.10"
FROZEN = bool(getattr(sys, "frozen", False))
HERE = os.path.dirname(os.path.abspath(__file__))

if FROZEN:
    RES_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    # Windows: junto a BeatSync.exe. Mac: dentro del .app (Contents/Frameworks/bin), firmado con el resto.
    BIN_DIR = (os.path.join(RES_DIR, "bin") if sys.platform == "darwin"
               else os.path.join(os.path.dirname(sys.executable), "bin"))
    REMOTE_SCRIPT_SRC = os.path.join(RES_DIR, "ableton_remote_script", "BeatSync")
else:
    RES_DIR = HERE
    BIN_DIR = os.path.join(os.path.dirname(HERE), "bin")
    if sys.platform == "darwin" and os.path.isdir(os.path.join(os.path.dirname(HERE), "bin-mac")):
        BIN_DIR = os.path.join(os.path.dirname(HERE), "bin-mac")   # desde el código en Mac: lo que baja crear_instalador_mac
    REMOTE_SCRIPT_SRC = os.path.join(os.path.dirname(HERE), "ableton_remote_script", "BeatSync")

UI_DIR = os.path.join(RES_DIR, "ui")
DEFAULT_CONFIG = os.path.join(RES_DIR, "config.json")
ICON_ICO = os.path.join(RES_DIR, "assets", "beatsync.ico")
ICON_PNG = os.path.join(RES_DIR, "assets", "beatsync-256.png")


def _data_dir() -> str:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    d = os.path.join(base, APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


DATA_DIR = _data_dir()


def _cache_dir() -> str:
    """Conversiones de MP3/M4A a FLAC (fuera de la carpeta de beats del usuario)."""
    base = os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else None
    d = os.path.join(base, APP_NAME, "Convertidos") if base else os.path.join(DATA_DIR, "Convertidos")
    os.makedirs(d, exist_ok=True)
    return d


CACHE_DIR = _cache_dir()
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0   # subprocess sin ventana de consola
LOG_PATH = os.path.join(DATA_DIR, "beatsync.log")
USER_CONFIG = os.path.join(DATA_DIR, "config.json")

def _isolate_child_processes():
    """Programas externos (yt-dlp.exe, ffmpeg, deno) lanzados desde la app instalada en Windows.

    El arranque de PyInstaller fija la búsqueda de DLL en la carpeta del programa (SetDllDirectoryW) y
    eso lo heredan los procesos hijos: yt-dlp.exe (que también es Python empaquetado) cargaba las DLL
    de BeatSync en vez de las suyas y se colgaba. Durante cada lanzamiento se restaura la búsqueda
    normal y se le avisa al hijo que es un programa aparte (PYINSTALLER_RESET_ENVIRONMENT)."""
    import subprocess
    import threading
    base = subprocess.Popen
    lock = threading.Lock()

    class IsolatedPopen(base):
        def __init__(self, *args, **kwargs):
            env = dict(kwargs.get("env") or os.environ)
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep)
                                          if os.path.normcase(p.rstrip("\\/")) != os.path.normcase(RES_DIR))
            kwargs["env"] = env
            if sys.platform != "win32":
                return super().__init__(*args, **kwargs)
            import ctypes
            k32 = ctypes.windll.kernel32
            with lock:
                k32.SetDllDirectoryW(None)
                try:
                    super().__init__(*args, **kwargs)
                finally:
                    k32.SetDllDirectoryW(RES_DIR)

    subprocess.Popen = IsolatedPopen


if FROZEN:
    _isolate_child_processes()

# Copia actualizable de yt-dlp en Mac (el .app firmado no se puede modificar por dentro)
USER_BIN = os.path.join(DATA_DIR, "bin")

# Los ejecutables incluidos (deno para YouTube, yt-dlp) tienen que estar en el PATH
for _d in (BIN_DIR, USER_BIN):
    if os.path.isdir(_d) and _d not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = _d + os.pathsep + os.environ.get("PATH", "")
if sys.platform == "darwin":   # abierto desde el Finder el PATH es mínimo: sumar Homebrew por si acaso
    for _d in ("/opt/homebrew/bin", "/usr/local/bin"):
        if os.path.isdir(_d) and _d not in os.environ["PATH"].split(os.pathsep):
            os.environ["PATH"] += os.pathsep + _d


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        elif not k.startswith("_"):
            out[k] = v
    return out


def load_config() -> dict:
    """Config por defecto del programa + lo que el usuario cambió (así las versiones nuevas
    suman opciones sin pisar sus ajustes)."""
    with open(DEFAULT_CONFIG, encoding="utf-8") as f:
        defaults = json.load(f)
    if not os.path.exists(USER_CONFIG):
        return defaults
    try:
        with open(USER_CONFIG, encoding="utf-8") as f:
            user = json.load(f)
    except (OSError, ValueError):
        return defaults
    return _merge(defaults, user)


def save_config(cfg: dict):
    tmp = USER_CONFIG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, USER_CONFIG)
