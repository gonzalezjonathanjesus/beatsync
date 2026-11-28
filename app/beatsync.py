#!/usr/bin/env python3
"""
BeatSync - Arrastrá un beat (o pegá un link de YouTube) y Ableton queda listo para grabar.

  python beatsync.py                         -> abre la app
  python beatsync.py beat.mp3 | "https://…"  -> abre la app con ese beat
  python beatsync.py ARCHIVO_O_LINK --cli [--folder CARPETA] [--bpm 140] [--key "A minor"]
                     [--autotune antares_pro|waves_tune_rt|both] [--no-send]
  python beatsync.py --dump                  -> parámetros de autotunes y retornos
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import paths  # noqa: E402

if sys.stdout is None or sys.stderr is None:          # app instalada (sin consola): todo al log
    _log = open(paths.LOG_PATH, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _log
    sys.stderr = sys.stderr or _log

from audio_analysis import analyze, key_label                                  # noqa: E402
from ableton_client import AbletonNotRunning                                   # noqa: E402
from core import (load_config, parse_key, build_payload, client_from,           # noqa: E402
                  summarize_dump, downbeat_in_first_bar, DEFAULT_FOLDER)
import state as st                                                              # noqa: E402
import youtube as yt                                                            # noqa: E402


# --------------------------------------------------------------------------- #
# Línea de comandos
# --------------------------------------------------------------------------- #
def run_cli(args):
    cfg = load_config()
    client = client_from(cfg)
    if args.dump:
        reply = client.dump("")
        print("\n".join(summarize_dump(reply, cfg)))
        return
    source, title = args.source, None
    if yt.is_url(source):
        s = st.load()
        folder = args.folder or st.last_folder(s) or DEFAULT_FOLDER
        print(f"Descargando en {folder}…")
        info = yt.download_audio(source, folder, progress=lambda m: print("  " + m))
        st.remember_folder(s, folder)
        source, title = info["path"], info["title"]
        print(f"✓ {title} → {source}")
    res = analyze(source, cfg["analysis"]["bpm_range"], cfg["analysis"].get("grid_anchor", "bass"))
    bpm = args.bpm or res.bpm
    root, mode = parse_key(args.key) if args.key else (res.root, res.mode)
    print(f"BPM {bpm} · {key_label(root, mode)} ({key_label(root, mode, 'es')}) · "
          f"primer '1' en {downbeat_in_first_bar(res.first_downbeat_s, bpm):.3f} s")
    offset, start = None, 0.0
    if cfg["options"].get("import_beat", True) and cfg["options"].get("align_to_grid", True) and not args.no_send:
        import aligner
        cut = int(cfg["options"].get("start_bar", 1)) <= 1
        source, plan = aligner.make_aligned(source, res.first_sound_s, res.first_downbeat_s, bpm, cut)
        offset, start = plan["one_in_file_s"], plan["trim_s"]
        print(f"En grilla: el clip arranca a {start:.2f} s del audio (sin copias)")
    payload = build_payload(source, bpm, root, mode, cfg, res.first_downbeat_s, args.autotune, title, offset, start)
    d, r = payload["delay"], payload["reverb"]
    print(f"Delay L {d['division_l']} {d['time_l_ms']} ms · R {d['division_r']} {d['time_r_ms']} ms | "
          f"Reverb pre {r['predelay_ms']} ms · decay {r['decay_ms']} ms")
    if args.no_send:
        return
    reply = client.apply(payload)
    for s_ in reply.get("done", []):
        print("  ✓", s_)
    for s_ in reply.get("warnings", []):
        print("  ⚠", s_)


def selftest() -> int:
    """Prueba rápida del programa armado (la usa la compilación en GitHub): análisis, ffmpeg, yt-dlp y deno."""
    import shutil
    import tempfile
    import numpy as np
    from scipy.io import wavfile
    from audio_analysis import find_ffmpeg
    problems = []
    sr, bpm = 44100, 120.0
    t = np.arange(int(sr * 16)) / sr
    y = np.zeros_like(t)
    for k in range(int(16 * bpm / 60)):
        i = int(k * 60 / bpm * sr)
        n = min(4000, len(y) - i)
        y[i:i + n] += np.sin(2 * np.pi * 60 * t[:n]) * np.exp(-t[:n] * 30)
    path = os.path.join(tempfile.mkdtemp(), "selftest.wav")
    wavfile.write(path, sr, (y / np.abs(y).max() * 20000).astype(np.int16))
    try:
        res = analyze(path, (80, 160))
        if abs(res.bpm - bpm) > 1:
            problems.append(f"BPM {res.bpm} en vez de {bpm}")
    except Exception as e:
        problems.append(f"análisis: {e}")
    if not find_ffmpeg():
        problems.append("falta ffmpeg")
    import subprocess
    for tool in ("yt-dlp", "deno"):
        exe = shutil.which(tool)
        if not exe:
            if paths.FROZEN:
                problems.append(f"falta {tool}")
            continue
        try:   # lanzado igual que en una descarga real: así se detecta si se cuelga o no arranca
            out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=90,
                                 creationflags=0x08000000 if sys.platform == "win32" else 0)
            if out.returncode != 0 or not out.stdout.strip():
                problems.append(f"{tool} no arranca (código {out.returncode})")
        except subprocess.TimeoutExpired:
            problems.append(f"{tool} se colgó")
    print("BeatSync", paths.VERSION, "selftest:", "OK" if not problems else "; ".join(problems))
    return 1 if problems else 0


def main():
    if "--version" in sys.argv:
        print("BeatSync", paths.VERSION)
        return
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    ap = argparse.ArgumentParser(description="BeatSync: beat/link → BPM + escala + grilla + autotune + sends")
    ap.add_argument("source", nargs="?", help="archivo de audio o link de YouTube")
    ap.add_argument("--cli", action="store_true", help="sin ventana")
    ap.add_argument("--folder", help="carpeta para descargar links (por defecto, la última usada)")
    ap.add_argument("--no-send", action="store_true", help="solo analizar")
    ap.add_argument("--bpm", type=float)
    ap.add_argument("--key", help='ej. "A minor" o "La menor"')
    ap.add_argument("--autotune", choices=["antares_pro", "waves_tune_rt", "both"])
    ap.add_argument("--dump", action="store_true", help="listar parámetros de autotunes y retornos")
    args = ap.parse_args()
    if args.cli or args.dump:
        if not args.source and not args.dump:
            ap.error("en modo --cli pasá un archivo o un link")
        try:
            run_cli(args)
        except (AbletonNotRunning, yt.DownloadError) as e:
            print("⚠", e)
            sys.exit(1)
    else:
        import app_window
        app_window.run(args.source)


if __name__ == "__main__":
    main()
