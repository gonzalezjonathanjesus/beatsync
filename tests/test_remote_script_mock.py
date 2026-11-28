"""
Prueba de integración sin Ableton: simula el Live Object Model con una PLANTILLA como la tuya
(pistas con solo autotune, grupo con la cadena vocal, retornos Delay y Reverb), levanta el
Remote Script real, le manda 'apply' por UDP con el cliente real y verifica todo.
"""
import math, os, sys, threading, time, types

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "ableton_remote_script"))

KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


# ------------------------------ mock de Live ------------------------------ #
class Param:
    def __init__(self, name, lo=0.0, hi=1.0, value=0.0, quantized=False, items=None, fmt=None):
        self.name, self.min, self.max, self.value = name, lo, hi, value
        self.is_quantized, self._items, self.is_enabled = quantized, items or [], True
        self._fmt = fmt or (lambda v: f"{v:.2f}")

    @property
    def value_items(self):
        # Igual que Live real: leerlo en un parámetro continuo tira error
        if not self.is_quantized:
            raise RuntimeError("Only quantized parameters have value items")
        return self._items

    def str_for_value(self, v):
        if self._items:
            return self._items[int(round(v - self.min))]
        return self._fmt(v)

    def shown(self):
        return self.str_for_value(self.value)


def ms_fmt(v):
    ms = 2000 ** v
    return f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.2f} s"


def pct(v):
    return f"{v * 100:.0f} %"


def db_fmt(v):
    return "-inf dB" if v <= 0 else f"{20 * math.log10(v / 0.85):.1f} dB"


class Device:
    def __init__(self, name, class_name, params, chains=None):
        self.name, self.class_name, self.parameters = name, class_name, params
        self.can_have_chains = chains is not None
        self.chains = chains or []


def onoff(n, v=0):
    return Param(n, 0, 1, v, True, ["Off", "On"])


def make_delay():
    items = ["1", "2", "3", "4", "5", "6", "8", "16"]
    return Device("Delay", "Delay", [
        onoff("Device On", 1), onoff("L Sync"), onoff("R Sync"),
        Param("L Sync Enum", 0, 7, 0, True, items), Param("R Sync Enum", 0, 7, 0, True, items),
        Param("L Time", 0, 1, .5, fmt=ms_fmt), Param("R Time", 0, 1, .5, fmt=ms_fmt),
        onoff("Link", 1), onoff("Ping Pong"),
        Param("Feedback", 0, .95, .5, fmt=pct), Param("Dry/Wet", 0, 1, .5, fmt=pct),
        onoff("Filter On"),
        Param("Filter Freq", 0, 1, .5, fmt=lambda v: f"{50 * 360 ** v:.0f} Hz" if 50 * 360 ** v < 1000 else f"{50 * 360 ** v / 1000:.1f} kHz"),
        Param("Filter Width", .5, 9, 3, fmt=lambda v: f"{v:.1f}")])


def make_reverb():
    return Device("Reverb", "Reverb", [
        Param("PreDelay", 0, 1, .3, fmt=lambda v: f"{0.5 * 500 ** v:.1f} ms"),
        Param("Decay Time", 0, 1, .4, fmt=lambda v: f"{200 * 300 ** v:.0f} ms" if 200 * 300 ** v < 1000 else f"{200 * 300 ** v / 1000:.2f} s"),
        Param("Dry/Wet", 0, 1, .5, fmt=pct)])


def make_autotune_pro():
    keys = ["C", "C#/Db", "D", "D#/Eb", "E", "F", "F#/Gb", "G", "G#/Ab", "A", "A#/Bb", "B"]
    scales = ["Chromatic", "Major", "Minor", "Harmonic Minor"]
    return Device("Auto-Tune Pro", "PluginDevice", [  # VST3 normalizado, sin value_items
        Param("Bypass"), Param("Key", fmt=lambda v: keys[min(11, int(v * 12))]),
        Param("Scale", fmt=lambda v: scales[min(3, int(v * 4))]),
        Param("Retune Speed", 0, 1, .2, fmt=lambda v: f"{v * 400:.0f}"),
        Param("Humanize", 0, 1, .5, fmt=lambda v: f"{v * 100:.0f}")])


def make_waves_tune():
    return Device("Waves Tune Real-Time Mono", "PluginDevice", [
        onoff("Device On", 1), Param("Speed", 0, 1, .5, fmt=lambda v: f"{v * 100:.0f} ms"),
        Param("Note Transition", 0, 1, .5), onoff("Link On/Off"), Param("Correction", 0, 1, .5),
        onoff("Correction On/Off", 0), Param("Reference Frequencey", 0, 1, .5), Param("Tolerance Time"),
        Param("Tolerance Cents"), Param("Vibrato Depth"), onoff("Vibrato On/Off"),
        Param("Scale Type", 0, 1, 0, fmt=lambda v: ["Chromatic", "Major", "Minor"][min(2, int(v * 3))]),
        Param("Scale Root", 0, 1, 0, fmt=lambda v: KEYS[min(11, int(v * 12))])])


class Mixer:
    def __init__(self, n):
        self.sends = [Param(f"Send {i}", 0, 1, 0, fmt=db_fmt) for i in range(n)]


class ClipSlot:
    def __init__(self):
        self.has_clip, self.clip = False, None

    def create_audio_clip(self, path):
        self.has_clip, self.clip = True, types.SimpleNamespace(path=path, warping=True, name="")


class Track:
    def __init__(self, name, devices=(), n_returns=0, armable=True):
        self.name, self.devices = name, list(devices)
        self.clip_slots = [ClipSlot() for _ in range(8)]
        self.mixer_device = Mixer(n_returns)
        self.arrangement_clips = []
        self.can_be_armed, self.arm = armable, False

    def create_audio_clip(self, path, position):
        c = types.SimpleNamespace(path=path, start_time=position, warping=True, name="", start_marker=0.0, loop_start=0.0)
        self.arrangement_clips.append(c)
        return c

    def delete_clip(self, c):
        self.arrangement_clips.remove(c)


class BrowserItem:
    def __init__(self, name, children=(), folder=False, factory=None):
        self.name, self.children, self.is_loadable, self.is_folder = name, list(children), not folder, folder
        self.factory, self.uri = factory, ""


class Song:
    def __init__(self, template=True):
        self.tempo, self.signature_numerator, self.current_song_time = 120.0, 4, 0.0
        self.root_note, self.scale_name, self.scale_mode = 0, "Major", False
        self.view = types.SimpleNamespace(selected_track=None, select_device=lambda d: None)
        self.tracks, self.return_tracks = [], []
        if template:
            self.return_tracks = [Track("A-Delay", [make_delay()], armable=False),
                                  Track("B-Reverb", [make_reverb()], armable=False),
                                  Track("C-Throw", [make_delay()], armable=False)]
            rack = Device("Audio Effect Rack", "AudioEffectGroupDevice", [],
                          chains=[types.SimpleNamespace(devices=[make_waves_tune()])])
            self.tracks = [Track("Beat", n_returns=3), Track("Lead", [make_autotune_pro()], 3),
                           Track("Dobles", [rack], 3), Track("Adlibs", [make_autotune_pro()], 3),
                           Track("Cadena Vocal", [], 3, armable=False)]
            self.tracks[1].mixer_device.sends[0].value = 0.3   # el Lead ya tenía send: no tocar
            self.tracks[0].arrangement_clips.append(types.SimpleNamespace(path="viejo.wav", start_time=0))

    def create_audio_track(self, i):
        self.tracks.append(Track("Audio", n_returns=len(self.return_tracks)))

    def create_return_track(self):
        self.return_tracks.append(Track("Return", armable=False))
        for t in self.tracks:
            t.mixer_device = Mixer(len(self.return_tracks))

    def create_scene(self, i): pass
    def begin_undo_step(self): pass
    def end_undo_step(self): pass


SONG = None


class Browser:
    audio_effects = BrowserItem("Audio Effects", [BrowserItem("Delay", factory=make_delay),
                                                   BrowserItem("Reverb", factory=make_reverb)], folder=True)
    plugins = BrowserItem("Plug-ins", [BrowserItem("VST3", [
        BrowserItem("Antares", [BrowserItem("Auto-Tune Pro", factory=make_autotune_pro)], folder=True),
        BrowserItem("Waves", [BrowserItem("Waves Tune Real-Time Mono", factory=make_waves_tune)], folder=True)],
        folder=True)], folder=True)

    def load_item(self, item):
        SONG.view.selected_track.devices.append(item.factory())


class App:
    browser = Browser()
    def get_major_version(self): return 12
    def get_minor_version(self): return 1
    def get_bugfix_version(self): return 0


live = types.ModuleType("Live")
live.Application = types.SimpleNamespace(get_application=lambda: App())
sys.modules["Live"] = live
cs_mod = types.ModuleType("_Framework.ControlSurface")


class ControlSurface:
    def __init__(self, c): pass
    def song(self): return SONG
    def show_message(self, m): pass
    def log_message(self, m): pass
    def update_display(self): pass
    def disconnect(self): pass


cs_mod.ControlSurface = ControlSurface
sys.modules["_Framework"] = types.ModuleType("_Framework")
sys.modules["_Framework.ControlSurface"] = cs_mod

from BeatSync import create_instance                          # noqa: E402
from beatsync import build_payload, load_config, parse_key     # noqa: E402
from ableton_client import AbletonClient                       # noqa: E402
from fx_calc import reverb_settings                            # noqa: E402
from core import build_session_payload                          # noqa: E402


def run_cmd(song, cmd, profile="antares_pro", cfg_mut=None):
    global SONG
    SONG = song
    surface = create_instance(None)
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            surface.update_display(); time.sleep(0.01)
    th = threading.Thread(target=loop, daemon=True); th.start()
    try:
        cfg = load_config()
        cfg["options"]["create_missing"] = True
        if cfg_mut:
            cfg_mut(cfg)
        payload = build_session_payload(cfg, song.tempo, profile)
        c = AbletonClient(timeout=5)
        return c.check(payload) if cmd == "check" else c.setup(payload)
    finally:
        stop.set(); th.join(); surface.disconnect()


def run(song, profile, cfg_mut=None, downbeat=0.37, bpm=140.0, offset=None, clip_start=0.0):
    global SONG
    SONG = song
    surface = create_instance(None)
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            surface.update_display(); time.sleep(0.01)
    th = threading.Thread(target=loop, daemon=True); th.start()
    try:
        client = AbletonClient(timeout=5)
        assert client.ping()["ok"]
        cfg = load_config()
        cfg["options"]["sends_from"] = ["Cadena Vocal"]
        cfg["options"]["set_send_levels"] = "if_off"
        cfg["options"]["start_bar"] = 2
        if cfg_mut:
            cfg_mut(cfg)
        payload = build_payload("/beats/beat.wav", bpm, 9, "minor", cfg, downbeat, profile, "Mi Beat", offset, clip_start)
        return client.apply(payload)
    finally:
        stop.set(); th.join(); surface.disconnect()


RESULTS = []


def check(cond, msg):
    RESULTS.append(bool(cond))
    print(("  OK   " if cond else "  FAIL ") + msg)


def g(dev, name):
    return next(p for p in dev.parameters if p.name == name)


def show(reply):
    for s in reply["done"]: print("     ✓", s)
    for s in reply["warnings"]: print("     ⚠", s)


def main():
    assert parse_key("Am") == (9, "minor") and parse_key("La menor") == (9, "minor")
    assert parse_key("Fa# menor") == (6, "minor") and parse_key("Db major") == (1, "major")

    print("\n=== 1) Plantilla + Antares Auto-Tune Pro ===")
    song = Song(); reply = run(song, "antares_pro"); show(reply)
    T = {t.name: t for t in song.tracks}
    check(song.tempo == 140 and song.root_note == 9 and song.scale_name == "Minor", "tempo 140 y escala A minor")
    clips = T["Beat"].arrangement_clips
    check(len(clips) == 1 and clips[0].path == "/beats/beat.wav", "beat anterior reemplazado por el nuevo")
    exp = 4 - 0.37 * 140 / 60
    check(abs(clips[0].start_time - exp) < 1e-6 and clips[0].warping is False,
          f"clip en {clips[0].start_time:.4f} tiempos → su '1' (0.37 s) cae justo en el compás 2")
    check(clips[0].name == "Mi Beat", "clip con el título del beat")
    for n in ("Lead", "Adlibs"):
        at = T[n].devices[0]
        check(g(at, "Key").shown() == "A" and g(at, "Scale").shown() == "Minor" and g(at, "Retune Speed").shown() == "10",
              f"Auto-Tune Pro en '{n}': A / Minor / Retune 10")
    wt = T["Dobles"].devices[0].chains[0].devices[0]
    check(g(wt, "Scale Root").shown() == "C", "Waves Tune NO se toca cuando elegís solo Auto-Tune Pro")
    dl, rv = song.return_tracks[0].devices[0], song.return_tracks[1].devices[0]
    check(g(dl, "L Sync Enum").shown() == "4" and g(dl, "R Sync Enum").shown() == "3" and g(dl, "Dry/Wet").shown() == "100 %",
          "retorno Delay: 1/4 + 1/8D, 100% wet")
    er = reverb_settings(140, load_config()["reverb"])
    check(g(rv, "PreDelay").shown().startswith("26.") and g(rv, "Dry/Wet").shown() == "100 %"
          and abs(float(g(rv, "Decay Time").shown().split()[0]) * 1000 - er["decay_ms"]) < 10,
          f"retorno Reverb: pre {g(rv, 'PreDelay').shown()}, decay {g(rv, 'Decay Time').shown()}, 100% wet")
    th = song.return_tracks[2].devices[0]
    check(g(th, "L Sync Enum").shown() == "6" and g(th, "Link").shown() == "On" and g(th, "Feedback").shown() == "55 %"
          and g(th, "Dry/Wet").shown() == "100 %", "retorno Throw (no confundido con Delay): 1/4D, link, 55% feedback, 100% wet")
    check(g(dl, "Feedback").shown() == "30 %", "el Delay conserva su propio feedback")
    cv = T["Cadena Vocal"].mixer_device.sends
    check(cv[0].shown() == "-14.0 dB" and cv[1].shown() == "-12.0 dB", "sends del grupo 'Cadena Vocal': -14 / -12 dB")
    check(T["Lead"].mixer_device.sends[0].value == 0.3, "sends que ya tenían nivel: respetados")
    check(T["Lead"].arm and not T["Adlibs"].arm, "pista 'Lead' armada para grabar")
    check(abs(song.current_song_time - 0.0) < 1e-9, "playhead un compás antes del '1'")
    check(not reply["warnings"], "sin avisos")

    print("\n=== 2) Plantilla + Ambos (Waves Tune dentro de un rack) ===")
    song = Song(); reply = run(song, "both"); show(reply)
    wt = song.tracks[2].devices[0].chains[0].devices[0]
    check(g(wt, "Scale Root").shown() == "A" and g(wt, "Scale Type").shown() == "Minor"
          and g(wt, "Correction On/Off").shown() == "On", "Waves Tune (en rack) en 'Dobles': Root A / Type Minor / Correction On")
    check(g(song.tracks[1].devices[0], "Key").shown() == "A", "Auto-Tune Pro también configurado")

    print("\n=== 3) Solo Waves Tune, beat a 87.5 BPM con el '1' en 1.9 s (más de un compás) ===")
    song = Song(); reply = run(song, "waves_tune_rt", downbeat=1.9, bpm=87.5)
    bar = 4 * 60 / 87.5
    c = song.tracks[0].arrangement_clips[0]
    landing = c.start_time + (1.9 % bar) * 87.5 / 60
    check(abs(landing - 4.0) < 1e-6, f"el '1' cae en el compás 2 (clip en {c.start_time:.3f})")
    check(g(song.tracks[1].devices[0], "Key").shown() == "C", "Auto-Tune Pro sin tocar")
    check(song.tracks[2].arm, "arma 'Dobles' (la primera pista con Waves Tune)")

    print("\n=== 4) Set vacío + 'crear lo que falte' ===")
    song = Song(template=False)
    reply = run(song, "antares_pro", lambda c: c["options"].update(create_missing=True, sends_from=[]))
    show(reply)
    names = [t.name for t in song.tracks]; rets = [t.name for t in song.return_tracks]
    check("Beat" in names and "Vocal" in names, f"pistas creadas: {names}")
    check(rets == ["Delay", "Reverb", "Throw"] and all(t.devices for t in song.return_tracks),
          f"retornos creados con sus efectos: {rets}")
    voc = next(t for t in song.tracks if t.name == "Vocal")
    check(voc.devices and g(voc.devices[0], "Key").shown() == "A", "Auto-Tune Pro cargado y configurado en 'Vocal'")
    check(voc.mixer_device.sends[1].shown() == "-12.0 dB", "send de 'Vocal' a Reverb -12 dB")

    print("\n=== 5) Plantilla sin autotunes + modo plantilla (no crear) ===")
    song = Song(); song.tracks = [song.tracks[0], song.tracks[4]]
    reply = run(song, "antares_pro", lambda c: c["options"].update(create_missing=False))
    check(any("No encontré" in w for w in reply["warnings"]) and len(song.tracks) == 2,
          "avisa que no hay autotune y no crea nada")

    print("\n=== 6) Auto-Tune con Key y Scale en un solo parámetro + sends sin tocar ===")
    song = Song()
    combo = Param("Key and Scale", 0, 23, 0, True, [f"{k} {m}" for m in ("Major", "Minor") for k in
                  ["C", "C#/Db", "D", "D#/Eb", "E", "F", "F#/Gb", "G", "G#/Ab", "A", "A#/Bb", "B"]])
    song.tracks[1].devices = [Device("AutoTune 2026", "PluginDevice", [combo, Param("Retune Speed", 0, 1, .2, fmt=lambda v: f"{v * 400:.0f}")])]
    reply = run(song, "antares_pro", lambda c: c["options"].update(set_send_levels="never"))
    check(combo.shown() == "A Minor", f"Key and Scale = {combo.shown()}")
    check(song.tracks[4].mixer_device.sends[0].value == 0, "con 'no tocar', los sends quedan como estaban")

    print("\n=== 7) Beat en el compás 1 (sin pre-roll) ===")
    song = Song()
    run(song, "antares_pro", lambda c: c["options"].update(start_bar=1))
    clip = song.tracks[0].arrangement_clips[0]
    check(abs(clip.start_time - (0 - 0.37 * 140 / 60) % 4) < 1e-6 or clip.start_time >= 0, "clip ubicado")
    song = Song()
    reply = run(song, "antares_pro", lambda c: c["options"].update(start_bar=1), downbeat=0.0)
    clip = song.tracks[0].arrangement_clips[0]
    check(clip.start_time == 0 and song.current_song_time == 0, f"con el 1 al inicio del archivo, el clip queda en 1.1.1 (tiempo {clip.start_time})")

    print("\n=== 8) Set vacío: revisar y preparar la sesión ===")
    song = Song(template=False)
    chk = run_cmd(song, "check")
    check(chk["beat_track"] is None and not chk["autotunes"] and not chk["returns"]["delay"]["exists"],
          "la revisión detecta que falta todo (sin modificar nada)")
    check(chk["plugins"].get("Antares Auto-Tune Pro") and chk["plugins"].get("Waves Tune Real-Time"),
          "detecta qué autotunes están instalados")
    check(len(song.tracks) == 0 and len(song.return_tracks) == 0, "revisar no crea nada")
    reply = run_cmd(song, "setup"); show(reply)
    names = [t.name for t in song.tracks]; rets = [t.name for t in song.return_tracks]
    check(names == ["Beat", "Vocal"], f"pistas creadas: {names}")
    check(rets == ["Delay", "Reverb", "Throw"] and all(t.devices for t in song.return_tracks), f"envíos creados con su efecto: {rets}")
    voc = song.tracks[1]
    check(voc.devices and voc.devices[0].name == "Auto-Tune Pro", "Auto-Tune Pro cargado en 'Vocal'")
    check(voc.mixer_device.sends[0].shown() == "-14.0 dB" and voc.mixer_device.sends[1].shown() == "-12.0 dB",
          "sends de la voz conectados a Delay y Reverb")
    check(voc.arm, "voz armada")
    check(song.tempo == 120.0, "preparar la sesión no cambia el tempo")
    chk = run_cmd(song, "check")
    check(chk["beat_track"] == "Beat" and chk["autotunes"] and all(r["exists"] and r["native"] for r in chk["returns"].values()),
          "después de preparar, la revisión da todo OK")
    check(chk["returns"]["reverb"]["fed_by"] == ["Vocal"], "y sabe qué pistas mandan a cada envío")
    reply = run_cmd(song, "setup")
    check(len(song.tracks) == 2 and len(song.return_tracks) == 3, "preparar dos veces no duplica nada")

    print("\n=== 9) Plantilla propia con un plugin de terceros en el Throw ===")
    song = Song()
    song.return_tracks[2].devices = [Device("ValhallaDelay", "PluginDevice", [Param("Mix")])]
    reply = run_cmd(song, "setup")
    check([d.name for d in song.return_tracks[2].devices] == ["ValhallaDelay"], "no le agrega otro delay al Throw de la persona")
    check(len(song.tracks) == 5 and len(song.return_tracks) == 3, "no crea pistas ni envíos que ya existen")
    check(g(song.tracks[1].devices[0], "Key").shown() == "C", "preparar la sesión no toca la tonalidad del autotune")

    print("\n=== 10) Solo tiene Waves Tune instalado y elige Auto-Tune Pro ===")
    song = Song(template=False)
    old = Browser.plugins
    Browser.plugins = BrowserItem("Plug-ins", [BrowserItem("Waves", [BrowserItem("Waves Tune Real-Time Mono", factory=make_waves_tune)], folder=True)], folder=True)
    try:
        reply = run_cmd(song, "setup", "antares_pro")
    finally:
        Browser.plugins = old
    check(song.tracks[1].devices and "Waves Tune" in song.tracks[1].devices[0].name, "usa el autotune que sí está instalado")

    print("\n=== 11) Sin copias: el clip usa el archivo original y saltea el silencio ===")
    def bar1(c): c["options"]["start_bar"] = 1
    song = Song(); reply = run(song, "antares_pro", bar1, offset=0.0, clip_start=2.37); show(reply)
    c = {t.name: t for t in song.tracks}["Beat"].arrangement_clips[0]
    check(c.path == "/beats/beat.wav" and abs(c.start_marker - 2.37) < 1e-9 and abs(c.loop_start - 2.37) < 1e-9
          and c.start_time == 0 and not reply.get("clip_start_failed"),
          "archivo original, inicio del clip a 2,37 s y el 1 en el compás 1.1.1")
    def warp(c): bar1(c); c["options"]["warp_beat"] = True
    song = Song(); reply = run(song, "antares_pro", warp, offset=0.0, clip_start=2.37)
    check(reply.get("clip_start_failed") is True, "si no se puede mover el inicio, avisa para usar el plan B")
    ok = all(RESULTS)
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} verificaciones OK" + ("  —  TODO OK" if ok else "  —  HAY FALLAS"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
