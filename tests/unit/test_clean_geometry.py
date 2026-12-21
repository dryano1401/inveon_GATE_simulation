"""``geometry.mode: clean`` without Geant4 (decision D-022).

* :mod:`inveon.core.solid_model`: solids, booleans, claimants and the
  locate emulation (checked against the real navigator in
  ``tests/geometry/test_clean_geometry_geant4.py``);
* configuration: where clean is implemented, and ``ConfigError`` elsewhere;
* the clean PET tree: no point has two claimants, crystal centres and copy
  numbers identical to ``as_written``, materials changed only where the
  precedence table says.
"""

from __future__ import annotations

import copy
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import yaml

from inveon.core.clean_geometry import material_masses
from inveon.core.configuration import ConfigError, config_from_dict, load_config
from inveon.core.solid_model import (
    Box,
    Cone,
    Intersection,
    Node,
    Sphere,
    Subtraction,
    Trd,
    Tube,
    Union,
    VolumeTree,
    sample_box,
)
from inveon.core.transforms import Transform, rotation_matrix

REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- solids


@pytest.mark.parametrize(
    "solid",
    [
        Box((2.0, 3.0, 4.0)),
        Tube(0.5, 1.5, 2.0),
        Tube(0.5, 1.5, 2.0, -30.0, 60.0),
        Cone(0.0, 1.0, 0.2, 0.6, 2.0),
        Trd(2.0, 1.0, 1.0, 3.0, 2.0),
        Sphere(0.5, 1.5),
    ],
)
def test_solid_volume_matches_monte_carlo(solid) -> None:
    lo, hi = solid.bbox()
    rng = np.random.default_rng(1)
    p = sample_box(rng, lo, hi, 400000)
    f = solid.contains(p).mean()
    v = f * np.prod(hi - lo)
    err = np.sqrt(f * (1 - f) / len(p)) * np.prod(hi - lo)
    assert abs(v - solid.volume()) <= 5 * err + 1e-9 * solid.volume()


def test_boolean_solids_place_b_by_active_transform() -> None:
    a = Box((4.0, 4.0, 4.0))
    b = Box((1.0, 1.0, 1.0))
    t = Transform(rotation_matrix("z", 45.0), (1.5, 0.0, 0.0))
    pts = np.array(
        [[1.5, 0.0, 0.0], [1.5, 0.6, 0.0], [0.0, 0.0, 0.0], [-1.5, 0.0, 0.0]]
    )
    # rotated by 45 deg the unit box reaches 0.707 along y
    assert Subtraction(a, b, t).contains(pts).tolist() == [False, False, True, True]
    assert Intersection(a, b, t).contains(pts).tolist() == [True, True, False, False]
    assert Union(Box((1.0, 1.0, 1.0)), b, t).contains(pts).tolist() == [
        True,
        True,
        True,
        False,
    ]


def _toy_tree() -> VolumeTree:
    """mother M (box 10) with daughters A, B overlapping, C protruding."""
    return VolumeTree(
        [
            Node("world", None, None, "W"),
            Node("M", "world", Box((10, 10, 10)), "m"),
            Node("A", "M", Box((4, 4, 4)), "a", (Transform(translation=(-1, 0, 0)),)),
            Node("B", "M", Box((4, 4, 4)), "b", (Transform(translation=(1, 0, 0)),)),
            Node("C", "M", Box((4, 4, 4)), "c", (Transform(translation=(0, 0, 5)),)),
        ]
    )


def test_claimants_and_locate_emulation() -> None:
    tree = _toy_tree()
    pts = np.array(
        [
            [0.0, 0.0, 0.0],  # A & B: last placed (B) is located
            [-2.5, 0.0, 0.0],  # A only
            [
                0.0,
                0.0,
                6.0,
            ],  # C outside its mother: claimed by C and world, located world
            [0.0, 0.0, 4.0],  # C inside M
            [4.0, 4.0, 0.0],  # M only
        ]
    )
    c = tree.classify(pts)
    assert c.counts.tolist() == [2, 1, 2, 1, 1]
    assert c.located_names().tolist() == ["B", "A", "world", "C", "M"]
    assert c.overlap_keys() == {0: ("A", "B"), 2: ("C", "world")}


# ---------------------------------------------------------------- config


def _raw(path: str) -> dict:
    return yaml.safe_load((REPO / path).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "path",
    [
        "configs/pet/paper/sensitivity_250_750.yaml",
        "configs/pet/paper/sensitivity_350_650.yaml",
        "configs/pet/smoke.yaml",
        "configs/spect/paper/paper_sensitivity_1MGP10_ror30.yaml",
        "configs/spect/paper/paper_sensitivity_5MWB10_ror30.yaml",
    ],
)
def test_clean_accepted(path) -> None:
    d = _raw(path)
    d["geometry"] = {"mode": "clean"}
    cfg = config_from_dict(d)
    assert cfg.geometry.mode == "clean"


@pytest.mark.parametrize(
    ("path", "precedence", "match"),
    [
        ("configs/ct/air_scan.yaml", "effective", "modality 'ct'"),
        ("configs/pet/nemaiq.yaml", "effective", "pet.phantom.type"),
        (
            "configs/pet/paper/archive_na22_sensitivity_350_650.yaml",
            "effective",
            "v1_1 only",
        ),
        (
            "configs/pet/paper/sensitivity_250_750.yaml",
            "intended",
            "not implemented for PET",
        ),
        (
            "configs/spect/combos/1MHR05_30_co57point_co57dig.yaml",
            "effective",
            "1MGP10",
        ),
    ],
)
def test_clean_rejected_where_not_implemented(path, precedence, match) -> None:
    d = _raw(path)
    d["geometry"] = {"mode": "clean", "clean_precedence": precedence}
    with pytest.raises(ConfigError, match=match):
        config_from_dict(d)


def test_spect_5mwb10_intended_accepted() -> None:
    d = _raw("configs/spect/paper/paper_sensitivity_5MWB10_ror30.yaml")
    d["geometry"] = {"mode": "clean", "clean_precedence": "intended"}
    assert config_from_dict(d).geometry.clean_precedence == "intended"


def test_default_mode_unchanged() -> None:
    cfg = load_config(REPO / "configs/pet/paper/sensitivity_250_750.yaml")
    assert cfg.geometry.mode == "as_written"
    d = copy.deepcopy(_raw("configs/pet/smoke.yaml"))
    d.pop("geometry")
    assert config_from_dict(d).geometry.mode == "as_written"


# ---------------------------------------------------------------- PET clean tree


def _cube():
    return SimpleNamespace(
        type="cube",
        size_mm=(10, 10, 10),
        material="Plastic",
        translation_mm=(0, 0, 0),
        insertion="before_bed",
    )


@pytest.fixture(scope="module")
def pet_trees():
    from inveon.pet.clean import as_written_tree, clean_tree

    return as_written_tree(_cube()), clean_tree(_cube())


@pytest.fixture(scope="module")
def pet_points():
    rng = np.random.default_rng(7)
    p = sample_box(rng, (-100, -100, -70), (100, 100, 70), 60000)
    r = np.hypot(p[:, 0], p[:, 1])
    p = p[(r > 76) & (r < 100)]
    q = sample_box(rng, (-100, -100, 56), (100, 100, 66), 30000)
    q = q[np.hypot(q[:, 0], q[:, 1]) > 78]
    return np.vstack([p, q, q * [1, 1, -1]])


def test_pet_clean_tree_has_one_claimant_everywhere(pet_trees, pet_points) -> None:
    aw, cl = pet_trees
    assert (aw.classify(pet_points).counts >= 2).any()  # as written: overlaps
    c = cl.classify(pet_points)
    assert c.counts.min() == 1 and c.counts.max() == 1


def test_pet_clean_crystals_identical(pet_trees) -> None:
    from inveon.pet.ids import crystal_centres

    aw, cl = pet_trees
    for tree in (aw, cl):
        lso = [i for i in tree.instances if i.name == "LSO"]
        assert len(lso) == 25600
        centres = np.array([i.to_world.translation for i in lso])
        # instance order: head, block, crystal copy (= legacy flat index order)
        np.testing.assert_allclose(centres, crystal_centres("v1_1"), atol=1e-9)
        assert [i.copy_path[-3:-1] for i in lso[:2]] == [(0, 0), (0, 1)]
    a = {i.name: i for i in aw.instances if i.name in ("head", "block")}
    c = {i.name: i for i in cl.instances if i.name in ("head", "block")}
    assert a.keys() == c.keys()


#: (as-written located material, clean material) pairs allowed by the
#: precedence table of inveon.pet.clean (P-1..P-8 and the documented slivers)
ALLOWED_CHANGES = {
    ("worldDefaultAir", "Air"),  # P-2, P-8
    ("worldDefaultAir", "LSO"),  # P-1 (LSO protrusions)
    ("Tungsten", "LSO"),  # P-1 (LSO & carter)
    ("Air", "LSO"),  # P-1 (LSO in blocks protruding from heads)
    ("Air", "Plastic"),  # P-6 (lightguide2 overhang), P-4
    ("Tungsten", "Air"),  # P-3 (cylindricalPET & carter), gaps (deviation)
    ("Plastic", "Air"),  # P-6 sector edge
    ("worldDefaultAir", "Plastic"),  # light-guide parts protruding from blocks
    ("Plastic", "LSO"),  # P-1 (LSO & light guides)
    ("Air", "Tungsten"),  # P-3 (block & carter)
    ("Plastic", "Tungsten"),  # P-3 (light guides & carter)
    ("Tungsten", "Plastic"),  # P-3 deviation: light-guide slivers between end crystals
    ("worldDefaultAir", "Tungsten"),  # P-3
}


def test_pet_clean_material_changes_documented(pet_trees, pet_points) -> None:
    aw, cl = pet_trees
    ma = aw.classify(pet_points).located_materials()
    mc = cl.classify(pet_points).located_materials()
    changed = Counter(zip(ma[ma != mc], mc[ma != mc], strict=True))
    assert set(changed) <= ALLOWED_CHANGES, set(changed) - ALLOWED_CHANGES
    assert "Lead" not in set(mc)  # BACK is not built (P-7) and never located as written
    assert "Lead" not in set(ma)


def test_pet_lightguide_decomposition_is_exact() -> None:
    """The in-block light-guide boxes cover exactly (light guides clipped to
    the block) minus the crystals, in the (y, z) plane."""
    from inveon.pet.clean import (
        _crystal_footprints,
        _lightguide_footprints,
        _rectangles,
    )

    rects = _rectangles(with_crystals=True)
    rng = np.random.default_rng(3)
    p = rng.uniform(-16.0, 16.0, size=(200000, 2))
    in_lg = np.zeros(len(p), bool)
    for _n, y, z in _lightguide_footprints():
        in_lg |= (
            (p[:, 0] > y[0]) & (p[:, 0] < y[1]) & (p[:, 1] > z[0]) & (p[:, 1] < z[1])
        )
    in_c = np.zeros(len(p), bool)
    for y, z in _crystal_footprints():
        in_c |= (
            (p[:, 0] > y[0]) & (p[:, 0] < y[1]) & (p[:, 1] > z[0]) & (p[:, 1] < z[1])
        )
    cover = np.zeros(len(p), int)
    for _n, y, z in rects:
        cover += (
            (p[:, 0] > y[0]) & (p[:, 0] < y[1]) & (p[:, 1] > z[0]) & (p[:, 1] < z[1])
        )
    assert cover.max() == 1
    np.testing.assert_array_equal(cover == 1, in_lg & ~in_c)


def test_material_masses_same_sample_differences() -> None:
    t1 = VolumeTree(
        [Node("world", None, None, "air"), Node("A", "world", Box((2, 2, 2)), "w")]
    )
    t2 = VolumeTree(
        [Node("world", None, None, "air"), Node("A", "world", Box((2, 2, 1)), "w")]
    )
    m = material_masses(
        {"a": t1, "b": t2}, {"air": 0.0, "w": 1.0}, (-1, -1, -1), (1, 1, 1), 200000
    )
    assert m["mass_g"]["a"]["w"] == pytest.approx(8e-3, rel=1e-12)  # whole box
    d, e = m["diff_g"]["b"]["w"]
    assert abs(d + 4e-3) < 5 * e
