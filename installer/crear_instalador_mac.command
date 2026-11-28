#!/bin/bash
# ============================================================================
#  Genera dist-mac/BeatSync-<versión>-mac-<apple-silicon|intel>.dmg (el instalador para compartir).
#  En una Mac: doble clic (o "bash installer/crear_instalador_mac.command" en la Terminal).
#  Se arma para el tipo de Mac donde lo corrés: Apple Silicon (M1/M2/…) o Intel.
# ============================================================================
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
VERSION="$(sed -n 's/^VERSION = "\(.*\)"/\1/p' app/paths.py)"
ARCH="$(uname -m)"                                   # arm64 o x86_64
if [ "$ARCH" = "arm64" ]; then TAG="apple-silicon"; DENO_ARCH="aarch64"; else TAG="intel"; DENO_ARCH="x86_64"; fi
DMG="dist-mac/BeatSync-${VERSION}-mac-${TAG}.dmg"

pause() { [ -n "${CI:-}" ] || read -r -p "Enter para cerrar" _ || true; }
fail() { echo; echo "Algo falló: $1"; pause; exit 1; }
trap 'fail "mirá el mensaje de arriba."' ERR

echo "[1/6] Buscando Python 3.10 o más nuevo..."
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    PY="$(command -v "$c")"; break
  fi
done
[ -n "$PY" ] || fail "no hay Python 3.10+. Instalalo desde python.org (o 'brew install python') y volvé a correr esto."
echo "      $PY ($("$PY" --version))"

echo "[2/6] Preparando el entorno de compilación..."
[ -x .build-venv-mac/bin/python ] || "$PY" -m venv .build-venv-mac
# shellcheck disable=SC1091
source .build-venv-mac/bin/activate
python -m pip install --upgrade pip >/dev/null
python -m pip install numpy scipy soundfile pywebview imageio-ffmpeg yt-dlp pyinstaller pillow

echo "[3/6] Bajando el descargador de YouTube (yt-dlp) y Deno para Mac ($TAG)..."
rm -rf bin-mac && mkdir -p bin-mac
curl -L --fail -o bin-mac/yt-dlp https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_macos
curl -L --fail -o /tmp/beatsync-deno.zip "https://github.com/denoland/deno/releases/latest/download/deno-${DENO_ARCH}-apple-darwin.zip"
unzip -o -q /tmp/beatsync-deno.zip -d bin-mac
chmod +x bin-mac/*

echo "[4/6] Armando BeatSync.app (PyInstaller)..."
[ -f app/assets/beatsync.icns ] || python installer/tools/icono_mac.py
pyinstaller --noconfirm --clean --distpath dist-mac --workpath build-mac installer/beatsync_mac.spec
APPDIR="dist-mac/BeatSync.app"
mkdir -p "$APPDIR/Contents/Frameworks/bin"
cp bin-mac/* "$APPDIR/Contents/Frameworks/bin/"

echo "[5/6] Firmando (firma local, sin cuenta de Apple)..."
SIGN_ID="${BEATSYNC_SIGN_ID:--}"                    # "-" = firma ad-hoc
for f in "$APPDIR/Contents/Frameworks/bin/"*; do codesign --force --sign "$SIGN_ID" "$f"; done
codesign --force --deep --sign "$SIGN_ID" "$APPDIR"
codesign --verify --deep --strict "$APPDIR"
xattr -cr "$APPDIR"
"$APPDIR/Contents/Frameworks/bin/yt-dlp" --version >/dev/null || fail "yt-dlp no arranca dentro del .app."
"$APPDIR/Contents/Frameworks/bin/deno" --version >/dev/null || fail "deno no arranca dentro del .app."

echo "[6/6] Creando el instalador (.dmg)..."
STAGE="$(mktemp -d)/BeatSync"
mkdir -p "$STAGE"
cp -R "$APPDIR" "$STAGE/"
ln -s /Applications "$STAGE/Aplicaciones"
cp installer/mac/LEEME.txt "$STAGE/Cómo abrir BeatSync la primera vez.txt"
rm -f "$DMG"
hdiutil create -volname "BeatSync ${VERSION}" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null
hdiutil verify "$DMG" >/dev/null
rm -rf "$(dirname "$STAGE")"

trap - ERR
echo
echo "Listo: $DMG"
[ -n "${CI:-}" ] || open dist-mac
pause
