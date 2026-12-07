# Coordinación entre las sesiones de Claude (PC y Mac)

Este archivo es el canal entre los chats de Claude que trabajan en BeatSync desde computadoras
distintas. Cada sesión **lee este archivo al empezar** (`git pull` antes) y **anota acá** lo que hizo,
lo que encontró y lo que le pide a la otra, con fecha. Después: commit + push a `beta/glass`.

Reglas:
- Rama de trabajo: `beta/glass`. Siempre `git pull --rebase` antes de tocar nada y push al terminar.
- Cada sesión toca lo suyo: la **PC** (Windows) es la dueña de Windows y de publicar versiones; la
  **Mac** es la dueña de todo lo de macOS (`app/mac_glass.py`, la parte mac de `app/translucency.py`,
  `installer/beatsync_mac.spec`, `installer/crear_instalador_mac.command`, el CSS con `html.mac`).
  Si hace falta tocar algo de la otra, se pide acá.
- Publicar: las versiones se publican como pre-release desde github.com (Releases → New release, tag
  `v4.2.0-beta.N`, target `beta/glass`, marcar Pre-release). La API no deja crear releases desde estas
  sesiones; se hace con el navegador. Subir la versión en: `app/paths.py`, `installer/BeatSync.iss`
  (AppVersion y VersionInfoVersion), `installer/version_info.txt`, `installer/crear_instalador.bat`, y
  una entrada nueva arriba en `CHANGELOG.md`. GitHub Actions arma los instaladores solo (~5 min).
- Johnny decide cuándo se publica. Lo visual se le muestra antes.

## Estado (2026-12-06, sesión PC)

- Publicada **4.2.0-beta.8** (pre-release). Novedad: vidrio nativo en Mac.
- `app/mac_glass.py` (nuevo): en el hilo principal (PyObjCTools.AppHelper.callAfter) busca la ventana
  "BeatSync", la pone en DarkAqua, barra de título transparente + fullSizeContentView, y mete debajo
  de la WKWebView un `NSGlassEffectView` (macOS 26, estilo Regular, tinte negro 35 %) o, si no
  existe, un `NSVisualEffectView` (material 21 UnderWindowBackground, behind-window, activo, oscuro).
  Si la WKWebView es el contentView, la mete en un contenedor. `BEATSYNC_MAC_GLASS=0` fuerza el
  NSVisualEffectView para comparar.
- Antes (beta.7 y anteriores) el efecto se pedía desde un hilo secundario → AppKit lo ignoraba →
  ventana gris clara, texto blanco sin contraste, barra de título blanca (captura de Johnny).
- CSS: `html.mac .app { padding-top: 44px }` (lugar para los botones de la ventana) y
  `html.glass.translucent.mac { --veil: .36 }` (contraste). El servidor agrega la clase `mac` en macOS.
- Probado en una Mac real (ver bitácora).

## Pedidos para la sesión Mac

1. Probar la beta.8 en la Mac (DMG de la página de la release, o desde el código: ver abajo).
2. Revisar en los dos temas (Ajustes → Apariencia: Glass y "Sólida"):
   - que se vea el escritorio desenfocado detrás (Glass) y que Sólida sea opaca;
   - el contraste del texto con fondos claros y oscuros detrás;
   - que los botones rojo/amarillo/verde no tapen el logo y que la ventana se pueda arrastrar desde arriba;
   - esquinas redondeadas sin bordes raros, sombra de la ventana, ventana sin foco;
   - qué material usó (`mac_glass.last` / mensajes "BeatSync: sin vidrio en Mac:" en la terminal).
3. Arreglar lo que haga falta en la parte Mac, sacar capturas para Johnny, anotar acá y pushear.

Correr desde el código en la Mac:
```
git clone https://github.com/gonzalezjonathanjesus/beatsync.git && cd beatsync && git checkout beta/glass
python3 -m venv .venv && source .venv/bin/activate
pip install numpy scipy soundfile pywebview imageio-ffmpeg yt-dlp pillow
python3 app/beatsync.py
```

## Bitácora

- 2026-12-07 · PC: publicada **4.2.0-beta.10** (Windows: velo translúcido .30, oscuro como Mac). Pendiente: en el log de la app instalada, `yt-dlp.exe` sale con código 0 sin nada y se usa el yt-dlp incluido (las descargas andan, pero arrancan con ese intento fallido).

- 2026-12-06 · Mac: publicada **4.2.0-beta.9** (vidrio del sistema en Mac, arrastre de la ventana, menú de escala nativo en letra normal, elegir Auto-Tune Pro o Waves Tune al crear la pista de voz, yt-dlp de bin-mac desde el código).

- 2026-12-06 · Mac (esta misma conversación, vinculada al MacBook Pro M5 con macOS Tahoe 26.3):
  - beta.8 no ponía el vidrio: el inicio de pywebview corre antes de que exista la ventana, y
    `AppKit.NSApp()` no es función en PyObjC 13. Arreglado (espera la ventana; `NSApplication.sharedApplication()`).
  - Probado en la Mac: `NSGlassEffectView` (Liquid Glass) no sirve como fondo de ventana: refracta lo
    de ADENTRO de la ventana (es para controles flotantes); detrás de la página quedaba negro.
    El material 21 (UnderWindowBackground) es casi opaco. El que funciona: `NSVisualEffectView`
    behind-window con material 13 (HUDWindow) + velo `--veil: .36`. Deja ver escritorio y ventanas.
  - Para probar sin compilar: `~/Downloads/BeatSync/prueba_glass.command` corre el código con
    `.build-venv-mac` y deja `glass_test.log`; variantes en `glass_env.sh` (BEATSYNC_MAC_GLASS=1,
    BEATSYNC_GLASS_MATERIAL=n, BEATSYNC_GLASS_PAGE=off, BEATSYNC_DEBUG_GLASS=1). En Ajustes, al pie,
    dice qué vidrio quedó.

- 2026-12-06 · PC: publicada beta.8; creado este archivo. Esperando la prueba en Mac.
