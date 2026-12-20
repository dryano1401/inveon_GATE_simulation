"""SPECT geometry, analytic (T-GEO-ROT/REP/TREE/DIM/PLACE, SP-1..SP-4).

The expected values are the tables of SCIENTIFIC_SPECIFICATION.md §3; the
model under test is the interpretation of the transcribed legacy macros
(no Geant4, no legacy archive needed).
"""

from __future__ import annotations

import numpy as np
import pytest

from inveon.core.transforms import legacy_rotation
from inveon.spect.collimators import (
    COLLIMATORS,
    apertures,
    collimator_of,
    keel_names,
    project_point,
)
from inveon.spect.constants import LEGACY_ROR_FIXTURES, MACRO_COMMANDS
from inveon.spect.geometry import (
    GeometryOverrides,
    copies_of,
    head_translation_from_ror,
    path_to_world,
    placement_of,
    ror_from_head_translation,
    world_transforms,
)
from inveon.spect.legacy import interpret

HEAD_LINES = "SPECT/mac/template_1MGP10.mac:44-62"
SD_LINES = "SPECT/mac/template_1MGP10.mac:110-144"
OV30 = GeometryOverrides(head_translation_mm=head_translation_from_ror(30))


def model_of(col: str):
    housing, collimator, _ = COLLIMATORS[col]
    return interpret(HEAD_LINES, housing, collimator, SD_LINES)


@pytest.fixture(scope="module", params=sorted(COLLIMATORS))
def col_model(request):
    return request.param, model_of(request.param)


# ---------------------------------------------------------------- SP-1 ROR


def test_ror_rule_and_inverse() -> None:
    for ror, t in ((25, 122.5), (30, 127.5), (35, 132.5), (360, 457.5)):
        assert head_translation_from_ror(ror) == pytest.approx(t, abs=1e-12)
        assert ror_from_head_translation(t) == pytest.approx(ror, abs=1e-12)


@pytest.mark.parametrize("where", sorted(LEGACY_ROR_FIXTURES))
def test_legacy_translations_are_fixtures_of_the_ror_rule(where: str) -> None:
    """The active setTranslation of every protocol = T(ROR of its comment)."""
    ror, _comment = LEGACY_ROR_FIXTURES[where]
    key, line = where.rsplit(":", 1)
    text = dict(MACRO_COMMANDS[key])[int(line)]
    assert text.startswith("/gate/SPECThead/placement/setTranslation")
    x = float(text.split()[1])
    # Finding: the ROR 25 line has an arithmetic slip in its comment
    # ("ROR(25mm) - d(2.5mm) = 23.5mm", gatelab_run_COBALT57_1MGP10_25.mac:50),
    # so the legacy translation is 1 mm larger than the rule (pinhole at 26 mm).
    offset = 1.0 if ror == 25 else 0.0
    assert x == pytest.approx(head_translation_from_ror(ror) + offset, abs=1e-12)


def test_template_translation_as_written_is_ror30() -> None:
    m = interpret("SPECT/mac/template_1MGP10.mac")
    assert m.volumes["SPECThead"].translation.value == (127.5, 0.0, 0.0)
    m = interpret("SPECT/mac/inveonSPECT.mac")
    # two active translation lines (54 then 57): the later one wins
    assert m.volumes["SPECThead"].translation.value == (457.5, 0.0, 0.0)
    assert m.volumes["SPECThead"].translation.source.endswith("inveonSPECT.mac:57")


def test_head_box_and_ring(col_model) -> None:
    _, m = col_model
    h = m.volumes["SPECThead"]
    assert h.mother == "world" and h.shape == "box"
    assert (h.p("XLength"), h.p("YLength"), h.p("ZLength")) == (200, 203, 237)
    assert h.material.value == "Air"
    heads = copies_of(h, OV30)
    assert len(heads) == 2
    np.testing.assert_allclose(heads[0].translation, (127.5, 0, 0), atol=1e-9)
    np.testing.assert_allclose(heads[1].translation, (-127.5, 0, 0), atol=1e-9)
    np.testing.assert_allclose(
        heads[1].rotation, legacy_rotation((0, 0, 1), 180), atol=1e-12
    )


# ---------------------------------------------------------- SP-2 housing


HOUSING_X = {"1MGP10": -52, "1MHR05": -52, "1MHR05_30": -52, "1MME30": -52}


def test_housing_dimensions_and_rotation(col_model) -> None:
    col, m = col_model
    h = m.volumes["Housing"]
    assert h.shape == "trpd" and h.mother == "SPECThead"
    assert h.material.value == "Lead"
    dims = [h.p(k) for k in ("X1Length", "Y1Length", "X2Length", "Y2Length")]
    assert dims == pytest.approx([114, 75, 237, 203])
    assert h.p("ZLength") == pytest.approx(66)
    pl = placement_of(h)
    np.testing.assert_allclose(pl.translation, (HOUSING_X.get(col, -57), 0, 0))
    # T-GEO-ROT: +90 deg about Y, active; three-point mapping
    R = legacy_rotation((0, 1, 0), 90)
    np.testing.assert_allclose(pl.rotation, R, atol=1e-12)
    np.testing.assert_allclose(R @ (0, 0, 1), (1, 0, 0), atol=1e-12)
    np.testing.assert_allclose(R @ (1, 0, 0), (0, 0, -1), atol=1e-12)
    np.testing.assert_allclose(R @ (0, 1, 0), (0, 1, 0), atol=1e-12)
    hi = m.volumes["HousingInterior"]
    assert hi.material.value == "Air" and hi.mother == "Housing"
    assert [
        hi.p(k) for k in ("X1Length", "Y1Length", "X2Length", "Y2Length", "ZLength")
    ] == pytest.approx([104, 65, 227, 193, 56])
    np.testing.assert_allclose(placement_of(hi).translation, (0, 0, 5))
    hh = m.volumes["HousingHole"]
    assert [hh.p(k) for k in ("XLength", "YLength", "ZLength")] == [46, 46, 10]
    np.testing.assert_allclose(placement_of(hh).translation, (0, 0, -28))
    # the subtracted trpd box keeps GATE's default position (F-SP5)
    assert "XBoxPos" not in h.params


# -------------------------------------------------------- SP-3 collimators

PLATE = {
    "1MGP10": (15, (-92.5, 0, -6.035)),
    "1MHR05": (15, (-92.5, 0, -6.035)),
    "1MHR05_30": (15, (-92.5, 0, -6.035)),
    "1MME30": (15, (-92.5, 0, -6.035)),
    "5MWB10": (10, (-95, 0, -6.035)),
}
APERTURE = {  # front cone (Rmax1, Rmax2, h), keel (r, h), back cone, local z
    "1MGP10": ((2.8, 0.5, 2.3), (0.5, 0.4), (0.5, 12.8, 12.3), (-6.35, -5, 1.35)),
    "1MHR05": ((2.65, 0.25, 2.4), (0.25, 0.2), (0.25, 12.65, 12.4), (-6.3, -5, 1.3)),
    "1MHR05_30": ((2.65, 1.5, 2.4), (1.5, 0.2), (1.5, 12.65, 12.4), (-6.3, -5, 1.3)),
    "1MME30": ((8.4, 1.5, 6.9), (1.5, 1.2), (1.5, 8.4, 6.9), (-4.05, 0, 4.05)),
}


def test_collimator_plate(col_model) -> None:
    col, m = col_model
    assert collimator_of(m) == col
    c = m.volumes["collimator"]
    assert c.shape == "trpd" and c.mother == "SPECThead"
    assert c.material.value == "Tungsten"
    assert [c.p(k) for k in ("X1Length", "X2Length", "Y1Length", "Y2Length")] == (
        pytest.approx([96.93, 96.93, 46, 71.92])
    )
    thick, tr = PLATE[col]
    assert c.p("ZLength") == pytest.approx(thick)
    pl = placement_of(c)
    np.testing.assert_allclose(pl.translation, tr, atol=1e-12)
    np.testing.assert_allclose(pl.rotation, legacy_rotation((0, 1, 0), 90), atol=1e-12)


@pytest.mark.parametrize("col", sorted(APERTURE))
def test_single_pinhole_apertures(col: str) -> None:
    m = model_of(col)
    front, keel, back, zs = APERTURE[col]
    names = ["collimatorhole", "collimatorkeel", "collimatorhole2"]
    # insertion order front cone, keel, back cone (navigator order matters)
    assert [n for n in m.volumes if n in names] == names
    f, k, b = (m.volumes[n] for n in names)
    assert (f.shape, k.shape, b.shape) == ("cone", "cylinder", "cone")
    assert all(v.mother == "collimator" for v in (f, k, b))
    assert all(v.material.value == "Air" for v in (f, k, b))
    assert (f.p("Rmax1"), f.p("Rmax2"), f.p("Height")) == pytest.approx(front)
    assert (k.p("Rmax"), k.p("Height")) == pytest.approx(keel)
    assert (b.p("Rmax1"), b.p("Rmax2"), b.p("Height")) == pytest.approx(back)
    for v, z in zip((f, k, b), zs, strict=True):
        np.testing.assert_allclose(placement_of(v).translation, (-6.035, 0, z))


def test_5mwb10_apertures_table() -> None:
    m = model_of("5MWB10")
    carriers = {
        1: ((-14.035, -12, -2.5), 21.8014, -7.5946),
        2: ((-21.035, 7, -2.5), -13.1340, -14.9314),
        3: ((1.965, 12, -2.5), -21.8014, 7.5946),
        4: ((8.965, -7, -2.5), 13.1340, 14.9314),
    }
    h0 = m.volumes["collimatorhole0"]
    assert h0.mother == "collimator" and h0.material.value == "Tungsten"
    np.testing.assert_allclose(placement_of(h0).translation, (-6.035, 0, 0))
    for i, (tr, ax_deg, ay_deg) in carriers.items():
        r1 = m.volumes[f"collimatorhole{i}r1"]
        assert r1.mother == "collimator"
        assert r1.material is None  # unset -> Vacuum (F-SP2)
        assert [r1.p(k) for k in ("XLength", "YLength", "ZLength")] == pytest.approx(
            [11.23, 11.23, 15]
        )
        pl = placement_of(r1)
        np.testing.assert_allclose(pl.translation, tr, atol=1e-12)
        np.testing.assert_allclose(
            pl.rotation, legacy_rotation((1, 0, 0), ax_deg), atol=1e-12
        )
        inner = m.volumes[f"collimatorhole{i}"]
        assert inner.mother == f"collimatorhole{i}r1"
        pi = placement_of(inner)
        np.testing.assert_allclose(pi.translation, (0, 0, 2.5), atol=1e-12)
        np.testing.assert_allclose(
            pi.rotation, legacy_rotation((0, 1, 0), ay_deg), atol=1e-12
        )
    for i in range(5):
        box = m.volumes[f"collimatorhole{i}"]
        assert [box.p(k) for k in ("XLength", "YLength", "ZLength")] == pytest.approx(
            [11.23, 11.23, 10]
        )
        a, k, b = (
            m.volumes[n]
            for n in (
                f"collimatorhole{i}a",
                f"collimatorkeel{i}k",
                f"collimatorhole{i}b",
            )
        )
        assert (a.p("Rmax1"), a.p("Rmax2"), a.p("Height")) == pytest.approx(
            (4.0297, 0.5, 4.6)
        )
        assert (k.p("Rmax"), k.p("Height")) == pytest.approx((0.5, 0.4))
        assert (b.p("Rmax1"), b.p("Rmax2"), b.p("Height")) == pytest.approx(
            (0.5, 9.1708, 11.3)
        )
        zs = [placement_of(v).translation[2] for v in (a, k, b)]
        assert zs == pytest.approx([-5, -2.5, 3.35])


def test_5mwb10_insertion_order() -> None:
    """Same mothers and insertion order as 5MWB10.mac (navigator semantics)."""
    m = model_of("5MWB10")
    names = [n for n in m.volumes if n.startswith("collimator")]
    expected = ["collimator", "collimatorhole0", "collimatorhole0a"]
    expected += ["collimatorkeel0k", "collimatorhole0b"]
    for i in range(1, 5):
        expected += [
            f"collimatorhole{i}r1",
            f"collimatorhole{i}",
            f"collimatorhole{i}a",
            f"collimatorkeel{i}k",
            f"collimatorhole{i}b",
        ]
    assert names == expected


# ----------------------------------------------------------- SP-4 detector

CRYSTAL_X = {"1MGP10": -7.5, "1MHR05": -7.5, "1MHR05_30": -7.5}
COMPARTMENT_X = {"1MGP10": 5, "1MHR05": 5, "1MHR05_30": 5}
SHIELD_X = {"1MGP10": 20, "1MHR05": 20, "1MHR05_30": 20}


def test_detector_tree_dimensions_and_placements(col_model) -> None:
    col, m = col_model
    assert path_to_world(m, "pixel") == ["SPECThead", "crystal", "module", "pixel"]
    tab = {
        "crystal": ("SPECThead", (10, 158.4, 158.4), "Plastic", CRYSTAL_X.get(col, -12.5)),
        "module": ("crystal", (10, 52.8, 52.8), "Plastic", 0.0),
        "pixel": ("module", (10, 2, 2), "NaI", 0.0),
        "compartment": ("SPECThead", (15, 158.4, 158.4), "Glass", COMPARTMENT_X.get(col, 0)),
        "shielding": ("SPECThead", (15, 158.4, 158.4), "Lead", SHIELD_X.get(col, 15)),
    }  # fmt: skip
    for name, (mother, size, mat, x) in tab.items():
        v = m.volumes[name]
        assert v.mother == mother and v.shape == "box"
        assert [v.p(k) for k in ("XLength", "YLength", "ZLength")] == pytest.approx(
            size
        )
        assert v.material.value == mat
        np.testing.assert_allclose(placement_of(v).translation[0], x)
    # detector after the plate in insertion order (SPECThead daughters)
    assert [d.name for d in m.daughters("SPECThead")] == [
        "Housing",
        "collimator",
        "crystal",
        "compartment",
        "shielding",
    ]


def test_cubic_arrays(col_model) -> None:
    """T-GEO-REP: module 1x3x3 pitch 52.8, pixel 1x24x24 pitch 2.2."""
    _, m = col_model
    mods = copies_of(m.volumes["module"])
    pix = copies_of(m.volumes["pixel"])
    assert len(mods) == 9 and len(pix) == 576
    for k, t in enumerate(mods):
        iy, iz = k % 3, k // 3
        np.testing.assert_allclose(
            t.translation, (0, (iy - 1) * 52.8, (iz - 1) * 52.8), atol=1e-9
        )
    for k, t in enumerate(pix):
        iy, iz = k % 24, k // 24
        np.testing.assert_allclose(
            t.translation, (0, (iy - 11.5) * 2.2, (iz - 11.5) * 2.2), atol=1e-9
        )


def test_pixel_world_positions_head_frames() -> None:
    m = model_of("1MGP10")
    wt = dict(world_transforms(m, "pixel", OV30))
    # head 0, module 0, pixel 0: -y, -z corner; crystal mid-plane x = 120
    np.testing.assert_allclose(wt[(0, 0, 0, 0)].translation, (120, -78.1, -78.1))
    # head 1 (180 deg about Z): world Y reversed, Z unchanged (SP-4)
    np.testing.assert_allclose(wt[(1, 0, 0, 0)].translation, (-120, 78.1, -78.1))
    np.testing.assert_allclose(wt[(0, 0, 8, 575)].translation, (120, 78.1, 78.1))


# ----------------------------------------------------------- pinhole centres

KEEL_WORLD_X = {"1MGP10": 30, "1MHR05": 30, "1MHR05_30": 30, "1MME30": 35}


@pytest.mark.parametrize("col", sorted(KEEL_WORLD_X))
def test_single_pinhole_centres(col: str) -> None:
    m = model_of(col)
    aps = apertures(m, OV30)
    assert [a.head for a in aps] == [0, 1]
    x = KEEL_WORLD_X[col]
    np.testing.assert_allclose(aps[0].centre_mm, (x, 0, 0), atol=1e-9)
    np.testing.assert_allclose(aps[1].centre_mm, (-x, 0, 0), atol=1e-9)
    np.testing.assert_allclose(aps[0].axis, (1, 0, 0), atol=1e-12)


def test_5mwb10_pinhole_centres_and_axes() -> None:
    m = model_of("5MWB10")
    assert keel_names(m) == [f"collimatorkeel{i}k" for i in range(5)]
    aps = {(a.head, a.keel): a for a in apertures(m, OV30)}
    exp = {
        0: ((30, 0, 0), (1, 0, 0)),
        1: ((30.02, -12.008, 7.67), (0.920, -0.368, 0.132)),
        2: ((30.082, 7.019, 14.356), (0.941, 0.220, 0.258)),
        3: ((30.02, 12.008, -7.67), (0.920, 0.368, -0.132)),
        4: ((30.082, -7.019, -14.356), (0.941, -0.220, -0.258)),
    }
    for i, (c, ax) in exp.items():
        a = aps[(0, f"collimatorkeel{i}k")]
        np.testing.assert_allclose(a.centre_mm, c, atol=1e-3)
        np.testing.assert_allclose(a.axis, ax, atol=1e-3)
    # finding: the four oblique axes do not meet in one point on the z axis
    zs = sorted(
        aps[(0, f"collimatorkeel{i}k")].axis_closest_point_to_z_axis()[2]
        for i in range(1, 5)
    )
    assert zs[0] < -6 and zs[-1] > 6
    assert len({round(z, 2) for z in zs}) == 4


@pytest.mark.parametrize(
    ("col", "mag"),
    [("1MGP10", 3.0), ("1MHR05", 3.0), ("1MHR05_30", 3.0), ("1MME30", 80 / 35)],
)
def test_isocentre_projection_magnification(col: str, mag: float) -> None:
    """Analytic part of V-SPECT-PIN: centre of the image, M = FL'/ROR'."""
    m = model_of(col)
    for a in apertures(m, OV30):
        p = project_point(m, np.zeros(3), a, OV30)
        assert p.magnification == pytest.approx(mag, abs=1e-12)
        assert (p.row, p.col) == pytest.approx((36.0, 36.0), abs=1e-9)
