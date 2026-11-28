"""Memoria de BeatSync entre usos: carpetas recientes, última carpeta, preferencias de la ventana."""
from __future__ import annotations

import json
import os
import sys


def _state_dir() -> str:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    d = os.path.join(base, "BeatSync")
    os.makedirs(d, exist_ok=True)
    return d


from paths import DATA_DIR  # noqa: E402

STATE_PATH = os.path.join(DATA_DIR, "estado.json")
MAX_RECENT = 10

DEFAULTS = {
    "recent_folders": [],
    "ask_folder_each_time": True,
    "autotune_profile": "antares_pro",
}


def load() -> dict:
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    out = dict(DEFAULTS)
    out.update(data)
    # descartar carpetas que ya no existen
    out["recent_folders"] = [p for p in out["recent_folders"] if os.path.isdir(p)][:MAX_RECENT]
    return out


def save(state: dict):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    os.replace(tmp, STATE_PATH)


def remember_folder(state: dict, folder: str) -> dict:
    folder = os.path.abspath(folder)
    rec = [p for p in state.get("recent_folders", []) if os.path.normcase(p) != os.path.normcase(folder)]
    state["recent_folders"] = [folder] + rec[: MAX_RECENT - 1]
    save(state)
    return state


def last_folder(state: dict) -> str | None:
    rec = state.get("recent_folders") or []
    return rec[0] if rec else None
