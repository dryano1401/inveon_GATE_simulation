"""Legacy GATE placement, repeater and move semantics in pure numpy.

This module is the single implementation of specification SH-2 / SH-3 used by
all modalities. It needs no Geant4, so geometry tables (crystal and pixel
centres, ID maps) can be computed and tested without a simulation run.

Units: lengths in **mm**, angles in **degrees** (plain floats).

Conventions
-----------
*Active rotation.* A rotation matrix ``R`` maps a vector expressed in the
daughter (local) frame to the same vector expressed in the mother frame:
``p_mother = R @ p_local + t``. This is the convention of
``opengate`` ``volume.rotation`` (passed to ``G4PVPlacement`` as a
``G4Transform3D``) and of ``scipy.spatial.transform.Rotation.as_matrix()``.

*Legacy GATE placement* [v7.0 proxy, GateVolumePlacement]: the macro
``setRotationAxis a`` / ``setRotationAngle θ`` builds the *frame* rotation
``F = R(-θ, a)`` which Geant4 interprets as the inverse of the active
rotation. The daughter is therefore actively rotated by ``+θ`` about ``a``:
``R_active = F^T = R(+θ, a)`` (:func:`legacy_rotation`). The translation is
expressed in the mother frame and is not rotated.

*Repeaters and moves* [v7.0 proxy, GateArrayRepeater, GateAngularRepeater,
GateOrbitingMove]: GATE updates the frame matrix as
``F' = R(-φ, axis) · F`` (CLHEP ``HepRotation::rotate`` left-multiplies). In
the active convention used here this is ``R' = R · R(+φ, axis)``
(right-multiplication). For a volume without its own placement rotation
(``R = I``, which is the case for every ring-repeated or orbiting volume of the
Inveon model) this is the same as rotating the volume about the mother axis.
For a volume that *does* carry a placement rotation the literal GATE rule is
reproduced; :func:`ring_transforms` documents this.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import ArrayLike, NDArray

__all__ = [
    "Transform",
    "chain_positions",
    "compose",
    "cubic_array_copy_index",
    "cubic_array_ijk",
    "cubic_array_positions",
    "cubic_array_transforms",
    "legacy_frame_rotation",
    "legacy_rotation",
    "orbit_transform",
    "placement",
    "ring_transforms",
    "rotation_matrix",
]

FloatArray = NDArray[np.float64]

_AXES = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}


def _as_axis(axis: ArrayLike | str) -> FloatArray:
    if isinstance(axis, str):
        try:
            axis = _AXES[axis.lower()]
        except KeyError as exc:
            raise ValueError(f"unknown axis name {axis!r}; use x, y or z") from exc
    a = np.asarray(axis, dtype=float).reshape(3)
    norm = float(np.linalg.norm(a))
    if norm == 0.0:
        raise ValueError("rotation axis must be non-zero")
    return a / norm


def _as_vec3(v: ArrayLike, name: str = "vector") -> FloatArray:
    a = np.asarray(v, dtype=float)
    if a.shape != (3,):
        raise ValueError(f"{name} must have 3 components, got shape {a.shape}")
    return a


def rotation_matrix(axis: ArrayLike | str, angle_deg: float) -> FloatArray:
    """Active right-handed rotation by ``angle_deg`` about ``axis`` (Rodrigues).

    ``axis`` may be a 3-vector (normalised internally) or ``"x"``, ``"y"``,
    ``"z"``. Positive angles are counter-clockwise looking down the axis
    towards the origin.
    """
    a = _as_axis(axis)
    theta = np.deg2rad(float(angle_deg))
    c, s = np.cos(theta), np.sin(theta)
    K = np.array([[0.0, -a[2], a[1]], [a[2], 0.0, -a[0]], [-a[1], a[0], 0.0]])
    R = np.eye(3) + s * K + (1.0 - c) * (K @ K)
    # remove round-off for the exact quarter turns used by the legacy macros
    R[np.abs(R) < 1e-15] = 0.0
    return R


def legacy_rotation(axis: ArrayLike | str, angle_deg: float) -> FloatArray:
    """Active rotation matrix equivalent to GATE ``setRotationAxis/Angle``.

    Specification SH-2: the daughter is actively rotated by ``+angle_deg``
    about ``axis``. Assign the result to ``opengate`` ``volume.rotation``.
    """
    return rotation_matrix(axis, angle_deg)


def legacy_frame_rotation(axis: ArrayLike | str, angle_deg: float) -> FloatArray:
    """The *frame* rotation GATE passes to ``G4PVPlacement`` (``R(-angle)``).

    Provided so tests can map points through the literal Geant4 frame
    convention ``p_mother = F^{-1} @ p_local + t`` and compare with
    :func:`legacy_rotation`.
    """
    return rotation_matrix(axis, -float(angle_deg))


@dataclass(frozen=True)
class Transform:
    """Rigid transform ``p_parent = rotation @ p_local + translation`` (mm).

    Transforms compose with ``@``: ``(mother_to_world @ local_to_mother)``
    maps local coordinates to world coordinates.
    """

    rotation: FloatArray = field(default_factory=lambda: np.eye(3))
    translation: FloatArray = field(default_factory=lambda: np.zeros(3))

    def __post_init__(self) -> None:
        R = np.asarray(self.rotation, dtype=float)
        t = np.asarray(self.translation, dtype=float)
        if R.shape != (3, 3):
            raise ValueError(f"rotation must be 3x3, got {R.shape}")
        if t.shape != (3,):
            raise ValueError(f"translation must have 3 components, got {t.shape}")
        if not np.allclose(R @ R.T, np.eye(3), atol=1e-9) or np.linalg.det(R) < 0:
            raise ValueError("rotation must be a proper orthogonal matrix")
        object.__setattr__(self, "rotation", R)
        object.__setattr__(self, "translation", t)

    @classmethod
    def identity(cls) -> Transform:
        """The identity transform."""
        return cls()

    def apply(self, points: ArrayLike) -> FloatArray:
        """Map one point ``(3,)`` or many points ``(N, 3)`` to the parent frame."""
        p = np.asarray(points, dtype=float)
        return p @ self.rotation.T + self.translation

    def apply_vector(self, vectors: ArrayLike) -> FloatArray:
        """Rotate direction vectors (no translation)."""
        return np.asarray(vectors, dtype=float) @ self.rotation.T

    def inverse(self) -> Transform:
        """The inverse transform (parent to local)."""
        Rt = self.rotation.T
        return Transform(Rt, -Rt @ self.translation)

    def __matmul__(self, other: Transform) -> Transform:
        """``self @ other`` applies ``other`` first, then ``self``."""
        if not isinstance(other, Transform):
            return NotImplemented
        return Transform(
            self.rotation @ other.rotation,
            self.rotation @ other.translation + self.translation,
        )

    def almost_equal(self, other: Transform, atol: float = 1e-9) -> bool:
        """Element-wise comparison of rotation and translation."""
        return bool(
            np.allclose(self.rotation, other.rotation, atol=atol)
            and np.allclose(self.translation, other.translation, atol=atol)
        )


def placement(
    translation: ArrayLike = (0.0, 0.0, 0.0),
    rotation_axis: ArrayLike | str | None = None,
    rotation_angle_deg: float = 0.0,
) -> Transform:
    """Transform of a legacy ``placement/setTranslation`` + ``setRotation*``.

    With ``rotation_axis=None`` the rotation is the identity (GATE default).
    """
    R = (
        np.eye(3)
        if rotation_axis is None
        else legacy_rotation(rotation_axis, rotation_angle_deg)
    )
    return Transform(R, _as_vec3(translation, "translation"))


def compose(*chain: Transform) -> Transform:
    """Compose transforms listed from the **outermost** to the innermost.

    ``compose(world_from_head, head_from_block, block_from_crystal)`` returns
    ``world_from_crystal``: a point in the crystal frame is mapped by the last
    transform first.
    """
    result = Transform.identity()
    for t in chain:
        result = result @ t
    return result


# --------------------------------------------------------------------------
# cubicArray repeater
# --------------------------------------------------------------------------


def _as_counts(n: Sequence[int] | ArrayLike) -> tuple[int, int, int]:
    c = tuple(int(x) for x in np.asarray(n).reshape(3))
    if any(x < 1 for x in c):
        raise ValueError(f"repeat numbers must be >= 1, got {c}")
    return c  # type: ignore[return-value]


def cubic_array_copy_index(
    i: ArrayLike, j: ArrayLike, k: ArrayLike, n: Sequence[int]
) -> NDArray[np.int64]:
    """Legacy copy index ``i + nx*(j + ny*k)`` (x fastest, then y, then z)."""
    nx, ny, nz = _as_counts(n)
    i, j, k = (np.asarray(v, dtype=np.int64) for v in (i, j, k))
    if np.any((i < 0) | (i >= nx) | (j < 0) | (j >= ny) | (k < 0) | (k >= nz)):
        raise ValueError("cubic array index out of range")
    return i + nx * (j + ny * k)


def cubic_array_ijk(
    copy_index: ArrayLike, n: Sequence[int]
) -> tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64]]:
    """Inverse of :func:`cubic_array_copy_index`: copy index to ``(i, j, k)``."""
    nx, ny, nz = _as_counts(n)
    c = np.asarray(copy_index, dtype=np.int64)
    if np.any((c < 0) | (c >= nx * ny * nz)):
        raise ValueError("copy index out of range")
    return c % nx, (c // nx) % ny, c // (nx * ny)


def cubic_array_positions(
    n: Sequence[int],
    pitch: ArrayLike,
    centre: ArrayLike = (0.0, 0.0, 0.0),
    auto_centre: bool = True,
) -> FloatArray:
    """Copy positions of a GATE ``cubicArray`` repeater, in legacy copy order.

    Parameters
    ----------
    n:
        ``(nx, ny, nz)`` repeat numbers.
    pitch:
        ``(dx, dy, dz)`` repeat vector in mm.
    centre:
        Position of the original volume in its mother frame (mm), i.e. the
        placement translation (plus moves) before the repeater.
    auto_centre:
        GATE ``autoCenter`` flag (default on): the array is centred on
        ``centre``; otherwise copy 0 sits at ``centre``.

    Returns
    -------
    ``(nx*ny*nz, 3)`` array; row ``c`` is copy ``c = i + nx*(j + ny*k)``.
    The volume's rotation is not changed by this repeater.
    """
    nx, ny, nz = _as_counts(n)
    d = _as_vec3(pitch, "pitch")
    p0 = _as_vec3(centre, "centre")
    if auto_centre:
        p0 = p0 + 0.5 * np.array([1 - nx, 1 - ny, 1 - nz], dtype=float) * d
    k, j, i = np.meshgrid(np.arange(nz), np.arange(ny), np.arange(nx), indexing="ij")
    ijk = np.stack([i.ravel(), j.ravel(), k.ravel()], axis=1).astype(float)
    return p0 + ijk * d


def cubic_array_transforms(
    n: Sequence[int],
    pitch: ArrayLike,
    base: Transform | None = None,
    auto_centre: bool = True,
) -> list[Transform]:
    """:func:`cubic_array_positions` as :class:`Transform` objects.

    ``base`` is the placement of the original volume (rotation kept for every
    copy, translation used as the array centre).
    """
    base = base or Transform.identity()
    pos = cubic_array_positions(n, pitch, base.translation, auto_centre)
    return [Transform(base.rotation, p) for p in pos]


# --------------------------------------------------------------------------
# ring repeater and orbiting move
# --------------------------------------------------------------------------


def _rotate_about_line(
    angle_deg: float, point1: FloatArray, point2: FloatArray
) -> Transform:
    """Active rotation about the line ``point1 -> point2`` (HepGeom::Rotate3D)."""
    R = rotation_matrix(point2 - point1, angle_deg)
    return Transform(R, point1 - R @ point1)


def ring_transforms(
    n: int,
    translation: ArrayLike,
    rotation: ArrayLike | None = None,
    first_angle: float = 0.0,
    angular_span: float = 360.0,
    point1: ArrayLike = (0.0, 0.0, 0.0),
    point2: ArrayLike = (0.0, 0.0, 1.0),
    auto_rotation: bool = True,
) -> list[Transform]:
    """Copies of a GATE ``ring`` (angular) repeater [v7.0 proxy].

    Copy ``i`` has angle ``φ_i = first_angle + i * pitch`` with
    ``pitch = span / n`` for a full 360° span and ``span / (n - 1)`` otherwise
    (GateAngularRepeater::PushMyPlacements). Its position is the original
    ``translation`` rotated by ``+φ_i`` about the line ``point1 -> point2``
    (counter-clockwise seen from +Z for the default axis). With
    ``auto_rotation`` the orientation becomes ``rotation @ R(+φ_i, axis)``
    (see module docstring; equal to ``R(+φ_i) @ rotation`` whenever
    ``rotation`` commutes with the axis rotation, e.g. ``rotation = I``).
    The modulo/z-shift options of the repeater are not implemented (unused
    by the Inveon macros).

    Angles in degrees, lengths in mm. Returns ``n`` transforms in copy order.
    """
    if int(n) < 1:
        raise ValueError("ring repeat number must be >= 1")
    n = int(n)
    t0 = _as_vec3(translation, "translation")
    R0 = np.eye(3) if rotation is None else np.asarray(rotation, dtype=float)
    p1, p2 = _as_vec3(point1, "point1"), _as_vec3(point2, "point2")
    span = float(angular_span)
    if 359.9995 < span < 360.0005:
        pitch = span / n
    else:
        pitch = span / (n - 1) if n > 1 else 0.0
    axis = p2 - p1
    out: list[Transform] = []
    for i in range(n):
        phi = float(first_angle) + pitch * i
        rot_line = _rotate_about_line(phi, p1, p2)
        pos = rot_line.apply(t0)
        R = R0 @ rotation_matrix(axis, phi) if auto_rotation else R0
        out.append(Transform(R, pos))
    return out


def orbit_transform(
    angle_deg: float,
    translation: ArrayLike,
    rotation: ArrayLike | None = None,
    point1: ArrayLike = (0.0, 0.0, 0.0),
    point2: ArrayLike = (0.0, 0.0, 1.0),
    auto_rotation: bool = True,
) -> Transform:
    """Placement after a GATE ``orbiting`` move by ``angle_deg`` [v7.0 proxy].

    The legacy angle is ``velocity * t`` evaluated once per run at the run
    start time (specification SH-3); the default velocity is 0. Same rotation
    rule as :func:`ring_transforms` (GateOrbitingMove::PushMyPlacements).
    """
    t0 = _as_vec3(translation, "translation")
    R0 = np.eye(3) if rotation is None else np.asarray(rotation, dtype=float)
    p1, p2 = _as_vec3(point1, "point1"), _as_vec3(point2, "point2")
    pos = _rotate_about_line(angle_deg, p1, p2).apply(t0)
    R = R0 @ rotation_matrix(p2 - p1, angle_deg) if auto_rotation else R0
    return Transform(R, pos)


def chain_positions(
    levels: Iterable[Sequence[Transform]],
) -> list[tuple[tuple[int, ...], Transform]]:
    """Expand nested repeated levels into world transforms.

    ``levels`` lists, from the outermost level to the innermost, the copies
    of each level in its mother frame. Returns ``[(copy_numbers, transform)]``
    where ``copy_numbers`` has one entry per level (outermost first) and the
    innermost copy varies fastest. Useful for ID-centre tables, e.g.
    ``chain_positions([heads, blocks, crystals])``.
    """
    result: list[tuple[tuple[int, ...], Transform]] = [((), Transform.identity())]
    for copies in levels:
        result = [
            ((*ids, c), parent @ t)
            for ids, parent in result
            for c, t in enumerate(copies)
        ]
    return result
