"""Genera beats sintéticos con BPM y tonalidad conocidos y verifica la detección."""
import os, sys, tempfile
import numpy as np
from scipy.io import wavfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from audio_analysis import analyze, NOTE_NAMES  # noqa: E402

SR = 44100
MAJ = [0, 4, 7]; MIN = [0, 3, 7]


def tone(freq, dur, amp=0.2):
    t = np.arange(int(dur * SR)) / SR
    env = np.minimum(1, t * 50) * np.exp(-t * 1.5)
    return amp * env * (np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(4 * np.pi * freq * t))


def kick(dur=0.3):
    t = np.arange(int(dur * SR)) / SR
    f = 50 + 100 * np.exp(-t * 30)
    return 0.9 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 12)


def noise_hit(dur, amp, decay):
    t = np.arange(int(dur * SR)) / SR
    return amp * np.random.randn(len(t)) * np.exp(-t * decay)


def make_beat(bpm, root, mode, bars=16, swing_trap=True, lead=0.0):
    beat = 60 / bpm
    total = int(bars * 4 * beat * SR) + SR
    out = np.zeros(total)

    def add(sig, t):
        i = int(t * SR); out[i:i + len(sig)] += sig[: max(0, total - i)]

    # progresión i - VI - III - VII (menor) o I - V - vi - IV (mayor)
    prog = [0, 8, 10, 0] if mode == "minor" else [0, 7, 9, 5]
    for bar in range(bars):
        t0 = bar * 4 * beat
        deg = prog[bar % 4]
        chord_root = root + deg
        is_minor_chord = (mode == "minor" and deg in (0, 5)) or (mode == "major" and deg in (2, 9))
        intervals = MIN if is_minor_chord else MAJ
        for iv in intervals:
            add(tone(261.63 * 2 ** ((chord_root % 12 + iv) / 12), 4 * beat, 0.12), t0)
        # 808 en la raíz del acorde
        add(tone(55 * 2 ** (((chord_root - 9) % 12) / 12), 2 * beat, 0.35), t0)
        # melodía en la escala
        scale = [0, 2, 3, 5, 7, 8, 10] if mode == "minor" else [0, 2, 4, 5, 7, 9, 11]
        for i in range(8):
            n = scale[(i * 3 + bar) % 7]
            add(tone(523.25 * 2 ** (((root + n) % 12) / 12), beat / 2, 0.06), t0 + i * beat / 2)
        for b in range(4):
            tb = t0 + b * beat
            if b in (0, 2) or (swing_trap and b == 3):
                add(kick(), tb if b != 3 else tb + beat / 2)
            if b in (1, 3):
                add(noise_hit(0.2, 0.4, 20), tb)
            for h in range(4 if swing_trap else 2):
                add(noise_hit(0.03, 0.1, 150), tb + h * beat / (4 if swing_trap else 2))
    out /= np.max(np.abs(out))
    return np.concatenate([np.zeros(int(lead * SR)), out])


def main():
    np.random.seed(1)
    cases = [(140, 9, "minor"), (95, 0, "major"), (128, 4, "minor"),
             (87.5, 7, "major"), (160, 1, "minor"), (72, 5, "minor"), (110, 2, "major")]
    leads = [0.0, 0.37, 1.234, 0.05, 2.0, 0.8, 0.111]
    ok_bpm = ok_key = ok_grid = 0
    errs = []
    with tempfile.TemporaryDirectory() as d:
        for (bpm, root, mode), lead in zip(cases, leads):
            p = os.path.join(d, f"beat_{bpm}_{root}{mode}.wav")
            wavfile.write(p, SR, (make_beat(bpm, root, mode, lead=lead) * 32000).astype(np.int16))
            r = analyze(p)
            bpm_ok = any(abs(r.bpm - bpm * m) < 0.6 * m for m in (0.5, 1, 2))  # doble/mitad = misma grilla
            key_ok = r.root == root and r.mode == mode
            ok_bpm += bpm_ok; ok_key += key_ok
            bar = 4 * 60 / bpm
            err = (r.first_downbeat_s - lead + bar / 2) % bar - bar / 2   # error módulo compás
            errs.append(err)
            grid_ok = abs(err) < 0.015
            ok_grid += grid_ok
            print(f"   grilla: downbeat {r.first_downbeat_s:.3f}s (real {lead:.3f}s, error {err * 1000:+.1f} ms) "
                  f"{'OK' if grid_ok else 'GRILLA MAL'}")
            print(f"esperado {bpm:>6} {NOTE_NAMES[root]:>2} {mode:<5} | detectado {r.bpm:>6} "
                  f"{r.key_name:<9} (conf {r.bpm_confidence}/{r.key_confidence}) "
                  f"{'OK' if bpm_ok else 'BPM MAL'} {'OK' if key_ok else 'KEY MAL'}")
    print(f"BPM {ok_bpm}/{len(cases)}  Tonalidad {ok_key}/{len(cases)}  Grilla {ok_grid}/{len(cases)}"
          f"  (error medio {np.mean(errs) * 1000:+.1f} ms)")


if __name__ == "__main__":
    main()
