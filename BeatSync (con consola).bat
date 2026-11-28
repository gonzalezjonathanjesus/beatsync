@echo off
REM Igual que BeatSync.bat pero mostrando la consola (para ver errores).
cd /d "%~dp0app"
python beatsync.py %*
pause
