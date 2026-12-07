# Cambios

## 4.2.0-beta.10

- Windows: la ventana Glass es translúcida oscura, como en Mac (deja ver lo de atrás desenfocado, con más contraste).

## 4.2.0-beta.9

- Mac: la ventana ahora sí es translúcida (deja ver el escritorio desenfocado), con el vidrio del sistema. En la beta.8 el efecto no llegaba a aplicarse y la ventana quedaba oscura. Probado en macOS Tahoe 26.3.
- Mac: la ventana se puede arrastrar desde arriba (y el doble clic hace lo que tengas configurado en macOS).
- Mac: el menú de la escala se abre con letra de tamaño normal.
- Al crear lo que falta en la sesión, elegís si la pista de voz va con Auto-Tune Pro o con Waves Tune (si tenés los dos instalados).
- En Ajustes, al pie, dice qué vidrio usa la ventana en Mac (o por qué no pudo ponerlo).

## 4.2.0-beta.8

- Mac: vidrio nativo con las herramientas oficiales de Apple. En macOS 26 (Tahoe) usa Liquid Glass; en versiones anteriores, el desenfoque oscuro del sistema. Antes la ventana quedaba gris clara y con poco contraste.
- Mac: la barra de título se integra al vidrio, con los botones de la ventana flotando arriba a la izquierda.
- Mac: más contraste en Glass aunque atrás haya algo claro, y los atajos dicen ⌘ en vez de Ctrl.

## 4.2.0-beta.7

- Glass: la luz de fondo queda siempre en el ámbar de BeatSync (ya no cambia de color con la tonalidad del beat).

## 4.2.0-beta.6

- Apariencia "Sólida (más liviana)" en lugar de la Clásica: el mismo diseño Glass (botones, interruptores, menús, barras de desplazamiento, botón flotante), con fondo de color plano y sin transparencias ni desenfoques, que es lo que más le cuesta a la placa de video.
- Pasar de Sólida a Glass se ve bien al instante, sin reiniciar la app.

## 4.2.0-beta.5

- Más rápido: el análisis de un beat tarda unas 3 veces menos (usa todos los núcleos), con los mismos resultados.
- La ventana abre antes: lo pesado del análisis se carga en segundo plano.
- Los MP3/M4A se pasan a FLAC mientras mirás el análisis, así "Preparar Ableton" no espera.
- Menos trabajo con la app quieta: la interfaz ya no pide ni redibuja datos que no cambiaron.
- Botón "Preparar Ableton" flotante abajo, con estados (preparando, listo, error) y un fundido detrás.
- Selector de tonalidad en grilla (menores y mayores, con su número Camelot y la detectada marcada).
- No vuelve a bajar un beat de YouTube que ya tenés: usa el archivo que está.
- La ventana es un poco más oscura.

## 4.2.0-beta.4

- Clic derecho en los campos de texto: menú propio con Pegar y bajar, Pegar, Cortar, Copiar y Seleccionar todo.
- Selector de autotune en vidrio neutro (sin el amarillo).
- Barras de desplazamiento finas y redondeadas; en Ajustes no pasan la curva de las esquinas.
- Campos numéricos con flechas propias integradas al campo (mantener apretado repite).

## 4.2.0-beta.3

- El amarillo de BeatSync es el acento de todo: interruptores, menús, selecciones, bordes de foco y el "Sync" del logo. El verde queda solo para estados (Ableton conectado, pista encontrada).
- Menús desplegables propios en vidrio, con tilde amarilla en la opción elegida (Windows; en Mac, el menú del sistema).
- Ventana sin foco: gris oscuro en vez del gris claro de Windows.
- Ajustes más legibles: panel más opaco y la pantalla de atrás más oscura y desenfocada.
- Más aire en la zona del link ("Otro beat") y espaciado consistente en toda la interfaz.

## 4.2.0-beta.2

- La ventana es translúcida de verdad: se ve Ableton y el escritorio desenfocados detrás de BeatSync (Acrylic en Windows 11, vibrancy en Mac).
- Menos cajas: el vidrio queda solo en las áreas clave (tarjeta del beat, campo del link, selector de autotune y botón principal); el resto flota sobre el fondo.
- En Windows 10, o si el sistema no lo permite, se usa el fondo propio de la versión anterior.

## 4.2.0-beta.1

- Diseño nuevo "Glass" (en prueba): paneles de vidrio translúcido al estilo de macOS e iOS.
- La luz de fondo toma el color de la tonalidad del beat (cada número Camelot tiene el suyo) y la forma de onda del beat se ve desenfocada detrás del vidrio.
- BPM grande al estilo de los widgets de Apple, interruptores y listas como en Ajustes de iOS, selector de autotune con pastilla deslizante.
- Ajustes → Apariencia: Glass o Clásica (el diseño de siempre).
- Respeta "Reducir transparencia" del sistema.

## 4.1.0

- Instalador para Mac (`.dmg` para Apple Silicon e Intel) y desinstalación desde la app en Mac.
- Sin copias de los beats: el silencio inicial se saltea moviendo el inicio del clip en Ableton.
- Los links de YouTube se bajan en FLAC; los MP3/M4A se convierten una sola vez fuera de tu carpeta de beats.
- Ajustes → borrar las copias "(en grilla)" de versiones anteriores (van a la Papelera).
- Arreglo: en la versión instalada de Windows la descarga de YouTube se quedaba en "Conectando…".
- La compilación prueba el programa armado y verifica que el instalador no salga dañado.

## 4.0.1

- La grilla se alinea al inicio del 808 con precisión de milisegundos.
- Instalador de Windows con acceso directo, menú Inicio y desinstalador.
- Revisa la sesión de Ableton y crea lo que falta (pista Beat, voz con autotune, envíos).
