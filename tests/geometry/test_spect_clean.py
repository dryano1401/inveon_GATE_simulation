"""SPECT ``geometry.mode: clean`` without Geant4 (D-022): numpy volume trees."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from inveon.core.configuration import load_config
from inveon.core.solid_model import sample_box

pytestmark = pytest.mark.legacy

REPO = Path(__file__).resolve().parents[2]


def _sim(col: str, tmp_path: Path):
    from inveon.spect.simulation import SPECTSimulation

    cfg = load_config(REPO / f"configs/spect/paper/paper_sensitivity_{col}_ror30.yaml")
    return SPECTSimulation(cfg, output_dir=tmp_path, verbose_level="WARNING")


def _points(s, n=150000):
    rng = np.random.default_rng(21)
    x0 = float(s.overrides.head_translation_mm)
    return sample_box(rng, (x0 - 106, -45, -45), (x0 - 75, 45, 45), n)


#: (as-written located material, clean material) allowed per precedence
ALLOWED = {
    "effective": {
        ("Tungsten", "Air"),  # S-5 back cones in the plate
        ("Vacuum", "Air"),  # S-4 back cones in the carriers
        ("Air", "Tungsten"),  # S-2 W boxes behind the plate
    },
    "intended": {
        ("Tungsten", "Air"),  # apertures cut from the plate
        ("Vacuum", "Tungsten"),  # carriers become plate
        ("Vacuum", "Air"),  # carrier regions inside the apertures
    },
}


@pytest.mark.parametrize("precedence", ["effective", "intended"])
def test_5mwb10_clean_tree(tmp_path, precedence) -> None:
    from inveon.spect.clean import clean_tree, macro_tree

    s = _sim("5MWB10", tmp_path)
    p = _points(s)
    aw = macro_tree(s.model, s.overrides).classify(p, cell_mm=1.0)
    cl = clean_tree(s.model, precedence, s.overrides).classify(p, cell_mm=1.0)
    assert aw.counts.max() >= 2
    assert cl.counts.min() == 1 and cl.counts.max() == 1
    ma, mc = aw.located_materials(), cl.located_materials()
    d = ma != mc
    assert d.any()
    assert set(Counter(zip(ma[d], mc[d], strict=True))) <= ALLOWED[precedence]
    # detector, housing and shielding untouched
    na = aw.located_names()
    for name in ("pixel", "Housing", "compartment", "shielding", "crystal", "module"):
        sel = na == name
        assert (mc[sel] == ma[sel]).all(), name


def test_1mgp10_clean_tree_is_as_written(tmp_path) -> None:
    from inveon.spect.clean import clean_tree, macro_tree

    s = _sim("1MGP10", tmp_path)
    p = _points(s, 60000)
    aw = macro_tree(s.model, s.overrides).classify(p, cell_mm=1.0)
    cl = clean_tree(s.model, "effective", s.overrides).classify(p, cell_mm=1.0)
    assert aw.counts.max() == 1  # no overlaps as written
    np.testing.assert_array_equal(aw.located_names(), cl.located_names())
