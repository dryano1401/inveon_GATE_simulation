"""PET-2: legacy identifiers <-> opengate copy numbers, analytic crystal centres.

Legacy ``cylindricalPET`` system IDs (GATE output ``rsectorID``,
``moduleID``, ``submoduleID``, ``crystalID``, ``layerID``):

* ``rsectorID`` = ring copy of ``head`` (0..15, SH-3),
* ``moduleID``  = cubicArray copy of ``block`` (0..3, increasing z),
* ``submoduleID`` = 0 (no submodule level is attached),
* ``crystalID`` = cubicArray copy of ``crystal`` = ``iy + 20*iz`` (0..399),
* ``layerID`` = 0 (single layer ``LSO``).

The port builds every repeater as repeated placements whose Geant4 copy
number is the legacy copy number (:mod:`inveon.pet.geometry`), so the map is
the identity on the copy numbers of the levels ``head/block/crystal``; this
module makes it explicit, parses opengate's ``PreStepUniqueVolumeID``
strings, provides the inverse, a flat index ``0..25599`` and the table of all
25 600 crystal centres computed analytically from PET-1 (no Geant4).
"""

# Unit suffixes (Bq, keV, MeV) and legacy GATE branch names (rsectorID, ...)
# keep their conventional case (N803/N815 ignored in pyproject.toml).

from __future__ import annotations

from typing import NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

from inveon.core.transforms import chain_positions

from . import constants as pc
from .geometry import (
    block_transforms,
    crystal_transforms,
    get_variant,
    head_transforms,
)

__all__ = [
    "LegacyID",
    "crystal_centres",
    "flat_index",
    "flat_index_inverse",
    "legacy_ids",
    "legacy_ids_inverse",
    "parse_unique_volume_ids",
]

#: Depth (index in the copy-number array, world = 0) of each level.
DEPTH_WORLD, DEPTH_CYL, DEPTH_HEAD, DEPTH_BLOCK, DEPTH_CRYSTAL, DEPTH_LSO = range(6)


class LegacyID(NamedTuple):
    """GATE ``cylindricalPET`` identifiers of one crystal."""

    rsectorID: int
    moduleID: int
    submoduleID: int
    crystalID: int
    layerID: int


def parse_unique_volume_ids(ids: ArrayLike) -> NDArray[np.int64]:
    """Parse opengate ``PreStepUniqueVolumeID`` strings to copy-number arrays.

    ``"LSO-0_0_13_2_58_0"`` -> ``[0, 0, 13, 2, 58, 0]`` (world first). Returns
    an ``(N, 6)`` int64 array; raises ``ValueError`` for any string that is not
    an ``LSO`` volume ID of depth 6.
    """
    arr = np.asarray(ids)
    if arr.ndim == 0:
        arr = arr.reshape(1)
    uniq, inv = np.unique(arr.astype(str), return_inverse=True)
    table = np.empty((len(uniq), 6), dtype=np.int64)
    for i, s in enumerate(uniq):
        name, _, nums = s.rpartition("-")
        parts = nums.split("_")
        if name != pc.SENSITIVE_VOLUME or len(parts) != 6:
            raise ValueError(f"not an LSO unique volume ID: {s!r}")
        table[i] = [int(p) for p in parts]
    return table[inv.reshape(-1)]


def legacy_ids(
    head_copy: ArrayLike, block_copy: ArrayLike, crystal_copy: ArrayLike
) -> dict[str, NDArray[np.int64]]:
    """Copy numbers of ``head/block/crystal`` -> legacy ID columns.

    Vectorised; validates ranges. Returns a dict with the five legacy
    columns.
    """
    h = np.asarray(head_copy, dtype=np.int64)
    b = np.asarray(block_copy, dtype=np.int64)
    c = np.asarray(crystal_copy, dtype=np.int64)
    if np.any((h < 0) | (h >= pc.N_HEADS)):
        raise ValueError("head copy number out of range")
    if np.any((b < 0) | (b >= pc.N_BLOCKS)):
        raise ValueError("block copy number out of range")
    if np.any((c < 0) | (c >= pc.N_CRYSTALS_PER_BLOCK)):
        raise ValueError("crystal copy number out of range")
    zeros = np.zeros_like(h)
    return {
        "rsectorID": h.copy(),
        "moduleID": b.copy(),
        "submoduleID": zeros,
        "crystalID": c.copy(),
        "layerID": zeros.copy(),
    }


def legacy_ids_inverse(
    rsectorID: ArrayLike,
    moduleID: ArrayLike,
    crystalID: ArrayLike,
    submoduleID: ArrayLike = 0,
    layerID: ArrayLike = 0,
) -> tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64]]:
    """Legacy IDs -> ``(head_copy, block_copy, crystal_copy)``."""
    if np.any(np.asarray(submoduleID) != 0) or np.any(np.asarray(layerID) != 0):
        raise ValueError("submoduleID and layerID must be 0 in the Inveon PET model")
    ids = legacy_ids(rsectorID, moduleID, crystalID)
    return ids["rsectorID"], ids["moduleID"], ids["crystalID"]


def flat_index(
    rsectorID: ArrayLike, moduleID: ArrayLike, crystalID: ArrayLike
) -> NDArray[np.int64]:
    """``crystalID + 400*(moduleID + 4*rsectorID)`` in ``0..25599``."""
    ids = legacy_ids(rsectorID, moduleID, crystalID)
    return ids["crystalID"] + pc.N_CRYSTALS_PER_BLOCK * (
        ids["moduleID"] + pc.N_BLOCKS * ids["rsectorID"]
    )


def flat_index_inverse(index: ArrayLike) -> LegacyID:
    """Inverse of :func:`flat_index` (arrays allowed)."""
    i = np.asarray(index, dtype=np.int64)
    if np.any((i < 0) | (i >= pc.N_CRYSTALS_TOTAL)):
        raise ValueError("flat crystal index out of range")
    c = i % pc.N_CRYSTALS_PER_BLOCK
    b = (i // pc.N_CRYSTALS_PER_BLOCK) % pc.N_BLOCKS
    h = i // (pc.N_CRYSTALS_PER_BLOCK * pc.N_BLOCKS)
    z = np.zeros_like(i)
    return LegacyID(h, b, z, c, z)


def crystal_centres(variant: str = "v1_1") -> NDArray[np.float64]:
    """World centres (mm) of all 25 600 LSO elements, row = :func:`flat_index`.

    Analytic: ``cylindricalPET`` (identity) @ head ring copy @ block copy @
    crystal copy @ LSO placement, all from PET-1 (or the chosen
    ``pet.geometry_variant``) via :mod:`inveon.core.transforms` (no Geant4).
    """
    rows = chain_positions(
        [
            head_transforms(variant),
            block_transforms(variant),
            crystal_transforms(variant),
        ]
    )
    lso = np.asarray(get_variant(variant).lso_translation_mm, dtype=float)
    out = np.empty((len(rows), 3))
    for k, (_, t) in enumerate(rows):
        out[k] = t.apply(lso)
    return out
