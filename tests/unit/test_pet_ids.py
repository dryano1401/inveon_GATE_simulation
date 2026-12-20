"""T-IDS (analytic part): PET-2 identifier bijection and crystal centres."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.pet import constants as pc
from inveon.pet.ids import (
    crystal_centres,
    flat_index,
    flat_index_inverse,
    legacy_ids,
    legacy_ids_inverse,
    parse_unique_volume_ids,
)


def test_counts() -> None:
    assert (
        pc.N_HEADS * pc.N_BLOCKS * pc.N_CRYSTALS_PER_BLOCK
        == pc.N_CRYSTALS_TOTAL
        == 25600
    )


def test_bijection_over_all_crystals() -> None:
    h, b, c = np.meshgrid(np.arange(16), np.arange(4), np.arange(400), indexing="ij")
    h, b, c = h.ravel(), b.ravel(), c.ravel()
    ids = legacy_ids(h, b, c)
    assert np.all(ids["submoduleID"] == 0) and np.all(ids["layerID"] == 0)
    flat = flat_index(ids["rsectorID"], ids["moduleID"], ids["crystalID"])
    assert sorted(flat.tolist()) == list(range(25600))  # injective and onto
    back = flat_index_inverse(flat)
    assert np.array_equal(back.rsectorID, h)
    assert np.array_equal(back.moduleID, b)
    assert np.array_equal(back.crystalID, c)
    hh, bb, cc = legacy_ids_inverse(ids["rsectorID"], ids["moduleID"], ids["crystalID"])
    assert np.array_equal(hh, h) and np.array_equal(bb, b) and np.array_equal(cc, c)


def test_range_checks() -> None:
    for args in ((16, 0, 0), (0, 4, 0), (0, 0, 400), (-1, 0, 0)):
        with pytest.raises(ValueError):
            legacy_ids(*args)
    with pytest.raises(ValueError):
        legacy_ids_inverse(0, 0, 0, submoduleID=1)
    with pytest.raises(ValueError):
        flat_index_inverse(25600)


def test_parse_unique_volume_ids() -> None:
    a = parse_unique_volume_ids(["LSO-0_0_13_2_58_0", "LSO-0_0_0_0_0_0"])
    assert a.tolist() == [[0, 0, 13, 2, 58, 0], [0, 0, 0, 0, 0, 0]]
    for bad in ("crystal-0_0_13_2_58", "LSO-0_0_13_2_58"):
        with pytest.raises(ValueError):
            parse_unique_volume_ids([bad])


def test_crystal_centres_analytic_layout() -> None:
    xyz = crystal_centres()
    assert xyz.shape == (25600, 3)
    r = np.hypot(xyz[:, 0], xyz[:, 1])
    # LSO centre: head x 85.5 + LSO x 0 in its crystal; transaxial offset y
    y_local = -15.2 + 1.6 * (np.arange(25600) % 400 % 20)
    np.testing.assert_allclose(r, np.hypot(85.5, y_local), atol=1e-9)
    idx = flat_index_inverse(np.arange(25600))
    iz = idx.crystalID // 20
    z = -48.0 + 32.0 * idx.moduleID - 15.2 + 1.6 * iz
    np.testing.assert_allclose(xyz[:, 2], z, atol=1e-9)
    # head 0 lies on +x; crystals of one head are coplanar (x' = 85.5)
    h0 = xyz[idx.rsectorID == 0]
    np.testing.assert_allclose(h0[:, 0], 85.5, atol=1e-9)
    # consecutive heads 22.5 deg apart (ring, SH-2 active rotation)
    centre_h = np.array(
        [xyz[idx.rsectorID == h][:, :2].mean(axis=0) for h in range(16)]
    )
    ang = np.degrees(np.arctan2(centre_h[:, 1], centre_h[:, 0]))
    diff = (ang - 22.5 * np.arange(16) + 180.0) % 360.0 - 180.0
    np.testing.assert_allclose(diff, 0.0, atol=1e-9)
    # distinct centres, minimum spacing = crystal pitch 1.6
    assert len(np.unique(np.round(xyz, 6), axis=0)) == 25600
