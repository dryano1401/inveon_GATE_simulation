"""T-IDS (Geant4 part) and T-OVERLAP for the PET-1 geometry and the phantoms.

Geant4 runs in a subprocess (``start_new_process=True``), initialisation
only (no events).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy as np
import pytest

from inveon.core.compat import hook_log_get
from inveon.core.configuration import load_config
from inveon.core.g4inspect import STATE_KEY, record_state_hook
from inveon.core.geometry import run_overlap_check
from inveon.pet.ids import crystal_centres, flat_index

pytestmark = pytest.mark.geant4

CONFIGS = Path(__file__).resolve().parents[2] / "configs" / "pet"


def _pet(tmp_path, name="smoke.yaml", mode="as_written"):
    from inveon.pet.simulation import PETSimulation

    cfg = load_config(CONFIGS / name)
    if mode != cfg.geometry.mode:
        cfg = dataclasses.replace(
            cfg, geometry=dataclasses.replace(cfg.geometry, mode=mode)
        )
    s = PETSimulation(cfg, output_dir=tmp_path, seed=1, verbose_level="WARNING")
    s.build()
    return s


def _placements(state, name):
    rows = sorted(state["placements"][name], key=lambda r: r["copy"])
    return [(np.asarray(r["rotation"]), np.asarray(r["translation_mm"])) for r in rows]


@pytest.mark.parametrize(
    ("config", "variant", "mode"),
    [
        ("smoke.yaml", "v1_1", "as_written"),
        ("smoke.yaml", "v1_1", "clean"),
        (
            "paper/archive_na22_sensitivity_350_650.yaml",
            "archive_2012_07",
            "as_written",
        ),
    ],
)
def test_crystal_centres_equal_geant4(tmp_path, config, variant, mode) -> None:
    """Crystal centres, copy numbers and counts; identical in clean mode (D-022)."""
    s = _pet(tmp_path, config, mode)
    assert s.pet.geometry_variant == variant
    s.sim.init_only = True
    s.sim.user_hook_after_init = record_state_hook
    s.sim.run(start_new_process=True)
    state = hook_log_get(s.sim, STATE_KEY)
    (cyl,) = _placements(state, "cylindricalPET")
    heads = _placements(state, "head")
    blocks = _placements(state, "block")
    crystals = _placements(state, "crystal")
    (lso,) = _placements(state, "LSO")
    assert (len(heads), len(blocks), len(crystals)) == (16, 4, 400)
    assert [
        r["copy"]
        for r in sorted(state["placements"]["crystal"], key=lambda r: r["copy"])
    ] == (list(range(400)))
    g4 = np.empty((25600, 3))
    for h, (Rh, th) in enumerate(heads):
        for b, (Rb, tb) in enumerate(blocks):
            for c, (Rc, tc) in enumerate(crystals):
                x = Rc @ lso[1] + tc
                x = Rb @ x + tb
                x = Rh @ x + th
                x = cyl[0] @ x + cyl[1]
                g4[flat_index(h, b, c)] = x
    np.testing.assert_allclose(crystal_centres(variant), g4, atol=1e-6, rtol=0)
    assert state["materials"]["LSO"]["material"] == "LSO"
    if mode == "clean":
        assert "BACK" not in state["materials"]  # rule P-7 (inveon.pet.clean)
    elif variant == "v1_1":
        assert state["materials"]["BACK"]["material"] == "Lead"
    else:
        assert "BACK" not in state["materials"]
        assert "BED" not in state["placements"]


def _report(tmp_path, name):
    s = _pet(tmp_path, name)
    rep = run_overlap_check(s.sim, resolution=1000, max_errors=1)
    assert all(r.kind != "unparsed" for r in rep.overlaps)
    return rep.pairs()


def _split_detector(pairs):
    """Return (crystal records, other records)."""
    crys = {p for p in pairs if p[0].startswith("crystal_rep_")}
    return crys, pairs - crys


DETECTOR_EXPECTED = {
    # F-PET1
    *{(f"head_rep_{k}", "cylindricalPET", "mother") for k in range(16)},
    *{(f"block_rep_{k}", "head", "mother") for k in range(4)},
    # F-PET2
    ("BACK", "crystal", "mother"),
    # F-PET3
    ("lightguide1", "lightguide3", "sibling"),
    ("lightguide2", "block", "mother"),
    ("lightguide3", "block", "mother"),
    ("lightguide4", "block", "mother"),
    # F-PET4
    ("carter", "cylindricalPET", "sibling"),
    ("carter2", "cylindricalPET", "sibling"),
    ("cylindricalPET", "carter", "sibling"),
}


def _check_crystals(crys) -> None:
    # F-PET3: crystals of the outer rows/columns overlap the light guides
    guides = {}
    for c in range(400):
        iy, iz = c % 20, c // 20
        g = set()
        if iy == 19:
            g.add("lightguide1")
        if iy == 0:
            g.add("lightguide2")
        if iz == 19:
            g.add("lightguide3")
        if iz == 0:
            g.add("lightguide4")
        if g:
            guides[f"crystal_rep_{c}"] = g
    assert {p[0] for p in crys} == set(guides)
    for vol, other, kind in crys:
        assert kind == "sibling" and other in guides[vol], (vol, other)
    assert len(guides) == 76


@pytest.mark.parametrize(
    ("config", "phantom_expected"),
    [
        ("smoke.yaml", set()),
        (
            "nemaiq.yaml",
            {  # F-PH1 and F-PET9 (BED overlaps the IQ phantom)
                ("BED", "Body", "sibling"),
                ("Body", "BED", "sibling"),
                ("bottom", "BED", "sibling"),
                ("lower", "Body", "mother"),
                ("upper_top", "upper", "sibling"),
                ("water_cylinder", "upper", "sibling"),
                ("air_cylinder", "upper", "sibling"),
                ("upper", "upper_top", "encapsulates"),
            },
        ),
        (
            "nema_mouse_line.yaml",  # F-PET9: phantom inserted after BED
            {("BED", "Phantom", "sibling"), ("Phantom", "BED", "sibling")},
        ),
        (
            "nema_rat_line.yaml",  # BED wholly inside the rat phantom
            {("BED", "Phantom", "sibling"), ("Phantom", "BED", "encapsulates")},
        ),
    ],
)
def test_overlap_findings_equal_expected_list(
    tmp_path, config, phantom_expected
) -> None:
    pairs = _report(tmp_path, config)
    crys, rest = _split_detector(pairs)
    _check_crystals(crys)
    assert rest == DETECTOR_EXPECTED | phantom_expected


def test_overlap_findings_archive_variant(tmp_path) -> None:
    """``archive_2012_07``: only the heads protrude from ``cylindricalPET``
    (outer corners and z, as F-PET1); no light guides, BACK, shields, BED."""
    pairs = _report(tmp_path, "paper/archive_na22_sensitivity_350_650.yaml")
    assert pairs == {(f"head_rep_{k}", "cylindricalPET", "mother") for k in range(16)}
