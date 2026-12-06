"""Prueba del módulo de links (yt-dlp simulado, sin internet) y de la memoria de carpetas."""
import os
import time, sys, tempfile, types
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
tmp = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["XDG_CONFIG_HOME"] = tmp
import youtube as yt, state as st  # noqa: E402

ok = []
def check(c, m): ok.append(bool(c)); print(("  OK   " if c else "  FAIL ") + m)

check(yt.is_url("https://www.youtube.com/watch?v=abc123") and yt.is_url("youtu.be/abc") and not yt.is_url("C:/beats/x.wav"),
      "reconoce links y no confunde rutas")
check(yt.clean_url("https://www.youtube.com/watch?v=abc&list=PL1&start_radio=1") == "https://www.youtube.com/watch?v=abc",
      "saca la playlist del link")

captured = {}
class FakeYDL:
    def __init__(self, opts): self.opts = opts; captured.update(opts)
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, url, download):
        for h in self.opts["progress_hooks"]:
            h({"status": "downloading", "_percent_str": "50%", "_speed_str": "1MiB/s"}); h({"status": "finished"})
        out = self.opts["outtmpl"].replace("%(title).120B.%(ext)s", "Type Beat 140.flac")
        open(out, "wb").write(b"RIFF")
        return {"title": "Type Beat 140", "uploader": "prod", "duration": 180, "requested_downloads": [{"filepath": out}]}
    def prepare_filename(self, info): return ""
sys.modules["yt_dlp"] = types.SimpleNamespace(YoutubeDL=FakeYDL)

folder = os.path.join(tmp, "Beats", "Noviembre")
msgs = []
info = yt.download_audio("https://youtu.be/abc", folder, msgs.append)
check(os.path.isfile(info["path"]) and info["path"].startswith(folder), f"descarga en la carpeta elegida: {info['path']}")
check(captured["postprocessors"][0]["preferredcodec"] == "flac" and captured["noplaylist"], "pide FLAC y solo el video")
check(any("50%" in m for m in msgs) and any("FLAC" in m for m in msgs), "informa el progreso")

s = st.load()
for f in ("A", "B", "A"):
    os.makedirs(os.path.join(tmp, f), exist_ok=True); st.remember_folder(s, os.path.join(tmp, f))
s2 = st.load()
check(s2["recent_folders"][:2] == [os.path.join(tmp, "A"), os.path.join(tmp, "B")], "recuerda carpetas recientes (sin repetir, la última primero)")
check(os.path.isfile(st.STATE_PATH), f"memoria guardada en {st.STATE_PATH}")
# ---- no bajar dos veces el mismo beat ----
import paths
paths.DATA_DIR = os.path.join(tmp, "datos"); os.makedirs(paths.DATA_DIR, exist_ok=True)
calls = []
real_download = yt._download
yt._download = lambda u, f, p=None: (calls.append(u), real_download(u, f, p))[1]
first = yt.download_audio("https://www.youtube.com/watch?v=AAAAAAAAAAA&list=PL9", folder)
again = yt.download_audio("https://youtu.be/AAAAAAAAAAA?si=x", os.path.join(tmp, "OtraCarpeta"))
check(len(calls) == 1 and again.get("existing") and again["path"] == first["path"],
      "el mismo video (otro formato de link, otra carpeta) no se vuelve a bajar")
os.remove(first["path"])
yt.download_audio("https://youtu.be/AAAAAAAAAAA", folder)
check(len(calls) == 2, "si el archivo se borró, se baja de nuevo")
yt._download = real_download

# yt-dlp.exe: si el archivo ya está en la carpeta (por ejemplo el WAV de una versión vieja) se corta antes de bajar
old = os.path.join(folder, "Beat Viejo.wav"); open(old, "wb").write(b"RIFF")
fake = os.path.join(tmp, "fake_ytdlp.py")
open(fake, "w").write("import sys,time\nprint('TITLE Beat Viejo', flush=True)\n"
                      f"print('NAME ' + {os.path.join(folder, 'Beat Viejo.webm')!r}, flush=True)\ntime.sleep(30)\n")
import subprocess as _sp
orig_popen = _sp.Popen
_sp.Popen = lambda cmd, **kw: orig_popen([sys.executable, fake], **kw)
t0 = time.time()
r = yt._download_with_exe("yt-dlp", "https://youtu.be/BBBBBBBBBBB", folder)
_sp.Popen = orig_popen
check(r.get("existing") and r["path"] == old and time.time() - t0 < 5, f"usa el que ya estaba en la carpeta sin bajar ({os.path.basename(r['path'])})")

print(f"{sum(ok)}/{len(ok)} OK"); sys.exit(0 if all(ok) else 1)
