"""Structured overlap check through Geant4 (SH-7 infrastructure, T-OVERLAP)."""

from __future__ import annotations

import pytest

from inveon.core.geometry import add_box, run_overlap_check
from inveon.core.materials import register_materials

pytestmark = pytest.mark.geant4


def test_overlap_check_reports_mother_and_sibling_overlaps() -> None:
    import opengate

    sim = opengate.Simulation()
    sim.verbose_level = "WARNING"
    register_materials(sim)
    sim.world.material = "worldDefaultAir"
    add_box(sim, "mother", (100, 100, 100), material="Water")
    # protrudes 3 mm through the +x face of its mother (like F-PET2 / F-CT3)
    add_box(
        sim,
        "protruding",
        (10, 10, 10),
        mother="mother",
        translation_mm=(48, 0, 0),
        material="Lead",
    )
    # two siblings overlapping by 2 mm along y (like the light guides, F-PET3)
    add_box(
        sim,
        "sib_a",
        (10, 10, 10),
        mother="mother",
        translation_mm=(0, 0, 0),
        material="Air",
    )
    add_box(
        sim,
        "sib_b",
        (10, 10, 10),
        mother="mother",
        translation_mm=(0, 8, 0),
        material="Air",
    )
    add_box(
        sim,
        "clean",
        (5, 5, 5),
        mother="mother",
        translation_mm=(-30, -30, -30),
        material="Air",
    )
    report = run_overlap_check(sim, resolution=2000)

    assert report.checked["clean:0"] is False
    assert report.checked["mother:0"] is False
    assert report.checked["protruding:0"] is True
    assert report.overlapping_volumes == {"protruding:0", "sib_a:0", "sib_b:0"}
    assert report.pairs() == {
        ("protruding", "mother", "mother"),
        ("sib_a", "sib_b", "sibling"),
        ("sib_b", "sib_a", "sibling"),
    }
    depth = {r.volume: r.depth_mm for r in report.overlaps}
    assert depth == pytest.approx(
        {"protruding": 3.0, "sib_a": 2.0, "sib_b": 2.0}, abs=0.01
    )
    assert all(r.kind != "unparsed" for r in report.overlaps)
    # settings restored
    assert sim.init_only is False and sim.user_hook_after_init is None
    d = report.to_dict()
    assert d["parameters"]["resolution"] == 2000
