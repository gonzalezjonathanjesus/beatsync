"""
BeatSync - Análisis de audio: BPM y tonalidad (escala).

Solo depende de numpy y scipy. Para leer MP3/M4A/FLAC usa ffmpeg (si está
instalado) o la librería soundfile. Los WAV se leen siempre sin dependencias extra.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, asdict

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

SR = 22050                 # frecuencia de análisis
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
MAX_SECONDS = 420          # se analizan hasta 7 minutos (la regresión de tempo usa todo el tema)

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
NOTE_NAMES_ES = ["Do", "Do#", "Re", "Re#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si"]

# Perfiles de Krumhansl-Kessler (peso de cada grado en tonalidades mayores/menores)
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

# Rueda Camelot (útil para DJs/productores)
CAMELOT_MAJOR = {0: "8B", 7: "9B", 2: "10B", 9: "11B", 4: "12B", 11: "1B",
                 6: "2B", 1: "3B", 8: "4B", 3: "5B", 10: "6B", 5: "7B"}
CAMELOT_MINOR = {9: "8A", 4: "9A", 11: "10A", 6: "11A", 1: "12A", 8: "1A",
                 3: "2A", 10: "3A", 5: "4A", 0: "5A", 7: "6A", 2: "7A"}


@dataclass
class AnalysisResult:
    path: str
    duration: float
    bpm: float
    bpm_confidence: float
    bpm_alternatives: list = field(default_factory=list)
    root: int = 0                 # 0 = C ... 11 = B
    mode: str = "minor"           # "major" | "minor"
    key_name: str = ""            # "A minor"
    key_name_es: str = ""         # "La menor"
    camelot: str = ""
    relative_key: str = ""
    key_confidence: float = 0.0
    key_alternatives: list = field(default_factory=list)
    first_sound_s: float = 0.0      # dónde termina el silencio inicial
    first_beat_s: float = 0.0       # dónde cae el primer tiempo de la grilla
    first_downbeat_s: float = 0.0   # dónde cae el primer "1" del compás
    grid_confidence: float = 0.0
    grid_error_ms: float | None = None   # desvío típico de los golpes respecto de la grilla final
    grid_anchor: str = "drums"           # con qué se alineó: "bass" (inicio del 808/kick) o "drums"
    bass_vs_drums_ms: float | None = None  # cuánto antes (−) o después (+) entra el 808 que los hats

    def to_dict(self):
        return asdict(self)


# --------------------------------------------------------------------------- #
# Carga de audio
# --------------------------------------------------------------------------- #
def load_audio(path: str, sr: int = SR, max_seconds: float = MAX_SECONDS) -> np.ndarray:
    """Devuelve audio mono float32 a `sr` Hz."""
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    ensure_scipy()

    ext = os.path.splitext(path)[1].lower()

    # 1) ffmpeg: lee cualquier formato y ya remuestrea
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        cmd = [ffmpeg, "-v", "error", "-i", path, "-t", str(max_seconds),
               "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
        proc = subprocess.run(cmd, capture_output=True, creationflags=_NO_WINDOW)
        if proc.returncode == 0 and proc.stdout:
            return np.frombuffer(proc.stdout, dtype=np.float32).copy()

    # 2) soundfile (WAV, AIFF, FLAC, OGG y MP3 con libsndfile >= 1.1)
    try:
        import soundfile as sf  # type: ignore
        data, file_sr = sf.read(path, dtype="float32", always_2d=True,
                                frames=int(max_seconds * 48000 * 2))
        return _to_mono_resampled(data, file_sr, sr, max_seconds)
    except ImportError:
        pass
    except Exception:
        if ext != ".wav":
            raise

    # 3) WAV con scipy
    if ext == ".wav":
        from scipy.io import wavfile
        file_sr, data = wavfile.read(path)
        if data.dtype.kind == "i":
            data = data.astype(np.float32) / np.iinfo(data.dtype).max
        elif data.dtype.kind == "u":
            data = (data.astype(np.float32) - 128) / 128
        if data.ndim == 1:
            data = data[:, None]
        return _to_mono_resampled(data.astype(np.float32), file_sr, sr, max_seconds)

    raise RuntimeError(
        f"No puedo leer '{ext}'. Instalá ffmpeg (recomendado) o "
        "'pip install soundfile', o convertí el beat a WAV.")


_scipy_lock = threading.Lock()
_scipy_ready = False


def ensure_scipy():
    """Carga las partes de scipy que usa el análisis (≈0,5 s), una sola vez y desde un solo hilo:
    si dos hilos importan scipy por primera vez a la vez, Python puede trabarse (DeadlockError).
    Así la ventana abre sin esperarlo, y los hilos del análisis lo encuentran ya cargado."""
    global _scipy_ready
    if _scipy_ready:
        return
    with _scipy_lock:
        if not _scipy_ready:
            import scipy.fft  # noqa: F401
            import scipy.io.wavfile  # noqa: F401
            import scipy.signal  # noqa: F401
            import scipy.ndimage  # noqa: F401
            _scipy_ready = True


warm_up = ensure_scipy     # se llama en segundo plano al abrir la app


_ffmpeg_cache = None


def find_ffmpeg():
    """ffmpeg del sistema o el que trae el paquete imageio-ffmpeg (pip). Se busca una vez (recorrer
    el PATH en Windows es lento); si no está, se vuelve a buscar la próxima vez."""
    global _ffmpeg_cache
    if _ffmpeg_cache and os.path.isfile(_ffmpeg_cache):
        return _ffmpeg_cache
    exe = shutil.which("ffmpeg")
    if not exe:
        try:
            import imageio_ffmpeg  # type: ignore
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            exe = None
    _ffmpeg_cache = exe
    return exe


def _to_mono_resampled(data, file_sr, sr, max_seconds):
    data = data[: int(max_seconds * file_sr)]
    mono = data.mean(axis=1)
    if file_sr != sr:
        g = np.gcd(int(file_sr), int(sr))
        from scipy.signal import resample_poly
        mono = resample_poly(mono, sr // g, int(file_sr) // g)
    return mono.astype(np.float32)


# --------------------------------------------------------------------------- #
# Utilidades DSP
# --------------------------------------------------------------------------- #
def _stft_mag(y: np.ndarray, n_fft: int, hop: int) -> np.ndarray:
    """Magnitud STFT, forma (frames, bins). FFT en float32 y en todos los núcleos."""
    if len(y) < n_fft:
        y = np.pad(y, (0, n_fft - len(y)))
    from scipy import fft as _fft
    frames = sliding_window_view(np.asarray(y, dtype=np.float32), n_fft)[::hop]   # vista: sin copiar
    window = np.hanning(n_fft).astype(np.float32)
    mags = np.empty((len(frames), n_fft // 2 + 1), dtype=np.float32)
    chunk = max(1, (1 << 21) // n_fft)   # ~8 MB por bloque: no usa demasiada RAM
    for start in range(0, len(frames), chunk):
        mags[start:start + chunk] = np.abs(
            _fft.rfft(frames[start:start + chunk] * window, axis=1, workers=-1))
    return mags


def _median_rows(m: np.ndarray, size: int) -> np.ndarray:
    """Mediana móvil por fila (= scipy median_filter con size=(1, size), mode="nearest"),
    ~3,5 veces más rápida."""
    half = size // 2
    out = np.empty_like(m)
    rows = max(1, (1 << 22) // max(1, m.shape[1] * size))   # bloques de ~16 MB
    for a in range(0, m.shape[0], rows):
        blk = np.pad(m[a:a + rows], ((0, 0), (half, half)), mode="edge")
        out[a:a + rows] = np.partition(sliding_window_view(blk, size, axis=1), half, axis=-1)[..., half]
    return out


def _interp(arr: np.ndarray, pos: np.ndarray | float) -> np.ndarray:
    return np.interp(pos, np.arange(len(arr)), arr)


# --------------------------------------------------------------------------- #
# BPM
# --------------------------------------------------------------------------- #
ONSET_NFFT, ONSET_HOP = 2048, 256


def onset_envelopes(y: np.ndarray, sr: int = SR):
    """Devuelve (env, env_graves, fps, t0): curva de ataques general, curva de ataques
    de graves (kick/808) y el tiempo en segundos que corresponde al índice 0."""
    n_fft, hop = ONSET_NFFT, ONSET_HOP
    fps = sr / hop
    mag = _stft_mag(y, n_fft, hop)

    # Agrupar en 36 bandas logarítmicas (tipo mel) para que los hi-hats, que ocupan
    # muchísimos bins agudos, no tapen al kick y al snare.
    freqs = np.fft.rfftfreq(n_fft, 1 / sr)
    edges = np.geomspace(30.0, 11000.0, 37)
    band_idx = np.digitize(freqs, edges) - 1
    bands = np.zeros((mag.shape[0], 36), dtype=np.float32)
    for b in range(36):
        sel = band_idx == b
        if sel.any():
            bands[:, b] = mag[:, sel].mean(axis=1)
    logb = np.log1p(100.0 * bands)
    flux = np.maximum(0.0, np.diff(logb, axis=0))
    centers = np.sqrt(edges[:-1] * edges[1:])
    weights = np.where(centers < 300, 2.0, np.where(centers < 3000, 1.0, 0.4))

    def clean(e):
        win = max(1, int(fps * 0.5))          # quitar tendencia lenta (~0.5 s)
        e = e - np.convolve(e, np.ones(win) / win, mode="same")
        return np.maximum(e, 0.0)

    env = clean(flux @ weights)
    # Para el "1" del compás: energía lineal de graves (kick + 808, no le gana el snare)
    low = bands[1:, centers < 150].sum(axis=1)
    # y croma por frame (los cambios de acorde caen casi siempre en el inicio del compás)
    sel = (freqs > 180) & (freqs < 2000)
    pcs = np.mod(np.round(69 + 12 * np.log2(freqs[sel] / 440.0)), 12).astype(int)
    chroma = np.zeros((mag.shape[0] - 1, 12), dtype=np.float32)
    msel = mag[1:, sel]
    msel = np.maximum(msel - 2.0 * _median_rows(msel, 15), 0.0)  # sin ruido
    for pc in range(12):
        chroma[:, pc] = msel[:, pcs == pc].sum(axis=1)
    t0 = (hop + n_fft / 2) / sr + GRID_LATENCY_S
    return env, (low, chroma), fps, t0


GRID_LATENCY_S = 0.0315  # calibrado en tests/test_analysis.py (picos de flujo llegan antes)


def detect_bpm(y: np.ndarray, sr: int = SR, bpm_min=55.0, bpm_max=210.0,
               fold_range=(75.0, 150.0), envelopes=None):
    env, _, fps, _ = envelopes or onset_envelopes(y, sr)
    if env.std() < 1e-9:
        return 120.0, 0.0, []
    env = (env - env.mean()) / env.std()

    # Autocorrelación vía FFT
    n = len(env)
    spec = np.fft.rfft(env, 2 * n)
    ac = np.fft.irfft(spec * np.conj(spec))[:n]
    ac = ac / ac[0]

    def periodicity(bpm_arr, ks, min_valid=1):
        """Promedio de la autocorrelación en k períodos de beat (solo lags que entran en el tema)."""
        lag = 60.0 * fps / bpm_arr
        tot = np.zeros_like(bpm_arr); cnt = np.zeros_like(bpm_arr)
        for k in ks:
            L = k * lag
            ok = L < 0.45 * n
            tot += np.where(ok, _interp(ac, np.minimum(L, n - 1)), 0.0)
            cnt += ok
        return np.where(cnt >= min_valid, tot / np.maximum(cnt, 1), -1.0)

    # Un beat es un loop: se repite casi igual cada 2, 4, 8 y 16 compases. Esa repetición larga
    # es lo que separa el tempo real de los patrones sincopados (3+3+2, tresillos) que engañan
    # a la autocorrelación corta.
    bpms = np.arange(bpm_min, bpm_max, 0.02)
    long_ = periodicity(bpms, (8, 16, 32, 64, 128))
    short = periodicity(bpms, (1, 2, 3, 4))
    score = long_ + 0.6 * short
    best = float(bpms[int(np.argmax(score))])

    # Refinado fino con todos los compases que entren
    fine = np.arange(best * 0.995, best * 1.005, best * 0.00002)
    fscore = periodicity(fine, (16, 32, 64, 128, 256))
    if fscore.max() > -1:
        best = float(fine[int(np.argmax(fscore))])

    # Doble/mitad son igual de "correctos" en lo matemático: lo llevamos al rango preferido
    lo, hi = fold_range
    while best < lo:
        best *= 2
    while best > hi:
        best /= 2

    # Los beats casi siempre están en BPM entero (o .5)
    if abs(best - round(best)) <= 0.3:
        best = float(round(best))
    else:
        best = round(best * 2) / 2

    z = (np.max(score) - np.median(score)) / (score.std() + 1e-9)
    confidence = float(np.clip((z - 1.5) / 3.0, 0, 1))
    alternatives = [b for b in (best / 2, best * 2) if 50 <= b <= 220]
    return best, round(confidence, 2), [round(a, 2) for a in alternatives]


def detect_grid(envelopes, bpm: float, beats_per_bar: int = 4):
    """Fase de la grilla: devuelve (primer_tiempo_s, primer_downbeat_s, confianza).
    El downbeat (el "1" del compás) se elige por dónde pega más fuerte el kick/808."""
    env, low_and_chroma, fps, t0 = envelopes
    period = 60.0 * fps / bpm
    n = len(env)
    ks = np.arange(0, int((n - 1) / period))
    if len(ks) < 8:
        return t0, t0, 0.0
    phases = np.arange(0.0, period, 0.1)
    scores = np.array([_interp(env, ph + ks * period).mean() for ph in phases])
    phase = float(phases[int(np.argmax(scores))])

    low, chroma = low_and_chroma
    n_beats = int((n - 1 - phase) / period)
    win = max(1, int(0.07 * fps))
    beat_low = np.zeros(n_beats)
    beat_chroma = np.zeros((n_beats, 12))
    for i in range(n_beats):
        a = int(round(phase + i * period))
        b_ = int(round(phase + (i + 1) * period))
        beat_low[i] = low[a:a + win].max() if a < len(low) else 0.0
        beat_chroma[i] = chroma[a:b_].sum(axis=0)
    def per_position(x):
        return np.array([x[b::beats_per_bar].mean() if len(x[b::beats_per_bar]) else 0.0
                         for b in range(beats_per_bar)])

    lowp = per_position(beat_low)
    # Cambio armónico entre compases: con la ventana alineada al compás real cada ventana
    # tiene un solo acorde y las ventanas vecinas difieren más.
    novp = np.zeros(beats_per_bar)
    for b in range(beats_per_bar):
        wins = [beat_chroma[i:i + beats_per_bar].sum(axis=0)
                for i in range(b, n_beats - beats_per_bar + 1, beats_per_bar)]
        if len(wins) < 3:
            continue
        w = np.array(wins)
        w = w / (np.linalg.norm(w, axis=1, keepdims=True) + 1e-9)
        novp[b] = np.mean(1.0 - np.sum(w[1:] * w[:-1], axis=1))
    combo = lowp / (lowp.max() + 1e-9) + novp / (novp.max() + 1e-9)
    # Desempate: el primer sonido fuerte del tema casi siempre cae en un "1"
    loud = np.nonzero(env > 0.3 * np.percentile(env, 99))[0]
    if len(loud):
        first_pos = int(round((loud[0] - phase) / period)) % beats_per_bar
        combo[first_pos] += 0.35
    b = int(np.argmax(combo))
    srt = np.sort(combo)
    conf = float(np.clip((srt[-1] - srt[-2]) / (srt[-1] + 1e-9) * 3, 0, 1))
    first_beat = phase / fps + t0
    first_down = (phase + b * period) / fps + t0
    return round(first_beat, 4), round(first_down, 4), round(conf, 2)


BANDS = ((None, 200.0), (200.0, 4000.0), (4000.0, None))   # graves (808/kick), medios (snare/clap), agudos (hats)


def _band(y, sr, lo, hi):
    from scipy.signal import butter, sosfiltfilt   # filtfilt: fase cero, no corre los ataques en el tiempo
    if lo and hi:
        return sosfiltfilt(butter(4, [lo, hi], "bandpass", fs=sr, output="sos"), y)
    if lo:
        return sosfiltfilt(butter(4, lo, "highpass", fs=sr, output="sos"), y)
    return sosfiltfilt(butter(4, hi, "lowpass", fs=sr, output="sos"), y)


def _moving_avg(x, w):
    """= np.convolve(x, np.ones(w) / w, "same") en O(n) en vez de O(n·w)."""
    if len(x) < w:
        return np.convolve(x, np.ones(w) / w, "same")
    n = len(x)
    c = np.cumsum(np.concatenate(([0.0], np.asarray(x, dtype=np.float64))))
    # sumas de ventana con los bordes recortados (como "same"): c[min(i + (w-1)//2 + 1, n)] - c[max(i - w//2, 0)]
    c = np.concatenate((np.zeros(w // 2), c, np.full((w - 1) // 2, c[-1])))
    return (c[w:w + n] - c[:n]) / w


def _attacks_in(sig, sr, max_n, raw=None):
    """Ataques de una señal: (tiempos, fuerza relativa, tiempo de subida en s).
    `raw`: resultado de _raw_attacks ya calculado sobre la misma señal (para no repetirlo)."""
    times, strength, rise, rank = raw if raw is not None else _raw_attacks(sig, sr, max_n)
    keep = [i for i, r in enumerate(rank) if r < max_n]
    times = [times[i] for i in keep]; strength = [strength[i] for i in keep]; rise = [rise[i] for i in keep]
    if strength:
        strength = list(np.array(strength) / max(strength))
    return times, strength, rise


def _raw_attacks(sig, sr, max_n):
    """Ataques sin normalizar: (tiempos, fuerza, subida, número de pico) de los primeros max_n picos."""
    from scipy.ndimage import maximum_filter1d
    from scipy.signal import find_peaks
    a = np.abs(sig)
    W = int(sr * 0.015) | 1
    hold = maximum_filter1d(a, size=W, origin=(W - 1) // 2)   # máximo de los últimos 15 ms (causal)
    sw = int(sr * 0.02)
    sm = _moving_avg(hold, sw)
    if sm.max() <= 0:
        return [], [], [], []
    pk, _ = find_peaks(sm, height=sm.max() * 0.2, distance=int(sr * 0.06))
    times, strength, rise, rank = [], [], [], []
    for k, p in enumerate(pk[:max_n]):
        a0 = max(0, p - int(0.08 * sr))
        seg = hold[a0:p + int(0.01 * sr)]
        if len(seg) < 4:
            continue
        top_i = int(np.argmax(seg)); top = seg[top_i]
        below = np.nonzero(seg[:top_i] < 0.25 * top)[0]
        if not len(below):
            continue
        st = a0 + below[-1] + 1                                   # primera muestra por encima del umbral
        if hold[max(0, st - int(0.03 * sr)):st].mean() >= 0.5 * top:
            continue                                              # no es una subida real
        up = np.nonzero(seg[below[-1] + 1:top_i + 1] >= 0.9 * top)[0]
        rise_s = (up[0] if len(up) else top_i - below[-1]) / sr  # cuánto tarda en llegar al 90 %
        times.append(st / sr); strength.append(top); rise.append(rise_s); rank.append(k)
    return times, strength, rise, rank


def band_attacks(y: np.ndarray, sr: int = SR, pool=None):
    """Ataques crudos de las tres bandas (los graves con LOW_MAX_N picos, para el ancla).
    Con `pool` (un ThreadPoolExecutor) las tres bandas se procesan en paralelo: numpy y scipy
    sueltan el GIL en los filtros, así que aprovecha varios núcleos."""
    def one(band):
        n = LOW_MAX_N if band[0] is None else 2000
        return _raw_attacks(_band(y, sr, *band), sr, n)
    return list(pool.map(one, BANDS)) if pool else [one(b) for b in BANDS]


def precise_attacks(y: np.ndarray, sr: int = SR, max_n: int = 2000, with_rise: bool = False,
                    low_raw=None, raws=None):
    """Ataques con precisión de muestra, buscados por separado en graves, medios y agudos.

    - Por bandas: cuando un hi-hat y un 808 suenan juntos, el hi-hat tiene su propio ataque
      (en la señal completa el 808, más fuerte, lo tapa).
    - Envolvente que retiene el máximo de los últimos 15 ms: sube en la primera muestra del golpe y
      no cae en los cruces por cero de un 808 (antes eso hacía medir los 808 10–20 ms tarde).
    Devuelve (tiempos_s, fuerza[, subida_s])."""
    T, S, R = [], [], []
    for i, (lo, hi) in enumerate(BANDS):
        raw = raws[i] if raws is not None else (low_raw if lo is None else None)
        if raw is not None:
            t, st, r = _attacks_in(None, sr, max_n, raw=raw)
        else:
            t, st, r = _attacks_in(_band(y, sr, lo, hi), sr, max_n)
        T += t; S += st; R += r
    order = np.argsort(T)
    T, S, R = np.array(T)[order], np.array(S)[order], np.array(R)[order]
    return (T, S, R) if with_rise else (T, S)


def _wmedian(x, w):
    o = np.argsort(x)
    c = np.cumsum(w[o])
    return float(x[o][np.searchsorted(c, c[-1] / 2.0)])


def _weights(st, rise):
    """Peso de cada golpe: manda lo que tiene ataque seco (hats, snares, claps, kicks duros), que es lo
    que está cuantizado a la grilla. Un 808 de ataque blando o un pad pesan poco aunque sean fuertes."""
    return np.sqrt(np.clip(st, 0, None)) / (1.0 + (rise * 1000.0) / 1.5)


def _grid_fit(t, st, bpm, downbeat):
    """Para un BPM: mejor fase (búsqueda exhaustiva cada 0,25 ms) y cuánto se corre la grilla por tramos.

    Costo robusto: para cada golpe, la distancia a la corchea más cercana (topeada, así los golpes con
    swing o fuera de la grilla no tiran), pesada por la fuerza del golpe."""
    six = 60.0 / bpm / 4.0
    eighth = 2 * six
    w = st                                                   # ya viene como peso (ver _weights)
    cap = 0.2 * six
    offs = np.arange(-six, six, 0.00025)
    costs = np.empty(len(offs))
    step = max(1, (1 << 20) // max(1, len(t)))          # varias fases por pasada (~8 MB por bloque)
    for a in range(0, len(offs), step):
        dev = (t[None, :] - (downbeat + offs[a:a + step, None])) / eighth
        dev = (dev - np.round(dev)) * eighth
        costs[a:a + step] = np.sum(w * np.minimum(np.abs(dev), cap), axis=1)
    downbeat = downbeat + offs[int(np.argmin(costs))]
    dev = (t - downbeat) / eighth
    dev = (dev - np.round(dev)) * eighth
    sel = np.abs(dev) < cap
    if sel.sum() < 8:
        return downbeat, None, None
    downbeat += _wmedian(dev[sel], w[sel])                     # ajuste final sub-paso (mediana pesada)
    dev = (t - downbeat) / eighth
    dev = (dev - np.round(dev)) * eighth
    sel = np.abs(dev) < cap
    ts, ds = t[sel], dev[sel]
    meds = [np.median(ds[(ts >= a) & (ts < a + 20)]) for a in np.arange(0, ts.max(), 20)
            if np.sum((ts >= a) & (ts < a + 20)) >= 4]
    # mediana (no promedio): un tramo raro (un corte, un final distinto) no debe decidir el tempo
    wander = float(np.median(np.abs(meds))) if meds else 0.0
    # qué parte (pesada) de los golpes cae en la grilla: un tempo apenas equivocado los va perdiendo
    _grid_fit.inliers = float(w[np.abs(dev) < 0.12 * six].sum() / (w.sum() + 1e-12))
    return downbeat, wander, float(np.median(np.abs(ds)))


LOW_MAX_N = 3000   # golpes de graves que mira el ancla (precise_attacks usa los primeros 2000)


def _anchor_phase(y, sr, bpm, downbeat, anchor, low_raw=None):
    """Fase final según el ancla. 'bass': el inicio de los 808/kicks (lo que se ve en la forma de onda y
    se escucha contra el metrónomo). Si el beat no tiene suficientes 808/kicks con un inicio claro y
    consistente, se queda con la fase de la percusión. Devuelve (downbeat, ancla_usada, diferencia_ms)."""
    if anchor != "bass":
        return downbeat, "drums", None
    if low_raw is None:
        low_raw = _raw_attacks(_band(y, sr, None, 200.0), sr, LOW_MAX_N)
    t, st, r = _attacks_in(None, sr, LOW_MAX_N, raw=low_raw)
    t, st = np.array(t), np.array(st)
    if len(t) < 6:
        return downbeat, "drums", None
    six = 60.0 / bpm / 4.0
    cap = 0.35 * six
    # solo 808/kicks que caen cerca de una corchea de la grilla de la percusión
    g = (t - downbeat) / (2 * six)
    dev = (g - np.round(g)) * 2 * six
    sel = np.abs(dev) < cap
    if sel.sum() < 6:
        return downbeat, "drums", None
    d = dev[sel]
    shift = _wmedian(d, np.sqrt(st[sel]))
    spread = float(np.median(np.abs(d - shift)))
    if spread > 0.006:                       # 808s sin un inicio consistente (deslizados, humanizados)
        return downbeat, "drums", None
    return downbeat + shift, "bass", round(shift * 1000.0, 1)


def refine_grid(y: np.ndarray, bpm: float, downbeat: float, sr: int = SR, anchor: str = "bass",
                raws=None):
    """Ajuste fino de tempo y fase con los ataques reales (precisión de muestra).

    - Solo cuentan los golpes cerca de una corchea (las semicorcheas impares suelen tener swing).
    - Candidatos: el BPM entero/medio y el que sale de una regresión sobre todo el tema. Se queda con
      el entero salvo que se corra claramente (más de 2 ms promedio por tramo que el de la regresión):
      así un beat de YouTube que quedó en 137,08 no se desfasa, y uno de 120 no termina en 120,01.
    Devuelve (bpm, downbeat, desvío_típico_ms, n_golpes)."""
    # cada banda se filtra y se analiza una sola vez (los graves los usan los ataques y el ancla)
    raws = raws if raws is not None else band_attacks(y, sr)
    low_raw = raws[0]
    t, st, rise = precise_attacks(y, sr, with_rise=True, raws=raws)
    if len(t) < 12:
        return bpm, downbeat, None, len(t)
    st = _weights(st, rise)
    six = 60.0 / bpm / 4.0
    d0, _, _ = _grid_fit(t, st, bpm, downbeat)
    g = (t - d0) / (2 * six)
    n = np.round(g) * 2
    dev = (g - np.round(g)) * 2 * six
    sel = np.abs(dev) < 0.2 * six
    if sel.sum() < 8:
        return bpm, downbeat, None, int(sel.sum())
    slope = np.polyfit(n[sel], t[sel], 1)[0]
    fit_bpm = round(60.0 / (slope * 4.0), 2)

    cands = []
    for b in dict.fromkeys([float(round(fit_bpm)), round(fit_bpm * 2) / 2, float(round(bpm, 2)), fit_bpm]):
        if abs(b - fit_bpm) > 0.5:
            continue
        d, wander, typical = _grid_fit(t, st, b, d0)
        if wander is not None:
            cands.append((b, d, wander, typical, _grid_fit.inliers))
    if not cands:
        return bpm, downbeat, None, int(sel.sum())
    best_wander = min(c[2] for c in cands)
    best_in = max(c[4] for c in cands)
    # el primero de la lista (prioriza enteros) que no se corra más de 2 ms por tramo que el mejor
    # y que no pierda golpes en la grilla (un tempo levemente equivocado los pierde a lo largo del tema)
    chosen = max(cands, key=lambda c: c[4])
    for c in cands:
        if c[2] <= best_wander + 0.002 and c[4] >= best_in * 0.9:
            chosen = c
            break
    b, d, wander, typical, _ = chosen
    d2, used, diff = _anchor_phase(y, sr, b, d, anchor, low_raw=low_raw)
    refine_grid.last = {"anchor": used, "bass_vs_drums_ms": diff}
    return float(b), round(d2, 5), round(typical * 1000, 2), int(sel.sum())


# --------------------------------------------------------------------------- #
# Tonalidad
# --------------------------------------------------------------------------- #
KEY_NFFT, KEY_HOP = 16384, 4096      # ~1.35 Hz de resolución: separa semitonos en graves


def _chroma(mag: np.ndarray, sr: int, fmin: float, fmax: float) -> np.ndarray:
    n_fft = KEY_NFFT
    freqs = np.fft.rfftfreq(n_fft, 1 / sr)
    sel = (freqs >= fmin) & (freqs <= fmax)
    midi = 69 + 12 * np.log2(freqs[sel] / 440.0)
    pcs = np.mod(np.round(midi), 12).astype(int)
    # penaliza bins que caen lejos del centro del semitono
    closeness = np.cos(np.pi * (midi - np.round(midi))) ** 2

    # Quitar el "piso" de ruido (hi-hats, snares, platos): nos quedamos solo con picos tonales
    m = mag[:, sel]
    floor = _median_rows(m, 31)
    m = np.maximum(m - 2.0 * floor, 0.0)
    m = np.sqrt(m) * closeness
    chroma = np.zeros((m.shape[0], 12), dtype=np.float64)
    for pc in range(12):
        chroma[:, pc] = m[:, pcs == pc].sum(axis=1)
    # normaliza cada frame (que los frames fuertes no lo dominen todo)
    energy = chroma.sum(axis=1, keepdims=True)
    chroma = chroma / (energy + 1e-9) * np.sqrt(energy / (energy.max() + 1e-9))
    return chroma.sum(axis=0)


def detect_key(y: np.ndarray, sr: int = SR, minor_bias: float = 0.02):
    mag = _stft_mag(y, KEY_NFFT, KEY_HOP)  # una sola STFT para las dos bandas
    full = _chroma(mag, sr, 65.0, 2100.0)
    bass = _chroma(mag, sr, 30.0, 260.0)   # el 808/bajo suele marcar la tónica
    chroma = full / full.sum() + 0.6 * bass / bass.sum()

    def corr(a, b):
        a = a - a.mean(); b = b - b.mean()
        return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))

    scores = []
    for root in range(12):
        scores.append([corr(chroma, np.roll(MAJOR_PROFILE, root)), root, "major"])
        scores.append([corr(chroma, np.roll(MINOR_PROFILE, root)), root, "minor"])

    # Desempate mayor/relativa menor (comparten las mismas notas): gana la que tenga
    # la tónica más marcada en el bajo/808. Leve sesgo a menor (mayoría en trap/urbano).
    bass_n = bass / bass.sum()
    for sc in scores:
        root, mode = sc[1], sc[2]
        sc[0] += 0.35 * (bass_n[root] + 0.5 * bass_n[(root + 7) % 12])
        if mode == "minor":
            sc[0] += minor_bias
    scores.sort(key=lambda s: s[0], reverse=True)
    best, second = scores[0], scores[1]
    confidence = float(np.clip((best[0] - second[0]) * 8 + 0.4 * best[0], 0, 1))
    alts = [key_label(r, m) for _, r, m in scores[1:4]]
    return best[1], best[2], round(confidence, 2), alts


def key_label(root: int, mode: str, lang="en") -> str:
    if lang == "es":
        return f"{NOTE_NAMES_ES[root]} {'mayor' if mode == 'major' else 'menor'}"
    return f"{NOTE_NAMES[root]} {mode}"


def relative_of(root: int, mode: str):
    return ((root + 3) % 12, "major") if mode == "minor" else ((root - 3) % 12, "minor")


def describe_key(root: int, mode: str) -> dict:
    rel = relative_of(root, mode)
    return {
        "root": root, "mode": mode,
        "key_name": key_label(root, mode),
        "key_name_es": key_label(root, mode, "es"),
        "camelot": (CAMELOT_MAJOR if mode == "major" else CAMELOT_MINOR)[root],
        "relative_key": key_label(*rel),
    }


# --------------------------------------------------------------------------- #
# API principal
# --------------------------------------------------------------------------- #
def first_sound(y: np.ndarray, sr: int = SR, floor_db: float = -42.0) -> float:
    """Segundos de silencio al principio (lo que está por debajo de floor_db respecto del pico)."""
    hop = 256
    n = len(y) // hop
    if n == 0:
        return 0.0
    rms = np.sqrt((y[: n * hop].reshape(n, hop) ** 2).mean(axis=1))
    thr = rms.max() * 10 ** (floor_db / 20.0)
    idx = np.nonzero(rms > thr)[0]
    if not len(idx):
        return 0.0
    # afinar dentro del bloque: primera muestra por encima del umbral
    i0 = idx[0] * hop
    seg = np.abs(y[max(0, i0 - hop): i0 + hop])
    j = np.nonzero(seg > thr)[0]
    start = max(0, i0 - hop) + (j[0] if len(j) else hop)
    return round(start / sr, 4)


def analyze(path: str, bpm_range=(75.0, 150.0), grid_anchor: str = "bass", audio_out: list | None = None) -> AnalysisResult:
    """`audio_out`: si se pasa una lista, se le agrega el audio decodificado (mono, SR) para no
    tener que volver a leer el archivo (la forma de onda de la interfaz sale de acá)."""
    ensure_scipy()                 # antes de abrir hilos (ver ensure_scipy)
    y = load_audio(path)
    if audio_out is not None:
        audio_out.append(y)
    if len(y) < SR * 3:
        raise ValueError("El audio es demasiado corto (mínimo ~3 segundos).")
    y = y / (np.max(np.abs(y)) + 1e-9)

    # Lo que no depende del BPM (tonalidad y ataques por banda) corre en paralelo con la
    # detección de tempo: en una PC de 4+ núcleos el análisis tarda la mitad.
    with ThreadPoolExecutor(max_workers=5) as pool:
        key_job = pool.submit(detect_key, y)
        raws_job = pool.submit(band_attacks, y, SR, pool)
        envs = onset_envelopes(y)
        bpm, bpm_conf, bpm_alts = detect_bpm(y, fold_range=tuple(bpm_range), envelopes=envs)
        fb, fd, gconf = detect_grid(envs, bpm)
        refine_grid.last = {"anchor": "drums", "bass_vs_drums_ms": None}
        bpm, fd, grid_err_ms, n_hits = refine_grid(y, bpm, fd, anchor=grid_anchor, raws=raws_job.result())
        anchor_info = dict(refine_grid.last)
        root, mode, key_conf, key_alts = key_job.result()
    info = describe_key(root, mode)
    return AnalysisResult(
        path=os.path.abspath(path), duration=round(len(y) / SR, 2),
        bpm=bpm, bpm_confidence=bpm_conf, bpm_alternatives=bpm_alts,
        key_confidence=key_conf, key_alternatives=key_alts,
        first_sound_s=first_sound(y), first_beat_s=fb, first_downbeat_s=fd, grid_confidence=gconf,
        grid_error_ms=grid_err_ms, grid_anchor=anchor_info["anchor"],
        bass_vs_drums_ms=anchor_info["bass_vs_drums_ms"], **info)


if __name__ == "__main__":
    import json, sys
    for p in sys.argv[1:]:
        print(json.dumps(analyze(p).to_dict(), indent=2, ensure_ascii=False))
