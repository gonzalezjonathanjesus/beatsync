"""Beat con silencio adelante (y con/sin anacrusa) → la copia alineada tiene que empezar justo en un compás."""
import os, sys, tempfile
import numpy as np
from scipy.io import wavfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "app"))
from test_analysis import make_beat, SR
from audio_analysis import analyze
import aligner

ok = []
def check(c, m): ok.append(bool(c)); print(("  OK   " if c else "  FAIL ") + m)

def riser(dur):
    t = np.arange(int(dur * SR)) / SR
    return 0.25 * np.random.randn(len(t)) * (t / dur) ** 2

cases = [  # (bpm, silencio antes del primer "1", duración de la entrada antes del "1")
    (140, 2.37, 0.0), (95, 0.85, 0.0), (128, 3.10, 0.9), (87.5, 0.40, 0.35), (150, 5.0, 0.0)]
with tempfile.TemporaryDirectory() as d:
    for i, (bpm, sil, pick) in enumerate(cases):
        np.random.seed(10 + i)
        body = make_beat(bpm, 9, "minor", bars=12)
        audio = np.zeros(int(sil * SR) + len(body))
        audio[int(sil * SR):] += body
        if pick:
            r = riser(pick); a = int((sil - pick) * SR); audio[a:a + len(r)] += r
        src = os.path.join(d, f"yt_{i}.wav")
        wavfile.write(src, SR, (audio / np.abs(audio).max() * 30000).astype(np.int16))

        r = analyze(src, (80, 160))
        out, plan = aligner.make_aligned(src, r.first_sound_s, r.first_downbeat_s, r.bpm)
        beat = 60 / bpm; bar = 4 * beat
        check(out == src and sorted(os.listdir(d)) == sorted(f"yt_{k}.wav" for k in range(i + 1)),
              "  usa el archivo original, sin crear copias")
        sr_, data = wavfile.read(out)
        data = data[int(round(plan["trim_s"] * sr_)):]      # lo que suena en Ableton (inicio del clip movido)
        lead = np.argmax(np.abs(data.astype(float)) > 300) / sr_
        real_one_in_out = sil - plan["trim_s"]          # dónde quedó el "1" real en el archivo final
        err = (plan["one_in_file_s"] - real_one_in_out + bar / 2) % bar - bar / 2
        # ubicación en Ableton (compás 2 = tiempo 4): pos = 4 - offset
        pos = 4 - plan["one_in_file_s"] / beat
        while pos < 0: pos += 4
        landing = pos + real_one_in_out / beat
        print(f"{bpm:>5} BPM, silencio {sil:.2f} s, entrada {pick:.2f} s → recorte {plan['trim_s']:.3f} s, "
              f"el 1 a {plan['one_in_file_s']:.3f} s del inicio, clip en el tiempo {pos:.3f}")
        check(lead < beat / 4 + 0.005, f"  sin espacio en blanco al principio (queda {lead * 1000:.0f} ms, menos de una semicorchea)")
        check(abs(err) < 0.004, f"  el 1 está donde BeatSync dice (error {err * 1000:+.1f} ms)")
        check(abs((landing % 4)) < 0.01 or abs(landing % 4 - 4) < 0.01, f"  en Ableton el 1 cae en línea de compás (tiempo {landing:.3f})")
print("\n--- Modo compás 1: el beat arranca justo en 1.1.1 ---")
with tempfile.TemporaryDirectory() as d:
    for i, (bpm, sil, pick) in enumerate(cases):
        np.random.seed(10 + i)
        body = make_beat(bpm, 9, "minor", bars=12)
        audio = np.zeros(int(sil * SR) + len(body)); audio[int(sil * SR):] += body
        if pick:
            r_ = riser(pick); a = int((sil - pick) * SR); audio[a:a + len(r_)] += r_
        src = os.path.join(d, f"b1_{i}.wav")
        wavfile.write(src, SR, (audio / np.abs(audio).max() * 30000).astype(np.int16))
        r = analyze(src, (80, 160))
        out, plan = aligner.make_aligned(src, r.first_sound_s, r.first_downbeat_s, r.bpm, cut_intro=True)
        beat = 60 / bpm; bar = 4 * beat
        check(out == src, "  usa el archivo original, sin crear copias")
        sr_, data = wavfile.read(out)
        data = data[int(round(plan["trim_s"] * sr_)):]
        real_one = sil - plan["trim_s"]
        err = (real_one + bar / 2) % bar - bar / 2          # el 1 real tiene que estar en 0 (o múltiplo de compás)
        first = np.argmax(np.abs(data.astype(float)) > 300) / sr_
        print(f"{bpm:>5} BPM, silencio {sil:.2f}, entrada {pick:.2f} → corte {plan['trim_s']:.3f} s (entrada cortada {plan['cut_intro_s']:.2f} s)")
        check(plan["one_in_file_s"] == 0 and abs(err) < 0.004, f"  el archivo arranca justo en el 1 (error {err * 1000:+.1f} ms) → clip en 1.1.1")
        check(first < 0.004, f"  sin espacio al principio ({first * 1000:.1f} ms)")
print("\n--- MP3: una sola conversión a FLAC, fuera de la carpeta de beats ---")
from paths import CACHE_DIR
from audio_analysis import find_ffmpeg
import subprocess
with tempfile.TemporaryDirectory() as d:
    np.random.seed(3)
    body = make_beat(140, 9, "minor", bars=8)
    audio = np.concatenate([np.zeros(int(1.3 * SR)), body])
    w = os.path.join(d, "src.wav"); wavfile.write(w, SR, (audio / np.abs(audio).max() * 30000).astype(np.int16))
    mp3 = os.path.join(d, "beat.mp3")
    subprocess.run([find_ffmpeg(), "-v", "error", "-y", "-i", w, "-b:a", "192k", mp3], check=True); os.remove(w)
    r = analyze(mp3, (80, 160))
    out, plan = aligner.make_aligned(mp3, r.first_sound_s, r.first_downbeat_s, r.bpm)
    out2, _ = aligner.make_aligned(mp3, r.first_sound_s, r.first_downbeat_s, r.bpm)
    check(out.endswith(".flac") and os.path.dirname(out) == CACHE_DIR and os.listdir(d) == ["beat.mp3"],
          f"  FLAC en la carpeta de BeatSync, nada nuevo junto al beat ({os.path.basename(out)})")
    check(out2 == out, "  la segunda vez reutiliza la conversión")
    import audio_analysis as aa; y, sr2 = aa.load_audio(out), aa.SR
    lead = np.argmax(np.abs(y) > 0.01) / sr2
    check(abs(lead - r.first_sound_s) < 0.003, f"  misma línea de tiempo que el análisis ({(lead - r.first_sound_s) * 1000:+.1f} ms)")
    os.remove(out)
print(f"{sum(ok)}/{len(ok)} OK"); sys.exit(0 if all(ok) else 1)
