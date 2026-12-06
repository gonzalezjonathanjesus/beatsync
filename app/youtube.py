"""
Descarga del audio de un link (YouTube, SoundCloud, etc.) con yt-dlp, convertido a FLAC (sin pérdida, la mitad que un WAV).

Requisitos (los instala el instalador):
  pip install -U "yt-dlp[default]" imageio-ffmpeg
  + Deno (runtime de JavaScript que yt-dlp necesita para YouTube desde nov. 2025)
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
import threading
import sys

import paths  # noqa: F401  (agrega la carpeta bin del programa al PATH)

URL_RE = re.compile(r"^(https?://)?([\w-]+\.)*(youtube\.com|youtu\.be|music\.youtube\.com|soundcloud\.com)/\S+",
                    re.IGNORECASE)


class DownloadError(Exception):
    pass


def is_url(text: str) -> bool:
    t = (text or "").strip()
    return bool(URL_RE.match(t)) or t.lower().startswith(("http://", "https://"))


def clean_url(text: str) -> str:
    t = text.strip().strip('"').strip("'")
    # Un link de un video dentro de una playlist: nos quedamos solo con el video
    t = re.sub(r"[&?]list=[^&]+", "", t)
    t = re.sub(r"[&?]start_radio=[^&]+", "", t)
    if not t.lower().startswith("http"):
        t = "https://" + t
    return t


def _ffmpeg_location():
    exe = shutil.which("ffmpeg")
    if exe:
        return os.path.dirname(exe)
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def ytdlp_exe():
    """yt-dlp incluido con el programa (o en el PATH). En la versión instalada es el que se usa."""
    return shutil.which("yt-dlp")


def _has_module():
    try:
        import yt_dlp  # noqa: F401
        return True
    except ImportError:
        return False


_req_ok_at = 0.0


def check_requirements() -> list[str]:
    """Devuelve una lista de problemas (vacía si está todo). La interfaz lo pregunta cada 3 s:
    si está todo bien no se vuelve a revisar el PATH por un minuto (en Windows es lento)."""
    global _req_ok_at
    if time.time() - _req_ok_at < 60:
        return []
    problems = _check_requirements()
    if not problems:
        _req_ok_at = time.time()
    return problems


def _check_requirements() -> list[str]:
    problems = []
    if not ytdlp_exe() and not _has_module():
        problems.append("Falta el descargador (yt-dlp). Reinstalá BeatSync.")
    if not _ffmpeg_location():
        problems.append("Falta ffmpeg: 'pip install imageio-ffmpeg' (o instalá ffmpeg).")
    if not (shutil.which("deno") or shutil.which("node")):
        problems.append("Falta Deno (YouTube lo necesita): Windows 'winget install DenoLand.Deno', "
                        "Mac 'brew install deno'. Después reiniciá BeatSync.")
    return problems


_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
STALL_S = 120
AUDIO_EXTS = (".flac", ".wav", ".mp3", ".m4a", ".aiff", ".aif", ".ogg", ".opus")


# ---------- no bajar dos veces el mismo beat ----------
# Se recuerda cada video por su ID (descargas.json en la carpeta de datos de BeatSync). Si el archivo
# sigue existiendo, en cualquier carpeta, se usa ese. Para lo bajado antes de este índice (o con otro
# formato, como el WAV de versiones viejas) se compara con el nombre que yt-dlp le daría.
_YT_ID = re.compile(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([\w-]{11})")


def video_key(url: str) -> str:
    m = _YT_ID.search(url)
    if m:
        return "youtube:" + m.group(1)
    return re.sub(r"[?#].*$", "", url.strip().lower().rstrip("/"))


def _index_path() -> str:
    return os.path.join(paths.DATA_DIR, "descargas.json")


def _index_load() -> dict:
    import json
    try:
        with open(_index_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _index_save(key: str, path: str, title) -> None:
    import json
    idx = _index_load()
    idx[key] = {"path": path, "title": title}
    try:
        with open(_index_path(), "w", encoding="utf-8") as f:
            json.dump(idx, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def already_downloaded(url: str):
    """El beat de este link, si ya está en la PC (lo bajó BeatSync antes y no se borró)."""
    e = _index_load().get(video_key(clean_url(url)))
    if e and e.get("path") and os.path.isfile(e["path"]):
        return {"path": e["path"], "title": e.get("title") or os.path.splitext(os.path.basename(e["path"]))[0],
                "uploader": None, "duration": None, "url": url, "existing": True}
    return None


def _existing_for(filename: str):
    """Mismo nombre que le pondría yt-dlp, con cualquier formato de audio (FLAC nuevo, WAV viejo…)."""
    base = os.path.splitext(filename)[0]
    for ext in AUDIO_EXTS:
        if os.path.isfile(base + ext):
            return base + ext
    return None


def _download_with_exe(exe: str, url: str, folder: str, progress=None) -> dict:
    """Descarga con yt-dlp.exe (versión instalada del programa)."""
    outtmpl = os.path.join(folder, "%(title).120B.%(ext)s")
    cmd = [exe, "--no-playlist", "--windows-filenames", "--no-overwrites", "-f", "bestaudio/best",
           "--concurrent-fragments", "4",   # si YouTube lo entrega en partes, baja 4 a la vez
           "-x", "--audio-format", "flac", "--postprocessor-args", "ExtractAudio:-ar 44100 -sample_fmt s16",
           "-o", outtmpl, "--newline", "--progress", "--no-simulate",
           "--progress-template", "download:PROG %(progress._percent_str)s %(progress._speed_str)s",
           "--print", "before_dl:TITLE %(title)s", "--print", "before_dl:NAME %(filename,_filename)s",
           "--print", "after_move:FILE %(filepath)s"]
    loc = _ffmpeg_location()
    if loc:
        cmd += ["--ffmpeg-location", loc]
    cmd.append(url)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", env=env, creationflags=_NO_WINDOW)
    title, path, tail = None, None, []
    last = [time.monotonic()]
    stalled = [False]

    def watchdog():   # si yt-dlp no dice nada en 2 minutos, se lo corta y se muestra el error
        while proc.poll() is None:
            if time.monotonic() - last[0] > STALL_S:
                stalled[0] = True
                proc.kill()
                return
            time.sleep(1)
    threading.Thread(target=watchdog, daemon=True).start()
    for line in proc.stdout:
        last[0] = time.monotonic()
        line = line.strip()
        if line.startswith("PROG "):
            if progress:
                progress("Descargando… " + line[5:].strip())
        elif line.startswith("TITLE "):
            title = line[6:]
        elif line.startswith("NAME "):
            found = _existing_for(line[5:])
            if found:                      # ya estaba en la carpeta: no se baja de nuevo
                proc.kill()
                proc.wait()
                return {"path": found, "title": title or os.path.splitext(os.path.basename(found))[0],
                        "uploader": None, "duration": None, "url": url, "existing": True}
        elif line.startswith("FILE "):
            path = line[5:]
        elif line:
            tail.append(line)
            if "ExtractAudio" in line and progress:
                progress("Convirtiendo a FLAC…")
    proc.wait()
    if proc.returncode != 0 or not path or not os.path.exists(path):
        if stalled[0]:
            raise DownloadError("El descargador dejó de responder (2 minutos sin avanzar).")
        msg = " ".join(tail[-3:]) or f"el descargador se cerró sin explicar nada (código {proc.returncode})"
        hint = ""
        if "JavaScript" in msg or "Signature" in msg or "403" in msg:
            hint = " → Probá 'Actualizar el descargador' en Ajustes."
        elif "Sign in" in msg or "age" in msg.lower():
            hint = " → El video pide iniciar sesión (restricción de edad/privado)."
        raise DownloadError(f"No se pudo descargar: {msg}{hint}")
    return {"path": path, "title": title or os.path.splitext(os.path.basename(path))[0],
            "uploader": None, "duration": None, "url": url}


def download_audio(url: str, folder: str, progress=None) -> dict:
    """Descarga a `folder` como FLAC, salvo que el beat ya esté en la PC: entonces devuelve ese archivo
    con "existing": True. Devuelve {"path", "title", "uploader", "duration", "url"}."""
    hit = already_downloaded(url)
    if hit:
        return hit
    info = _download(url, folder, progress)
    if not info.get("existing") or not already_downloaded(url):
        _index_save(video_key(clean_url(url)), info["path"], info.get("title"))
    return info


def _download(url: str, folder: str, progress=None) -> dict:
    """progress(texto) se llama con mensajes de avance."""
    os.makedirs(folder, exist_ok=True)
    exe = ytdlp_exe()
    if exe and (paths.FROZEN or not _has_module()):
        try:
            return _download_with_exe(exe, clean_url(url), folder, progress)
        except DownloadError as e:
            if not _has_module():
                raise
            # Plan B: la copia de yt-dlp que viene dentro del programa (sin proceso aparte)
            print("yt-dlp externo falló, uso el incluido:", e)
            if progress:
                progress("Reintentando…")
    try:
        import yt_dlp  # type: ignore
    except ImportError as e:
        raise DownloadError("yt-dlp no está instalado. Ejecutá el instalador de BeatSync.") from e

    os.makedirs(folder, exist_ok=True)
    url = clean_url(url)

    def hook(d):
        if not progress:
            return
        if d.get("status") == "downloading":
            pct = d.get("_percent_str", "").strip()
            spd = d.get("_speed_str", "").strip()
            progress(f"Descargando… {pct} {spd}")
        elif d.get("status") == "finished":
            progress("Convirtiendo a FLAC…")

    opts = {
        "format": "bestaudio/best",
        "concurrent_fragment_downloads": 4,
        "outtmpl": os.path.join(folder, "%(title).120B.%(ext)s"),
        "noplaylist": True,
        "windowsfilenames": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [hook],
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "flac"}],
        "postprocessor_args": {"extractaudio": ["-ar", "44100", "-sample_fmt", "s16"]},
        "overwrites": False,
    }
    loc = _ffmpeg_location()
    if loc:
        opts["ffmpeg_location"] = loc
    found, ydl_ref = {}, [None]

    def skip_if_present(info, *, incomplete=False):
        if incomplete or ydl_ref[0] is None:
            return None
        hit = _existing_for(ydl_ref[0].prepare_filename(info))
        if hit:
            found.update(path=hit, title=info.get("title"))
            return "ya está en la carpeta"
        return None
    opts["match_filter"] = skip_if_present

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl_ref[0] = ydl
            info = ydl.extract_info(url, download=True)
            if found:
                return {"path": found["path"], "title": found.get("title"), "uploader": None, "duration": None,
                        "url": url, "existing": True}
    except Exception as e:  # yt_dlp.utils.DownloadError y otros
        msg = str(e)
        hint = ""
        if "JavaScript" in msg or "Signature" in msg or "403" in msg:
            hint = " → Instalá Deno y actualizá yt-dlp (botón 'Actualizar yt-dlp' o el instalador)."
        elif "Sign in" in msg or "age" in msg.lower():
            hint = " → El video pide iniciar sesión (restricción de edad/privado)."
        raise DownloadError(f"No se pudo descargar: {msg}{hint}") from e

    if info.get("_type") == "playlist" and info.get("entries"):
        info = info["entries"][0]

    path = None
    for rd in info.get("requested_downloads") or []:
        path = rd.get("filepath") or rd.get("filename")
    if not path or not os.path.exists(path):
        base = os.path.splitext(yt_dlp.YoutubeDL(opts).prepare_filename(info))[0]
        path = base + ".flac"
    if not os.path.exists(path):
        raise DownloadError("La descarga terminó pero no encuentro el audio en " + folder)

    return {"path": path, "title": info.get("title"), "uploader": info.get("uploader"),
            "duration": info.get("duration"), "url": url}


def update_ytdlp() -> str:
    exe = ytdlp_exe()
    if exe and paths.FROZEN and sys.platform == "darwin" and not exe.startswith(paths.USER_BIN):
        # En Mac no se puede tocar nada dentro del .app firmado: se actualiza una copia propia
        import shutil as _sh
        os.makedirs(paths.USER_BIN, exist_ok=True)
        own = os.path.join(paths.USER_BIN, "yt-dlp")
        _sh.copy2(exe, own)
        os.chmod(own, 0o755)
        if paths.USER_BIN not in os.environ["PATH"].split(os.pathsep):
            os.environ["PATH"] = paths.USER_BIN + os.pathsep + os.environ["PATH"]
        exe = own
    if exe and (paths.FROZEN or not _has_module()):
        proc = subprocess.run([exe, "-U"], capture_output=True, text=True, creationflags=_NO_WINDOW)
        if proc.returncode != 0:
            raise DownloadError((proc.stderr or proc.stdout)[-500:])
        ver = subprocess.run([exe, "--version"], capture_output=True, text=True, creationflags=_NO_WINDOW)
        return ver.stdout.strip()
    proc = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]"],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise DownloadError(proc.stderr[-500:])
    import importlib
    import yt_dlp.version  # type: ignore
    importlib.reload(yt_dlp.version)
    return yt_dlp.version.__version__
