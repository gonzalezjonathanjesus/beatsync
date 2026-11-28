@echo off
setlocal
echo === Instalando BeatSync 2 ===
cd /d "%~dp0"
python -m pip install -U -r app\requirements.txt
if errorlevel 1 (
  echo No se pudo instalar. Instala Python 3.10+ desde python.org marcando "Add Python to PATH".
  pause
  exit /b 1
)
echo.
echo Instalando Deno (YouTube lo necesita) y ffmpeg...
where deno >nul 2>nul || winget install -e --id DenoLand.Deno --accept-source-agreements --accept-package-agreements
where ffmpeg >nul 2>nul || winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('MyDocuments')"`) do set "DOCS=%%D"
set "DEST=%DOCS%\Ableton\User Library\Remote Scripts\BeatSync"
if not exist "%DEST%" mkdir "%DEST%"
if exist "%DEST%\__pycache__" rmdir /s /q "%DEST%\__pycache__"
xcopy /E /Y /I "ableton_remote_script\BeatSync" "%DEST%" >nul
echo.
echo Remote Script copiado a:
echo   %DEST%
echo.
echo Reinicia Ableton. Si es la primera vez: Preferencias ^> Link, Tempo ^& MIDI
echo y elegi "BeatSync" en un slot de Control Surface (Input/Output: None).
echo Si winget instalo Deno recien, cerra y volve a abrir BeatSync.
pause
