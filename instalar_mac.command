#!/bin/bash
set -e
cd "$(dirname "$0")"
echo "=== Instalando BeatSync 2 ==="
python3 -m pip install --user -U -r app/requirements.txt
if command -v brew >/dev/null; then
  command -v deno >/dev/null || brew install deno
  command -v ffmpeg >/dev/null || brew install ffmpeg
else
  command -v deno >/dev/null || curl -fsSL https://deno.land/install.sh | sh
fi
DEST="$HOME/Music/Ableton/User Library/Remote Scripts/BeatSync"
mkdir -p "$DEST"; rm -rf "$DEST/__pycache__"
cp -R ableton_remote_script/BeatSync/* "$DEST/"
echo
echo "Remote Script copiado a: $DEST"
echo "Reiniciá Ableton. Primera vez: Settings > Link, Tempo & MIDI > Control Surface: BeatSync (Input/Output: None)."
read -p "Enter para cerrar"
