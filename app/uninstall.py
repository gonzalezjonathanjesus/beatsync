"""Desinstalar desde la app (Mac). En Windows lo hace el desinstalador de Inno Setup.

Saca el script de Ableton, opcionalmente los ajustes, y manda BeatSync.app a la Papelera.
Nunca toca beats ni proyectos de Ableton.
"""
import os
import shutil
import sys

import paths
from ableton_setup import target_dir


def app_bundle() -> str | None:
    """…/BeatSync.app si estamos corriendo desde el .app."""
    p = os.path.abspath(sys.executable)
    for _ in range(4):
        p = os.path.dirname(p)
        if p.endswith(".app"):
            return p
    return None


def available() -> bool:
    return sys.platform == "darwin" and paths.FROZEN and app_bundle() is not None


def run(remove_settings: bool) -> dict:
    from cleanup import _trash_mac
    done = []
    script = target_dir()
    if os.path.isfile(os.path.join(script, "BeatSync.py")):
        shutil.rmtree(script, ignore_errors=True)
        done.append("script de Ableton")
    if remove_settings:
        for d in (paths.DATA_DIR, paths.CACHE_DIR):
            if os.path.isdir(d):
                shutil.rmtree(d, ignore_errors=True)
        done.append("ajustes")
    bundle = app_bundle()
    if bundle and not _trash_mac([bundle]):
        done.append("BeatSync.app (a la Papelera)")
    return {"removed": done}
