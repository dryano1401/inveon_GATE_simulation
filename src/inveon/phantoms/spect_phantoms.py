"""Analytic SPECT phantoms and the GATE ``Forbid`` emulation (SP-6, I-90).

The phantom *volumes* are built like every other legacy volume, from the
transcribed macros (``NEMA_NU_4_MOUSE.mac``, ``NEMA_NU_4_IQ*.mac``,
``SPECTIQ_part1.mac``, ``COBALT57_WATER_PHANTOM.mac``, ``NEMA-NU4.mac``,
``NEMA_NU_4_RAT.mac``, the ``movsource`` water spheres) by
:mod:`inveon.spect.geometry`. This module adds what the sources need:

* :func:`locate` — a numpy emulation of the Geant4 navigator's
  ``LocateGlobalPointAndSetup`` on the interpreted phantom tree: at each level
  the daughters are tested **from the last inserted to the first** and the
  first that contains the point wins, then its daughters are searched
  (``G4NormalNavigation.icc:62`` and ``G4VoxelNavigation.icc:128`` iterate
  ``sampleNo = nDaughters-1 ... 0``, Geant4 11.4; the same loop exists in
  9.x). With overlapping siblings (the IQ phantoms place ``upper``,
  ``upper_top``, ``water_cylinder``, ``air_cylinder`` as overlapping world
  daughters) the result is therefore the *last inserted* overlapping sibling.
* :func:`forbid_partition` — exact partition of a GPS volume source into the
  regions located in each volume. GATE ``Forbid`` (``GateSPSPosDistribution
  ::GeneratePositionsWithForbid``, GATE v7.0 ``GateSPSPosDistribution.cc:
  148-203``) re-samples a position until the located volume is not in the
  forbidden list, so the emission rate is unchanged and positions are
  uniform over the allowed part. The port reproduces this with one opengate
  sub-source per allowed located volume, same shape and centre, ``confine``
  to that volume (opengate/Geant4 ``G4SPSPosDistribution`` confinement
  re-samples until the located physical volume has that name), and activity
  ``A * V_region / V_allowed`` with ``V`` the exact analytic volumes. Total
  activity is preserved; forbidden regions receive no emission.

Supported shapes for the partition: z-aligned cylinders/tubes/half-cylinders
placed by translation only, against a z-aligned cylindrical source, where
every pair of candidate volumes is nested or disjoint inside the source. The
shipped ``NEMA_NU_4_IQ_SOURCE_part2.mac`` and ``SPECTIQ_part2.mac`` satisfy
this; anything else raises ``NotImplementedError`` rather than approximate.

Finding (not in the specification): every ``SPECTIQ_part1.mac`` volume of the
upper section (``Body``, ``upper``, ``upper_top``, ``water_cylinder``,
``air_cylinder``) is a **half** cylinder (``setPhiStart 90 deg``,
``setDeltaPhi 180 deg``, lines 23-24, 35-36, 49-50, 62-63, 75-76): only
``x < 0`` exists, so the x > 0 half of the 140 keV ``maincylinder`` source is
located in the world and emits there.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from inveon.spect.legacy import MacroModel, SourceSpec, VolumeSpec

__all__ = [
    "ARCHIVE_TC99M_UNIFORM_CYLINDER",
    "PAPER_PHANTOMS",
    "PAPER_TC99M_SPHERE",
    "ForbidRegion",
    "ZSector",
    "forbid_partition",
    "locate",
    "zsector_of",
]

_EPS = 1e-9

#: Paper-reconstructed source (NOT a legacy macro): Lee, Gregor, Osborne,
#: Mol Imaging 2013;12(7):434-445, Methods: "200 µCi 99mTc in a uniform sphere
#: with the activity distributed over 250 µL (spherical radius = 3.91 mm)" of
#: water. Stands in for the missing ``T99M_sphere.mac`` (inveonSPECT.mac:222).
#: The water sphere is the ``movsource`` of ``I125_sphere.mac:15-23`` (same
#: radius); the photon energy is 140 keV mono, as every 99mTc source of the
#: archive (``NEMA_NU_4_MOUSE.mac:58-59``).
PAPER_TC99M_SPHERE: dict[str, object] = {
    "label": "paper-reconstructed (Lee et al. 2013), not a legacy macro",
    "activity_bq": 200e-6 * 3.7e10,  # 200 µCi (paper)
    "radius_mm": 3.91,  # paper; equals I125_sphere.mac:42
    "energy_kev": 140.0,  # NEMA_NU_4_MOUSE.mac:59 (99mTc line used in the archive)
    "centre_mm": (0.0, 0.0, 0.0),
    "water_sphere_macro": "SPECT/mac/I125_sphere.mac:15-23",
}


#: Source reconstructed from the development archive (NOT a shipped legacy
#: macro): the GPS block quoted in ``Result.zip``
#: ``SPECT/T99M_UNIFORM_CYLINDER_SPECIFICATION.DOC`` ("Actual Macro"):
#: ``setActivity 0.00020 Ci``, ``gps/particle gamma``, ``energytype Mono``,
#: ``monoenergy 140 keV``, ``type Volume``, ``shape Cylinder``,
#: ``radius 1.28 cm``, ``centre 0. 0. 0. cm``, ``halfz 2.54 cm``,
#: ``angtype iso``. GPS semantics: cylinder axis along world z, ``halfz`` is
#: the half-length, uniform in volume. The archive's inline comments read
#: "radius 2.56cm" / "5.08cm height"; the *commands* (r 12.8 mm, half-z
#: 25.4 mm) are used. The block attaches the source to no phantom, so it is
#: in air (assumption: the run had no phantom either).
ARCHIVE_TC99M_UNIFORM_CYLINDER: dict[str, object] = {
    "label": "reconstructed from the development archive "
    "(T99M_UNIFORM_CYLINDER_SPECIFICATION.DOC), not a shipped legacy macro; "
    "in air (assumption)",
    "activity_bq": 200e-6 * 3.7e10,  # setActivity 0.00020 Ci
    "energy_kev": 140.0,  # monoenergy 140 keV
    "shape": "Cylinder",
    "radius_mm": 12.8,  # gps/radius 1.28 cm
    "halfz_mm": 25.4,  # gps/halfz 2.54 cm
    "centre_mm": (0.0, 0.0, 0.0),  # gps/centre 0. 0. 0. cm
}


#: Paper-reconstructed phantoms (NOT legacy macros). ``water_sphere_r10mm``:
#: the scatter-fraction phantom "57Co point source in a ~2 cm water sphere"
#: (Lee et al. 2013). "~2 cm" is read as the diameter (radius 10 mm); this
#: reading is an assumption and is recorded with every use.
PAPER_PHANTOMS: dict[str, dict[str, object]] = {
    "water_sphere_r10mm": {
        "label": "paper-reconstructed (Lee et al. 2013), not a legacy macro; "
        "'~2 cm' read as diameter (assumption)",
        "volume": "paper_water_sphere",
        "radius_mm": 10.0,
        "material": "Water",
    },
}


# ---------------------------------------------------------------------------
# navigator emulation
# ---------------------------------------------------------------------------


def _local(vol: VolumeSpec, p: NDArray[np.float64]) -> NDArray[np.float64]:
    from inveon.spect.geometry import placement_of

    return placement_of(vol).inverse().apply(p)


def _phi_ok(
    vol: VolumeSpec, x: NDArray[np.float64], y: NDArray[np.float64]
) -> NDArray[np.bool_]:
    d = vol.p("DeltaPhi", 360.0)
    if d >= 360.0:
        return np.ones(len(x), dtype=bool)
    phi = np.degrees(np.arctan2(y, x)) % 360.0
    s = vol.p("PhiStart", 0.0) % 360.0
    return ((phi - s) % 360.0) <= d


def _contains(vol: VolumeSpec, p_local: NDArray[np.float64]) -> NDArray[np.bool_]:
    x, y, z = p_local[:, 0], p_local[:, 1], p_local[:, 2]
    s = vol.shape
    if s == "box":
        return (
            (np.abs(x) <= vol.p("XLength") / 2)
            & (np.abs(y) <= vol.p("YLength") / 2)
            & (np.abs(z) <= vol.p("ZLength") / 2)
        )
    if s == "cylinder":
        r = np.hypot(x, y)
        return (
            (np.abs(z) <= vol.p("Height") / 2)
            & (r <= vol.p("Rmax"))
            & (r >= vol.p("Rmin", 0.0))
            & _phi_ok(vol, x, y)
        )
    if s == "sphere":
        r = np.sqrt(x * x + y * y + z * z)
        return (r <= vol.p("Rmax")) & (r >= vol.p("Rmin", 0.0))
    if s == "cone":
        h = vol.p("Height")
        f = (z + h / 2) / h
        rmax = vol.p("Rmax1") + f * (vol.p("Rmax2") - vol.p("Rmax1"))
        rmin = vol.p("Rmin1", 0.0) + f * (vol.p("Rmin2", 0.0) - vol.p("Rmin1", 0.0))
        r = np.hypot(x, y)
        return (np.abs(z) <= h / 2) & (r <= rmax) & (r >= rmin) & _phi_ok(vol, x, y)
    raise NotImplementedError(f"locate: shape {s} of {vol.name}")


def locate(
    model: MacroModel,
    points_mm: NDArray[np.float64],
    exclude: tuple[str, ...] = ("SPECThead",),
) -> NDArray[np.object_]:
    """Name of the volume Geant4 would locate for each world point.

    Volumes in ``exclude`` (and their subtrees) are ignored (the detector
    heads are far from the phantoms; their solids are not emulated).
    """
    pts = np.atleast_2d(np.asarray(points_mm, dtype=float))
    out = np.full(len(pts), "world", dtype=object)

    def search(mother: str, idx: NDArray[np.int64], p: NDArray[np.float64]) -> None:
        remaining = np.ones(len(idx), dtype=bool)
        for vol in reversed(model.daughters(mother)):
            if vol.name in exclude or not remaining.any():
                continue
            sel = np.flatnonzero(remaining)
            pl = _local(vol, p[sel])
            inside = _contains(vol, pl)
            if inside.any():
                hit = sel[inside]
                out[idx[hit]] = vol.name
                remaining[hit] = False
                search(vol.name, idx[hit], pl[inside])

    search("world", np.arange(len(pts)), pts)
    return out


# ---------------------------------------------------------------------------
# analytic partition
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ZSector:
    """z-aligned cylinder sector in world coordinates (mm, deg)."""

    name: str
    cx: float
    cy: float
    rmin: float
    rmax: float
    phi0: float
    dphi: float
    z0: float
    z1: float

    @property
    def full(self) -> bool:
        return self.dphi >= 360.0 - _EPS

    def area(self) -> float:
        return 0.5 * math.radians(min(self.dphi, 360.0)) * (self.rmax**2 - self.rmin**2)

    def volume(self) -> float:
        return self.area() * (self.z1 - self.z0)


def zsector_of(vol: VolumeSpec) -> ZSector:
    """World ZSector of a world-daughter cylinder placed by translation only."""
    if vol.shape != "cylinder" or vol.mother != "world":
        raise NotImplementedError(
            f"{vol.name}: only world-level cylinders are supported"
        )
    if vol.rotation_angle is not None and float(vol.rotation_angle.value) != 0.0:
        raise NotImplementedError(f"{vol.name}: rotated cylinders are not supported")
    t = (0.0, 0.0, 0.0) if vol.translation is None else vol.translation.value
    h = vol.p("Height")
    return ZSector(
        vol.name,
        float(t[0]),
        float(t[1]),
        vol.p("Rmin", 0.0),
        vol.p("Rmax"),
        vol.p("PhiStart", 0.0),
        vol.p("DeltaPhi", 360.0),
        float(t[2]) - h / 2,
        float(t[2]) + h / 2,
    )


def _clip_z(a: ZSector, z0: float, z1: float) -> ZSector | None:
    lo, hi = max(a.z0, z0), min(a.z1, z1)
    if hi - lo <= _EPS:
        return None
    return ZSector(a.name, a.cx, a.cy, a.rmin, a.rmax, a.phi0, a.dphi, lo, hi)


def _in_halfplane_set(inner: ZSector, outer: ZSector) -> bool:
    """Is the cross-section of ``inner`` inside the angular range of ``outer``?"""
    if outer.full:
        return True
    if abs(outer.dphi - 180.0) > _EPS:
        raise NotImplementedError("only full or half (180°) sectors are supported")
    # outer half-plane: points q with (q - c) . n >= 0, n = bisector direction
    mid = math.radians(outer.phi0 + 90.0)
    n = np.array([math.cos(mid), math.sin(mid)])
    off = np.array([inner.cx - outer.cx, inner.cy - outer.cy])
    if inner.full:
        return float(off @ n) >= inner.rmax - _EPS
    if abs(inner.dphi - 180.0) > _EPS or abs((inner.phi0 - outer.phi0) % 360.0) > _EPS:
        return False
    return float(off @ n) >= -_EPS  # same orientation, centre inside/on the boundary


def _xs_contains(outer: ZSector, inner: ZSector) -> bool:
    d = math.hypot(inner.cx - outer.cx, inner.cy - outer.cy)
    if d + inner.rmax > outer.rmax + _EPS:
        return False
    if outer.rmin > _EPS:
        if d < _EPS and inner.rmin >= outer.rmin - _EPS:
            pass
        else:
            return False
    return _in_halfplane_set(inner, outer)


def _xs_disjoint(a: ZSector, b: ZSector) -> bool:
    d = math.hypot(a.cx - b.cx, a.cy - b.cy)
    if d >= a.rmax + b.rmax - _EPS:
        return True
    if d < _EPS and (a.rmin >= b.rmax - _EPS or b.rmin >= a.rmax - _EPS):
        return True
    if d < _EPS and not a.full and not b.full and abs(a.dphi - 180) < _EPS:
        return abs(((a.phi0 - b.phi0) % 360.0) - 180.0) < _EPS
    return False


def _clip_to_source(v: ZSector, c: ZSector) -> ZSector | None:
    """``v ∩ c`` for a full source cylinder ``c``; None if zero measure."""
    vz = _clip_z(v, c.z0, c.z1)
    if vz is None or _xs_disjoint(vz, c):
        return None
    if _xs_contains(c, vz):
        return vz
    d = math.hypot(v.cx - c.cx, v.cy - c.cy)
    if d < _EPS:  # concentric: clip radii to the source radius
        rmax = min(vz.rmax, c.rmax)
        if rmax - vz.rmin <= _EPS:
            return None
        return ZSector(v.name, v.cx, v.cy, vz.rmin, rmax, v.phi0, v.dphi, vz.z0, vz.z1)
    raise NotImplementedError(f"{v.name}: partial radial overlap with the source")


def _rel(a: ZSector, b: ZSector) -> str:
    """'disjoint', 'a_in_b', 'b_in_a' or 'equal' for clipped sectors."""
    if min(a.z1, b.z1) - max(a.z0, b.z0) <= _EPS or _xs_disjoint(a, b):
        return "disjoint"
    a_in_b = a.z0 >= b.z0 - _EPS and a.z1 <= b.z1 + _EPS and _xs_contains(b, a)
    b_in_a = b.z0 >= a.z0 - _EPS and b.z1 <= a.z1 + _EPS and _xs_contains(a, b)
    if a_in_b and b_in_a:
        return "equal"
    if a_in_b:
        return "a_in_b"
    if b_in_a:
        return "b_in_a"
    raise NotImplementedError(f"{a.name} and {b.name} overlap partially")


def _union_volume(items: list[ZSector]) -> float:
    """Volume of a union of pairwise nested-or-disjoint sectors."""
    maximal = []
    for i, a in enumerate(items):
        dominated = False
        for j, b in enumerate(items):
            if i == j:
                continue
            r = _rel(a, b)
            if r == "a_in_b" or (r == "equal" and j < i):
                dominated = True
                break
        if not dominated:
            maximal.append(a)
    for i, a in enumerate(maximal):
        for b in maximal[i + 1 :]:
            if _rel(a, b) != "disjoint":
                raise NotImplementedError(f"{a.name} and {b.name} overlap")
    return sum(m.volume() for m in maximal)


@dataclass(frozen=True)
class ForbidRegion:
    """One located region of a forbid-partitioned source."""

    volume: str  # located volume name ("world" for none)
    volume_mm3: float
    fraction: float  # of the allowed volume (= of the activity)
    forbidden: bool


def forbid_partition(model: MacroModel, source: SourceSpec) -> list[ForbidRegion]:
    """Exact located-volume partition of a cylindrical source with ``Forbid``.

    Returns allowed and forbidden regions; the allowed fractions sum to 1.
    """
    if source.get("type") != "Volume" or source.get("shape") != "Cylinder":
        raise NotImplementedError("Forbid emulation supports cylindrical sources only")
    r = float(source.get("radius_mm"))
    hz = float(source.get("halfz_mm"))
    cx, cy, cz = source.get("centre_mm", (0.0, 0.0, 0.0))
    c = ZSector("source", cx, cy, 0.0, r, 0.0, 360.0, cz - hz, cz + hz)
    forbidden = {f.value for f in source.forbid}
    cands: list[tuple[int, ZSector, VolumeSpec]] = []
    for k, vol in enumerate(model.daughters("world")):
        if vol.name == "SPECThead":
            continue
        if vol.shape != "cylinder":
            # must not overlap the source at all
            raise NotImplementedError(f"{vol.name}: non-cylinder world daughter")
        clipped = _clip_to_source(zsector_of(vol), c)
        if clipped is None:
            continue
        for dvol in model.daughters(vol.name):
            # daughters inside the source region would split the region further
            dz = zsector_of(_as_world(dvol, vol))
            if _clip_to_source(dz, c) is not None:
                raise NotImplementedError(f"{dvol.name}: daughter inside the source")
        cands.append((k, clipped, vol))
    unknown = forbidden - {v.name for _, _, v in cands}
    regions: list[ForbidRegion] = []
    allowed_total = 0.0
    raw: list[tuple[str, float, bool]] = []
    for i, (_, a, vol) in enumerate(cands):
        later = [b for _, b, _ in cands[i + 1 :]]
        if any(_rel(a, b) in ("a_in_b", "equal") for b in later):
            v = 0.0
        else:
            inside = [b for b in later if _rel(a, b) == "b_in_a"]
            v = a.volume() - (_union_volume(inside) if inside else 0.0)
        raw.append((vol.name, v, vol.name in forbidden))
    world_v = (
        c.volume() - _union_volume([a for _, a, _ in cands]) if cands else c.volume()
    )
    raw.append(("world", world_v, "world" in forbidden))
    for _name, v, forb in raw:
        if not forb:
            allowed_total += v
    if allowed_total <= 0:
        raise ValueError(f"{source.name}: the whole source volume is forbidden")
    for name, v, forb in raw:
        if v <= _EPS:
            continue
        regions.append(ForbidRegion(name, v, 0.0 if forb else v / allowed_total, forb))
    for name in sorted(unknown):  # forbidden volumes not intersecting the source
        regions.append(ForbidRegion(name, 0.0, 0.0, True))
    return regions


def _as_world(dvol: VolumeSpec, mother: VolumeSpec) -> VolumeSpec:
    """Copy of a cylinder daughter re-expressed as a world daughter."""
    from dataclasses import replace

    from inveon.spect.legacy import Cited

    mt = (0.0, 0.0, 0.0) if mother.translation is None else mother.translation.value
    dt = (0.0, 0.0, 0.0) if dvol.translation is None else dvol.translation.value
    if dvol.shape != "cylinder":
        raise NotImplementedError(f"{dvol.name}: non-cylinder daughter")
    t = tuple(a + b for a, b in zip(mt, dt, strict=True))
    return replace(dvol, mother="world", translation=Cited(t, dvol.inserted_at))
