"""Per-run motion of the SPECT heads or of the phantom (SH-3, SP-7).

GATE evaluates an ``orbiting`` move once per run, at the run start time:
angle = ``speed * t_start`` about the axis ``point1 -> point2`` (default
``(0,0,0) -> (0,0,1)``), auto-rotation on, default speed 0. The GateLab
protocol orbits both heads (0.133333333 deg/s, 45 s slices → 6° steps,
``gatelab_run_COBALT57_1MGP10_25.mac:63,229``); the calibration protocols
orbit the *phantom* box with the heads fixed (0.266667 deg/s → 12.000015°
steps, ``run_calibration_*_CO57.mac:100,262``). The templates and
``inveonSPECT.mac`` insert the move but never set a speed (0, static).

:func:`orbit_angles` returns, per run, ``{volume: angle_deg}``; the geometry
builder turns them into opengate dynamic parametrisation.
"""

from __future__ import annotations

from collections.abc import Sequence

from .geometry import HEAD
from .legacy import MacroModel

__all__ = ["orbit_angles", "orbit_speeds"]


def orbit_speeds(
    model: MacroModel, head_speed_override_deg_per_s: float | None = None
) -> dict[str, float]:
    """Orbit speed (deg/s) of every volume with an ``orbiting`` move."""
    out: dict[str, float] = {}
    for name, vol in model.volumes.items():
        mv = next((m for m in vol.moves if m.kind == "orbiting"), None)
        if mv is None:
            continue
        speed = float(mv.params["speed"].value) if "speed" in mv.params else 0.0
        if name == HEAD and head_speed_override_deg_per_s is not None:
            speed = float(head_speed_override_deg_per_s)
        out[name] = speed
    return out


def orbit_angles(
    model: MacroModel,
    intervals_s: Sequence[Sequence[float]],
    head_speed_override_deg_per_s: float | None = None,
) -> list[dict[str, float]]:
    """Per run ``{volume: speed * t_run_start}`` in degrees (SH-3)."""
    speeds = orbit_speeds(model, head_speed_override_deg_per_s)
    return [{v: s * float(iv[0]) for v, s in speeds.items()} for iv in intervals_s]
