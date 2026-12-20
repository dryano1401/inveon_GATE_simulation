"""Collimator catalogue and analytic pinhole geometry (SP-3).

The collimator volumes themselves are built from the macros by
:mod:`inveon.spect.geometry`; this module derives, without Geant4, what the
tests and validation checks need:

* :data:`COLLIMATORS`: the five shipped collimators with their housing,
  collimator and crystal macros;
* :func:`apertures`: for each head and each aperture, the world position of
  the keel (pinhole) centre and the aperture axis (keel local +z, which
  points from the object side towards the crystal);
* :func:`project_point`: the central-ray projection of a point through a
  pinhole onto the crystal mid-plane, in head-frame (y, z), with the
  magnification, and the legacy (headID, crystalID, pixelID) / image
  (row, col) it falls on.

Notes recorded as findings (handoff): the 1MME30 keel is at plate local z 0
(1MME30.mac:64), i.e. head x = -92.5, not 2.5 mm behind the front face as for
the other collimators (spec SP-4 text "pinhole centre 2.5 behind it"); the
5MWB10 aperture axes cross the rotation axis at different axial positions
(see :func:`apertures`).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .constants import COLLIMATOR_MACROS, CRYSTAL_MACRO_OF_COLLIMATOR, HOUSING_MACROS
from .geometry import GeometryOverrides, world_transforms
from .legacy import MacroModel

__all__ = [
    "COLLIMATORS",
    "Aperture",
    "Projection",
    "apertures",
    "collimator_of",
    "keel_names",
    "project_point",
]

#: name -> (housing macro, collimator macro, crystal macro)
COLLIMATORS: dict[str, tuple[str, str, str]] = {
    k: (HOUSING_MACROS[k], COLLIMATOR_MACROS[k], CRYSTAL_MACRO_OF_COLLIMATOR[k])
    for k in COLLIMATOR_MACROS
}


@dataclass(frozen=True)
class Aperture:
    """One pinhole of one head, in world coordinates (mm)."""

    head: int
    keel: str
    centre_mm: np.ndarray
    axis: np.ndarray  # unit vector, object side -> crystal side
    radius_mm: float
    keel_height_mm: float

    def axis_closest_point_to_z_axis(self) -> np.ndarray:
        """Point of the aperture axis closest to the world Z axis."""
        c, a = self.centre_mm, self.axis
        # minimise |(c + s a)_xy|^2
        axy = a[:2]
        s = -float(np.dot(c[:2], axy) / np.dot(axy, axy))
        return c + s * a


@dataclass(frozen=True)
class Projection:
    """Central-ray projection of a point through one aperture."""

    head: int
    keel: str
    head_yz_mm: np.ndarray  # position on the crystal mid-plane, head frame
    magnification: float
    row: float  # continuous image row (0..72), legacy row = 24*(c//3)+p//24
    col: float  # continuous image col (0..72), legacy col = 24*(c%3)+p%24


def keel_names(model: MacroModel) -> list[str]:
    """Keel (pinhole) volumes in insertion order."""
    return [n for n in model.volumes if n.startswith("collimatorkeel")]


def collimator_of(model: MacroModel) -> str:
    """Name of the collimator macro interpreted into ``model``."""
    found = [
        k
        for k, v in COLLIMATOR_MACROS.items()
        if any(e[0] == v for e in model.executed)
    ]
    found += [k for k, v in COLLIMATOR_MACROS.items() if v in model.root]
    if not found:
        raise ValueError("no collimator macro in the model")
    return found[0]


def apertures(
    model: MacroModel,
    overrides: GeometryOverrides | None = None,
    head_angle_deg: float = 0.0,
) -> list[Aperture]:
    """All apertures (keels) of all heads, analytically (SH-2/SH-3)."""
    out = []
    angles = {"SPECThead": head_angle_deg}
    for name in keel_names(model):
        vol = model.volumes[name]
        for copies, t in world_transforms(model, name, overrides, angles):
            axis = t.rotation @ np.array([0.0, 0.0, 1.0])
            out.append(
                Aperture(
                    head=int(copies[0]),
                    keel=name,
                    centre_mm=t.translation.copy(),
                    axis=axis / np.linalg.norm(axis),
                    radius_mm=vol.p("Rmax"),
                    keel_height_mm=vol.p("Height"),
                )
            )
    return out


def _head_transform(model: MacroModel, head: int, overrides, head_angle_deg: float):
    return next(
        t
        for c, t in world_transforms(
            model, "SPECThead", overrides, {"SPECThead": head_angle_deg}
        )
        if c[0] == head
    )


def project_point(
    model: MacroModel,
    point_mm: np.ndarray,
    aperture: Aperture,
    overrides: GeometryOverrides | None = None,
    head_angle_deg: float = 0.0,
) -> Projection:
    """Project ``point_mm`` through ``aperture`` onto the crystal mid-plane.

    The crystal mid-plane is the head-frame plane ``x = x_crystal`` (crystal
    placement, e.g. -7.5 mm for FL 95). The image row runs along head +z and
    the column along head +y (module/pixel cubicArray order, SP-4); the
    continuous indices are measured from the detector edge in pitch units of
    the 72 x 72 legacy layout (2.2 mm pixel pitch, 52.8 mm module pitch; the
    0.2 mm gaps of the pixel grid are absorbed in the pitch).
    """
    head_t = _head_transform(model, aperture.head, overrides, head_angle_deg)
    inv = head_t.inverse()
    p = inv.apply(np.asarray(point_mm, dtype=float))
    c = inv.apply(aperture.centre_mm)
    crystal = model.volumes["crystal"]
    x_d = float(crystal.translation.value[0]) if crystal.translation else 0.0
    if not (p[0] < c[0] < x_d):
        raise ValueError("point must be on the object side of the pinhole")
    s = (x_d - c[0]) / (c[0] - p[0])
    yz = c[1:] + s * (c[1:] - p[1:])
    # legacy layout: extent 3 * 52.8 = 158.4 mm, 72 pitches of 2.2 mm
    mod = model.volumes["module"]
    pix = model.volumes["pixel"]
    n_mod = int(mod.repeaters[0].params["setRepeatNumberY"].value)
    mod_pitch = float(mod.repeaters[0].params["setRepeatVector"].value[1])
    n_pix = int(pix.repeaters[0].params["setRepeatNumberY"].value)
    pitch = mod_pitch / n_pix
    half = 0.5 * n_mod * mod_pitch
    return Projection(
        head=aperture.head,
        keel=aperture.keel,
        head_yz_mm=yz,
        magnification=float(s),
        row=float((yz[1] + half) / pitch),
        col=float((yz[0] + half) / pitch),
    )
