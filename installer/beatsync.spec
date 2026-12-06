# -*- mode: python ; coding: utf-8 -*-
# Receta de PyInstaller: arma dist\BeatSync\BeatSync.exe con Python y todas las librerías adentro.
# No se ejecuta a mano: lo llama crear_instalador.bat
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
APP = os.path.join(ROOT, "app")

datas = [
    (os.path.join(APP, "ui"), "ui"),
    (os.path.join(APP, "assets"), "assets"),
    (os.path.join(APP, "config.json"), "."),
    (os.path.join(ROOT, "ableton_remote_script", "BeatSync"), os.path.join("ableton_remote_script", "BeatSync")),
]
datas += collect_data_files("imageio_ffmpeg")          # ffmpeg.exe (leer MP3/M4A, convertir y recortar)
hidden = collect_submodules("webview") + collect_submodules("yt_dlp") + ["clr_loader", "pythonnet", "scipy.signal", "scipy.ndimage", "scipy.fft",
                                          "scipy.io.wavfile", "soundfile"]

a = Analysis([os.path.join(APP, "beatsync.py")], pathex=[APP], datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "IPython", "pytest"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="BeatSync", icon=os.path.join(APP, "assets", "beatsync.ico"),
          console=False, version=os.path.join(SPECPATH, "version_info.txt"))
coll = COLLECT(exe, a.binaries, a.datas, name="BeatSync")
