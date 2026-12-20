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


# ------------------------------------------------- archived early geometry
# Independent copy of the archived July 2012 macro (older model package,
# PET/mac/.Gate/run_NA22_sensitivity/run_NA22_sensitivity1.mac, line numbers):
SPEC_A12 = {
    "cylindricalPET": (
        "world",
        "tube",
        (80.5, 90.5, 127.2),
        (0, 0, 0),
        "Air",
        1,
    ),  # 8-12
    "head": (
        "cylindricalPET",
        "box",
        (10, 31.8, 127.8),
        (85.5, 0, 0),
        "Air",
        16,
    ),  # 17-21, 61
    "block": ("head", "box", (10, 31.8, 31.8), (0, 0, 0), "Air", 4),  # 26-30, 54-57
    "crystal": (
        "block",
        "box",
        (10, 1.59, 1.59),
        (0, 0, 0),
        "Air",
        400,
    ),  # 34-38, 49-52
    "LSO": ("crystal", "box", (10, 1.59, 1.59), (0, 0, 0), "LSO", 1),  # 42-46
}


@pytest.fixture(scope="module")
def built_a12():
    opengate = pytest.importorskip("opengate")
    from inveon.core.materials import register_materials

    sim = opengate.Simulation()
    register_materials(sim)
    return sim, build_pet_detector(sim, "archive_2012_07")


def test_archive_variant_tree_dimensions_materials(built_a12) -> None:
    sim, vols = built_a12
    names = [n for n in sim.volume_manager.volumes if n != "world"]
    assert names == list(SPEC_A12)  # no carter, light guides, BACK
    for name, (mother, solid, dims, t, mat, n) in SPEC_A12.items():
        v = vols[name]
        assert (v.mother, v.material) == (mother, mat), name
        if solid == "box":
            np.testing.assert_allclose(v.size, dims, atol=1e-12)
        else:
            np.testing.assert_allclose([v.rmin, v.rmax, 2 * v.dz], dims, atol=1e-12)
        tr = np.asarray(v.translation, dtype=float).reshape(-1, 3)
        assert len(tr) == n, name
        if n == 1:
            np.testing.assert_allclose(tr[0], t, atol=1e-12)


def test_archive_variant_repeaters() -> None:
    h = head_transforms("archive_2012_07")
    assert len(h) == 16
    for k, t in enumerate(h):
        a = np.radians(22.5 * k)
        np.testing.assert_allclose(
            t.translation, [85.5 * np.cos(a), 85.5 * np.sin(a), 0], atol=1e-9
        )
    b = block_transforms("archive_2012_07")
    np.testing.assert_allclose(
        [x.translation[2] for x in b], [-47.7, -15.9, 15.9, 47.7], atol=1e-12
    )
    c = crystal_transforms("archive_2012_07")
    assert len(c) == 400
    for i in (0, 19, 20, 399):
        iy, iz = i % 20, i // 20
        np.testing.assert_allclose(
            c[i].translation,
            [0, -15.105 + 1.59 * iy, -15.105 + 1.59 * iz],
            atol=1e-12,
        )


def test_archive_variant_crystal_centres() -> None:
    from inveon.pet.ids import crystal_centres, flat_index_inverse

    xyz = crystal_centres("archive_2012_07")
    assert xyz.shape == (25600, 3)
    idx = flat_index_inverse(np.arange(25600))
    iy, iz = idx.crystalID % 20, idx.crystalID // 20
    y_local = -15.105 + 1.59 * iy
    np.testing.assert_allclose(
        np.hypot(xyz[:, 0], xyz[:, 1]), np.hypot(85.5, y_local), atol=1e-9
    )
    z = -47.7 + 31.8 * idx.moduleID - 15.105 + 1.59 * iz
    np.testing.assert_allclose(xyz[:, 2], z, atol=1e-9)
    a = np.radians(22.5 * idx.rsectorID)
    np.testing.assert_allclose(
        xyz[:, 0], 85.5 * np.cos(a) - y_local * np.sin(a), atol=1e-9
    )
    np.testing.assert_allclose(
        xyz[:, 1], 85.5 * np.sin(a) + y_local * np.cos(a), atol=1e-9
    )
    # the archived crystals fill their block exactly (20 x 1.59 = 31.8 mm)
    assert np.ptp(xyz[idx.rsectorID == 0][:, 2]) == pytest.approx(4 * 31.8 - 1.59)


def test_default_geometry_is_v1_1_and_unchanged() -> None:
    from inveon.pet.config import validate_pet_section
    from inveon.pet.geometry import (
        DEFAULT_GEOMETRY_VARIANT,
        DETECTOR_TREE,
        GEOMETRY_VARIANTS,
        get_variant,
    )
    from inveon.pet.ids import crystal_centres

    assert DEFAULT_GEOMETRY_VARIANT == "v1_1"
    assert validate_pet_section({}).geometry_variant == "v1_1"
    v = get_variant("v1_1")
    assert v.tree is DETECTOR_TREE and v.has_bed
    assert [r.name for r in DETECTOR_TREE] == [n for n in SPEC if n != "BED"]
    np.testing.assert_allclose(crystal_centres(), crystal_centres("v1_1"))
    assert [x.translation[2] for x in block_transforms()] == pytest.approx(
        [-48, -16, 16, 48]
    )
    assert set(GEOMETRY_VARIANTS) == {"v1_1", "archive_2012_07"}
    assert not get_variant("archive_2012_07").has_bed
    with pytest.raises(ValueError, match="unknown PET geometry variant"):
        get_variant("clean")
