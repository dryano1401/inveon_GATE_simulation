"""Legacy SPECT identifiers ↔ opengate copy numbers (SP-4, OUT-1).

Legacy GATE ``SPECThead`` system (``template_1MGP10.mac:110-111``): the
``crystal`` level is attached to ``module`` and the ``pixel`` level to
``pixel``; ``headID`` is the copy number of the ``SPECThead`` ring copy. The
legacy IDs are therefore the copy numbers

* ``headID``    = ring copy of ``SPECThead`` (0, 1),
* ``crystalID`` = cubicArray copy of ``module`` = ``my + 3*mz`` (0-8),
* ``pixelID``   = cubicArray copy of ``pixel``  = ``py + 24*pz`` (0-575),

and opengate places repeated volumes with copy number = list index in the
same order (SH-3). opengate writes the touchable history of a hit in
``PreStepUniqueVolumeID`` as ``"<name>_rep_<copy>-<c0>_<c1>_..._<cn>"`` where
``c0`` is the world and ``c1..cn`` the copy numbers from the world daughter
down to the hit volume (verified on opengate 10.1.2 with a repeated
head/module/pixel tree). :func:`copies_from_unique_volume_id` parses it.

The GateMonitor image layout (SP-7a): ``row = 24*(crystalID // 3) +
pixelID // 24`` (head-frame z index), ``col = 24*(crystalID % 3) + pixelID %
24`` (head-frame y index). Both maps and the analytic pixel-centre table are
pure functions; the bijection and Geant4-centre tests are in
``tests/unit/test_spect_ids.py`` and ``tests/geometry/test_spect_geant4.py``.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray

from .geometry import GeometryOverrides, world_transforms
from .legacy import MacroModel

__all__ = [
    "N_CRYSTALS",
    "N_PIXELS_PER_CRYSTAL",
    "N_PIXELS_PER_HEAD",
    "copies_from_unique_volume_id",
    "flat_index",
    "from_flat_index",
    "ids_from_row_col",
    "pixel_centre_table",
    "row_col",
]

# Counts follow from the crystal macros (module cubicArray 1x3x3,
# 1MGP10_pixelatedcrystal.mac:46-49; pixel cubicArray 1x24x24, :60-63);
# pixel_centre_table() checks them against the interpreted model.
N_CRYSTALS = 9
N_PIXELS_SIDE = 24
N_PIXELS_PER_CRYSTAL = N_PIXELS_SIDE * N_PIXELS_SIDE
N_PIXELS_PER_HEAD = N_CRYSTALS * N_PIXELS_PER_CRYSTAL
IMAGE_SIDE = 3 * N_PIXELS_SIDE


def row_col(
    crystal_id: ArrayLike, pixel_id: ArrayLike
) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """GateMonitor image row/column (0..71) of ``(crystalID, pixelID)``."""
    c = np.asarray(crystal_id, dtype=np.int64)
    p = np.asarray(pixel_id, dtype=np.int64)
    if np.any((c < 0) | (c >= N_CRYSTALS) | (p < 0) | (p >= N_PIXELS_PER_CRYSTAL)):
        raise ValueError("crystalID/pixelID out of range")
    row = N_PIXELS_SIDE * (c // 3) + p // N_PIXELS_SIDE
    col = N_PIXELS_SIDE * (c % 3) + p % N_PIXELS_SIDE
    return row, col


def ids_from_row_col(
    row: ArrayLike, col: ArrayLike
) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """Inverse of :func:`row_col`."""
    r = np.asarray(row, dtype=np.int64)
    c = np.asarray(col, dtype=np.int64)
    if np.any((r < 0) | (r >= IMAGE_SIDE) | (c < 0) | (c >= IMAGE_SIDE)):
        raise ValueError("row/col out of range")
    crystal = 3 * (r // N_PIXELS_SIDE) + c // N_PIXELS_SIDE
    pixel = N_PIXELS_SIDE * (r % N_PIXELS_SIDE) + c % N_PIXELS_SIDE
    return crystal, pixel


def flat_index(
    head: ArrayLike, crystal: ArrayLike, pixel: ArrayLike
) -> NDArray[np.int64]:
    """``head * 5184 + crystal * 576 + pixel``."""
    h, c, p = (np.asarray(v, dtype=np.int64) for v in (head, crystal, pixel))
    return h * N_PIXELS_PER_HEAD + c * N_PIXELS_PER_CRYSTAL + p


def from_flat_index(
    idx: ArrayLike,
) -> tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64]]:
    """Inverse of :func:`flat_index`."""
    i = np.asarray(idx, dtype=np.int64)
    return (
        i // N_PIXELS_PER_HEAD,
        (i % N_PIXELS_PER_HEAD) // N_PIXELS_PER_CRYSTAL,
        i % N_PIXELS_PER_CRYSTAL,
    )


def copies_from_unique_volume_id(
    uids: Sequence[str],
) -> tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64]]:
    """``(head, module, pixel)`` copy numbers from ``PreStepUniqueVolumeID``.

    The path is ``world_SPECThead_crystal_module_pixel``: head = component 1,
    module = component -2, pixel = component -1.
    """
    n = len(uids)
    head = np.empty(n, dtype=np.int64)
    mod = np.empty(n, dtype=np.int64)
    pix = np.empty(n, dtype=np.int64)
    for i, u in enumerate(uids):
        s = u.decode() if isinstance(u, bytes) else str(u)
        parts = s.rsplit("-", 1)[-1].split("_")
        if len(parts) < 5:
            raise ValueError(f"unexpected unique volume ID {s!r}")
        head[i] = int(parts[1])
        mod[i] = int(parts[-2])
        pix[i] = int(parts[-1])
    return head, mod, pix


def pixel_centre_table(
    model: MacroModel,
    overrides: GeometryOverrides | None = None,
    head_angle_deg: float = 0.0,
) -> NDArray[np.float64]:
    """World centres (mm) of every NaI pixel, shape ``(heads, 9, 576, 3)``.

    Index = legacy ``[headID, crystalID, pixelID]``. Computed from the
    interpreted macros with the SH-2/SH-3 transforms (no Geant4).
    """
    wt = world_transforms(model, "pixel", overrides, {"SPECThead": head_angle_deg})
    copies = np.array([c for c, _ in wt])  # (head, crystal, module, pixel)
    n_heads = int(copies[:, 0].max()) + 1
    if (
        copies[:, 2].max() + 1 != N_CRYSTALS
        or copies[:, 3].max() + 1 != N_PIXELS_PER_CRYSTAL
    ):
        raise ValueError("detector layout differs from 9 x 576 pixels per head")
    out = np.empty((n_heads, N_CRYSTALS, N_PIXELS_PER_CRYSTAL, 3))
    for c, t in wt:
        out[c[0], c[2], c[3]] = t.translation
    return out
