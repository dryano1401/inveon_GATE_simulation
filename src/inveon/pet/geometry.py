"""PET-1: Inveon PET volume tree, built exactly as written in ``inveonPET.mac``.

World daughters in legacy insertion order: ``cylindricalPET``, ``carter``,
``carter2``, (phantom, ``inveonPET.mac:209``), ``BED`` (``:215``). Inside:
``cylindricalPET`` > ``head`` (ring x16) > ``block`` (cubicArray 1x1x4) >
``lightguide1..4``, ``crystal`` (cubicArray 1x20x20) > ``LSO``, ``BACK``.

The anomalies F-PET1..F-PET5 are reproduced, not corrected (D-005):

* F-PET1 ``head`` protrudes from ``cylindricalPET``; ``block`` from ``head``.
* F-PET2 ``BACK`` (lead) is placed at x = +10 mm in ``crystal`` whose
  half-length in x is 5 mm: it lies *wholly outside its mother*. Geant4
  (11.4.3 via opengate 10.1.2) builds this placement without error; the
  overlap check reports it (expected finding). Because the navigator only
  enters a daughter from inside its mother, no track can ever be located in
  ``BACK``: the lead backing is absent from the transported geometry, as it
  was in legacy GATE (same Geant4 placement semantics).
* F-PET3 light guides (0.1 / 1 / 1 / 1 mm) overlap the outer crystal rows.
* F-PET4 ``carter``/``carter2`` intersect the ends of ``cylindricalPET``.
* F-PET5 ``BED`` is polyethylene and transported.

Geometry variants (``pet.geometry_variant``):

* ``v1_1`` (default): the shipped v1.1 ``inveonPET.mac`` as written, above.
* ``archive_2012_07`` (opt-in, not a legacy v1.1 geometry): the early
  geometry of the July 2012 Na-22 sensitivity cluster-split macros of the
  older model package (``constants.A12_*``, ``kind="archive"``; see
  ``project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md`` section 10): only
  ``cylindricalPET`` > ``head`` (10 x 31.8 x 127.8 mm at 85.5 mm, ring x16) >
  ``block`` (10 x 31.8 x 31.8 mm, cubicArray 1x1x4 at 31.8 mm) > ``crystal``
  (10 x 1.59 x 1.59 mm, cubicArray 1x20x20 at 1.59 mm) > ``LSO``. No
  ``carter``/``carter2``, no light guides, no ``BACK``, no ``BED``. Same
  hierarchy and copy numbering, so :mod:`inveon.pet.ids` applies unchanged.
  The heads protrude from ``cylindricalPET`` at their outer corners and in z
  (as F-PET1); nothing else overlaps.

Repeaters are explicit repeated placements (``translation``/``rotation``
lists, :func:`inveon.core.geometry.set_placements`) computed with
:mod:`inveon.core.transforms`, so the Geant4 copy number of each level equals
the legacy repeater copy number. Verified with a real run (opengate 10.1.2):
``PreStepUniqueVolumeID`` of a hit in LSO is the string
``"LSO-<world>_<cylindricalPET>_<head>_<block>_<crystal>_<LSO>"`` of copy
numbers from the world down, e.g. ``LSO-0_0_13_2_58_0`` = head 13, block 2,
crystal 58; :mod:`inveon.pet.ids` parses it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from inveon.core.geometry import add_box, add_tube, set_placements
from inveon.core.transforms import (
    Transform,
    cubic_array_transforms,
    ring_transforms,
)

from . import constants as pc

__all__ = [
    "DEFAULT_GEOMETRY_VARIANT",
    "DETECTOR_TREE",
    "GEOMETRY_VARIANTS",
    "DetectorVariant",
    "VolumeRow",
    "block_transforms",
    "build_bed",
    "build_pet_detector",
    "crystal_transforms",
    "get_variant",
    "head_transforms",
]


def head_transforms(variant: str = "v1_1") -> list[Transform]:
    """16 ring copies of ``head`` in the ``cylindricalPET`` frame (SH-3)."""
    v = get_variant(variant)
    return ring_transforms(v.head_ring_n, v.head_translation_mm)


def block_transforms(variant: str = "v1_1") -> list[Transform]:
    """4 cubicArray copies of ``block`` in the ``head`` frame."""
    v = get_variant(variant)
    return cubic_array_transforms(
        v.block_repeat_n,
        v.block_pitch_mm,
        Transform(translation=v.block_translation_mm),
    )


def crystal_transforms(variant: str = "v1_1") -> list[Transform]:
    """400 cubicArray copies of ``crystal`` in the ``block`` frame."""
    v = get_variant(variant)
    return cubic_array_transforms(
        v.crystal_repeat_n,
        v.crystal_pitch_mm,
        Transform(translation=v.crystal_translation_mm),
    )


@dataclass(frozen=True)
class VolumeRow:
    """One row of the PET-1 table (as written)."""

    name: str
    mother: str
    solid: str
    dims: tuple[float, ...]  # box: x, y, z; tube: rmin, rmax, height
    translation_mm: tuple[float, float, float]
    material: str
    copies: int


#: PET-1 table in legacy insertion order (BED is added by :func:`build_bed`).
DETECTOR_TREE: tuple[VolumeRow, ...] = (
    VolumeRow(
        "cylindricalPET",
        "world",
        "tube",
        (pc.CYL_RMIN_MM, pc.CYL_RMAX_MM, pc.CYL_HEIGHT_MM),
        (0.0, 0.0, 0.0),
        pc.CYL_MATERIAL,
        1,
    ),
    VolumeRow(
        "carter",
        "world",
        "tube",
        (pc.CARTER_RMIN_MM, pc.CARTER_RMAX_MM, pc.CARTER_HEIGHT_MM),
        (0.0, 0.0, pc.CARTER_Z_MM),
        pc.CARTER_MATERIAL,
        1,
    ),
    VolumeRow(
        "carter2",
        "world",
        "tube",
        (pc.CARTER2_RMIN_MM, pc.CARTER2_RMAX_MM, pc.CARTER2_HEIGHT_MM),
        (0.0, 0.0, pc.CARTER2_Z_MM),
        pc.CARTER2_MATERIAL,
        1,
    ),
    VolumeRow(
        "head",
        "cylindricalPET",
        "box",
        pc.HEAD_SIZE_MM,
        pc.HEAD_TRANSLATION_MM,
        pc.HEAD_MATERIAL,
        pc.N_HEADS,
    ),
    VolumeRow(
        "block",
        "head",
        "box",
        pc.BLOCK_SIZE_MM,
        (0.0, 0.0, 0.0),
        pc.BLOCK_MATERIAL,
        pc.N_BLOCKS,
    ),
    *(
        VolumeRow(name, "block", "box", size, t, mat, 1)
        for name, t, size, mat in pc.LIGHTGUIDES
    ),
    VolumeRow(
        "crystal",
        "block",
        "box",
        pc.CRYSTAL_SIZE_MM,
        (0.0, 0.0, 0.0),
        pc.CRYSTAL_MATERIAL,
        pc.N_CRYSTALS_PER_BLOCK,
    ),
    VolumeRow(
        "LSO",
        "crystal",
        "box",
        pc.LSO_SIZE_MM,
        pc.LSO_TRANSLATION_MM,
        pc.LSO_MATERIAL,
        1,
    ),
    VolumeRow(
        "BACK",
        "crystal",
        "box",
        pc.BACK_SIZE_MM,
        pc.BACK_TRANSLATION_MM,
        pc.BACK_MATERIAL,
        1,
    ),
)

BED_ROW = VolumeRow(
    "BED", "world", "box", pc.BED_SIZE_MM, pc.BED_TRANSLATION_MM, pc.BED_MATERIAL, 1
)

#: Archived early geometry (``archive_2012_07``), from the ``A12_*`` constants.
ARCHIVE_2012_07_TREE: tuple[VolumeRow, ...] = (
    VolumeRow(
        "cylindricalPET",
        "world",
        "tube",
        (pc.A12_CYL_RMIN_MM, pc.A12_CYL_RMAX_MM, pc.A12_CYL_HEIGHT_MM),
        pc.A12_CYL_TRANSLATION_MM,
        pc.A12_CYL_MATERIAL,
        1,
    ),
    VolumeRow(
        "head",
        "cylindricalPET",
        "box",
        pc.A12_HEAD_SIZE_MM,
        pc.A12_HEAD_TRANSLATION_MM,
        pc.A12_HEAD_MATERIAL,
        pc.A12_HEAD_RING_N,
    ),
    VolumeRow(
        "block",
        "head",
        "box",
        pc.A12_BLOCK_SIZE_MM,
        (0.0, 0.0, 0.0),
        pc.A12_BLOCK_MATERIAL,
        pc.A12_BLOCK_REPEAT_N[2],
    ),
    VolumeRow(
        "crystal",
        "block",
        "box",
        pc.A12_CRYSTAL_SIZE_MM,
        (0.0, 0.0, 0.0),
        pc.A12_CRYSTAL_MATERIAL,
        pc.A12_CRYSTAL_REPEAT_N[1] * pc.A12_CRYSTAL_REPEAT_N[2],
    ),
    VolumeRow(
        "LSO",
        "crystal",
        "box",
        pc.A12_LSO_SIZE_MM,
        pc.A12_LSO_TRANSLATION_MM,
        pc.A12_LSO_MATERIAL,
        1,
    ),
)


@dataclass(frozen=True)
class DetectorVariant:
    """One PET detector geometry: volume rows and repeater parameters."""

    name: str
    tree: tuple[VolumeRow, ...]
    head_ring_n: int
    head_translation_mm: tuple[float, float, float]
    block_repeat_n: tuple[int, int, int]
    block_pitch_mm: tuple[float, float, float]
    block_translation_mm: tuple[float, float, float]
    crystal_repeat_n: tuple[int, int, int]
    crystal_pitch_mm: tuple[float, float, float]
    crystal_translation_mm: tuple[float, float, float]
    lso_translation_mm: tuple[float, float, float]
    has_bed: bool
    description: str


DEFAULT_GEOMETRY_VARIANT = "v1_1"

#: name -> variant. ``v1_1`` is the model default (shipped ``inveonPET.mac``).
GEOMETRY_VARIANTS: dict[str, DetectorVariant] = {
    "v1_1": DetectorVariant(
        name="v1_1",
        tree=DETECTOR_TREE,
        head_ring_n=pc.HEAD_RING_N,
        head_translation_mm=pc.HEAD_TRANSLATION_MM,
        block_repeat_n=pc.BLOCK_REPEAT_N,
        block_pitch_mm=pc.BLOCK_PITCH_MM,
        block_translation_mm=pc.BLOCK_TRANSLATION_MM,
        crystal_repeat_n=pc.CRYSTAL_REPEAT_N,
        crystal_pitch_mm=pc.CRYSTAL_PITCH_MM,
        crystal_translation_mm=pc.CRYSTAL_TRANSLATION_MM,
        lso_translation_mm=pc.LSO_TRANSLATION_MM,
        has_bed=True,
        description="shipped v1.1 PET/mac/inveonPET.mac as written (default)",
    ),
    "archive_2012_07": DetectorVariant(
        name="archive_2012_07",
        tree=ARCHIVE_2012_07_TREE,
        head_ring_n=pc.A12_HEAD_RING_N,
        head_translation_mm=pc.A12_HEAD_TRANSLATION_MM,
        block_repeat_n=pc.A12_BLOCK_REPEAT_N,
        block_pitch_mm=pc.A12_BLOCK_PITCH_MM,
        block_translation_mm=pc.A12_BLOCK_TRANSLATION_MM,
        crystal_repeat_n=pc.A12_CRYSTAL_REPEAT_N,
        crystal_pitch_mm=pc.A12_CRYSTAL_PITCH_MM,
        crystal_translation_mm=pc.A12_CRYSTAL_TRANSLATION_MM,
        lso_translation_mm=pc.A12_LSO_TRANSLATION_MM,
        has_bed=False,
        description=(
            "early geometry of the archived July 2012 Na-22 sensitivity macros "
            "(older model package; not the v1.1 model)"
        ),
    ),
}


def get_variant(name: str) -> DetectorVariant:
    """The :class:`DetectorVariant` called ``name`` (``ValueError`` if unknown)."""
    try:
        return GEOMETRY_VARIANTS[name]
    except KeyError:
        raise ValueError(
            f"unknown PET geometry variant {name!r}; known: {sorted(GEOMETRY_VARIANTS)}"
        ) from None


def _add_row(sim: Any, row: VolumeRow) -> Any:
    if row.solid == "tube":
        rmin, rmax, h = row.dims
        return add_tube(
            sim,
            row.name,
            rmin,
            rmax,
            h,
            mother=row.mother,
            translation_mm=row.translation_mm,
            material=row.material,
        )
    return add_box(
        sim,
        row.name,
        row.dims,
        mother=row.mother,
        translation_mm=row.translation_mm,
        material=row.material,
    )


def build_pet_detector(sim: Any, variant: str = "v1_1") -> dict[str, Any]:
    """Add the PET-1 detector volumes (without BED); returns ``{name: volume}``."""
    v = get_variant(variant)
    vols: dict[str, Any] = {}
    for row in v.tree:
        vols[row.name] = _add_row(sim, row)
    set_placements(vols["head"], head_transforms(variant))
    set_placements(vols["block"], block_transforms(variant))
    set_placements(vols["crystal"], crystal_transforms(variant))
    return vols


def build_bed(sim: Any) -> Any:
    """Add ``BED`` (``inveonPET.mac:215-221``, F-PET5)."""
    return _add_row(sim, BED_ROW)
