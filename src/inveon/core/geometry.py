"""Builders for OpenGATE volumes from legacy GATE-style specifications.

Legacy macros give *full* lengths (``setXLength``, ``setHeight``), a rotation
as axis + angle, a mother and a material that defaults to ``Vacuum`` when
``setMaterial`` is absent (specification SH-4). OpenGATE 10.1.2 uses full
lengths for ``Box`` (``size``) but half lengths for ``Tubs``/``Cons``/``Trd``
(``dz``, ``dx1`` ...), and its default material is ``G4_AIR``. The helpers
here hide those differences. Lengths are in **mm**, angles in **degrees**.

Each builder returns the opengate volume it added, so modality code can keep
references. Repeated placements (cubicArray, ring) are expressed with
:func:`set_placements`, using transforms from :mod:`inveon.core.transforms`;
opengate then creates one ``G4PVPlacement`` per transform with copy number
equal to the list index (same order as legacy GATE copy numbers).

Overlap check
-------------
:func:`run_overlap_check` initialises Geant4 (no event loop) and calls
``G4PVPlacement::CheckOverlaps`` on every placement through an opengate
``user_hook_after_init``. ``CheckOverlaps`` returns only a boolean; the
details (other volume, local point, overlap depth) exist only as the text of
the Geant4 warning ``GeomVol1002``, which opengate forwards to its loguru
logger. The hook captures those messages and parses them into
:class:`OverlapRecord` objects; anything that cannot be parsed is kept as raw
text. Parametrised and image volumes are skipped (reported in
``skipped``) because they are not ``G4PVPlacement``.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import ArrayLike

from . import units
from .compat import hook_log_get, hook_log_set, release_unstarted_image_solids
from .materials import DEFAULT_MATERIAL
from .transforms import Transform, legacy_rotation

__all__ = [
    "GATE_TRPD_DEFAULT_BOX_POSITION_MM",
    "GATE_TRPD_DEFAULT_BOX_SIZE_MM",
    "OverlapRecord",
    "OverlapReport",
    "Rotation",
    "add_box",
    "add_cone",
    "add_sphere",
    "add_trpd",
    "add_tube",
    "apply_placement",
    "make_trpd",
    "parse_overlap_message",
    "resolve_rotation",
    "run_overlap_check",
    "set_placements",
    "trd_contains",
]

log = logging.getLogger(__name__)

#: ``None`` (identity), ``(axis, angle_deg)`` (legacy setRotationAxis/Angle)
#: or a 3x3 active rotation matrix.
Rotation = Any

#: GateTrpd default extruded-box full lengths and position (GATE v7.0
#: ``GateTrpd.cc`` default constructor: all 1.0 cm) [v7.0 proxy]. The Inveon
#: macros set the box lengths to 0.1 mm but never its position (SP-2, F-SP5).
GATE_TRPD_DEFAULT_BOX_SIZE_MM: tuple[float, float, float] = (10.0, 10.0, 10.0)
GATE_TRPD_DEFAULT_BOX_POSITION_MM: tuple[float, float, float] = (10.0, 10.0, 10.0)


def resolve_rotation(rotation: Rotation) -> np.ndarray:
    """Active 3x3 rotation matrix from ``None``, ``(axis, angle_deg)`` or a matrix."""
    if rotation is None:
        return np.eye(3)
    if isinstance(rotation, tuple) and len(rotation) == 2 and np.ndim(rotation[1]) == 0:
        axis, angle = rotation
        return legacy_rotation(axis, float(angle))
    R = np.asarray(rotation, dtype=float)
    if R.shape != (3, 3):
        raise ValueError("rotation must be None, (axis, angle_deg) or a 3x3 matrix")
    return R


def apply_placement(
    volume: Any,
    *,
    mother: str = "world",
    translation_mm: ArrayLike = (0.0, 0.0, 0.0),
    rotation: Rotation = None,
    material: str | None = None,
) -> Any:
    """Set mother, translation (mm), legacy rotation and material of a volume.

    ``material=None`` applies the legacy default ``Vacuum`` (SH-4), not the
    opengate default ``G4_AIR``.
    """
    volume.mother = mother
    t = np.asarray(translation_mm, dtype=float).reshape(3)
    volume.translation = list(t * units.mm)
    volume.rotation = resolve_rotation(rotation)
    if material is None:
        log.debug(
            "volume %s: no material given, legacy default %s",
            volume.name,
            DEFAULT_MATERIAL,
        )
        material = DEFAULT_MATERIAL
    volume.material = material
    return volume


def set_placements(volume: Any, transforms: Sequence[Transform]) -> Any:
    """Place ``volume`` once per transform (repeater); copy number = list index.

    ``transforms`` are in the mother frame, in mm, e.g. from
    :func:`inveon.core.transforms.cubic_array_transforms` or
    :func:`~inveon.core.transforms.ring_transforms`.
    """
    if not transforms:
        raise ValueError("at least one transform is required")
    volume.translation = [list(t.translation * units.mm) for t in transforms]
    volume.rotation = [np.asarray(t.rotation, dtype=float) for t in transforms]
    return volume


def _add(sim: Any, kind: str, name: str) -> Any:
    return sim.add_volume(kind, name)


def add_box(
    sim: Any,
    name: str,
    size_mm: ArrayLike,
    *,
    mother: str = "world",
    translation_mm: ArrayLike = (0.0, 0.0, 0.0),
    rotation: Rotation = None,
    material: str | None = None,
) -> Any:
    """Legacy ``box`` with full lengths ``(x, y, z)`` in mm."""
    vol = _add(sim, "Box", name)
    vol.size = list(np.asarray(size_mm, dtype=float).reshape(3) * units.mm)
    return apply_placement(
        vol,
        mother=mother,
        translation_mm=translation_mm,
        rotation=rotation,
        material=material,
    )


def add_tube(
    sim: Any,
    name: str,
    rmin_mm: float,
    rmax_mm: float,
    height_mm: float,
    *,
    phi_start_deg: float = 0.0,
    delta_phi_deg: float = 360.0,
    mother: str = "world",
    translation_mm: ArrayLike = (0.0, 0.0, 0.0),
    rotation: Rotation = None,
    material: str | None = None,
) -> Any:
    """Legacy ``cylinder``: ``setRmin/setRmax/setHeight`` (full height) in mm."""
    vol = _add(sim, "Tubs", name)
    vol.rmin = float(rmin_mm) * units.mm
    vol.rmax = float(rmax_mm) * units.mm
    vol.dz = 0.5 * float(height_mm) * units.mm
    vol.sphi = float(phi_start_deg) * units.deg
    vol.dphi = float(delta_phi_deg) * units.deg
    return apply_placement(
        vol,
        mother=mother,
        translation_mm=translation_mm,
        rotation=rotation,
        material=material,
    )


def add_cone(
    sim: Any,
    name: str,
    rmin1_mm: float,
    rmax1_mm: float,
    rmin2_mm: float,
    rmax2_mm: float,
    height_mm: float,
    *,
    phi_start_deg: float = 0.0,
    delta_phi_deg: float = 360.0,
    mother: str = "world",
    translation_mm: ArrayLike = (0.0, 0.0, 0.0),
    rotation: Rotation = None,
    material: str | None = None,
) -> Any:
    """Legacy ``cone``: radii at -h/2 (``1``) and +h/2 (``2``), full height, mm."""
    vol = _add(sim, "Cons", name)
    vol.rmin1 = float(rmin1_mm) * units.mm
    vol.rmax1 = float(rmax1_mm) * units.mm
    vol.rmin2 = float(rmin2_mm) * units.mm
    vol.rmax2 = float(rmax2_mm) * units.mm
    vol.dz = 0.5 * float(height_mm) * units.mm
    vol.sphi = float(phi_start_deg) * units.deg
    vol.dphi = float(delta_phi_deg) * units.deg
    return apply_placement(
        vol,
        mother=mother,
        translation_mm=translation_mm,
        rotation=rotation,
        material=material,
    )


def add_sphere(
    sim: Any,
    name: str,
    rmin_mm: float,
    rmax_mm: float,
    *,
    mother: str = "world",
    translation_mm: ArrayLike = (0.0, 0.0, 0.0),
    rotation: Rotation = None,
    material: str | None = None,
) -> Any:
    """Legacy ``sphere`` (full sphere, ``setRmin/setRmax``) in mm."""
    vol = _add(sim, "Sphere", name)
    vol.rmin = float(rmin_mm) * units.mm
    vol.rmax = float(rmax_mm) * units.mm
    return apply_placement(
        vol,
        mother=mother,
        translation_mm=translation_mm,
        rotation=rotation,
        material=material,
    )


def make_trpd(
    name: str,
    x1_mm: float,
    y1_mm: float,
    x2_mm: float,
    y2_mm: float,
    z_mm: float,
    *,
    box_size_mm: ArrayLike = GATE_TRPD_DEFAULT_BOX_SIZE_MM,
    box_position_mm: ArrayLike = GATE_TRPD_DEFAULT_BOX_POSITION_MM,
) -> Any:
    """Create (but do not add) a legacy ``trpd`` = ``G4Trd`` minus a box.

    Arguments are GATE's *full* lengths (``setX1Length`` ... ``setZLength``,
    ``setX/Y/ZBoxLength``) and the box centre (``setX/Y/ZBoxPos``) in mm.
    ``x1, y1`` are at ``-z/2``, ``x2, y2`` at ``+z/2``. The opengate
    ``TrdVolume`` takes **half** lengths (``dx1 = x1/2`` ... ``dz = z/2``,
    ``opengate/geometry/solids.py`` ``TrdSolid``), exactly as GateTrpd passes
    them to ``G4Trd``. The subtraction is built with
    ``opengate.geometry.volumes.subtract_volumes`` at ``box_position_mm`` with
    identity rotation, as in ``GateTrpd::ConstructOwnSolidAndLogicalVolume``
    [v7.0 proxy]. The default box position (10, 10, 10) mm is GATE's
    default, which the Inveon macros never override (SP-2).
    """
    from opengate.geometry.volumes import BoxVolume, TrdVolume, subtract_volumes

    trd = TrdVolume(name=f"{name}_trd")
    trd.dx1 = 0.5 * float(x1_mm) * units.mm
    trd.dx2 = 0.5 * float(x2_mm) * units.mm
    trd.dy1 = 0.5 * float(y1_mm) * units.mm
    trd.dy2 = 0.5 * float(y2_mm) * units.mm
    trd.dz = 0.5 * float(z_mm) * units.mm
    box = BoxVolume(name=f"{name}_box")
    box.size = list(np.asarray(box_size_mm, dtype=float).reshape(3) * units.mm)
    pos = list(np.asarray(box_position_mm, dtype=float).reshape(3) * units.mm)
    return subtract_volumes(trd, box, translation=pos, new_name=name)


def add_trpd(
    sim: Any,
    name: str,
    x1_mm: float,
    y1_mm: float,
    x2_mm: float,
    y2_mm: float,
    z_mm: float,
    *,
    box_size_mm: ArrayLike = GATE_TRPD_DEFAULT_BOX_SIZE_MM,
    box_position_mm: ArrayLike = GATE_TRPD_DEFAULT_BOX_POSITION_MM,
    mother: str = "world",
    translation_mm: ArrayLike = (0.0, 0.0, 0.0),
    rotation: Rotation = None,
    material: str | None = None,
) -> Any:
    """:func:`make_trpd`, added to ``sim`` and placed (see :func:`apply_placement`)."""
    vol = make_trpd(
        name,
        x1_mm,
        y1_mm,
        x2_mm,
        y2_mm,
        z_mm,
        box_size_mm=box_size_mm,
        box_position_mm=box_position_mm,
    )
    sim.add_volume(vol)
    return apply_placement(
        vol,
        mother=mother,
        translation_mm=translation_mm,
        rotation=rotation,
        material=material,
    )


def trd_contains(
    point_mm: ArrayLike,
    x1_mm: float,
    y1_mm: float,
    x2_mm: float,
    y2_mm: float,
    z_mm: float,
) -> bool:
    """True if a local point lies inside (or on) a G4Trd given by GATE full lengths.

    Pure-numpy helper used to decide whether the trpd box removes material
    (finding F-SP5).
    """
    x, y, z = np.asarray(point_mm, dtype=float).reshape(3)
    hz = 0.5 * z_mm
    if abs(z) > hz:
        return False
    f = (z + hz) / z_mm  # 0 at -z/2, 1 at +z/2
    hx = 0.5 * (x1_mm + f * (x2_mm - x1_mm))
    hy = 0.5 * (y1_mm + f * (y2_mm - y1_mm))
    return bool(abs(x) <= hx and abs(y) <= hy)


# --------------------------------------------------------------------------
# overlap check
# --------------------------------------------------------------------------

_LENGTH_UNITS_MM = {
    "fm": 1e-12,
    "nm": 1e-6,
    "um": 1e-3,
    "mum": 1e-3,
    "mm": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "km": 1e6,
}
_RE_MOTHER = re.compile(
    r"Overlap is detected for volume (?P<vol>\S+?)(?::(?P<copy>\d+))? \((?P<solid>\w+)\)"
    r" with its mother volume (?P<other>\S+) \("
)
_RE_SIBLING = re.compile(
    r"Overlap is detected for volume (?P<vol>\S+?)(?::(?P<copy>\d+))? \((?P<solid>\w+)\)"
    r" with (?P<other>\S+?)(?::(?P<ocopy>\d+))? \("
)
#: Geant4 ``G4PVPlacement::CheckOverlaps`` form for a sibling that lies wholly
#: inside the checked volume ("... apparently fully encapsulating volume ...
#: at the same level !").
_RE_ENCAPS = re.compile(
    r"Overlap is detected for volume (?P<vol>\S+?)(?::(?P<copy>\d+))? \((?P<solid>\w+)\)"
    r"\s+apparently fully encapsulating volume (?P<other>\S+?)(?::(?P<ocopy>\d+))? \("
)
_RE_DEPTH = re.compile(r"by (?:at least:? )?(?P<val>[-+0-9.eE]+) ?(?P<unit>[a-zA-Z]+)")


@dataclass(frozen=True)
class OverlapRecord:
    """One overlap reported by Geant4 (``GeomVol1002``)."""

    volume: str
    copy_number: int | None
    #: "mother", "sibling", "encapsulates" (the checked volume wholly contains
    #: the sibling ``other``) or "unparsed"
    kind: str
    other: str | None
    depth_mm: float | None
    message: str


@dataclass
class OverlapReport:
    """Result of :func:`run_overlap_check`."""

    checked: dict[str, bool] = field(default_factory=dict)
    overlaps: list[OverlapRecord] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    parameters: dict[str, Any] = field(default_factory=dict)

    @property
    def overlapping_volumes(self) -> set[str]:
        """Names of physical volumes whose check returned true."""
        return {k for k, v in self.checked.items() if v}

    def pairs(self) -> set[tuple[str, str | None, str]]:
        """``{(volume, other, kind)}`` for set comparisons in tests (T-OVERLAP)."""
        return {(r.volume, r.other, r.kind) for r in self.overlaps}

    def to_dict(self) -> dict[str, Any]:
        """JSON-compatible form (stored as an artefact by the modality runs)."""
        return {
            "parameters": dict(self.parameters),
            "checked": dict(self.checked),
            "skipped": list(self.skipped),
            "overlaps": [r.__dict__.copy() for r in self.overlaps],
        }


def parse_overlap_message(message: str) -> OverlapRecord:
    """Parse the text of a Geant4 ``GeomVol1002`` warning."""
    depth = None
    md = _RE_DEPTH.search(message)
    if md and md.group("unit") in _LENGTH_UNITS_MM:
        try:
            depth = float(md.group("val")) * _LENGTH_UNITS_MM[md.group("unit")]
        except ValueError:
            depth = None
    m = _RE_MOTHER.search(message)
    if m:
        return OverlapRecord(
            m.group("vol"),
            int(m.group("copy")) if m.group("copy") else None,
            "mother",
            m.group("other"),
            depth,
            message,
        )
    m = _RE_ENCAPS.search(message)
    if m:
        return OverlapRecord(
            m.group("vol"),
            int(m.group("copy")) if m.group("copy") else None,
            "encapsulates",
            m.group("other"),
            depth,
            message,
        )
    m = _RE_SIBLING.search(message)
    if m:
        return OverlapRecord(
            m.group("vol"),
            int(m.group("copy")) if m.group("copy") else None,
            "sibling",
            m.group("other"),
            depth,
            message,
        )
    return OverlapRecord("?", None, "unparsed", None, depth, message)


def _overlap_check_hook(simulation_engine: Any, arg: dict[str, Any]) -> None:
    """opengate ``user_hook_after_init``: run CheckOverlaps on all placements.

    Module-level so that it can be pickled when the simulation runs in a
    subprocess. Results go to ``simulation_engine.user_hook_log``.
    """
    from loguru import logger

    previous = arg.get("previous")
    if previous is not None:
        fn, fn_arg = previous
        fn(simulation_engine) if fn_arg is None else fn(simulation_engine, fn_arg)

    messages: list[str] = []

    def sink(msg: Any) -> None:
        text = str(msg.record["message"])
        if "GeomVol1002" in text or "Overlap is detected" in text:
            messages.append(text)

    handler = logger.add(sink, level="WARNING", format="{message}")
    checked: dict[str, bool] = {}
    skipped: list[str] = []
    raw: list[str] = []
    try:
        vm = simulation_engine.simulation.volume_manager
        world = simulation_engine.simulation.world.name
        for vol in vm.volumes.values():
            if vol.name == world:
                continue
            for pv in getattr(vol, "g4_physical_volumes", []) or []:
                if not hasattr(pv, "CheckOverlaps"):
                    skipped.append(f"{vol.name} ({type(pv).__name__})")
                    continue
                name = f"{pv.GetName()}:{pv.GetCopyNo()}"
                messages.clear()
                checked[name] = bool(
                    pv.CheckOverlaps(
                        int(arg["resolution"]),
                        float(arg["tolerance"]),
                        True,
                        int(arg["max_errors"]),
                    )
                )
                raw.extend(messages)
            if not getattr(vol, "g4_physical_volumes", None):
                skipped.append(f"{vol.name} (no placement)")
    finally:
        logger.remove(handler)
    release_unstarted_image_solids(simulation_engine)
    hook_log_set(
        simulation_engine,
        "inveon_overlap_check",
        {"checked": checked, "skipped": skipped, "messages": raw},
    )


def run_overlap_check(
    sim: Any,
    *,
    resolution: int = 10000,
    tolerance_mm: float = 0.0,
    max_errors: int = 1,
    start_new_process: bool = True,
) -> OverlapReport:
    """Initialise the geometry once and report all volume overlaps.

    ``sim`` must have its geometry (and anything required for
    initialisation, e.g. physics) defined. The simulation is initialised with
    ``init_only=True`` (no events) and opengate's placement-time check is
    disabled for this call to avoid duplicate messages; both settings are
    restored afterwards. ``resolution`` is the number of surface points per
    volume, ``max_errors`` the number of reports per volume
    (``G4PVPlacement::CheckOverlaps(res, tol, verbose, maxErr)``).

    Geant4 can be initialised only once per process. With
    ``start_new_process=True`` (default) the check runs in a subprocess and
    the same ``sim`` can afterwards be run normally (again with
    ``start_new_process=True`` if anything else ran Geant4 in this process).
    """
    saved = (
        sim.init_only,
        sim.check_volumes_overlap,
        sim.user_hook_after_init,
        sim.user_hook_after_init_arg,
    )
    previous = None if saved[2] is None else (saved[2], saved[3])
    params = {
        "resolution": int(resolution),
        "tolerance": float(tolerance_mm) * units.mm,
        "max_errors": int(max_errors),
        "previous": previous,
    }
    sim.init_only = True
    sim.check_volumes_overlap = False
    sim.user_hook_after_init = _overlap_check_hook
    sim.user_hook_after_init_arg = params
    try:
        sim.run(start_new_process=start_new_process)
    finally:
        (
            sim.init_only,
            sim.check_volumes_overlap,
            sim.user_hook_after_init,
            sim.user_hook_after_init_arg,
        ) = saved
    data = hook_log_get(sim, "inveon_overlap_check")
    report = OverlapReport(
        checked=dict(data["checked"]),
        overlaps=[parse_overlap_message(m) for m in data["messages"]],
        skipped=list(data["skipped"]),
        parameters={
            "resolution": int(resolution),
            "tolerance_mm": float(tolerance_mm),
            "max_errors": int(max_errors),
        },
    )
    log.info(
        "overlap check: %d placements checked, %d overlapping, %d skipped",
        len(report.checked),
        len(report.overlapping_volumes),
        len(report.skipped),
    )
    return report
