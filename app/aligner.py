"""
Deja el beat "en grilla" sin espacios en blanco.

  1. Se busca el primer "1" (inicio de compás) que no quede antes de donde arranca el sonido.
  2. Se recorta solo el silencio de adelante, hasta la semicorchea de la grilla que queda justo antes
     del primer sonido (así nunca se corta una entrada y el clip arranca en un punto de la grilla).
  3. NUNCA se agrega silencio: si el beat tiene una entrada antes del "1" (un tag, una melodía),
     el clip se ubica en Ableton un poco antes del compás, para que su "1" caiga justo en la línea.
Devuelve dónde quedó el "1" dentro del archivo final; el Remote Script lo usa para ubicar el clip.
"""
from __future__ import annotations

import math
import os
import re
import subprocess
import threading

import numpy as np

from audio_analysis import find_ffmpeg
from paths import NO_WINDOW


def plan(first_sound_s: float, downbeat_s: float, bpm: float, beats_per_bar: int = 4,
         cut_intro: bool = False) -> dict:
    """cut_intro=True (el beat va en el compás 1): el archivo arranca exactamente en el primer "1";
    lo que suene antes (una entrada de menos de un compás) se corta, con un fade de 3 ms."""
    beat = 60.0 / bpm
    bar = beat * beats_per_bar
    sixteenth = beat / 4.0
    # primer "1" que no quede antes del sonido (tolerancia: una semicorchea)
    k = math.ceil((first_sound_s - sixteenth - downbeat_s) / bar)
    one = downbeat_s + k * bar
    # semicorchea de la grilla justo antes del primer sonido (5 ms de margen)
    steps = math.ceil((one - first_sound_s - 0.005) / sixteenth)
    start = one - steps * sixteenth
    trim = start if start > 0.01 else 0.0
    if cut_intro:
        trim = max(one, 0.0)
    return {
        "trim_s": round(trim, 6),                         # lo que se recorta del principio
        "one_in_file_s": round(one - trim, 6),            # dónde queda el "1" en el archivo final
        "intro_beats": round((one - max(first_sound_s, trim)) / beat, 2),
        "first_one_s": round(one, 6),
        "cut_intro_s": round(max(0.0, one - max(first_sound_s, 0.0)), 4) if cut_intro else 0.0,
        "bar_s": bar,
    }


def _sample_rate(ffmpeg: str, path: str) -> int:
    proc = subprocess.run([ffmpeg, "-hide_banner", "-i", path], capture_output=True, text=True,
                          creationflags=NO_WINDOW)
    m = re.search(r"Audio:.*?(\d{4,6}) Hz", proc.stderr)
    return int(m.group(1)) if m else 44100


def render(path: str, trim_s: float, out_path: str, fade_ms: float = 0.0) -> str:
    """Escribe out_path (WAV 24 bits, misma frecuencia y canales) sin los primeros trim_s segundos."""
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        sr = _sample_rate(ffmpeg, path)
        af = (f"atrim=start_sample={int(round(trim_s * sr))},asetpts=PTS-STARTPTS" if trim_s > 0
              else "anull")
        if fade_ms > 0:
            af += f",afade=t=in:st=0:d={fade_ms / 1000:.4f}"
        cmd = [ffmpeg, "-v", "error", "-y", "-i", path, "-af", af, "-c:a", "flac" if out_path.lower().endswith(".flac") else "pcm_s24le",
               "-ar", str(sr), out_path]
        proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW)
        if proc.returncode != 0:
            raise RuntimeError("ffmpeg no pudo recortar el beat: " + proc.stderr[-300:])
        return out_path
    from audio_analysis import ensure_scipy
    ensure_scipy()
    from scipy.io import wavfile
    sr, data = wavfile.read(path)                         # sin ffmpeg: solo WAV
    data = data[int(round(trim_s * sr)):].copy()
    if fade_ms > 0:
        n = int(sr * fade_ms / 1000)
        ramp = np.linspace(0, 1, n).reshape((-1,) + (1,) * (data.ndim - 1))
        data[:n] = (data[:n] * ramp).astype(data.dtype)
    wavfile.write(out_path, sr, data)
    return out_path


def cached_trim(path: str, trim_s: float, fade_ms: float = 0.0) -> str:
    """Plan B (solo si Live no deja mover el inicio del clip): recorte guardado en la caché de BeatSync."""
    from paths import CACHE_DIR
    stem = os.path.splitext(os.path.basename(path))[0][:80]
    ext = ".flac" if find_ffmpeg() else ".wav"
    out = os.path.join(CACHE_DIR, "%s [recorte %d ms]%s" % (stem, int(round(trim_s * 1000)), ext))
    if not os.path.exists(out):
        render(path, trim_s, out, fade_ms)
    return out


LOSSLESS = (".wav", ".aif", ".aiff", ".flac")


def converted_path(path: str) -> str:
    """Dónde va la versión FLAC de un MP3/M4A (en la carpeta de BeatSync, no en la de beats)."""
    import hashlib
    from paths import CACHE_DIR
    st = os.stat(path)
    tag = hashlib.sha1(f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:8]
    stem = os.path.splitext(os.path.basename(path))[0][:80]
    return os.path.join(CACHE_DIR, f"{stem} [{tag}].flac")


def to_flac(path: str, out_path: str) -> str:
    """Decodifica (con el mismo ffmpeg del análisis) a FLAC: sin pérdida y con la misma línea de tiempo."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("Para usar un MP3/M4A hace falta ffmpeg.")
    tmp = out_path + ".part.flac"
    proc = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", path, "-vn", "-c:a", "flac", "-sample_fmt", "s16", tmp],
                          capture_output=True, text=True, creationflags=NO_WINDOW)
    if proc.returncode != 0:
        raise RuntimeError("No pude convertir el audio: " + proc.stderr[-300:])
    os.replace(tmp, out_path)
    return out_path


_conv_locks: dict[str, threading.Lock] = {}
_conv_guard = threading.Lock()


def ensure_flac(path: str) -> str:
    """La versión FLAC de un MP3/M4A, haciéndola si falta. Si ya se está haciendo en segundo plano,
    espera a que termine en vez de convertir dos veces."""
    out = converted_path(path)
    with _conv_guard:
        lock = _conv_locks.setdefault(out, threading.Lock())
    with lock:
        if not os.path.exists(out):
            to_flac(path, out)
    return out


def prepare_async(path: str):
    """Empieza a convertir a FLAC apenas se analiza el beat, así "Preparar Ableton" no espera."""
    def run():
        try:
            ensure_flac(path)
        except Exception:
            pass                 # si falla, se reintenta (y se avisa) al preparar Ableton
    threading.Thread(target=run, daemon=True).start()


def make_aligned(path: str, first_sound_s: float, downbeat_s: float, bpm: float,
                 cut_intro: bool = False) -> tuple[str, dict]:
    """Devuelve (archivo que usa Ableton, plan). NO crea copias del beat.

    El recorte se hace en Ableton, moviendo el inicio del clip (plan["trim_s"], en segundos): el archivo
    queda intacto y lo recortado se puede recuperar estirando el clip.
    WAV/AIFF/FLAC se usan tal cual. Un MP3/M4A trae un relleno del encoder al principio que cada
    programa trata distinto; para que Ableton tenga exactamente la línea de tiempo analizada se pasa
    una vez a FLAC en la carpeta de BeatSync (no en la de beats)."""
    p = plan(first_sound_s, downbeat_s, bpm, cut_intro=cut_intro)
    if path.lower().endswith(LOSSLESS):
        return path, p
    out = ensure_flac(path)
    p["converted"] = True
    return out, p
