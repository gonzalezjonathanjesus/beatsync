# -*- coding: utf-8 -*-
"""
BeatSync - Remote Script para Ableton Live 11 / 12.

Escucha mensajes JSON por UDP en 127.0.0.1:9876 (los manda la app BeatSync) y:
  * pone el tempo del proyecto al BPM del beat
  * pone la escala del proyecto (Live 12: Scale Mode)
  * importa el beat en una pista de audio (Live 12)
  * crea/usa la pista "Vocal" y le carga/configura Auto-Tune, Delay y Reverb

Todo se ejecuta en el hilo principal de Live (update_display, cada ~100 ms),
así que es seguro tocar el Live Object Model.

Compatible con el Python de Live 11 (3.7): no usar walrus ni genéricos tipo list[str].
"""
from __future__ import absolute_import

import fnmatch
import json
import math
import os
import re
import socket
import traceback

import Live
from _Framework.ControlSurface import ControlSurface

HOST = "127.0.0.1"
PORT = 9876
VERSION = "4.1.0"

NOTE_SHARPS = ["c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b"]
NOTE_FLATS = ["c", "db", "d", "eb", "e", "f", "gb", "g", "ab", "a", "bb", "b"]
NOTE_ES = ["do", "do#", "re", "re#", "mi", "fa", "fa#", "sol", "sol#", "la", "la#", "si"]

DEFAULT_CANDIDATES = {
    "delay": {
        "device": ["Delay"],
        "l_sync": ["L Sync"], "r_sync": ["R Sync"],
        "l_division": ["L Sync Enum", "L 16th", "L Division"],
        "r_division": ["R Sync Enum", "R 16th", "R Division"],
        "l_time": ["L Time"], "r_time": ["R Time"],
        "link": ["Link"], "ping_pong": ["Ping Pong"],
        "feedback": ["Feedback"], "dry_wet": ["Dry/Wet"],
        "filter_on": ["Filter On"], "filter_freq": ["Filter Freq"], "filter_width": ["Filter Width"],
    },
    "reverb": {
        "device": ["Reverb"],
        "predelay": ["Predelay", "PreDelay", "Pre Delay"],
        "decay": ["Decay Time", "Decay"],
        "dry_wet": ["Dry/Wet"],
        "size": ["Room Size", "Size"],
    },
}


DEFAULT_CANDIDATES["throw"] = DEFAULT_CANDIDATES["delay"]
RETURN_KINDS = ("delay", "reverb", "throw")


# --------------------------------------------------------------------------- #
# Utilidades de parámetros
# --------------------------------------------------------------------------- #
def _norm(s):
    return re.sub(r"[^a-z0-9#]", "", (s or "").lower().replace(u"♯", "#"))


def _tokens(s):
    t = (s or "").lower().replace(u"♯", "#").replace(u"♭", "b").strip()
    parts = [p for p in re.split(r"[\s/|,()\-]+", t) if p]
    return set(parts + [t.replace(" ", "")])


_NUM_RE = re.compile(r"(-?inf)|(-?\d+(?:[.,]\d+)?)")


def _parse_display(text):
    """'350 ms' -> 350 ; '1.20 s' -> 1200 ; '1.2 kHz' -> 1200 ; '20 %' -> 20 ; '-12 dB' -> -12"""
    if text is None:
        return None
    s = str(text).strip().lower()
    m = _NUM_RE.search(s)
    if not m:
        return None
    if m.group(1):
        return -1e9
    v = float(m.group(2).replace(",", "."))
    rest = s[m.end():].strip()
    if rest.startswith("ms"):
        return v
    if rest.startswith("khz") or rest.startswith("k"):
        return v * 1000.0
    if rest.startswith("hz"):
        return v
    if rest.startswith("s") or rest.startswith("sec"):
        return v * 1000.0
    return v


def safe_items(p):
    """Opciones de un parámetro tipo lista. En Live, leer value_items de un parámetro continuo
    (como los de Waves Tune o Auto-Tune en VST3) tira 'Only quantized parameters have value items'."""
    try:
        if not p.is_quantized:
            return []
        return list(p.value_items or [])
    except Exception:
        return []


def find_param(device, candidates):
    params = list(device.parameters)
    for c in candidates:
        for p in params:
            if _norm(p.name) == _norm(c):
                return p
    for c in candidates:
        nc = _norm(c)
        if len(nc) < 3:
            continue
        for p in params:
            if nc in _norm(p.name):
                return p
    return None


def set_numeric(p, target):
    """Pone el parámetro para que su valor *mostrado* sea `target` (ms, Hz, %, dB...).
    Busca por bisección usando str_for_value, así funciona aunque la escala interna
    del parámetro sea logarítmica o normalizada 0..1."""
    lo, hi = float(p.min), float(p.max)
    try:
        d_lo = _parse_display(p.str_for_value(lo))
        d_hi = _parse_display(p.str_for_value(hi))
    except Exception:
        d_lo = d_hi = None

    if d_lo is None or d_hi is None or d_lo == d_hi:
        # Sin display utilizable: si el valor está en rango lo ponemos directo
        p.value = max(lo, min(hi, float(target)))
        return p.value

    increasing = d_hi > d_lo
    if p.is_quantized:
        best, best_err = lo, float("inf")
        for v in range(int(math.ceil(lo)), int(math.floor(hi)) + 1):
            d = _parse_display(p.str_for_value(v))
            if d is not None and abs(d - target) < best_err:
                best, best_err = v, abs(d - target)
        p.value = best
        return best

    a, b = lo, hi
    for _ in range(48):
        mid = (a + b) / 2.0
        d = _parse_display(p.str_for_value(mid))
        if d is None:
            break
        if (d < target) == increasing:
            a = mid
        else:
            b = mid
    # La bisección termina justo en el borde donde cambia el redondeo del display:
    # elegimos el candidato cuyo valor mostrado esté más cerca del objetivo.
    best, best_err = b, None
    span = (hi - lo) * 1e-4
    for cand in (b, b + span, (a + b) / 2.0, a, a - span):
        cand = max(lo, min(hi, cand))
        d = _parse_display(p.str_for_value(cand))
        if d is None:
            continue
        err = abs(d - target)
        if best_err is None or err < best_err - 1e-12:
            best, best_err = cand, err
    p.value = best
    return p.value


def set_choice(p, choices):
    """Elige la opción de un parámetro tipo lista (ej. Key = 'C#', Scale = 'Minor')."""
    wanted = [c.lower() for c in choices]
    items = safe_items(p)
    if items:
        for exact in (True, False):
            for i, item in enumerate(items):
                if (exact and item.lower().strip() in wanted) or \
                        (not exact and _tokens(item) & set(wanted)):
                    p.value = float(p.min) + i
                    return item

    lo, hi = float(p.min), float(p.max)
    if p.is_quantized or (hi - lo) >= 2 and float(hi).is_integer():
        values = [float(v) for v in range(int(lo), int(hi) + 1)]
    else:
        values = [lo + (hi - lo) * i / 400.0 for i in range(401)]
    shown = []
    for v in values:
        try:
            shown.append((v, p.str_for_value(v)))
        except Exception:
            pass
    for exact in (True, False):
        for v, s in shown:
            if (exact and s.lower().strip() in wanted) or (not exact and _tokens(s) & set(wanted)):
                p.value = v
                return s
    return None


def set_bool(p, on):
    p.value = float(p.max) if on else float(p.min)


def describe_param(p):
    d = {"name": p.name, "value": p.value, "min": p.min, "max": p.max,
         "quantized": bool(p.is_quantized)}
    try:
        d["display"] = p.str_for_value(p.value)
    except Exception:
        pass
    items = safe_items(p)
    if items:
        d["items"] = items
    return d


# --------------------------------------------------------------------------- #
# Control Surface
# --------------------------------------------------------------------------- #
class BeatSync(ControlSurface):

    def __init__(self, c_instance):
        ControlSurface.__init__(self, c_instance)
        self._jobs = []
        self._sock = None
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._sock.bind((HOST, PORT))
            self._sock.setblocking(False)
            if hasattr(socket, "SIO_UDP_CONNRESET"):   # Windows: ignorar ICMP "port unreachable"
                try:
                    self._sock.ioctl(socket.SIO_UDP_CONNRESET, False)
                except Exception:
                    pass
            self.show_message("BeatSync %s listo - esperando beats en el puerto %d" % (VERSION, PORT))
            self.log_message("BeatSync: escuchando en %s:%d" % (HOST, PORT))
        except Exception as e:
            self.show_message("BeatSync: no pude abrir el puerto %d (%s)" % (PORT, e))
            self.log_message("BeatSync error socket: " + traceback.format_exc())

    def disconnect(self):
        try:
            if self._sock:
                self._sock.close()
        except Exception:
            pass
        ControlSurface.disconnect(self)

    # ---- bucle (≈10 veces por segundo, hilo principal de Live) ----
    def update_display(self):
        ControlSurface.update_display(self)
        self._poll()
        self._run_jobs()

    def _poll(self):
        if not self._sock:
            return
        for _ in range(10):
            try:
                data, addr = self._sock.recvfrom(65535)
            except (BlockingIOError, socket.error):
                return
            try:
                msg = json.loads(data.decode("utf-8"))
                self._handle(msg, addr)
            except Exception as e:
                self.log_message("BeatSync error: " + traceback.format_exc())
                self._reply(addr, {"ok": False, "error": str(e)})

    def _schedule(self, ticks, fn):
        self._jobs.append([ticks, fn])

    def _run_jobs(self):
        due = [j for j in self._jobs if j[0] <= 0]
        self._jobs = [j for j in self._jobs if j[0] > 0]
        for j in self._jobs:
            j[0] -= 1
        for _, fn in due:
            try:
                fn()
            except Exception:
                self.log_message("BeatSync job error: " + traceback.format_exc())

    def _reply(self, addr, payload, out_file=None):
        if out_file:
            try:
                with open(out_file, "w") as f:
                    json.dump(payload, f, indent=2, ensure_ascii=False)
                payload = {"ok": payload.get("ok", True), "out_file": out_file}
            except Exception as e:
                payload = {"ok": False, "error": "No pude escribir %s: %s" % (out_file, e)}
        try:
            data = json.dumps(payload).encode("utf-8")
            if len(data) > 60000:
                data = json.dumps({"ok": False, "error": "respuesta muy grande; usá out_file"}).encode("utf-8")
            self._sock.sendto(data, addr)
        except Exception:
            self.log_message("BeatSync reply error: " + traceback.format_exc())

    # ---- comandos ----
    def _handle(self, msg, addr):
        cmd = msg.get("cmd")
        if cmd == "ping":
            app = Live.Application.get_application()
            self._reply(addr, {"ok": True, "version": VERSION, "tempo": self.song().tempo,
                               "path": os.path.dirname(os.path.abspath(__file__)),
                               "live": "%s.%s.%s" % (app.get_major_version(), app.get_minor_version(),
                                                     app.get_bugfix_version())})
        elif cmd == "dump":
            self._reply(addr, self._dump(msg), msg.get("out_file"))
        elif cmd == "apply":
            _Apply(self, msg, addr).start()
        elif cmd == "setup":
            msg = dict(msg, setup_only=True)
            msg.setdefault("options", {})["create_missing"] = True
            _Apply(self, msg, addr).start()
        elif cmd == "check":
            self._reply(addr, self._check(msg), msg.get("out_file"))
        else:
            self._reply(addr, {"ok": False, "error": "comando desconocido: %s" % cmd})

    def available_plugins(self):
        """Nombres de los plugins instalados que ve Live (se lee una sola vez: recorrer el browser es lento)."""
        if getattr(self, "_plugin_cache", None) is None:
            found = []
            try:
                _walk_browser(Live.Application.get_application().browser.plugins, 0, found)
            except Exception:
                pass
            self._plugin_cache = [i.name for i in found]
        return self._plugin_cache

    def _check(self, msg):
        """Inventario de la sesión, sin modificar nada."""
        ap = _Apply(self, msg, None)
        song = self.song()
        opts = msg.get("options", {})
        profiles = msg.get("autotune", {}).get("profiles", [])
        out = {"ok": True, "version": VERSION}
        beat = self.find_track(opts.get("beat_track", "Beat"))
        out["beat_track"] = beat.name if beat is not None else None

        ats = []
        for t in song.tracks:
            for d in iter_devices(t.devices):
                for prof in profiles:
                    if plugin_matches(d, prof.get("plugin_search", [])):
                        ats.append({"track": t.name, "device": d.name, "profile": prof.get("label")})
                        break
        out["autotunes"] = ats

        installed = self.available_plugins()
        out["plugins"] = {}
        for prof in profiles:
            out["plugins"][prof.get("label")] = any(
                w.lower() in n.lower() for n in installed for w in prof.get("plugin_search", []))

        rets = {}
        all_returns = list(song.return_tracks)
        for kind in RETURN_KINDS:
            if kind not in msg:
                continue
            t = ap._find_return(kind)
            if t is None:
                rets[kind] = {"exists": False}
                continue
            native = ap._native_on(t, kind)
            devs = [d.name for d in iter_devices(t.devices)]
            idx = all_returns.index(t) if t in all_returns else -1
            fed = []
            for src in song.tracks:
                sends = list(src.mixer_device.sends)
                if 0 <= idx < len(sends) and sends[idx].value > sends[idx].min + 1e-6:
                    fed.append(src.name)
            rets[kind] = {"exists": True, "name": t.name, "native": native is not None,
                          "devices": devs, "fed_by": fed}
        out["returns"] = rets
        return out

    def _dump(self, msg):
        song = self.song()
        wanted = (msg.get("track") or "").lower()
        tracks = [(t, False) for t in song.tracks] + [(t, True) for t in song.return_tracks]
        out = []
        for t, is_ret in tracks:
            if wanted and t.name.lower() != wanted:
                continue
            out.append({"track": t.name, "is_return": is_ret, "devices": [
                {"name": d.name, "class_name": d.class_name,
                 "parameters": [describe_param(p) for p in d.parameters]}
                for d in iter_devices(t.devices)]})
        return {"ok": True, "tracks": out}

    # ---- helpers usados por _Apply ----
    def find_track(self, name, returns=False):
        pool = self.song().return_tracks if returns else self.song().tracks
        for t in pool:
            if t.name.strip().lower() == name.strip().lower():
                return t
        return None

    def create_audio_track(self, name):
        song = self.song()
        song.create_audio_track(-1)
        t = song.tracks[len(song.tracks) - 1]
        t.name = name
        return t

    def create_return_track(self, name):
        song = self.song()
        song.create_return_track()
        t = song.return_tracks[len(song.return_tracks) - 1]
        t.name = name
        return t


# --------------------------------------------------------------------------- #
# Proceso de "apply" en varios ticks (cargar devices desde el browser es asíncrono)
# --------------------------------------------------------------------------- #
def iter_devices(devices):
    """Recorre devices, entrando en racks (Audio Effect Rack / Instrument Rack)."""
    for d in devices:
        yield d
        if getattr(d, "can_have_chains", False):
            for ch in d.chains:
                for sub in iter_devices(ch.devices):
                    yield sub


def _walk_browser(item, depth, out):
    if depth > 5:
        return
    for child in item.children:
        if child.is_loadable and not child.is_folder:
            out.append(child)
        if child.children:
            _walk_browser(child, depth + 1, out)


def dev_label(device):
    try:
        return "%s [%s]" % (device.name, device.canonical_parent.name)
    except Exception:
        return device.name


def plugin_matches(device, names):
    if device.class_name not in ("PluginDevice", "AuPluginDevice"):
        return False
    n = device.name.lower()
    return any(s.lower() in n for s in names)


def native_matches(device, kind):
    names = DEFAULT_CANDIDATES[kind]["device"]
    return device.class_name in names or device.name in names


class _Apply(object):

    def __init__(self, cs, msg, addr):
        self.cs = cs
        self.song = cs.song()
        self.msg = msg
        self.addr = addr
        self.ok = []
        self.warn = []
        self.opts = msg.get("options", {})
        self.autotunes = []        # (track, device, profile)
        self.returns = {}          # kind -> return track
        self.pending_loads = []    # (kind, track, profiles|None)
        self.vocal = None
        self.setup_only = bool(msg.get("setup_only"))
        self.created_returns = []  # retornos creados ahora: a estos sí se les conectan los sends

    def log_ok(self, s):
        self.ok.append(s)

    def log_warn(self, s):
        self.warn.append(s)
        self.cs.log_message("BeatSync aviso: " + s)

    # Paso 1 -----------------------------------------------------------------
    def start(self):
        try:
            self.song.begin_undo_step()
        except Exception:
            pass
        try:
            if self.setup_only:
                name = self.opts.get("beat_track", "Beat")
                if self.cs.find_track(name) is None:
                    self._get_or_create_track(name)
                else:
                    self.log_ok("La pista '%s' ya existe" % name)
            else:
                self._step_project()
                self._step_beat()
            self._step_find()
        except Exception:
            try:
                self.song.end_undo_step()
            except Exception:
                pass
            raise
        self._load_next()

    def _step_project(self):
        m = self.msg
        self.song.tempo = max(20.0, min(999.0, float(m["bpm"])))
        self.log_ok("Tempo del proyecto: %.2f BPM" % self.song.tempo)
        if self.opts.get("set_song_scale", True) and "root" in m:
            try:
                self.song.root_note = int(m["root"])
                self.song.scale_name = "Major" if m.get("mode") == "major" else "Minor"
                if self.opts.get("enable_scale_mode", True):
                    self.song.scale_mode = True
                self.log_ok("Escala del proyecto: %s %s" % (NOTE_SHARPS[int(m["root"])].upper(),
                                                            self.song.scale_name))
            except AttributeError:
                self.log_warn("Esta versión de Live no tiene Scale Mode (requiere Live 12).")

    def _step_find(self):
        m = self.msg
        create = self.opts.get("create_missing", False)

        # --- autotunes existentes en cualquier pista (también dentro de grupos y racks) ---
        at = m.get("autotune", {})
        if at.get("enabled", True):
            profiles = at.get("profiles", [])
            patterns = [p.lower() for p in self.opts.get("autotune_tracks", []) if p]
            for t in self.song.tracks:
                if patterns and not any(fnmatch.fnmatch(t.name.lower(), p) for p in patterns):
                    continue
                for d in iter_devices(t.devices):
                    for prof in profiles:
                        if plugin_matches(d, prof.get("plugin_search", [])):
                            self.autotunes.append((t, d, prof))
                            break
            if self.autotunes:
                names = []
                for t, _, _ in self.autotunes:
                    if t.name not in names:
                        names.append(t.name)
                self.log_ok("Encontré %d autotune(s) en: %s" % (len(self.autotunes), ", ".join(names)))
            elif create and profiles:
                vocal = self._get_or_create_track(self.opts.get("vocal_track", "Vocal"))
                self.pending_loads.append(("autotune", vocal, profiles))
            else:
                self.log_warn("No encontré %s en ninguna pista. Revisá el autotune elegido en la app "
                              "o los nombres en config.json." % " / ".join(p.get("label", "?") for p in profiles))

        # --- retornos de Delay y Reverb ---
        for kind in RETURN_KINDS:
            if kind not in m or not m.get(kind, {}).get("enabled", True):
                continue
            t = self._find_return(kind)
            if t is None and create:
                rname = self.opts.get("return_names", {}).get(kind, kind.capitalize())
                try:
                    self.song.create_return_track()
                    t = self.song.return_tracks[len(self.song.return_tracks) - 1]
                    t.name = rname
                    self.created_returns.append(kind)
                    self.log_ok("Creé el retorno '%s'" % rname)
                except Exception as e:
                    self.log_warn("No pude crear el retorno '%s': %s" % (rname, e))
            if t is None:
                self.log_warn("No encontré un retorno con %s (nombralo con '%s' o activá 'crear lo que falte')."
                              % (kind.capitalize(), "/".join(self.opts.get("returns", {}).get(kind, [kind]))))
                continue
            self.returns[kind] = t
            if self._native_on(t, kind) is None:
                native = DEFAULT_CANDIDATES[kind]["device"][0]
                found = [d.name for d in iter_devices(t.devices)]
                if create and not found:
                    # retorno vacío (o recién creado): se le carga el efecto de Ableton
                    self.pending_loads.append((kind, t, None))
                else:
                    # si ya tiene un plugin propio (Valhalla, H-Delay...) se respeta: no se duplica
                    if found:
                        self.log_warn("El retorno '%s' tiene %s, no el %s de Ableton, así que no lo toqué. "
                                      "Si tiene modo Sync, dejalo en Sync en la plantilla y sigue el tempo solo; "
                                      "o reemplazalo por el %s de Ableton para que BeatSync lo ajuste."
                                      % (t.name, ", ".join(found), native, native))
                    else:
                        self.log_warn("El retorno '%s' está vacío: cargale el %s de Ableton." % (t.name, native))

    def _find_return(self, kind):
        names = self.opts.get("returns", {})
        wanted = [_norm(n) for n in names.get(kind, [kind])]
        others = [_norm(n) for k, v in names.items() if k != kind for n in v]
        rets = list(self.song.return_tracks)
        # 1) por nombre ("Throw" no se confunde con "Delay" aunque los dos tengan un Delay adentro)
        for t in rets:
            if any(w and w in _norm(t.name) for w in wanted):
                return t
        if kind == "throw":
            return None
        # 2) por contenido, salteando retornos que se llaman como otro tipo
        for t in rets:
            if any(o and o in _norm(t.name) for o in others):
                continue
            if self._native_on(t, kind) is not None:
                return t
        return None

    def _native_on(self, track, kind):
        for d in iter_devices(track.devices):
            if native_matches(d, kind):
                return d
        return None

    def _get_or_create_track(self, name):
        t = self.cs.find_track(name)
        if t is None:
            t = self.cs.create_audio_track(name)
            self.log_ok("Creé la pista '%s'" % name)
        return t

    # Paso 2: cargar devices que falten (solo si create_missing) ----------------
    def _load_next(self):
        if not self.pending_loads:
            self.cs._schedule(2, self._configure)
            return
        kind, track, profs = self.pending_loads.pop(0)
        prof = None
        try:
            item = None
            if kind == "autotune":
                for prof in profs:
                    item = self._browser_item(kind, prof)
                    if item is not None:
                        break
            else:
                item = self._browser_item(kind, None)
            if item is None:
                if kind == "autotune":
                    self.log_warn("Creé la pista '%s' pero no encontré instalado ningún autotune compatible (%s). "
                                  "Cargá el tuyo en esa pista." % (track.name, ", ".join(p.get("label", "?") for p in profs)))
                else:
                    self.log_warn("No encontré '%s' en Audio Effects." % kind)
            else:
                self.song.view.selected_track = track
                devs = list(track.devices)
                if devs:
                    self.song.view.select_device(devs[-1])
                Live.Application.get_application().browser.load_item(item)
                self.log_ok("Cargué %s en '%s'" % (item.name, track.name))
                if kind == "autotune":
                    self._after_autotune_load = (track, prof)
        except Exception as e:
            self.log_warn("Error cargando %s: %s" % (kind, e))
        self.cs._schedule(3, self._load_next)

    def _browser_item(self, kind, prof):
        browser = Live.Application.get_application().browser
        if kind == "autotune":
            found = []
            self._walk(browser.plugins, 0, found)
            for wanted in prof.get("plugin_search", []):
                cands = [i for i in found if wanted.lower() in i.name.lower()]
                if cands:
                    cands.sort(key=lambda i: (0 if "vst3" in (i.name + getattr(i, "uri", "")).lower() else 1,
                                              len(i.name)))
                    return cands[0]
            return None
        target = DEFAULT_CANDIDATES[kind]["device"][0]
        for item in browser.audio_effects.children:
            if item.name == target and item.is_loadable:
                return item
        return None

    def _walk(self, item, depth, out):
        if depth > 5:
            return
        for child in item.children:
            if child.is_loadable and not child.is_folder:
                out.append(child)
            if child.children:
                self._walk(child, depth + 1, out)

    # Paso 3: configurar y responder --------------------------------------------
    def _configure(self):
        m = self.msg
        loaded = getattr(self, "_after_autotune_load", None)
        if loaded is not None:
            track, prof = loaded
            for d in iter_devices(track.devices):
                if plugin_matches(d, prof.get("plugin_search", [])):
                    self.autotunes.append((track, d, prof))

        for track, dev, prof in ([] if self.setup_only else self.autotunes):
            try:
                self._cfg_autotune(track, dev, prof, m.get("autotune", {}))
            except Exception as e:
                self.log_warn("Error configurando %s en '%s': %s" % (dev.name, track.name, e))
                self.cs.log_message(traceback.format_exc())

        for kind, fn in (("delay", self._cfg_delay), ("reverb", self._cfg_reverb), ("throw", self._cfg_delay)):
            t = self.returns.get(kind)
            if t is None:
                continue
            dev = self._native_on(t, kind)
            if dev is None:
                continue
            try:
                fn(dev, m.get(kind, {}))
            except Exception as e:
                self.log_warn("Error configurando %s: %s" % (kind, e))
                self.cs.log_message(traceback.format_exc())

        self._set_sends()
        self._arm()

        try:
            self.song.end_undo_step()
        except Exception:
            pass
        self.cs.show_message("BeatSync: %.1f BPM | %s | %d ajustes, %d avisos"
                             % (self.song.tempo, m.get("key_name", ""), len(self.ok), len(self.warn)))
        reply = {"ok": True, "done": self.ok, "warnings": self.warn}
        reply.update(getattr(self, "flags", {}))
        self.cs._reply(self.addr, reply, m.get("out_file"))

    # ---- beat -----------------------------------------------------------------
    def _step_beat(self):
        path = self.msg.get("audio_path")
        if not (self.opts.get("import_beat", True) and path):
            return
        name = self.opts.get("beat_track", "Beat")
        track = self._get_or_create_track(name)
        dest = self.opts.get("beat_destination", "arrangement")
        try:
            if dest == "arrangement":
                clip = self._beat_to_arrangement(track, path)
            else:
                slot = None
                for s_ in track.clip_slots:
                    if not s_.has_clip:
                        slot = s_
                        break
                if slot is None:
                    self.song.create_scene(-1)
                    slot = track.clip_slots[len(track.clip_slots) - 1]
                slot.create_audio_clip(path)
                clip = slot.clip
                self.log_ok("Beat en la Session, pista '%s'" % name)
            if clip is not None and not self.opts.get("warp_beat", False):
                # Sin warp el audio suena exacto; como tempo = BPM del beat, la grilla coincide.
                try:
                    clip.warping = False
                except Exception:
                    pass
            if clip is not None:
                self._set_clip_start(clip)
            if clip is not None:
                try:
                    clip.name = self.msg.get("beat_title") or clip.name
                except Exception:
                    pass
        except AttributeError:
            self.log_warn("Importar audio por script requiere Live 12. Arrastrá el beat a la pista '%s'." % name)
        except Exception as e:
            self.log_warn("No pude importar el beat: %s" % e)

    def _set_clip_start(self, clip):
        """Recorte SIN copiar el archivo: se corre el inicio del clip (como arrastrar su borde a mano).
        En un clip sin warp los marcadores van en segundos desde la primera muestra del audio."""
        start_s = float(self.msg.get("clip_start_s") or 0.0)
        if start_s <= 0.0005:
            return
        try:
            if clip.warping:
                self.flags = getattr(self, "flags", {})
                self.flags["clip_start_failed"] = True
                return
        except Exception:
            pass
        if not hasattr(self, "flags"):
            self.flags = {}
        for attr in ("start_marker", "loop_start"):
            try:
                setattr(clip, attr, start_s)
            except Exception as e:
                self.cs.log_message("BeatSync: no pude poner %s=%.4f (%s)" % (attr, start_s, e))
        try:
            ok = abs(float(clip.start_marker) - start_s) < 0.002
        except Exception:
            ok = False
        if ok:
            self.log_ok("El clip arranca a %.2f s del audio (sin copiar el archivo; estirá el borde del clip "
                        "para recuperar lo que quedó oculto)" % start_s)
        else:
            self.flags["clip_start_failed"] = True

    def _beat_to_arrangement(self, track, path):
        if self.opts.get("replace_previous_beat", True):
            try:
                for c in list(track.arrangement_clips):
                    track.delete_clip(c)
            except Exception:
                pass
        bpm = self.song.tempo
        bpb = int(getattr(self.song, "signature_numerator", 4) or 4)
        start_bar = max(1, int(self.opts.get("start_bar", 2)))
        target = float((start_bar - 1) * bpb)              # en tiempos (negras)
        if self.opts.get("align_to_grid", True):
            offset_beats = float(self.msg.get("downbeat_offset_s", 0.0)) * bpm / 60.0
        else:
            offset_beats = 0.0
        pos = target - offset_beats
        while pos < 0:
            pos += bpb
        clip = track.create_audio_clip(path, pos)
        try:
            self.song.current_song_time = max(0.0, target - bpb)   # playhead un compás antes del "1"
        except Exception:
            pass
        if offset_beats:
            first_one = int(round((pos + offset_beats) / bpb)) + 1
            self.log_ok("Beat en grilla: su primer 1 cae justo en el compás %d" % first_one)
        else:
            self.log_ok("Beat en el Arrangement desde el compás %d" % (int(pos / bpb) + 1))
        return clip

    # ---- sends y rec -------------------------------------------------------------
    def _set_sends(self):
        mode = self.opts.get("set_send_levels", "if_off")
        if not self.returns or (mode == "never" and not self.created_returns):
            return
        rets = list(self.song.return_tracks)
        sources = []
        for name in self.opts.get("sends_from", []):
            t = self.cs.find_track(name)
            if t is not None:
                sources.append(t)
        if not sources:
            for t, _, _ in self.autotunes:
                if not any(t == o for o in sources):
                    sources.append(t)
        for src in sources:
            sends = list(src.mixer_device.sends)
            for kind, ret in self.returns.items():
                if mode == "never" and kind not in self.created_returns:
                    continue
                try:
                    i = rets.index(ret)
                except ValueError:
                    continue
                if i >= len(sends):
                    continue
                p = sends[i]
                if (mode != "always" or kind in self.created_returns) and p.value > p.min + 1e-6:
                    continue
                db = float(self.msg.get(kind, {}).get("send_db", -12.0))
                set_numeric(p, db)
                self.log_ok("Send de '%s' a '%s': %s" % (src.name, ret.name, p.str_for_value(p.value)))

    def _arm(self):
        target = self.opts.get("arm_track", "auto")
        if not target:
            return
        t = None
        if target == "auto":
            t = self.autotunes[0][0] if self.autotunes else None
        else:
            t = self.cs.find_track(target)
        if t is None:
            return
        try:
            if t.can_be_armed:
                if self.opts.get("exclusive_arm", True):
                    for o in self.song.tracks:
                        if not (o == t) and o.can_be_armed and o.arm:
                            o.arm = False
                t.arm = True
                self.song.view.selected_track = t
                self.log_ok("Pista '%s' armada para grabar" % t.name)
        except Exception as e:
            self.log_warn("No pude armar '%s': %s" % (t.name, e))

    # ---- configuración de cada efecto --------------------------------------------
    def _p(self, dev, cands, required=True):
        p = find_param(dev, cands)
        if p is None and required:
            self.log_warn("%s: no encontré el parámetro %s (usá 'Ver parámetros' en la app)"
                          % (dev.name, "/".join(cands)))
        if p is not None and not p.is_enabled:
            self.log_warn("%s: el parámetro '%s' está bloqueado (¿automatizado/mapeado?)" % (dev.name, p.name))
            return None
        return p

    def _cfg_autotune(self, track, dev, prof, common):
        params = prof.get("params", {})
        values = prof.get("values", {})
        root = int(self.msg["root"])
        mode = self.msg.get("mode", "minor")
        if prof.get("use_relative_major") and mode == "minor":
            root, mode = (root + 3) % 12, "major"
        where = "%s [%s]" % (dev.name, track.name)

        key_choices = [NOTE_SHARPS[root], NOTE_FLATS[root], NOTE_ES[root],
                       "%s/%s" % (NOTE_SHARPS[root], NOTE_FLATS[root])]
        scale_vals = prof.get("scale_values", {}).get(mode, ["Major"] if mode == "major" else ["Minor"])

        combo = find_param(dev, params.get("key_scale", [])) if params.get("key_scale") else None
        if combo is not None and combo.is_enabled:
            wanted = []
            for k in key_choices:
                for sv in scale_vals:
                    wanted += ["%s %s" % (k, sv), "%s%s" % (k, sv), "%s%s" % (k, sv[:3]), "%s %s" % (k, sv[:3])]
            r = set_choice(combo, wanted)
            if r:
                self.log_ok("%s: %s = %s" % (where, combo.name, r))
            else:
                self.log_warn("%s: no pude poner %s=%s %s" % (where, combo.name, NOTE_SHARPS[root].upper(), scale_vals[0]))
            self._at_values(dev, params, prof.get("values", {}), where)
            return

        p = self._p(dev, params.get("key", ["Key"]))
        if p is not None:
            r = set_choice(p, key_choices)
            if r:
                self.log_ok("%s: Key = %s" % (where, r))
            else:
                self.log_warn("%s: no pude poner Key=%s" % (where, NOTE_SHARPS[root].upper()))

        p = self._p(dev, params.get("scale", ["Scale"]))
        if p is not None:
            r = set_choice(p, scale_vals)
            if r:
                self.log_ok("%s: Scale = %s" % (where, r))
            else:
                self.log_warn("%s: no pude poner Scale=%s" % (where, scale_vals[0]))

        self._at_values(dev, params, values, where)

    def _at_values(self, dev, params, values, where):
        for key, val in values.items():
            if val is None:
                continue
            p = self._p(dev, params.get(key, [key.replace("_", " ").title()]), required=False)
            if p is None:
                continue
            if isinstance(val, (str, list)):
                r = set_choice(p, val if isinstance(val, list) else [val])
                if r:
                    self.log_ok("%s: %s = %s" % (where, p.name, r))
            else:
                set_numeric(p, float(val))
                self.log_ok("%s: %s = %s" % (where, p.name, p.str_for_value(p.value)))

    def _cfg_delay(self, dev, cfg):
        c = DEFAULT_CANDIDATES["delay"]
        sync = cfg.get("sync", True)
        same = cfg.get("division_l") == cfg.get("division_r")
        p_link = self._p(dev, c["link"], required=False)
        if p_link is not None:
            set_bool(p_link, same)
        for side in ("l", "r"):
            if side == "r" and same and p_link is not None:
                continue
            ps = self._p(dev, c[side + "_sync"], required=False)
            if ps is not None:
                set_bool(ps, sync)
            if sync:
                pd = self._p(dev, c[side + "_division"])
                if pd is not None:
                    n = cfg.get("sixteenths_" + side)
                    if set_choice(pd, [str(n)]) is None:
                        set_numeric(pd, float(n))
                    self.log_ok("%s %s: %s" % (dev_label(dev), side.upper(), cfg.get("division_" + side)))
            else:
                pt = self._p(dev, c[side + "_time"])
                if pt is not None:
                    set_numeric(pt, float(cfg["time_" + side + "_ms"]))
                    self.log_ok("%s %s: %s" % (dev_label(dev), side.upper(), pt.str_for_value(pt.value)))
        for key, val in (("feedback", cfg.get("feedback")), ("dry_wet", 100.0),
                         ("filter_freq", cfg.get("filter_freq")), ("filter_width", cfg.get("filter_width"))):
            if val is None:
                continue
            p = self._p(dev, c[key], required=key in ("feedback", "dry_wet"))
            if p is not None:
                set_numeric(p, float(val))
                self.log_ok("%s: %s = %s" % (dev_label(dev), p.name, p.str_for_value(p.value)))
        for key in ("ping_pong", "filter_on"):
            if cfg.get(key) is None:
                continue
            p = self._p(dev, c[key], required=False)
            if p is not None:
                set_bool(p, bool(cfg[key]))

    def _cfg_reverb(self, dev, cfg):
        c = DEFAULT_CANDIDATES["reverb"]
        for key, val in (("predelay", cfg.get("predelay_ms")), ("decay", cfg.get("decay_ms")),
                         ("dry_wet", 100.0), ("size", cfg.get("size"))):
            if val is None:
                continue
            p = self._p(dev, c[key], required=key != "size")
            if p is not None:
                set_numeric(p, float(val))
                self.log_ok("Reverb: %s = %s" % (p.name, p.str_for_value(p.value)))
