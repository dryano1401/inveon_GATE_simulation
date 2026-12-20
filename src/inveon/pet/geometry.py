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
    "DETECTOR_TREE",
    "VolumeRow",
    "block_transforms",
    "build_bed",
    "build_pet_detector",
    "crystal_transforms",
    "head_transforms",
]


def head_transforms() -> list[Transform]:
    """16 ring copies of ``head`` in the ``cylindricalPET`` frame (SH-3)."""
    return ring_transforms(pc.HEAD_RING_N, pc.HEAD_TRANSLATION_MM)


def block_transforms() -> list[Transform]:
    """4 cubicArray copies of ``block`` in the ``head`` frame."""
    return cubic_array_transforms(
        pc.BLOCK_REPEAT_N,
        pc.BLOCK_PITCH_MM,
        Transform(translation=pc.BLOCK_TRANSLATION_MM),
    )


def crystal_transforms() -> list[Transform]:
    """400 cubicArray copies of ``crystal`` in the ``block`` frame."""
    return cubic_array_transforms(
        pc.CRYSTAL_REPEAT_N,
        pc.CRYSTAL_PITCH_MM,
        Transform(translation=pc.CRYSTAL_TRANSLATION_MM),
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


def build_pet_detector(sim: Any) -> dict[str, Any]:
    """Add the PET-1 detector volumes (without BED); returns ``{name: volume}``."""
    vols: dict[str, Any] = {}
    for row in DETECTOR_TREE:
        vols[row.name] = _add_row(sim, row)
    set_placements(vols["head"], head_transforms())
    set_placements(vols["block"], block_transforms())
    set_placements(vols["crystal"], crystal_transforms())
    return vols


def build_bed(sim: Any) -> Any:
    """Add ``BED`` (``inveonPET.mac:215-221``, F-PET5)."""
    return _add_row(sim, BED_ROW)
