@echo off
REM Abre BeatSync sin consola. Tambien podes arrastrar un beat encima de este archivo.
cd /d "%~dp0app"
start "" pythonw beatsync.py %*
