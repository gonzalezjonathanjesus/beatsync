<p align="center">
  <img src="app/assets/beatsync-1024.png" width="112" alt="">
</p>

<h1 align="center">BeatSync</h1>

<p align="center">
  Soltás un beat o pegás un link de YouTube, y Ableton Live queda listo para grabar voces.<br>
  Tempo, escala, beat en la grilla desde el compás 1, autotune afinado y envíos sincronizados al BPM.
</p>

<p align="center">
  <a href="https://github.com/gonzalezjonathanjesus/beatsync/releases/latest/download/BeatSync-Windows.exe"><b>Descargar para Windows</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/gonzalezjonathanjesus/beatsync/releases/latest/download/BeatSync-Mac-Apple-Silicon.dmg"><b>Mac (M1/M2/M3/M4)</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/gonzalezjonathanjesus/beatsync/releases/latest/download/BeatSync-Mac-Intel.dmg"><b>Mac (Intel)</b></a>
  <br><br>
  <a href="https://github.com/gonzalezjonathanjesus/beatsync/releases/latest"><img alt="Última versión" src="https://img.shields.io/github/v/release/gonzalezjonathanjesus/beatsync?label=versi%C3%B3n&color=f0b03f"></a>
  <a href="https://github.com/gonzalezjonathanjesus/beatsync/actions/workflows/instaladores.yml"><img alt="Instaladores" src="https://github.com/gonzalezjonathanjesus/beatsync/actions/workflows/instaladores.yml/badge.svg"></a>
</p>

<p align="center">
  <img src="docs/beatsync.png" width="380" alt="BeatSync con un beat analizado: 142 BPM, La menor, marcadores del 1 sobre la forma de onda y la lista de lo que se va a preparar en Ableton">
</p>

## Qué hace

1. **Escucha el beat.** Detecta el BPM, la tonalidad (con su Camelot y relativa) y dónde cae cada "1".
2. **Lo pone en la grilla.** Fija el tempo de Ableton, importa el beat en el Arrangement y lo alinea para
   que el inicio del 808 caiga justo en el compás 1.1.1 y sus compases coincidan con los de Ableton.
3. **Afina las voces.** Configura la tonalidad en todos tus Auto-Tune Pro o Waves Tune Real-Time, aunque
   estén dentro de grupos o racks.
4. **Sincroniza los efectos.** Delay (1/4 y 1/8 con puntillo), Reverb (pre-delay y cola al tempo) y Throw.
5. **Completa la sesión.** Si falta la pista del beat, una voz con autotune o algún envío, lo crea, sin
   duplicar lo que ya tenés ni reemplazar tus plugins.

Los links de YouTube se bajan en FLAC a la carpeta que elijas. BeatSync nunca hace copias de tus beats:
el silencio del principio se saltea moviendo el inicio del clip, y el archivo queda intacto.

## Instalar

**Requisitos:** Windows 10/11 (64 bits) o macOS 11+, Ableton Live 12, y Antares Auto-Tune Pro o Waves
Tune Real-Time.

### Windows

1. Bajá [**BeatSync-Windows.exe**](https://github.com/gonzalezjonathanjesus/beatsync/releases/latest/download/BeatSync-Windows.exe) y abrilo.
   Si aparece "Windows protegió tu PC": **Más información → Ejecutar de todas formas**.
2. No pide permisos de administrador. Crea los accesos directos y se desinstala desde
   *Configuración → Aplicaciones*.

### Mac

1. Bajá el `.dmg` de tu Mac: [**Apple Silicon**](https://github.com/gonzalezjonathanjesus/beatsync/releases/latest/download/BeatSync-Mac-Apple-Silicon.dmg)
   (M1 en adelante) o [**Intel**](https://github.com/gonzalezjonathanjesus/beatsync/releases/latest/download/BeatSync-Mac-Intel.dmg).
   ¿No sabés cuál? Menú  → *Acerca de esta Mac*: si dice "Chip Apple", es Apple Silicon.
2. Arrastrá BeatSync a **Aplicaciones**.
3. La primera vez macOS lo frena porque la app no está firmada por un desarrollador pago de Apple. Abrila,
   tocá **Listo**, y en *Ajustes del Sistema → Privacidad y seguridad* tocá **Abrir igualmente**. Es una
   sola vez.
4. Para desinstalar: en BeatSync, *Ajustes → Desinstalar BeatSync*.

### Conectar con Ableton (las dos plataformas)

BeatSync instala solo su script en Ableton. Abrí (o reiniciá) Ableton y elegí
**Preferencias → Link, Tempo & MIDI → Control Surface: BeatSync** (Input y Output: *None*). Es el único
paso a mano: Ableton no deja que otro programa lo haga.

## Uso

- **Soltá un beat** (WAV, AIFF, FLAC, MP3, M4A) o pegá un link de YouTube con Ctrl/Cmd + V.
- Revisá el BPM (½ y ×2 por si lo leyó a la mitad o al doble), la escala, y los marcadores del "1" sobre la
  forma de onda. Si el 1 quedó corrido, movelo con ◀ ▶.
- Elegí el autotune y tocá **Preparar Ableton**. En Ajustes podés hacer que lo haga solo al soltar el beat.

<details>
<summary><b>Qué revisa y qué crea en tu sesión</b></summary>

| Elemento | Si existe | Si falta |
|---|---|---|
| Pista **Beat** | la usa | la crea |
| Voces con autotune | configura todas, aunque estén en grupos o racks | crea **Vocal** con el autotune elegido |
| Envíos **Delay / Reverb / Throw** | los reconoce por nombre o por el efecto; si tienen un plugin propio (Valhalla, H-Delay…) lo respeta | los crea con los efectos de Ableton y conecta los sends de las voces |

Tus niveles de send no se tocan; solo se conectan los de los envíos que BeatSync acaba de crear.
</details>

<details>
<summary><b>Auto-Tune Pro: un paso en tu plantilla</b></summary>

Auto-Tune Pro tiene un parámetro por nota, así que Ableton no muestra sus controles solo. En el device,
encendé **Configure**, mové Key, Scale, Retune Speed, Humanize y Flex Tune en la ventana del plugin, apagá
Configure y guardá la plantilla. Waves Tune no necesita esto.
</details>

<details>
<summary><b>Problemas comunes</b></summary>

- **"Ableton no conectado":** Ableton abierto y BeatSync elegido como Control Surface.
- **"Reiniciá Ableton":** BeatSync actualizó su script; Ableton lo carga al reiniciar.
- **YouTube deja de bajar:** *Ajustes → Actualizar el descargador*.
- **Ajustes y log:** `%APPDATA%\BeatSync` en Windows, `~/Library/Application Support/BeatSync` en Mac
  (`beatsync.log` ayuda a encontrar errores).

Bajá solo beats que tengas derecho a usar.
</details>

## Cómo funciona

- **Análisis** (`app/audio_analysis.py`): envolventes de ataques en 36 bandas, tempo por repetición de
  compases (no por autocorrelación corta, que se confunde con la síncopa), tonalidad por croma sin ruido de
  fondo con perfiles de Krumhansl, y fase de la grilla ajustada con los ataques reales de todo el tema. Por
  defecto alinea al inicio del 808; si el bajo no es claro, a la percusión.
- **Ableton** (`ableton_remote_script/`): un MIDI Remote Script que recibe órdenes por UDP local y usa la
  API de Live para tempo, escala, clips, devices y envíos.
- **App** (`app/`): servidor local en Python con interfaz web, mostrada con pywebview.
- **Instaladores** (`installer/`): PyInstaller + Inno Setup en Windows, PyInstaller + `.dmg` en Mac.

## Desarrollo

```bash
pip install numpy scipy soundfile pywebview imageio-ffmpeg yt-dlp
python app/beatsync.py              # la app
python app/beatsync.py --selftest   # prueba rápida
python tests/test_analysis.py       # también: test_aligner, test_remote_script_mock, test_youtube_state
python tests/preview_ui.py 8765     # interfaz contra un Ableton simulado
```

### Versiones e instaladores

Cada etiqueta `vX.Y.Z` dispara [GitHub Actions](.github/workflows/instaladores.yml): arma los instaladores
de Windows, Mac Apple Silicon y Mac Intel, los prueba, y los publica en
[Releases](https://github.com/gonzalezjonathanjesus/beatsync/releases). Los links de descarga de arriba siempre apuntan
a la última versión.

1. Actualizá el número en `app/paths.py`, `ableton_remote_script/BeatSync/BeatSync.py`,
   `installer/BeatSync.iss`, `installer/version_info.txt` e `installer/crear_instalador.bat`.
2. Anotá los cambios en [CHANGELOG.md](CHANGELOG.md).
3. `git commit -am "BeatSync X.Y.Z" && git tag vX.Y.Z && git push --follow-tags`
   (o, desde GitHub: *Releases → Draft a new release*, etiqueta `vX.Y.Z` sobre `main`, *Publish*).
   Las notas de la versión salen solas de CHANGELOG.md.

Para armarlos a mano: `installer\crear_instalador.bat` (Windows) o
`bash installer/crear_instalador_mac.command` (Mac).

---

Hecho por [Johnny](https://github.com/gonzalezjonathanjesus) · The Surreal Records.
