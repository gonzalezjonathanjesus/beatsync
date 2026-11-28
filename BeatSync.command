#!/bin/bash
# Abrí BeatSync (doble clic). También: arrastrá un beat sobre este archivo en el Terminal.
cd "$(dirname "$0")/app"
python3 beatsync.py "$@"
