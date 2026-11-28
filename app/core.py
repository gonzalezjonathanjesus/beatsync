"""Lógica compartida por la ventana, el servidor local y la línea de comandos."""
from __future__ import annotations

import json
import os

from audio_analysis import describe_key, NOTE_NAMES, key_label
from fx_calc import delay_settings, reverb_settings
from ableton_client import AbletonClient

from paths import load_config, save_config, DATA_DIR  # noqa: F401  (ajustes en %APPDATA%\BeatSync)

HERE = os.path.dirname(os.path.abspath(__file__))
AUDIO_EXT = (".wav", ".mp3", ".aif", ".aiff", ".flac", ".ogg", ".m4a", ".mp4", ".aac", ".webm", ".opus")
ALL_KEYS = [key_label(r, m) for m in ("minor", "major") for r in range(12)]
AUTOTUNE_CHOICES = [("antares_pro", "Antares Auto-Tune Pro"), ("waves_tune_rt", "Waves Tune Real-Time"),
                    ("both", "Ambos (Auto-Tune Pro + Waves Tune)")]
DEFAULT_FOLDER = os.path.join(os.path.expanduser("~"), "Music", "Beats")


def parse_key(text: str):
    """'A minor', 'Am', 'La menor', 'F# major' -> (root, mode)"""
    t = text.strip().lower().replace("♯", "#").replace("♭", "b")
    es = {"do": "c", "re": "d", "mi": "e", "fa": "f", "sol": "g", "la": "a", "si": "b"}
    flats = {"db": "c#", "eb": "d#", "gb": "f#", "ab": "g#", "bb": "a#", "cb": "b", "fb": "e"}
    mode = "minor" if any(w in t for w in ("minor", "menor", "min")) or (
        len(t) <= 3 and t.endswith("m")) else "major"
    note = t.split()[0] if " " in t else t.rstrip("m")
    for k, v in es.items():
        if note.startswith(k):
            note = v + note[len(k):]
            break
    note = flats.get(note, note)
    if note.upper() not in NOTE_NAMES:
        raise ValueError("Tonalidad no reconocida: " + text)
    return NOTE_NAMES.index(note.upper()), mode


def downbeat_in_first_bar(downbeat_s: float, bpm: float, beats_per_bar=4) -> float:
    bar = beats_per_bar * 60.0 / bpm
    x = downbeat_s % bar
    return 0.0 if bar - x < 0.005 else round(x, 4)


def build_payload(path, bpm, root, mode, cfg, downbeat_s=0.0, profile=None, title=None, exact_offset_s=None,
                  clip_start_s=0.0) -> dict:
    info = describe_key(root, mode)
    profile = profile or cfg["autotune"].get("profile", "antares_pro")
    profs = cfg["autotune_profiles"]
    chosen = list(profs.values()) if profile == "both" else [profs[profile]]
    clean = lambda d: {k: v for k, v in d.items() if not k.startswith("_")}  # noqa: E731
    delay = dict(delay_settings(bpm, cfg["delay"]), enabled=cfg["delay"]["enabled"],
                 send_db=cfg["delay"].get("send_db", -14))
    throw = dict(delay_settings(bpm, cfg["throw"]), enabled=cfg["throw"]["enabled"],
                 send_db=cfg["throw"].get("send_db", -60)) if "throw" in cfg else {"enabled": False}
    reverb = dict(reverb_settings(bpm, cfg["reverb"]), enabled=cfg["reverb"]["enabled"],
                  send_db=cfg["reverb"].get("send_db", -12))
    return {
        "bpm": bpm, "root": root, "mode": mode, "key_name": info["key_name"],
        "audio_path": os.path.abspath(path) if path else None,
        "beat_title": title or (os.path.splitext(os.path.basename(path))[0] if path else None),
        # dónde está el "1" dentro del archivo que se importa (exacto si BeatSync lo recortó)
        "clip_start_s": clip_start_s,        # el clip empieza a esta altura del audio (segundos)
        "downbeat_offset_s": exact_offset_s if exact_offset_s is not None else downbeat_in_first_bar(downbeat_s, bpm),
        "options": clean(cfg["options"]),
        "autotune": {"enabled": cfg["autotune"]["enabled"], "profiles": [clean(p) for p in chosen]},
        "delay": delay, "reverb": reverb, "throw": throw,
    }


def build_session_payload(cfg, bpm: float, profile=None) -> dict:
    """Lo necesario para revisar o preparar la sesión (sin beat ni tonalidad)."""
    profile = profile or cfg["autotune"].get("profile", "antares_pro")
    profs = cfg["autotune_profiles"]
    # Si falta el autotune, se intenta cargar el elegido y, si no está instalado, cualquiera de los otros
    order = list(profs) if profile == "both" else [profile] + [k for k in profs if k != profile]
    clean = lambda d: {k: v for k, v in d.items() if not k.startswith("_")}  # noqa: E731
    out = {
        "bpm": bpm,
        "options": clean(cfg["options"]),
        "autotune": {"enabled": cfg["autotune"]["enabled"], "profiles": [clean(profs[k]) for k in order]},
        "delay": dict(delay_settings(bpm, cfg["delay"]), enabled=cfg["delay"]["enabled"],
                      send_db=cfg["delay"].get("send_db", -14)),
        "reverb": dict(reverb_settings(bpm, cfg["reverb"]), enabled=cfg["reverb"]["enabled"],
                       send_db=cfg["reverb"].get("send_db", -12)),
    }
    if "throw" in cfg:
        out["throw"] = dict(delay_settings(bpm, cfg["throw"]), enabled=cfg["throw"]["enabled"],
                            send_db=cfg["throw"].get("send_db", -60))
    return out


def client_from(cfg) -> AbletonClient:
    a = cfg["ableton"]
    return AbletonClient(a["host"], a["port"], a["timeout_s"])


def summarize_dump(reply: dict, cfg: dict) -> list[str]:
    """Solo lo que importa: autotunes y Delay/Reverb de los retornos."""
    names = [n.lower() for p in cfg["autotune_profiles"].values() for n in p["plugin_search"]]
    lines = []
    for t in reply.get("tracks", []):
        for d in t["devices"]:
            is_at = d["class_name"] in ("PluginDevice", "AuPluginDevice") and any(n in d["name"].lower() for n in names)
            is_fx = d["class_name"] in ("Delay", "Reverb") and t.get("is_return", True)
            if not (is_at or is_fx):
                continue
            lines.append(f"[{t['track']}] {d['name']} ({d['class_name']}) – {len(d['parameters'])} parámetros")
            for p in d["parameters"][:60]:
                extra = f"  opciones: {', '.join(p['items'][:14])}" if p.get("items") else ""
                lines.append(f"   · {p['name']} = {p.get('display', p['value'])}{extra}")
    if not lines:
        lines.append("No encontré autotunes ni Delay/Reverb nativos en el set abierto.")
    return lines


