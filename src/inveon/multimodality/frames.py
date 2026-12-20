"""Coordinate frames of the three Inveon models (specification §6, MM-1/MM-2).

Pure numpy; no Geant4. Lengths mm, angles degrees, active rotations
(``p_parent = R p_local + t``, :mod:`inveon.core.transforms`).

Frames
------
``pet_world`` / ``spect_world`` (SH-1)
    Origin at the scanner isocentre, **Z = scanner axis**, X/Y transaxial.
    The legacy PET and SPECT phantoms (voxel images, NEMA cylinders) are
    placed with their long axis along Z (PET-5, SP-6).
``ct_world`` (SH-1, CT-1, CT-2)
    Origin at the CT isocentre (centre of rotation of the real scanner, here
    the centre of ``Phantom_rotate``); **Z = X-ray beam axis**, source focal
    spot at z = -150, detector centre at z = +125 (125 mm detector) or
    +165 (165 mm detector).
``ct_object``
    Frame of the CT phantom image ``MOUSE`` (and of the analytic object it
    stands for): the image's own axes, centre at the origin, long axis = z.
    Placement chain (``inveonCT.mac:49-66``, SH-2 active rotations, no
    translations): ``ct_world <- Phantom_rotate (+90° about Y) <- Phantom
    (+30° about Z) <- MOUSE (identity)``. Hence
    ``p_ct_world = R_y(+90°) R_z(+30°) p_ct_object``; the object's long axis
    lies along **world X**.

Object convention (MM-1). The legacy package defines **no** registration
between modalities (MM-3): no shared world, bed, gantry offsets or transform.
The only frame relation that can be stated is the *object* convention used
here: an object described in ``ct_object`` coordinates is the same object
that the PET/SPECT models would place unrotated at their isocentre, i.e.
``p_pet_world = p_spect_world = p_ct_object``. This is a convention for
comparing results, **not** a physical registration of the Inveon gantries,
and none is introduced.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from inveon.core.transforms import Transform, compose, legacy_rotation

__all__ = [
    "CT_PHANTOM_BOX_ROTATION",
    "CT_PHANTOM_ROTATE_ROTATION",
    "FRAME_DESCRIPTIONS",
    "CTProjectionGeometry",
    "ct_object_to_ct_world",
    "ct_object_to_pet_world",
    "ct_world_to_ct_object",
    "ct_world_to_pet_world",
    "pet_world_to_ct_world",
    "transform_between",
]

#: ``Phantom_rotate``: setRotationAxis 0 1 0 / setRotationAngle 90 deg (inveonCT.mac:54-55).
CT_PHANTOM_ROTATE_ROTATION: tuple[tuple[float, float, float], float] = (
    (0.0, 1.0, 0.0),
    90.0,
)
#: ``Phantom``: setRotationAxis 0 0 1 / setRotationAngle 30 deg (inveonCT.mac:65-66).
CT_PHANTOM_BOX_ROTATION: tuple[tuple[float, float, float], float] = (
    (0.0, 0.0, 1.0),
    30.0,
)

FRAME_DESCRIPTIONS = {
    "pet_world": "PET world: isocentre origin, Z = scanner axis (SH-1)",
    "spect_world": "SPECT world: isocentre origin, Z = scanner axis (SH-1)",
    "ct_world": "CT world: isocentre origin, Z = beam axis, source z=-150, detector z=+125/+165",
    "ct_object": "CT phantom image frame: long axis z; ct_world = Ry(+90) Rz(+30) ct_object",
}


def ct_object_to_ct_world(
    rotate: tuple[ArrayLike, float] = CT_PHANTOM_ROTATE_ROTATION,
    box: tuple[ArrayLike, float] = CT_PHANTOM_BOX_ROTATION,
) -> Transform:
    """``p_ct_world = T(p_ct_object)``: Phantom_rotate ∘ Phantom placement."""
    outer = Transform(legacy_rotation(rotate[0], rotate[1]), np.zeros(3))
    inner = Transform(legacy_rotation(box[0], box[1]), np.zeros(3))
    return compose(outer, inner)


def ct_world_to_ct_object() -> Transform:
    """Inverse of :func:`ct_object_to_ct_world`."""
    return ct_object_to_ct_world().inverse()


def ct_object_to_pet_world() -> Transform:
    """Object convention (MM-1): identity (see module docstring; not a registration)."""
    return Transform.identity()


def ct_world_to_pet_world() -> Transform:
    """``p_pet_world`` of a CT-world point under the object convention."""
    return compose(ct_object_to_pet_world(), ct_world_to_ct_object())


def pet_world_to_ct_world() -> Transform:
    """Inverse of :func:`ct_world_to_pet_world`."""
    return ct_world_to_pet_world().inverse()


_DIRECT = {
    ("ct_object", "ct_world"): ct_object_to_ct_world,
    ("ct_object", "pet_world"): ct_object_to_pet_world,
    ("ct_object", "spect_world"): ct_object_to_pet_world,
}


def transform_between(src: str, dst: str) -> Transform:
    """Transform from frame ``src`` to frame ``dst`` (names of :data:`FRAME_DESCRIPTIONS`)."""
    for name in (src, dst):
        if name not in FRAME_DESCRIPTIONS:
            raise ValueError(
                f"unknown frame {name!r}; known: {sorted(FRAME_DESCRIPTIONS)}"
            )
    if src == dst:
        return Transform.identity()

    def to_object(f: str) -> Transform:  # f -> ct_object
        return (
            Transform.identity()
            if f == "ct_object"
            else _DIRECT[("ct_object", f)]().inverse()
        )

    def from_object(f: str) -> Transform:  # ct_object -> f
        return Transform.identity() if f == "ct_object" else _DIRECT[("ct_object", f)]()

    return compose(from_object(dst), to_object(src))


@dataclass(frozen=True)
class CTProjectionGeometry:
    """Central projection of the CT model (point focal spot approximation).

    ``source_mm`` is the focal-spot centre (``source_80v.mac:118``),
    ``detector_z_mm`` the plane onto which points are projected (detector
    centre, ``125MMCTScanner.mac:11``). Detector-frame coordinates are world
    x/y (no detector rotation in the legacy model).
    """

    source_mm: tuple[float, float, float] = (0.0, 0.0, -150.0)
    detector_z_mm: float = 125.0

    @property
    def sod_mm(self) -> float:
        return -self.source_mm[2]

    @property
    def sdd_mm(self) -> float:
        return self.detector_z_mm - self.source_mm[2]

    @property
    def magnification(self) -> float:
        """Magnification at the isocentre plane z = 0 (SDD/SOD)."""
        return self.sdd_mm / self.sod_mm

    def project(self, points_ct_world: ArrayLike) -> NDArray[np.float64]:
        """Detector-plane (x, y) of the ray from the focal spot through each point."""
        p = np.atleast_2d(np.asarray(points_ct_world, dtype=float))
        s = np.asarray(self.source_mm, dtype=float)
        dz = p[:, 2] - s[2]
        if np.any(dz <= 0):
            raise ValueError("points must lie downstream of the source (z > z_source)")
        f = (self.detector_z_mm - s[2]) / dz
        return s[:2] + (p[:, :2] - s[:2]) * f[:, None]
