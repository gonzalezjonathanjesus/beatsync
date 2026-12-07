@echo off
REM ===========================================================
REM  Genera dist\BeatSync-Setup-4.2.0-beta.10.exe (el instalador para compartir).
REM  Doble clic y esperar. Tarda unos minutos la primera vez.
REM ===========================================================
setlocal
cd /d "%~dp0\.."
set ROOT=%CD%

echo [1/5] Preparando Python...
where python >nul 2>nul || (echo Falta Python 3.10+ ^(python.org, tilda Add Python to PATH^). & if not defined CI pause & exit /b 1)
if not exist ".build-venv\Scripts\python.exe" python -m venv .build-venv
call ".build-venv\Scripts\activate.bat"
python -m pip install --upgrade pip >nul
python -m pip install numpy scipy soundfile pywebview imageio-ffmpeg yt-dlp pyinstaller || goto :error

echo [2/5] Bajando el descargador de YouTube y Deno...
if not exist bin mkdir bin
curl -L --fail -o bin\yt-dlp.exe https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe || goto :error
curl -L --fail -o "%TEMP%\deno.zip" https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip || goto :error
powershell -NoProfile -Command "Expand-Archive -Force '%TEMP%\deno.zip' '%ROOT%\bin'" || goto :error

echo [3/5] Armando el programa (PyInstaller)...
pyinstaller --noconfirm --clean --distpath dist --workpath build installer\beatsync.spec || goto :error
xcopy /E /Y /I bin "dist\BeatSync\bin" >nul
echo       Probando el programa armado (analisis, ffmpeg, descargador)...
"dist\BeatSync\BeatSync.exe" --selftest
if errorlevel 1 (echo El programa armado no paso la prueba. Detalle: & powershell -NoProfile -Command Get-Content -Tail 5 $env:APPDATA\BeatSync\beatsync.log & goto :error)

echo [4/5] Buscando Inno Setup...
set ISCC=
for %%P in ("%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe" "%ProgramFiles%\Inno Setup 7\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe") do if not defined ISCC if exist "%%~P" set "ISCC=%%~P"
if not defined ISCC (
  echo Instalando Inno Setup...
  winget install -e --id JRSoftware.InnoSetup --scope user --accept-source-agreements --accept-package-agreements
  for %%P in ("%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe") do if not defined ISCC if exist "%%~P" set "ISCC=%%~P"
)
if not defined ISCC (echo No encontre Inno Setup. Instalalo desde jrsoftware.org y volve a correr esto. & if not defined CI pause & exit /b 1)

echo [5/5] Creando el instalador...
set SETUP=BeatSync-Setup-4.2.0-beta.10.exe
set OUT=%TEMP%\BeatSyncSetupBuild
set LOG=%ROOT%\dist\ultimo_build.log
if exist "dist\%SETUP%" del /f /q "dist\%SETUP%"
set TRY=0
:compile
set /a TRY+=1
if exist "%OUT%" rmdir /s /q "%OUT%"
mkdir "%OUT%"
REM Se compila en una carpeta temporal y se verifica: si el antivirus bloquea el .exe justo cuando
REM Inno Setup lo termina, queda un instalador roto ("The setup files are corrupted").
"%ISCC%" /O"%OUT%" installer\BeatSync.iss > "%LOG%" 2>&1
if errorlevel 1 goto :retry
python installer\verificar_instalador.py "%OUT%\%SETUP%" >> "%LOG%" 2>&1 || goto :retry
copy /y "%OUT%\%SETUP%" "dist\%SETUP%" >nul || goto :retry
python installer\verificar_instalador.py "dist\%SETUP%" || goto :retry
goto :built
:retry
if %TRY% GEQ 3 (
  type "%LOG%"
  echo.
  echo El instalador salio roto 3 veces. Suele ser el antivirus revisando el archivo mientras se crea.
  echo Mandame el archivo dist\ultimo_build.log.
  goto :error
)
echo   Intento %TRY% fallo, reintento en 5 segundos...
ping -n 6 127.0.0.1 >nul
goto :compile

:built
echo.
echo Listo: dist\%SETUP%
if not defined CI explorer dist
if not defined CI pause
exit /b 0

:error
echo.
echo Algo fallo. Mira el mensaje de arriba.
if not defined CI pause
exit /b 1
