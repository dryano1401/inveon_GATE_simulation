"""Legacy-style volume builders, trpd (SP-2) and overlap-message parsing."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.core import units
from inveon.core.geometry import (
    add_box,
    add_cone,
    add_sphere,
    add_trpd,
    add_tube,
    make_trpd,
    parse_overlap_message,
    set_placements,
    trd_contains,
)
from inveon.core.transforms import cubic_array_transforms, legacy_rotation

# Housing of 1MGP10_inveonHousing.mac:20-30 (full lengths, mm)
HOUSING = {"x1_mm": 114.0, "y1_mm": 75.0, "x2_mm": 237.0, "y2_mm": 203.0, "z_mm": 66.0}
# Collimator plate (SP-3): X1 = X2 = 96.93, Y1 46, Y2 71.92, thickness 15
PLATE = {"x1_mm": 96.93, "y1_mm": 46.0, "x2_mm": 96.93, "y2_mm": 71.92, "z_mm": 15.0}


@pytest.fixture
def sim():
    import opengate

    return opengate.Simulation()


def test_box_full_lengths_default_vacuum_and_rotation(sim) -> None:
    v = add_box(
        sim, "BED", (25, 2.5, 80), translation_mm=(0, -12.5, 0), material="Polyethylene"
    )
    assert list(v.size) == [25 * units.mm, 2.5 * units.mm, 80 * units.mm]
    assert list(v.translation) == [0, -12.5 * units.mm, 0]
    assert v.material == "Polyethylene"
    r = add_box(sim, "Phantom_rotate", (100, 100, 100), rotation=((0, 1, 0), 90))
    assert (
        r.material == "Vacuum"
    )  # CT-3: material unset -> Vacuum (not opengate's G4_AIR)
    np.testing.assert_allclose(r.rotation, legacy_rotation("y", 90), atol=1e-15)
    m = add_box(
        sim, "m", (1, 1, 1), mother="Phantom_rotate", rotation=legacy_rotation("z", 30)
    )
    assert m.mother == "Phantom_rotate"
    np.testing.assert_allclose(m.rotation, legacy_rotation("z", 30))


def test_tube_cone_sphere_half_lengths(sim) -> None:
    t = add_tube(sim, "cylindricalPET", 80.5, 90.5, 127.2, material="Air")
    assert (t.rmin, t.rmax, t.dz) == (80.5, 90.5, pytest.approx(63.6))
    assert t.dphi == pytest.approx(360 * units.deg)
    c = add_cone(sim, "cone", 0, 2.8, 0, 0.5, 2.3, material="Air")
    assert (c.rmax1, c.rmax2, c.dz) == (2.8, 0.5, pytest.approx(1.15))
    s = add_sphere(sim, "s", 0, 3.91, material="Water")
    assert (s.rmin, s.rmax) == (0, 3.91)


def test_set_placements_from_cubic_array(sim) -> None:
    v = add_box(sim, "crystal", (10, 1.59, 1.59), material="Air")
    set_placements(v, cubic_array_transforms((1, 20, 20), (0, 1.6, 1.6)))
    assert len(v.translation) == 400 and len(v.rotation) == 400
    np.testing.assert_allclose(v.translation[0], [0, -15.2, -15.2])
    np.testing.assert_allclose(v.translation[399], [0, 15.2, 15.2])
    with pytest.raises(ValueError):
        set_placements(v, [])


def test_trpd_parameters_are_half_lengths_and_box_default_position(sim) -> None:
    v = add_trpd(
        sim,
        "Housing",
        **HOUSING,
        box_size_mm=(0.1, 0.1, 0.1),
        mother="world",
        translation_mm=(-52, 0, 0),
        rotation=((0, 1, 0), 90),
        material="Lead",
    )
    trd, box = v.creator_volumes
    assert (trd.dx1, trd.dy1, trd.dx2, trd.dy2, trd.dz) == (
        57.0,
        37.5,
        118.5,
        101.5,
        33.0,
    )
    assert list(box.size) == pytest.approx([0.1, 0.1, 0.1])
    assert list(v.translation_boolean_operation) == [10.0, 10.0, 10.0]  # GATE default
    np.testing.assert_allclose(v.rotation_boolean_operation, np.eye(3))
    assert v.operation == "subtract"
    assert v.material == "Lead" and v.name == "Housing"
    np.testing.assert_allclose(v.translation, [-52, 0, 0])


def test_trpd_g4_solid_volume_and_extent() -> None:
    """Builds the G4Trd (no run needed). Prismatoid volume h/6 (A1 + A2 + 4 Am)."""
    import opengate_core as g4

    v = make_trpd("H", **HOUSING)
    trd = v.creator_volumes[0]
    trd.construct_solid()
    x1, y1, x2, y2, h = (
        HOUSING[k] for k in ("x1_mm", "y1_mm", "x2_mm", "y2_mm", "z_mm")
    )
    expected = h / 6 * (x1 * y1 + x2 * y2 + 4 * (x1 + x2) / 2 * (y1 + y2) / 2)
    assert trd.g4_solid.GetCubicVolume() == pytest.approx(expected, rel=1e-12)
    lo, hi = g4.G4ThreeVector(), g4.G4ThreeVector()
    trd.g4_solid.BoundingLimits(lo, hi)
    assert (hi.x, hi.y, hi.z) == pytest.approx((x2 / 2, y2 / 2, h / 2))
    assert (lo.x, lo.y, lo.z) == pytest.approx((-x2 / 2, -y2 / 2, -h / 2))
    v.construct_solid()
    assert v.g4_solid.GetEntityType() == "G4SubtractionSolid"


def test_trpd_box_inside_housing_outside_plate_f_sp5() -> None:
    """F-SP5: the (10,10,10) mm box removes material from the housing only."""
    assert trd_contains((10, 10, 10), **HOUSING)
    assert not trd_contains((10, 10, 10), **PLATE)  # |z| = 10 > 7.5
    assert trd_contains((0, 0, 0), **PLATE)
    # faces: at z = -h/2 the half-widths are x1/2, y1/2
    assert trd_contains((57.0, 37.5, -33.0), **HOUSING)
    assert not trd_contains((57.1, 0, -33.0), **HOUSING)


# Messages as printed by opengate 10.1.2 / Geant4 11.4.3 (observed in a run)
MOTHER_MSG = (
    "G4Exception origin: G4PVPlacement::CheckOverlaps()\nG4Exception code: GeomVol1002\n"
    "G4Exception severity: G4ExceptionSeverity.JustWarning\n"
    "G4Exception: Overlap with mother volume !\n"
    "          Overlap is detected for volume c:0 (G4Box) with its mother volume b (G4Box)\n"
    "          protrusion at mother local point (53,-0.417446,-3.05829) by 3 mm  (max of 376 cases)"
)


def test_parse_overlap_messages() -> None:
    r = parse_overlap_message(MOTHER_MSG)
    assert (r.volume, r.copy_number, r.kind, r.other) == ("c", 0, "mother", "b")
    assert r.depth_mm == pytest.approx(3.0)
    sib = (
        "Overlap is detected for volume s1:0 (G4Box) with s2:0 (G4Box)\n"
        "          local point (1,2,3) overlapping by at least: 500 um "
    )
    r2 = parse_overlap_message(sib)
    assert (r2.volume, r2.kind, r2.other) == ("s1", "sibling", "s2")
    assert r2.depth_mm == pytest.approx(0.5)
    enc = (
        "Overlap is detected for volume upper:0 (G4Tubs)\n"
        "          apparently fully encapsulating volume upper_top:0 (G4Tubs)"
        " at the same level !"
    )
    r3 = parse_overlap_message(enc)
    assert (r3.volume, r3.copy_number, r3.kind, r3.other) == (
        "upper",
        0,
        "encapsulates",
        "upper_top",
    )
    assert r3.depth_mm is None
    assert parse_overlap_message("something else").kind == "unparsed"
