"""
BeatSync - Cálculo de tiempos de delay y reverb sincronizados al BPM.

Fórmulas estándar de mezcla:
  negra (1/4) en ms = 60000 / BPM
  corchea con puntillo (1/8D) = 1/8 * 1.5    tresillo (1/8T) = 1/8 * 2/3
  Reverb: pre-delay + decay  ≈ una figura musical (así la cola "respira" con el tempo)
"""
from __future__ import annotations

# Duración de cada figura expresada en negras
DIVISIONS = {
    "1/1": 4.0, "1/2D": 3.0, "1/2": 2.0, "1/2T": 4 / 3,
    "1/4D": 1.5, "1/4": 1.0, "1/4T": 2 / 3,
    "1/8D": 0.75, "1/8": 0.5, "1/8T": 1 / 3,
    "1/16D": 0.375, "1/16": 0.25, "1/16T": 1 / 6,
    "1/32": 0.125, "1/64": 0.0625, "1/128": 0.03125,
}

# El Delay de Ableton en modo Sync divide en semicorcheas: valores 1,2,3,4,5,6,8,16
DIVISION_TO_16THS = {"1/16": 1, "1/8": 2, "1/8D": 3, "1/4": 4, "1/4D": 6,
                     "1/2": 8, "1/2D": 12, "1/1": 16}
ABLETON_SYNC_STEPS = [1, 2, 3, 4, 5, 6, 8, 16]


def note_ms(bpm: float, division: str) -> float:
    return 60000.0 / bpm * DIVISIONS[division]


def delay_settings(bpm: float, cfg: dict) -> dict:
    """cfg: {"division_l": "1/4", "division_r": "1/8D", "feedback": 30, "dry_wet": 20, ...}"""
    left = cfg.get("division_l", "1/4")
    right = cfg.get("division_r", left)
    out = {
        "division_l": left, "division_r": right,
        "time_l_ms": round(note_ms(bpm, left), 2),
        "time_r_ms": round(note_ms(bpm, right), 2),
        "feedback": cfg.get("feedback", 30),
        "dry_wet": cfg.get("dry_wet", 20),
        "ping_pong": cfg.get("ping_pong", False),
        "filter_on": cfg.get("filter_on", True),
        "filter_freq": cfg.get("filter_freq", 1200),
        "filter_width": cfg.get("filter_width", 6),
    }
    # Si alguna división no existe en el modo Sync de Ableton (ej. tresillos),
    # se usa el modo Time en milisegundos exactos.
    out["sync"] = (left in DIVISION_TO_16THS and right in DIVISION_TO_16THS
                   and DIVISION_TO_16THS[left] in ABLETON_SYNC_STEPS
                   and DIVISION_TO_16THS[right] in ABLETON_SYNC_STEPS)
    out["sixteenths_l"] = DIVISION_TO_16THS.get(left)
    out["sixteenths_r"] = DIVISION_TO_16THS.get(right)
    return out


def reverb_settings(bpm: float, cfg: dict) -> dict:
    """
    cfg: {"predelay_division": "1/64", "decay_target_ms": 1500, "dry_wet": 18, ...}
    El decay se ajusta a la figura (1/4, 1/2, 1/2D, 1/1, 2 compases) cuya duración quede
    más cerca de decay_target_ms, restándole el pre-delay.
    """
    pre_div = cfg.get("predelay_division", "1/64")
    predelay = note_ms(bpm, pre_div)
    predelay = max(1.0, min(predelay, 250.0))           # rango del Reverb de Ableton

    if cfg.get("decay_division"):
        decay_div = cfg["decay_division"]
        total = note_ms(bpm, decay_div) if decay_div != "2/1" else note_ms(bpm, "1/1") * 2
    else:
        target = cfg.get("decay_target_ms", 1500)
        options = {d: note_ms(bpm, d) for d in ("1/4", "1/2", "1/2D", "1/1")}
        options["2/1"] = note_ms(bpm, "1/1") * 2
        decay_div, total = min(options.items(), key=lambda kv: abs(kv[1] - target))
    decay = max(200.0, min(total - predelay, 60000.0))
    return {
        "predelay_division": pre_div, "predelay_ms": round(predelay, 2),
        "decay_division": decay_div, "decay_ms": round(decay, 1),
        "dry_wet": cfg.get("dry_wet", 18),
        "size": cfg.get("size"), "hi_cut_hz": cfg.get("hi_cut_hz", 8000),
        "lo_cut_hz": cfg.get("lo_cut_hz", 250),
    }


def tempo_table(bpm: float) -> list[tuple[str, float]]:
    """Tabla de referencia para mostrar en la app."""
    return [(d, round(note_ms(bpm, d), 1)) for d in
            ("1/1", "1/2", "1/4", "1/4D", "1/4T", "1/8", "1/8D", "1/8T", "1/16", "1/32", "1/64")]
