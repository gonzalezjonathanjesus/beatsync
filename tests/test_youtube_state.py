"""Prueba del módulo de links (yt-dlp simulado, sin internet) y de la memoria de carpetas."""
import os, sys, tempfile, types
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
print(f"{sum(ok)}/{len(ok)} OK"); sys.exit(0 if all(ok) else 1)
