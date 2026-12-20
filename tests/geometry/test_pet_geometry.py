"""T-GEO-TREE/DIM/PLACE/REP (no Geant4) for the PET-1 detector and BED."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.pet.geometry import (
    block_transforms,
    build_bed,
    build_pet_detector,
    crystal_transforms,
    head_transforms,
)

# PET-1 table of the specification (independent copy): name -> (mother,
# solid, dims, translation, material, number of placements)
SPEC = {
    "cylindricalPET": ("world", "tube", (80.5, 90.5, 127.2), (0, 0, 0), "Air", 1),
    "carter": ("world", "tube", (50, 120, 10), (0, 0, -63.6), "Tungsten", 1),
    "carter2": ("world", "tube", (50, 120, 10), (0, 0, 63.6), "Tungsten", 1),
    "head": ("cylindricalPET", "box", (20, 31.8, 127.8), (85.5, 0, 0), "Air", 16),
    "block": ("head", "box", (20, 32, 32), (0, 0, 0), "Air", 4),
    "lightguide1": ("block", "box", (10, 0.1, 32), (-5, 15.9, 0), "Plastic", 1),
    "lightguide2": ("block", "box", (10, 1, 32), (-5, -15.9, 0), "Plastic", 1),
    "lightguide3": ("block", "box", (10, 32, 1), (-5, 0, 15.9), "Plastic", 1),
    "lightguide4": ("block", "box", (10, 32, 1), (-5, 0, -15.9), "Plastic", 1),
    "crystal": ("block", "box", (10, 1.59, 1.59), (0, 0, 0), "Air", 400),
    "LSO": ("crystal", "box", (10, 1.59, 1.59), (0, 0, 0), "LSO", 1),
    "BACK": ("crystal", "box", (10, 1.59, 1.59), (10, 0, 0), "Lead", 1),
    "BED": ("world", "box", (25, 2.5, 80), (0, -12.5, 0), "Polyethylene", 1),
}


@pytest.fixture(scope="module")
def built():
    opengate = pytest.importorskip("opengate")
    from inveon.core.materials import register_materials

    sim = opengate.Simulation()
    register_materials(sim)
    vols = build_pet_detector(sim)
    vols["BED"] = build_bed(sim)
    return sim, vols


def test_tree_dimensions_materials(built) -> None:
    sim, vols = built
    names = [n for n in sim.volume_manager.volumes if n != "world"]
    assert names == list(SPEC)  # insertion order as written
    for name, (mother, solid, dims, t, mat, n) in SPEC.items():
        v = vols[name]
        assert v.mother == mother, name
        assert v.material == mat, name
        if solid == "box":
            assert type(v).__name__ == "BoxVolume"
            np.testing.assert_allclose(v.size, dims, atol=1e-12)
        else:
            assert type(v).__name__ == "TubsVolume"
            np.testing.assert_allclose([v.rmin, v.rmax, 2 * v.dz], dims, atol=1e-12)
        tr = np.asarray(v.translation, dtype=float).reshape(-1, 3)
        assert len(tr) == n, name
        if n == 1:
            np.testing.assert_allclose(tr[0], t, atol=1e-12)


def test_repeaters() -> None:
    h = head_transforms()
    assert len(h) == 16
    for k, t in enumerate(h):
        a = np.radians(22.5 * k)
        np.testing.assert_allclose(
            t.translation, [85.5 * np.cos(a), 85.5 * np.sin(a), 0], atol=1e-9
        )
        np.testing.assert_allclose(t.apply(np.array([1.0, 0, 0])) - t.translation,
                                   [np.cos(a), np.sin(a), 0], atol=1e-12)  # fmt: skip
    b = block_transforms()
    np.testing.assert_allclose(
        [x.translation[2] for x in b], [-48, -16, 16, 48], atol=1e-12
    )
    c = crystal_transforms()
    assert len(c) == 400
    for i in (0, 19, 20, 399):
        iy, iz = i % 20, i // 20
        np.testing.assert_allclose(c[i].translation, [0, -15.2 + 1.6 * iy, -15.2 + 1.6 * iz],
                                   atol=1e-12)  # fmt: skip


def test_head_placements_use_rotation(built) -> None:
    _, vols = built
    rot = vols["head"].rotation
    assert len(rot) == 16
    a = np.radians(22.5 * 3)
    np.testing.assert_allclose(
        np.asarray(rot[3]) @ [1, 0, 0], [np.cos(a), np.sin(a), 0], atol=1e-12
    )
