"""SPECT geometry built from the interpreted legacy macros (SP-1...SP-4).

Every volume of the :class:`~inveon.spect.legacy.MacroModel` is created in
the order the macros insert it, with the same mother, solid, dimensions,
placement, material and repeaters, using the core builders of
:mod:`inveon.core.geometry` (SH-2 placement semantics, SH-3 repeaters, SH-4
``Vacuum`` default material). Nothing is "fixed": the protrusions and
overlaps of the shipped collimators (F-SP1...F-SP3) are reproduced and found
by the overlap check (T-OVERLAP); Geant4 navigates them as it does in any
overlapping geometry (undefined behaviour, D-005).

The only values that do not come from the macros are the configuration
overrides of :class:`~inveon.spect.config.SPECTConfig`: ``ror_mm`` (``T =
ROR - 2.5 + 100``, SP-1), ``heads`` and the head orbit speed. Motion (GATE
``orbiting`` moves, SH-3) is evaluated once per run at the run start time and
applied with opengate dynamic parametrisation (:mod:`inveon.spect.motion`).

Pure functions (:func:`placement_of`, :func:`copies_of`,
:func:`world_transforms`) give the analytic transforms used by the ID map,
the pinhole analytics and the tests without Geant4.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from inveon.core import geometry as cg
from inveon.core.transforms import (
    Transform,
    chain_positions,
    cubic_array_transforms,
    legacy_rotation,
    orbit_transform,
    ring_transforms,
)

from .constants import HEAD_TRANSLATION_OFFSET_MM, PINHOLE_DEPTH_D_MM
from .legacy import MacroError, MacroModel, VolumeSpec

__all__ = [
    "HEAD",
    "GeometryOverrides",
    "build_volumes",
    "copies_of",
    "head_translation_from_ror",
    "path_to_world",
    "placement_of",
    "ror_from_head_translation",
    "volume_copy_transforms",
    "world_transforms",
]

log = logging.getLogger(__name__)

#: Name of the SPECT head volume in the macros (template_1MGP10.mac:44).
HEAD = "SPECThead"


def head_translation_from_ror(ror_mm: float) -> float:
    """SP-1 rule ``T = ROR - d + 100`` (template_1MGP10.mac:50-51), in mm."""
    return float(ror_mm) - PINHOLE_DEPTH_D_MM + HEAD_TRANSLATION_OFFSET_MM


def ror_from_head_translation(t_mm: float) -> float:
    """Inverse of :func:`head_translation_from_ror`."""
    return float(t_mm) + PINHOLE_DEPTH_D_MM - HEAD_TRANSLATION_OFFSET_MM


@dataclass(frozen=True)
class GeometryOverrides:
    """Configuration values that replace macro values (SP-1)."""

    head_translation_mm: float | None = None
    heads: int | None = None


# ---------------------------------------------------------------------------
# analytic transforms
# ---------------------------------------------------------------------------


def placement_of(
    vol: VolumeSpec, overrides: GeometryOverrides | None = None
) -> Transform:
    """Placement transform (SH-2) of ``vol`` in its mother, before moves/repeaters."""
    t = np.zeros(3) if vol.translation is None else np.asarray(vol.translation.value)
    if vol.name == HEAD and overrides and overrides.head_translation_mm is not None:
        t = np.array([overrides.head_translation_mm, 0.0, 0.0])
    if vol.rotation_angle is not None and float(vol.rotation_angle.value) != 0.0:
        if vol.rotation_axis is None:
            raise MacroError(f"{vol.name}: setRotationAngle without setRotationAxis")
        R = legacy_rotation(vol.rotation_axis.value, float(vol.rotation_angle.value))
    else:
        R = np.eye(3)
    return Transform(R, t)


def _orbit(vol: VolumeSpec) -> tuple[float, np.ndarray, np.ndarray] | None:
    mv = next((m for m in vol.moves if m.kind == "orbiting"), None)
    if mv is None:
        return None
    speed = float(mv.params["speed"].value) if "speed" in mv.params else 0.0
    p1 = np.asarray(mv.params["point1"].value) if "point1" in mv.params else np.zeros(3)
    p2 = (
        np.asarray(mv.params["point2"].value)
        if "point2" in mv.params
        else np.array([0.0, 0.0, 1.0])
    )
    return speed, p1, p2


def copies_of(
    vol: VolumeSpec,
    overrides: GeometryOverrides | None = None,
    orbit_angle_deg: float = 0.0,
) -> list[Transform]:
    """Copies of ``vol`` in its mother: placement → orbit move → repeaters.

    ``orbit_angle_deg`` is the angle of the volume's ``orbiting`` move for the
    run being built (``speed * t_run_start``, SH-3); ignored without a move.
    """
    base = placement_of(vol, overrides)
    orb = _orbit(vol)
    if orb is not None and orbit_angle_deg != 0.0:
        _, p1, p2 = orb
        base = orbit_transform(
            orbit_angle_deg, base.translation, base.rotation, point1=p1, point2=p2
        )
    out = [base]
    for rep in vol.repeaters:
        new: list[Transform] = []
        for b in out:
            if rep.kind == "cubicArray":
                n = tuple(
                    int(rep.params[k].value) if k in rep.params else 1
                    for k in (
                        "setRepeatNumberX",
                        "setRepeatNumberY",
                        "setRepeatNumberZ",
                    )
                )
                vec = (
                    rep.params["setRepeatVector"].value
                    if "setRepeatVector" in rep.params
                    else (0.0, 0.0, 0.0)
                )
                new.extend(cubic_array_transforms(n, vec, b))
            elif rep.kind == "ring":
                n_ring = int(rep.params["setRepeatNumber"].value)
                if vol.name == HEAD and overrides and overrides.heads is not None:
                    n_ring = overrides.heads
                new.extend(ring_transforms(n_ring, b.translation, b.rotation))
            else:
                raise MacroError(f"{vol.name}: unsupported repeater {rep.kind}")
        out = new
    return out


def path_to_world(model: MacroModel, name: str) -> list[str]:
    """Volume names from the world daughter down to ``name``."""
    path = []
    cur = name
    while cur != "world":
        if cur not in model.volumes:
            raise KeyError(f"unknown volume {cur}")
        path.append(cur)
        cur = model.volumes[cur].mother
    return path[::-1]


def world_transforms(
    model: MacroModel,
    name: str,
    overrides: GeometryOverrides | None = None,
    orbit_angles_deg: dict[str, float] | None = None,
) -> list[tuple[tuple[int, ...], Transform]]:
    """All world transforms of ``name``: ``[(copy numbers outer→inner, T)]``."""
    angles = orbit_angles_deg or {}
    levels = [
        copies_of(model.volumes[v], overrides, angles.get(v, 0.0))
        for v in path_to_world(model, name)
    ]
    return chain_positions(levels)


# ---------------------------------------------------------------------------
# opengate construction
# ---------------------------------------------------------------------------


def _material(vol: VolumeSpec) -> str | None:
    return None if vol.material is None else str(vol.material.value)


def _create(sim: Any, vol: VolumeSpec) -> Any:
    """Create the opengate solid of ``vol`` (placement set afterwards)."""
    s = vol.shape
    mother = vol.mother
    mat = _material(vol)
    if s == "box":
        size = [vol.p("XLength"), vol.p("YLength"), vol.p("ZLength")]
        return cg.add_box(sim, vol.name, size, mother=mother, material=mat)
    if s == "trpd":
        box = [vol.p("XBoxLength"), vol.p("YBoxLength"), vol.p("ZBoxLength")]
        pos = [
            vol.p(k, d)
            for k, d in zip(
                ("XBoxPos", "YBoxPos", "ZBoxPos"),
                cg.GATE_TRPD_DEFAULT_BOX_POSITION_MM,
                strict=True,
            )
        ]
        return cg.add_trpd(
            sim,
            vol.name,
            vol.p("X1Length"),
            vol.p("Y1Length"),
            vol.p("X2Length"),
            vol.p("Y2Length"),
            vol.p("ZLength"),
            box_size_mm=box,
            box_position_mm=pos,
            mother=mother,
            material=mat,
        )
    if s == "cylinder":
        return cg.add_tube(
            sim,
            vol.name,
            vol.p("Rmin", 0.0),
            vol.p("Rmax"),
            vol.p("Height"),
            phi_start_deg=vol.p("PhiStart", 0.0),
            delta_phi_deg=vol.p("DeltaPhi", 360.0),
            mother=mother,
            material=mat,
        )
    if s == "cone":
        return cg.add_cone(
            sim,
            vol.name,
            vol.p("Rmin1", 0.0),
            vol.p("Rmax1"),
            vol.p("Rmin2", 0.0),
            vol.p("Rmax2"),
            vol.p("Height"),
            phi_start_deg=vol.p("PhiStart", 0.0),
            delta_phi_deg=vol.p("DeltaPhi", 360.0),
            mother=mother,
            material=mat,
        )
    if s == "sphere":
        # GATE sphere: phi 0..360, theta 0..180 by default. G4Sphere clips
        # sTheta + dTheta to pi, so the macros' "setDeltaTheta 360 deg"
        # (I125_sphere.mac:22) gives a full sphere [v7.0 proxy].
        full_phi = vol.p("PhiStart", 0.0) == 0.0 and vol.p("DeltaPhi", 360.0) >= 360.0
        full_theta = (
            vol.p("ThetaStart", 0.0) == 0.0 and vol.p("DeltaTheta", 180.0) >= 180.0
        )
        if not (full_phi and full_theta):
            raise MacroError(f"{vol.name}: partial spheres are not supported")
        return cg.add_sphere(
            sim,
            vol.name,
            vol.p("Rmin", 0.0),
            vol.p("Rmax"),
            mother=mother,
            material=mat,
        )
    raise MacroError(f"{vol.name}: unsupported shape {s}")


def volume_copy_transforms(
    model: MacroModel,
    overrides: GeometryOverrides | None,
    run_angles_deg: Sequence[dict[str, float]],
) -> dict[str, list[list[Transform]]]:
    """Per volume, per run, the list of copies in the mother frame."""
    out: dict[str, list[list[Transform]]] = {}
    for name, vol in model.volumes.items():
        out[name] = [
            copies_of(vol, overrides, angles.get(name, 0.0))
            for angles in run_angles_deg
        ]
    return out


def build_volumes(
    sim: Any,
    model: MacroModel,
    overrides: GeometryOverrides | None = None,
    run_angles_deg: Sequence[dict[str, float]] | None = None,
    skip: Sequence[str] = (),
) -> dict[str, Any]:
    """Create every macro volume in ``sim`` in macro insertion order.

    ``skip``: macro volumes not to create (``geometry.mode: clean`` builds
    the 5MWB10 collimator itself, :mod:`inveon.spect.clean`).

    ``run_angles_deg[r]`` maps a moving volume name to its orbit angle in run
    ``r`` (from :func:`inveon.spect.motion.orbit_angles`). If the copies of a
    volume differ between runs, the run-0 transforms are the static placement
    and opengate dynamic parametrisation supplies the others, one entry per
    run and per repetition index. Returns ``{name: opengate volume}``.
    """
    runs = list(run_angles_deg) if run_angles_deg else [{}]
    per_run = volume_copy_transforms(model, overrides, runs)
    created: dict[str, Any] = {}
    for name, vol in model.volumes.items():
        if name in skip:
            continue
        ov = _create(sim, vol)
        copies = per_run[name]
        if len(copies[0]) > 1:
            cg.set_placements(ov, copies[0])
        else:
            _place_single(ov, copies[0][0])
        moving = any(
            not all(a.almost_equal(b, 1e-12) for a, b in zip(c, copies[0], strict=True))
            for c in copies[1:]
        )
        if moving:
            from inveon.core import units

            for i in range(len(copies[0])):
                # One parametrisation per key: opengate 10.1.2
                # (Volume.create_changers, geometry/volumes.py:498-514) pops
                # ``repetition_index`` for the translation changer, so a joint
                # translation+rotation entry would rotate copy 0 with the
                # rotations of copy i. Separate entries keep the index.
                trs = [list(c[i].translation * units.mm) for c in copies]
                rots = [np.asarray(c[i].rotation) for c in copies]
                if len(copies[0]) > 1:
                    ov.add_dynamic_parametrisation(repetition_index=i, translation=trs)
                    ov.add_dynamic_parametrisation(repetition_index=i, rotation=rots)
                else:
                    ov.add_dynamic_parametrisation(translation=trs)
                    ov.add_dynamic_parametrisation(rotation=rots)
            log.info("%s: dynamic placement over %d runs", name, len(copies))
        created[name] = ov
    return created


def _place_single(ov: Any, t: Transform) -> None:
    from inveon.core import units

    ov.translation = list(t.translation * units.mm)
    ov.rotation = np.asarray(t.rotation, dtype=float)
