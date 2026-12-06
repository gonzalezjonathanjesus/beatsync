"""
Servidor local de BeatSync: sirve la interfaz (ui/index.html) y una API JSON que usa la ventana.
Solo escucha en 127.0.0.1.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

import numpy as np

from audio_analysis import analyze, describe_key, key_label, warm_up, SR
from fx_calc import delay_settings, reverb_settings
import ableton_setup
from paths import VERSION as APP_VERSION
from core import (load_config, save_config, parse_key, build_payload, build_session_payload, client_from, summarize_dump,
                  downbeat_in_first_bar, AUDIO_EXT, ALL_KEYS, DEFAULT_FOLDER)
import state as st
import uninstall
import aligner
import youtube as yt

from paths import UI_DIR, DATA_DIR

HERE = os.path.dirname(os.path.abspath(__file__))
WAVE_SECONDS = 45
WAVE_RATE = 60          # picos por segundo para dibujar la forma de onda


# --------------------------------------------------------------------------- #
# Trabajos en segundo plano (descarga, análisis, envío): uno a la vez
# --------------------------------------------------------------------------- #
class Job:
    def __init__(self, kind):
        self.id = uuid.uuid4().hex[:8]
        self.kind = kind
        self.stage = kind
        self.message = ""
        self.progress = None
        self.result = None
        self.error = None
        self.done = False
        self.started = time.time()

    def to_dict(self):
        return {"id": self.id, "kind": self.kind, "stage": self.stage, "message": self.message,
                "progress": self.progress, "result": self.result, "error": self.error, "done": self.done}


def _glass_info():
    try:
        import translucency
        return translucency.info()
    except Exception:  # noqa: BLE001
        return {}


class Backend:
    def __init__(self):
        self.lock = threading.Lock()
        self.job: Job | None = None
        self.beat: dict | None = None          # beat actual (análisis + ruta)
        self.live = None                       # último ping a Ableton
        self.native = None                     # ventana de pywebview (para diálogos nativos)
        self.translucent = False               # la ventana deja ver el escritorio (Acrylic / vibrancy)
        self.session = None                    # inventario de la sesión de Ableton
        self.session_at = 0.0
        try:
            self.script = ableton_setup.ensure_installed()
        except Exception as e:  # noqa: BLE001
            self.script = {"error": str(e)}
        threading.Thread(target=self._ping_loop, daemon=True).start()
        threading.Thread(target=warm_up, daemon=True).start()   # scipy se carga sin demorar la ventana

    # ---- Ableton ----
    def _ping_loop(self):
        while True:
            was = self.live
            try:
                self.live = client_from(load_config()).ping()
            except Exception:
                self.live = None
                self.session = None
            # Si Ableton cargó un script más viejo que el incluido, se actualiza en SU carpeta
            if self.live and self.live.get("version") != (self.script or {}).get("bundled"):
                if self.live.get("path") and not self.script.get("live_updated"):
                    try:
                        self.script = ableton_setup.ensure_installed(self.live.get("path"))
                        self.script["live_updated"] = True
                    except Exception as e:  # noqa: BLE001
                        self.script = dict(self.script or {}, error=str(e))
            # al conectarse (y cada 15 s) se revisa la sesión, si no hay nada en curso
            busy = self.job is not None and not self.job.done
            if self.live and not busy and (was is None or time.time() - self.session_at > 15):
                try:
                    self.check_session()
                except Exception:
                    pass
            time.sleep(3)

    def check_session(self):
        cfg = load_config()
        tempo = float((self.live or {}).get("tempo") or 120.0)
        mem = st.load()
        self.session = client_from(cfg).check(build_session_payload(cfg, tempo, mem.get("autotune_profile")))
        self.session_at = time.time()
        return self.session

    def setup_session(self):
        cfg = load_config()

        def work(job):
            job.stage, job.message = "setup", "Preparando la sesión…"
            tempo = float((self.live or {}).get("tempo") or 120.0)
            mem = st.load()
            reply = client_from(cfg).setup(build_session_payload(cfg, tempo, mem.get("autotune_profile")))
            if not reply.get("ok"):
                raise RuntimeError(reply.get("error") or "Ableton devolvió un error.")
            try:
                self.check_session()
            except Exception:
                pass
            return reply
        return self._start("setup", work)

    # ---- trabajos ----
    def _start(self, kind, fn):
        with self.lock:
            if self.job and not self.job.done:
                raise RuntimeError("Esperá a que termine lo que está en curso.")
            job = Job(kind)
            self.job = job

        def run():
            try:
                job.result = fn(job)
            except Exception as e:  # noqa: BLE001
                job.error = str(e)
                traceback.print_exc()
            finally:
                job.done = True
        threading.Thread(target=run, daemon=True).start()
        return job

    # ---- estado para la interfaz ----
    def status(self):
        cfg = load_config()
        mem = st.load()
        return {
            "app_version": APP_VERSION,
            "script": self.script,
            "session": self.session,
            "live": self.live,
            "mem": {"recent_folders": mem["recent_folders"], "ask_folder_each_time": mem["ask_folder_each_time"],
                    "autotune_profile": mem.get("autotune_profile", "antares_pro"),
                    "ui_theme": mem.get("ui_theme", "glass")},
            "settings": self._settings_view(cfg, mem),
            "profiles": [{"id": k, "label": v["label"]} for k, v in cfg["autotune_profiles"].items()],
            "keys": ALL_KEYS,
            "link_problems": yt.check_requirements(),
            # el estado del trabajo va por /api/job; acá solo lo mínimo (sin el resultado: la forma de onda pesa ~35 KB)
            "job": {k: v for k, v in self.job.to_dict().items() if k != "result"} if self.job else None,
            "native_dialogs": True,
            "glass": _glass_info(),
            "platform": sys.platform,
            "can_uninstall": uninstall.available(),
        }

    def _settings_view(self, cfg, mem):
        o = cfg["options"]
        return {
            "send_on_drop": o["send_on_drop"], "start_bar": o["start_bar"], "align_to_grid": o["align_to_grid"],
            "create_missing": o["create_missing"], "set_send_levels": o["set_send_levels"],
            "bpm_range": cfg["analysis"]["bpm_range"], "ask_folder_each_time": mem["ask_folder_each_time"],
            "grid_anchor": cfg["analysis"].get("grid_anchor", "bass"),
            "retune_speed": cfg["autotune_profiles"]["antares_pro"]["values"].get("retune_speed"),
            "toggles": {"beat": o["import_beat"], "autotune": cfg["autotune"]["enabled"],
                        "delay": cfg["delay"]["enabled"], "reverb": cfg["reverb"]["enabled"],
                        "throw": cfg.get("throw", {}).get("enabled", False)},
        }

    def save_settings(self, data):
        cfg = load_config()
        mem = st.load()
        o = cfg["options"]
        for k in ("send_on_drop", "align_to_grid", "create_missing", "set_send_levels"):
            if k in data:
                o[k] = data[k]
        if "start_bar" in data:
            o["start_bar"] = max(1, int(data["start_bar"]))
        if data.get("grid_anchor") in ("bass", "drums"):
            cfg["analysis"]["grid_anchor"] = data["grid_anchor"]
        if "bpm_range" in data:
            lo, hi = [float(x) for x in data["bpm_range"]]
            cfg["analysis"]["bpm_range"] = [lo, hi]
        if "retune_speed" in data and data["retune_speed"] not in ("", None):
            cfg["autotune_profiles"]["antares_pro"]["values"]["retune_speed"] = float(data["retune_speed"])
        t = data.get("toggles") or {}
        if "beat" in t:
            o["import_beat"] = bool(t["beat"])
        for k in ("autotune", "delay", "reverb", "throw"):
            if k in t and k in cfg:
                cfg[k]["enabled"] = bool(t[k])
        if "ask_folder_each_time" in data:
            mem["ask_folder_each_time"] = bool(data["ask_folder_each_time"])
        if data.get("ui_theme") in ("glass", "classic"):
            mem["ui_theme"] = data["ui_theme"]
        if "autotune_profile" in data:
            mem["autotune_profile"] = data["autotune_profile"]
            cfg["autotune"]["profile"] = data["autotune_profile"] if data["autotune_profile"] != "both" else "both"
        save_config(cfg)
        st.save(mem)
        return self._settings_view(cfg, mem)

    # ---- entrada: archivo o link ----
    def source(self, text):
        text = (text or "").strip().strip('"')
        if text.lower().endswith(".url") and os.path.isfile(text):
            with open(text, encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if line.upper().startswith("URL="):
                        text = line[4:].strip()
        if os.path.isfile(text):
            if not text.lower().endswith(AUDIO_EXT):
                raise ValueError("Ese archivo no es de audio. Usá WAV, MP3, AIFF, FLAC u OGG.")
            return {"job": self.start_analyze(text).to_dict()}
        if yt.is_url(text):
            mem = st.load()
            last = st.last_folder(mem)
            if not mem.get("ask_folder_each_time", True) and last:
                return {"job": self.start_download(text, last).to_dict()}
            return {"need_folder": True, "url": yt.clean_url(text),
                    "recent": mem["recent_folders"] or [], "default": last or DEFAULT_FOLDER}
        raise ValueError("Eso no es un archivo de audio ni un link.")

    def start_download(self, url, folder, always=False):
        problems = yt.check_requirements()
        hard = [p for p in problems if "yt-dlp" in p or "ffmpeg" in p]
        if hard:
            raise RuntimeError(" ".join(hard))
        folder = os.path.abspath(os.path.expanduser(folder))
        os.makedirs(folder, exist_ok=True)
        mem = st.load()
        if always:
            mem["ask_folder_each_time"] = False
        st.remember_folder(mem, folder)

        def work(job):
            job.stage, job.message, job.progress = "download", "Conectando…", 0.0

            def progress(msg):
                job.message = msg
                if "%" in msg:
                    try:
                        job.progress = float(msg.split("%")[0].split()[-1]) / 100.0
                    except ValueError:
                        pass
            info = yt.download_audio(url, folder, progress)
            if info.get("existing"):
                job.message = "Ya lo tenías: uso ese archivo"
            job.stage, job.message, job.progress = "analyze", "Escuchando el beat…", None
            result = self._analyze(info["path"], info["title"])
            if info.get("existing"):
                result["reused"] = os.path.dirname(info["path"])   # no se volvió a bajar
            return result
        return self._start("download", work)

    def start_analyze(self, path, title=None):
        def work(job):
            job.stage, job.message = "analyze", "Escuchando el beat…"
            return self._analyze(path, title)
        return self._start("analyze", work)

    def _analyze(self, path, title=None):
        cfg = load_config()
        audio = []
        r = analyze(path, cfg["analysis"]["bpm_range"], cfg["analysis"].get("grid_anchor", "bass"), audio_out=audio)
        y = audio[0][: int(SR * WAVE_SECONDS)]     # el mismo audio del análisis: no se decodifica dos veces
        if not path.lower().endswith(aligner.LOSSLESS):
            aligner.prepare_async(path)            # MP3/M4A: el FLAC para Ableton se va haciendo ya
        n = len(y) // (SR // WAVE_RATE)
        frames = y[: n * (SR // WAVE_RATE)].reshape(n, -1)
        peaks = np.abs(frames).max(axis=1)
        peaks = (peaks / (peaks.max() + 1e-9)).round(3).tolist()
        beat = {
            "path": path, "title": title or os.path.splitext(os.path.basename(path))[0],
            "folder": os.path.dirname(path), "duration": r.duration,
            "bpm": r.bpm, "bpm_alternatives": r.bpm_alternatives, "bpm_confidence": r.bpm_confidence,
            "key": r.key_name, "key_es": r.key_name_es, "camelot": r.camelot, "relative": r.relative_key,
            "key_confidence": r.key_confidence, "key_alternatives": r.key_alternatives,
            "downbeat": r.first_downbeat_s, "grid_confidence": r.grid_confidence, "first_sound": r.first_sound_s,
            "grid_error_ms": r.grid_error_ms,
            "grid_anchor": r.grid_anchor, "bass_vs_drums_ms": r.bass_vs_drums_ms,
            "wave": peaks, "wave_rate": WAVE_RATE,
        }
        self.beat = beat
        return beat

    # ---- valores de efectos para mostrar ----
    def fx_preview(self, bpm):
        cfg = load_config()
        d = delay_settings(bpm, cfg["delay"])
        r = reverb_settings(bpm, cfg["reverb"])
        t = delay_settings(bpm, cfg["throw"]) if "throw" in cfg else None
        return {"delay": d, "reverb": r, "throw": t}

    # ---- enviar a Ableton ----
    def send(self, data):
        if not self.beat and data.get("toggles", {}).get("beat", True):
            raise ValueError("Primero soltá un beat.")
        self.save_settings({"toggles": data.get("toggles", {}), "autotune_profile": data.get("profile")})
        cfg = load_config()
        bpm = float(data["bpm"])
        root, mode = parse_key(data["key"])
        downbeat = float(data.get("downbeat", self.beat["downbeat"] if self.beat else 0.0))
        beat = self.beat
        use_beat = bool(beat and cfg["options"]["import_beat"])
        align = use_beat and cfg["options"].get("align_to_grid", True)
        title = beat["title"] if beat else None

        def work(job):
            path, offset, note, start = (beat["path"] if use_beat else None), None, None, 0.0
            if align:
                job.stage, job.message = "send", "Poniendo el beat en grilla…"
                cut = int(cfg["options"].get("start_bar", 1)) <= 1
                if not beat["path"].lower().endswith(aligner.LOSSLESS):
                    job.message = "Convirtiendo a FLAC (una sola vez)…"
                path, note = aligner.make_aligned(beat["path"], beat.get("first_sound", 0.0), downbeat, bpm, cut)
                offset, start = note["one_in_file_s"], note["trim_s"]
            payload = build_payload(path, bpm, root, mode, cfg, downbeat, data.get("profile"), title, offset, start)
            job.stage, job.message = "send", "Preparando Ableton…"
            client = client_from(cfg)
            reply = client.apply(payload)
            if reply.get("clip_start_failed") and start > 0:
                # Plan B: esta versión de Live no deja mover el inicio del clip. Se hace un recorte, pero en
                # la carpeta de BeatSync (nunca al lado de tus beats).
                job.message = "Recortando el principio…"
                trimmed = aligner.cached_trim(path, start, 3.0 if note.get("cut_intro_s", 0) > 0 else 0.0)
                payload = build_payload(trimmed, bpm, root, mode, cfg, downbeat, data.get("profile"), title, offset, 0.0)
                reply = client.apply(payload)
            if note and reply.get("ok"):
                extra = []
                if note.get("cut_intro_s", 0) > 0.02:
                    extra.append("El clip empieza justo en el primer 1 (la entrada de %.2f s queda oculta, no borrada)"
                                 % note["cut_intro_s"])
                elif note["trim_s"] > 0.01:
                    extra.append("El clip saltea %.2f s de silencio del principio" % note["trim_s"])
                elif note["intro_beats"] >= 0.25:
                    n = round(note["intro_beats"], 1)
                    extra.append("El beat tiene %s %s de entrada antes del primer 1: el clip arranca un poco antes "
                                 "del compás para que el 1 caiga justo" % (("%g" % n).replace(".", ","), "tiempo" if n == 1 else "tiempos"))
                if note.get("converted"):
                    extra.append("Es MP3/M4A: Ableton usa una versión FLAC guardada en la carpeta de BeatSync")
                reply["done"] = extra + [d for d in reply.get("done", []) if not d.startswith("El clip arranca a")]
            try:
                self.check_session()
            except Exception:
                pass
            if not reply.get("ok"):
                raise RuntimeError(reply.get("error") or "Ableton devolvió un error.")
            return reply
        return self._start("send", work)

    def dump(self):
        cfg = load_config()
        reply = client_from(cfg).dump("")
        out = os.path.join(DATA_DIR, "parametros_set.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(reply, f, indent=2, ensure_ascii=False)
        return {"lines": summarize_dump(reply, cfg), "file": out}

    def update_ytdlp(self):
        return self._start("update", lambda job: {"version": yt.update_ytdlp()})

    def save_upload(self, name, data: bytes):
        """Modo navegador: el archivo arrastrado llega como bytes (sin ruta). Se guarda en la carpeta de
        BeatSync, no en la de beats, para no duplicar tus archivos; si ya está, se reutiliza."""
        from paths import CACHE_DIR
        folder = os.path.join(os.path.dirname(CACHE_DIR), "Arrastrados")
        os.makedirs(folder, exist_ok=True)
        base = os.path.basename(name) or "beat.wav"
        path = os.path.join(folder, base)
        stem, ext = os.path.splitext(path)
        i = 2
        while os.path.exists(path):
            if os.path.getsize(path) == len(data):
                return self.start_analyze(path)
            path = f"{stem} ({i}){ext}"
            i += 1
        with open(path, "wb") as f:
            f.write(data)
        return self.start_analyze(path)

    # ---- diálogos nativos ----
    def pick(self, kind, initial=None):
        if self.native is not None:
            import webview  # type: ignore
            ftype = getattr(webview, "FOLDER_DIALOG", 20) if kind == "folder" else getattr(webview, "OPEN_DIALOG", 10)
            kwargs = {"directory": initial or ""}
            if kind == "file":
                kwargs["file_types"] = ("Audio (" + ";".join("*" + e for e in AUDIO_EXT) + ")", "Todos (*.*)")
            res = self.native.create_file_dialog(ftype, **kwargs)
            return res[0] if res else None
        code = (
            "import tkinter as tk, tkinter.filedialog as fd, sys\n"
            "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
            + ("p = fd.askdirectory(initialdir=sys.argv[1] or None, title='Carpeta para tus beats')\n" if kind == "folder" else
               "p = fd.askopenfilename(initialdir=sys.argv[1] or None, title='Elegí un beat', "
               "filetypes=[('Audio', '" + " ".join("*" + e for e in AUDIO_EXT) + "')])\n")
            + "print(p or '')\n")
        if getattr(sys, "frozen", False):
            raise RuntimeError("No pude abrir el selector de archivos.")
        proc = subprocess.run([sys.executable, "-c", code, initial or ""], capture_output=True, text=True)
        out = proc.stdout.strip()
        return os.path.normpath(out) if out else None


BACKEND: Backend | None = None


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    server_version = "BeatSync"

    def log_message(self, *args):
        pass

    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        u = urlparse(self.path)
        b = BACKEND
        try:
            if u.path in ("/", "/index.html"):
                with open(os.path.join(UI_DIR, "index.html"), "rb") as f:
                    data = f.read()
                win = getattr(b, "translucent", False)               # la ventana puede ser transparente
                if st.load().get("ui_theme", "glass") == "classic":   # Sólida: el diseño Glass sin transparencias
                    cls = b"glass solid" + (b'" data-win-translucent="1' if win else b"")
                else:
                    cls = b"glass translucent" if win else b"glass"
                if sys.platform == "darwin" and win:   # barra de título integrada: lugar para los botones de la ventana
                    cls = b"mac " + cls
                data = data.replace(b'<html lang="es">', b'<html lang="es" class="' + cls + b'">', 1)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif u.path == "/api/status":
                self._json(b.status())
            elif u.path == "/api/job":
                job, seen = b.job, parse_qs(u.query).get("seen", [""])[0]
                if job and job.done and job.id == seen:      # ya lo mostró: no reenviar el beat entero cada 0,5 s
                    self._json({"id": job.id, "done": True, "seen": True})
                else:
                    self._json(job.to_dict() if job else {})
            elif u.path == "/api/clipboard":
                import clipboard
                self._json({"text": clipboard.get_text()})
            elif u.path == "/api/fx":
                bpm = float(parse_qs(u.query).get("bpm", ["120"])[0])
                self._json(b.fx_preview(bpm))
            else:
                self.send_error(404)
        except Exception as e:  # noqa: BLE001
            self._json({"error": str(e)}, 500)

    def do_POST(self):
        u = urlparse(self.path)
        b = BACKEND
        try:
            if u.path == "/api/upload":
                name = unquote(parse_qs(u.query).get("name", ["beat.wav"])[0])
                self._json({"job": b.save_upload(name, self._body()).to_dict()})
                return
            data = json.loads(self._body() or b"{}")
            if u.path == "/api/source":
                self._json(b.source(data.get("text")))
            elif u.path == "/api/download":
                self._json({"job": b.start_download(data["url"], data["folder"], data.get("always", False)).to_dict()})
            elif u.path == "/api/send":
                self._json({"job": b.send(data).to_dict()})
            elif u.path == "/api/settings":
                self._json(b.save_settings(data))
            elif u.path == "/api/pick":
                self._json({"path": b.pick(data.get("kind", "folder"), data.get("initial"))})
            elif u.path == "/api/session/check":
                self._json(b.check_session())
            elif u.path == "/api/session/setup":
                self._json({"job": b.setup_session().to_dict()})
            elif u.path == "/api/script/install":
                b.script = ableton_setup.ensure_installed()
                self._json(b.script)
            elif u.path == "/api/dump":
                self._json(b.dump())
            elif u.path == "/api/cleanup/scan":
                import cleanup
                f = cleanup.scan()
                self._json({"count": f["count"], "bytes": f["bytes"]})
            elif u.path == "/api/clipboard":
                import clipboard
                self._json({"ok": clipboard.set_text(str(data.get("text", "")))})
            elif u.path == "/api/uninstall":
                res = uninstall.run(bool(data.get("remove_settings")))
                self._json(res)
                threading.Timer(1.5, lambda: os._exit(0)).start()
            elif u.path == "/api/cleanup/run":
                import cleanup
                self._json(cleanup.run())
            elif u.path == "/api/update_ytdlp":
                self._json({"job": b.update_ytdlp().to_dict()})
            elif u.path == "/api/open_folder":
                p = data.get("path")
                if p and os.path.isdir(p):
                    if sys.platform == "win32":
                        os.startfile(p)  # type: ignore[attr-defined]
                    else:
                        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", p])
                self._json({"ok": True})
            else:
                self.send_error(404)
        except Exception as e:  # noqa: BLE001
            self._json({"error": str(e)}, 400)


def start(port=0):
    """Arranca el servidor en un hilo. Devuelve (url, backend, httpd)."""
    global BACKEND
    BACKEND = Backend()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_address[1]}/", BACKEND, httpd
