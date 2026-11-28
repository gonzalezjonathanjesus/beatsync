"""Instala (o actualiza) el Remote Script de BeatSync en la User Library de Ableton."""
from __future__ import annotations

import glob
import os
import re
import shutil
import sys

from paths import REMOTE_SCRIPT_SRC

_VER_RE = re.compile(r'^VERSION\s*=\s*"([^"]+)"', re.M)


def _documents_dir() -> str:
    """Carpeta Documentos real (respeta la redirección a OneDrive en Windows)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_PERSONAL = 5
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
                return buf.value
        except Exception:
            pass
        return os.path.join(os.path.expanduser("~"), "Documents")
    return os.path.expanduser("~/Documents")


def _custom_user_library() -> str | None:
    """Si el usuario movió la User Library, Live lo guarda en Library.cfg."""
    if sys.platform == "win32":
        base = os.path.join(os.environ.get("APPDATA", ""), "Ableton")
    else:
        base = os.path.expanduser("~/Library/Preferences/Ableton")
    cfgs = sorted(glob.glob(os.path.join(base, "Live *", "Preferences", "Library.cfg")), reverse=True)
    for cfg in cfgs:
        try:
            text = open(cfg, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        block = re.search(r"<UserLibrary>(.*?)</UserLibrary>", text, re.S)
        if not block:
            continue
        b = block.group(1)
        mp = re.search(r"<ProjectPath\s+Value=\"([^\"]*)\"", b)
        mn = re.search(r"<ProjectName\s+Value=\"([^\"]*)\"", b)
        if not mp or not mp.group(1):
            continue
        # Live guarda la carpeta que CONTIENE la librería y el nombre por separado:
        # ProjectPath="C:/Users/x/Documents/Ableton" + ProjectName="User Library"
        lib = os.path.normpath(os.path.join(mp.group(1), mn.group(1) if mn and mn.group(1) else "User Library"))
        if os.path.isdir(lib):
            return lib
    return None


def user_library() -> str:
    custom = _custom_user_library()
    if custom:
        return custom
    if sys.platform == "darwin":
        return os.path.expanduser("~/Music/Ableton/User Library")
    return os.path.join(_documents_dir(), "Ableton", "User Library")


def _version_of(path: str) -> str | None:
    try:
        with open(os.path.join(path, "BeatSync.py"), encoding="utf-8") as f:
            m = _VER_RE.search(f.read())
        return m.group(1) if m else None
    except OSError:
        return None


def target_dir() -> str:
    return os.path.join(user_library(), "Remote Scripts", "BeatSync")


def status() -> dict:
    dst = target_dir()
    return {"path": dst, "installed": _version_of(dst), "bundled": _version_of(REMOTE_SCRIPT_SRC),
            "ableton_found": os.path.isdir(os.path.dirname(os.path.dirname(dst)))}


def cleanup_misplaced():
    """Versiones anteriores de BeatSync (4.0.0) copiaban el script en Documentos\\Ableton\\Remote Scripts,
    una carpeta que Ableton no lee. Se borra solo si es nuestra (tiene BeatSync.py de BeatSync)."""
    removed = []
    lib = user_library()
    wrong = os.path.join(os.path.dirname(lib), "Remote Scripts", "BeatSync")
    if os.path.normcase(os.path.abspath(wrong)) != os.path.normcase(os.path.abspath(target_dir())) and \
            os.path.isfile(os.path.join(wrong, "BeatSync.py")) and _version_of(wrong):
        shutil.rmtree(wrong, ignore_errors=True)
        removed.append(wrong)
        parent = os.path.dirname(wrong)
        try:
            if not os.listdir(parent):
                os.rmdir(parent)
        except OSError:
            pass
    return removed


def ensure_installed(live_path: str | None = None) -> dict:
    """Copia el script si falta o si el incluido es más nuevo. Devuelve el estado y si cambió algo.
    live_path: carpeta desde la que Ableton cargó el script (la informa el propio script); es la fuente
    más confiable de dónde instalar."""
    st = status()
    if live_path and os.path.isdir(live_path):
        st["path"] = live_path
        st["installed"] = _version_of(live_path)
    try:
        st["cleaned"] = cleanup_misplaced()
    except Exception:
        st["cleaned"] = []
    st["changed"] = False
    if not st["bundled"]:
        return st
    if st["installed"] == st["bundled"]:
        return st
    dst = st["path"]
    try:
        os.makedirs(dst, exist_ok=True)
        cache = os.path.join(dst, "__pycache__")
        if os.path.isdir(cache):
            shutil.rmtree(cache, ignore_errors=True)
        for name in os.listdir(REMOTE_SCRIPT_SRC):
            src = os.path.join(REMOTE_SCRIPT_SRC, name)
            if os.path.isfile(src) and name.endswith(".py"):
                shutil.copy2(src, os.path.join(dst, name))
        st["changed"] = True
        st["previous"] = st["installed"]
        st["installed"] = st["bundled"]
    except OSError as e:
        st["error"] = str(e)
    return st
