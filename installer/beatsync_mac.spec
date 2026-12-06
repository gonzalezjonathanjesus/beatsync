# -*- mode: python ; coding: utf-8 -*-
# Receta de PyInstaller para Mac: arma dist/BeatSync.app con Python y todas las librerías adentro.
# No se ejecuta a mano: lo llama crear_instalador_mac.command (o la compilación en GitHub).
import glob
import os
import re
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
APP = os.path.join(ROOT, "app")
VERSION = re.search(r'VERSION = "([^"]+)"', open(os.path.join(APP, "paths.py"), encoding="utf-8").read()).group(1)
PLIST_VERSION = VERSION.split("-")[0]   # macOS solo acepta números (4.2.0-beta.1 → 4.2.0)

datas = [
    (os.path.join(APP, "ui"), "ui"),
    (os.path.join(APP, "assets"), "assets"),
    (os.path.join(APP, "config.json"), "."),
    (os.path.join(ROOT, "ableton_remote_script", "BeatSync"), os.path.join("ableton_remote_script", "BeatSync")),
]
# ffmpeg de imageio-ffmpeg: como binario (no como dato) para que quede firmado dentro del .app
datas += [d for d in collect_data_files("imageio_ffmpeg") if "ffmpeg-" not in os.path.basename(d[0])]
binaries = [(f, "imageio_ffmpeg/binaries") for f in glob.glob(
    os.path.join(os.path.dirname(__import__("imageio_ffmpeg").__file__), "binaries", "ffmpeg-*"))]
# yt-dlp y deno NO van acá: el script de compilación los copia después en Contents/Frameworks/bin
# (PyInstaller les reescribiría los encabezados y yt-dlp, que es un ejecutable empaquetado, se rompe).

hidden = collect_submodules("webview") + collect_submodules("yt_dlp") + ["objc", "Foundation", "AppKit", "WebKit", "Quartz", "PyObjCTools.AppHelper", "mac_glass", "translucency",
                                          "UniformTypeIdentifiers", "scipy.signal", "scipy.ndimage", "scipy.fft",
                                          "scipy.io.wavfile", "soundfile"]

a = Analysis([os.path.join(APP, "beatsync.py")], pathex=[APP], datas=datas, binaries=binaries,
             hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "IPython", "pytest", "clr_loader", "pythonnet"],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="BeatSync", console=False,
          argv_emulation=False, codesign_identity=os.environ.get("BEATSYNC_SIGN_ID") or None,
          icon=os.path.join(APP, "assets", "beatsync.icns"))
coll = COLLECT(exe, a.binaries, a.datas, name="BeatSync")
app = BUNDLE(
    coll,
    name="BeatSync.app",
    icon=os.path.join(APP, "assets", "beatsync.icns"),
    bundle_identifier="com.thesurrealrecords.beatsync",
    version=PLIST_VERSION,
    info_plist={
        "CFBundleDisplayName": "BeatSync",
        "CFBundleShortVersionString": PLIST_VERSION,
        "CFBundleVersion": PLIST_VERSION,
        "NSHumanReadableCopyright": "The Surreal Records",
        "LSMinimumSystemVersion": "11.0",
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.music",
        # macOS pide permiso la primera vez que BeatSync lee estas carpetas; este es el texto que ve el usuario
        "NSMusicFolderUsageDescription": "BeatSync lee tus beats para detectar BPM, tonalidad y grilla, y guarda ahí los que bajás de YouTube.",
        "NSDownloadsFolderUsageDescription": "BeatSync lee los beats que tengas en Descargas.",
        "NSDocumentsFolderUsageDescription": "BeatSync instala su script de Ableton y lee los beats que tengas en Documentos.",
        "NSDesktopFolderUsageDescription": "BeatSync lee los beats que arrastres desde el Escritorio.",
        "NSRemovableVolumesUsageDescription": "BeatSync lee beats guardados en discos externos.",
        "NSNetworkVolumesUsageDescription": "BeatSync lee beats guardados en discos de red.",
    },
)
