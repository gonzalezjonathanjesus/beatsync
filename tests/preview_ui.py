"""Levanta la app real contra el Ableton simulado (plantilla de los tests) para revisar la interfaz."""
import os, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
from scipy.io import wavfile
import test_remote_script_mock as M
from test_analysis import make_beat, SR
import server

MODE = sys.argv[2] if len(sys.argv) > 2 else "plantilla"
if MODE == "vacio":
    M.SONG = M.Song(template=False)
else:
    M.SONG = M.Song()
    M.SONG.return_tracks.append(M.Track("C-Throw", [M.make_delay()], armable=False))
    for t in M.SONG.tracks:
        t.mixer_device = M.Mixer(3)
if MODE != "offline":
    surface = M.create_instance(None)
    def loop():
        while True:
            surface.update_display(); time.sleep(0.01)
    threading.Thread(target=loop, daemon=True).start()

os.makedirs("/tmp/beats", exist_ok=True)
np.random.seed(4)
wavfile.write("/tmp/beats/Noche en Palermo (prod. Lunar).wav", SR,
              (make_beat(142, 9, "minor", lead=0.62) * 30000).astype(np.int16))
body = make_beat(140, 4, "minor", bars=12); np.random.seed(5)
sil, pick = 2.37, 0.9
audio = np.zeros(int(sil * SR) + len(body)); audio[int(sil * SR):] += body
t = np.arange(int(pick * SR)) / SR; a = int((sil - pick) * SR)
audio[a:a + len(t)] += 0.25 * np.random.randn(len(t)) * (t / pick) ** 2
wavfile.write("/tmp/beats/Type beat con silencio.wav", SR, (audio / np.abs(audio).max() * 30000).astype(np.int16))
url, backend, httpd = server.start(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
print("UI en", url, flush=True)
while True:
    time.sleep(1)
