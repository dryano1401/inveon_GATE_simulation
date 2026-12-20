"""SPECT geometry as built by Geant4: T-GEO-TREE/DIM/PLACE, T-IDS, T-OVERLAP.

Every check initialises Geant4 in a subprocess (``start_new_process=True``)
and reads back what was built through module-level hooks.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from inveon.core.compat import hook_log_get
from inveon.core.configuration import load_config
from inveon.core.geometry import run_overlap_check
from inveon.core.transforms import Transform
from inveon.spect.collimators import COLLIMATORS
from inveon.spect.g4checks import SPECT_STATE_KEY, spect_state_hook
from inveon.spect.geometry import copies_of
from inveon.spect.ids import pixel_centre_table
from inveon.spect.simulation import SPECTSimulation

pytestmark = pytest.mark.geant4

REPO = Path(__file__).resolve().parents[2]
SOLID = {
    "box": "G4Box",
    "trpd": "G4SubtractionSolid",
    "cylinder": "G4Tubs",
    "cone": "G4Cons",
    "sphere": "G4Sphere",
}


def _sim(col: str, tmp_path: Path) -> SPECTSimulation:
    cfg = load_config(REPO / f"configs/spect/combos/{col}_co57point_co57dig.yaml")
    s = SPECTSimulation(cfg, output_dir=tmp_path, verbose_level="WARNING")
    s.build()
    return s


@pytest.fixture(scope="module", params=sorted(COLLIMATORS))
def built(request, tmp_path_factory):
    col = request.param
    s = _sim(col, tmp_path_factory.mktemp(col))
    s.sim.init_only = True
    s.sim.user_hook_after_init = spect_state_hook
    s.sim.run(start_new_process=True)
    return col, s, hook_log_get(s.sim, SPECT_STATE_KEY)


def _strip(pv_name: str) -> str:
    return pv_name.split("_rep_")[0]


def test_tree_order_solids_materials(built) -> None:
    _, s, st = built
    m = s.model
    assert [_strip(n) for n in st["daughters"]["world"]] == ["SPECThead"] * 2
    for name, vol in m.volumes.items():
        exp = [d.name for d in m.daughters(name)]
        got = list(dict.fromkeys(_strip(n) for n in st["daughters"][name]))
        assert got == exp, name  # Geant4 daughter order = macro insertion order
        assert st["solids"][name] == SOLID[vol.shape], name
        mat = "Vacuum" if vol.material is None else str(vol.material.value)
        assert st["materials"][name]["material"] == mat, name


def test_placements_equal_analytic(built) -> None:
    _, s, st = built
    for name, vol in s.model.volumes.items():
        exp = copies_of(vol, s.overrides)
        rows = sorted(st["placements"][name], key=lambda r: r["copy"])
        assert [r["copy"] for r in rows] == list(range(len(exp))), name
        for r, t in zip(rows, exp, strict=True):
            np.testing.assert_allclose(r["translation_mm"], t.translation, atol=1e-9)
            np.testing.assert_allclose(r["rotation"], t.rotation, atol=1e-12)
            assert r["mother"] == vol.mother


def test_pixel_centres_geant4_equal_analytic_table(built) -> None:
    """T-IDS: world centres of the 2 x 5184 pixels from the Geant4 placements."""
    _, s, st = built

    def tr(name):
        return [
            Transform(np.asarray(r["rotation"]), np.asarray(r["translation_mm"]))
            for r in sorted(st["placements"][name], key=lambda r: r["copy"])
        ]

    heads, (crystal,), mods, pix = (
        tr(n) for n in ("SPECThead", "crystal", "module", "pixel")
    )
    g4 = np.empty((len(heads), 9, 576, 3))
    for h, th in enumerate(heads):
        for c, tm in enumerate(mods):
            base = th @ crystal @ tm
            for p, tp in enumerate(pix):
                g4[h, c, p] = (base @ tp).translation
    exp = pixel_centre_table(s.model, s.overrides)
    np.testing.assert_allclose(g4, exp, atol=1e-6)


EXPECTED_5MWB10 = {
    ("collimatorhole0", "collimatorhole1r1", "sibling"),
    ("collimatorhole0", "collimatorhole3r1", "sibling"),
    ("collimatorhole1r1", "collimatorhole0", "sibling"),
    ("collimatorhole3r1", "collimatorhole0", "sibling"),
}
for _i in range(5):
    EXPECTED_5MWB10 |= {
        (f"collimatorhole{_i}a", f"collimatorhole{_i}", "mother"),
        (f"collimatorhole{_i}b", f"collimatorhole{_i}", "mother"),
    }
for _i in range(1, 5):
    EXPECTED_5MWB10 |= {
        (f"collimatorhole{_i}", f"collimatorhole{_i}r1", "mother"),
        (f"collimatorhole{_i}r1", "collimator", "mother"),
    }


@pytest.mark.parametrize("col", sorted(COLLIMATORS))
def test_overlap_findings(col: str, tmp_path: Path) -> None:
    """T-OVERLAP: single pinholes are clean; 5MWB10 gives exactly F-SP1/F-SP2
    plus the inner-box protrusions and the hole0/carrier overlaps."""
    s = _sim(col, tmp_path)
    rep = run_overlap_check(s.sim, resolution=10000, tolerance_mm=0.0, max_errors=50)
    expected = EXPECTED_5MWB10 if col == "5MWB10" else set()
    assert rep.pairs() == expected
    assert not rep.skipped
    assert all(r.kind != "unparsed" for r in rep.overlaps)
