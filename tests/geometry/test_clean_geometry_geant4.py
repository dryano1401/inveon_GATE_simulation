"""``geometry.mode: clean`` as built by Geant4 (decision D-022).

* zero overlaps (CheckOverlaps on every placement) for the clean PET v1.1
  scanner and the clean SPECT heads (1MGP10; 5MWB10 ``effective`` and
  ``intended``);
* the Geant4 navigator locates random points in the volume and material the
  numpy model (:mod:`inveon.core.solid_model`) predicts, for the clean and
  the as-written trees (this checks the locate emulation used by the overlap
  inventory and the boolean-solid conventions of
  :func:`inveon.core.clean_geometry.opengate_solid`);
* SPECT pixel centres identical to the analytic table in clean mode;
* 1MGP10 (no overlaps): clean and as-written runs with the same seed give
  identical singles.

Geant4 runs in a subprocess (``start_new_process=True``).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from inveon.core.compat import hook_log_get
from inveon.core.configuration import load_config
from inveon.core.geometry import run_overlap_check
from inveon.core.navigator_probe import locate_points
from inveon.core.solid_model import sample_box
from inveon.core.transforms import Transform

pytestmark = pytest.mark.geant4

REPO = Path(__file__).resolve().parents[2]
PET_CUBE = REPO / "configs/pet/paper/sensitivity_250_750.yaml"


def _with_mode(cfg, mode: str, precedence: str = "effective"):
    g = dataclasses.replace(cfg.geometry, mode=mode, clean_precedence=precedence)
    return dataclasses.replace(cfg, geometry=g)


def _pet(tmp_path, mode: str):
    from inveon.pet.simulation import PETSimulation

    cfg = _with_mode(load_config(PET_CUBE), mode)
    s = PETSimulation(cfg, output_dir=tmp_path, seed=1, verbose_level="WARNING")
    s.build()
    return s


def _cube():
    return SimpleNamespace(
        type="cube",
        size_mm=(10, 10, 10),
        material="Plastic",
        translation_mm=(0, 0, 0),
        insertion="before_bed",
    )


def _compare_locate(sim, tree, points) -> None:
    res = locate_points(sim, points)
    c = tree.classify(points, cell_mm=1.0)
    names = np.array([n.split("_rep_")[0] for n in res["names"]])
    bad = (names != c.located_names()) | (res["materials"] != c.located_materials())
    assert not bad.any(), list(
        zip(c.located_names()[bad][:10], names[bad][:10], strict=True)
    )


# ---------------------------------------------------------------- PET


def test_pet_clean_has_no_overlaps(tmp_path) -> None:
    s = _pet(tmp_path, "clean")
    assert s.opengate_overlap_check is True  # clean default: fatal check on
    rep = run_overlap_check(s.sim, resolution=1000, max_errors=100)
    assert rep.pairs() == set()
    assert not rep.skipped
    # every clean placement was checked (heads, blocks, 400 crystals, pieces)
    assert len(rep.checked) > 500


@pytest.mark.parametrize("mode", ["as_written", "clean"])
def test_pet_navigator_matches_model(tmp_path, mode) -> None:
    from inveon.pet.clean import as_written_tree, clean_tree

    s = _pet(tmp_path, mode)
    rng = np.random.default_rng(11)
    p = sample_box(rng, (-100, -100, -70), (100, 100, 70), 60000)
    r = np.hypot(p[:, 0], p[:, 1])
    p = p[(r > 74) & (r < 100)]
    q = sample_box(rng, (-100, -100, 56), (100, 100, 66), 30000)
    q = q[np.hypot(q[:, 0], q[:, 1]) > 78]
    pts = np.vstack([p, q, q * [1, 1, -1]])
    tree = clean_tree(_cube()) if mode == "clean" else as_written_tree(_cube())
    _compare_locate(s.sim, tree, pts)


# ---------------------------------------------------------------- SPECT

SPECT_CASES = [
    ("1MGP10", "effective"),
    ("5MWB10", "effective"),
    ("5MWB10", "intended"),
]


def _spect(tmp_path, col: str, precedence: str, mode: str = "clean"):
    from inveon.spect.simulation import SPECTSimulation

    cfg = load_config(REPO / f"configs/spect/combos/{col}_co57point_co57dig.yaml")
    cfg = _with_mode(cfg, mode, precedence) if mode == "clean" else cfg
    s = SPECTSimulation(cfg, output_dir=tmp_path, verbose_level="WARNING")
    s.build()
    return s


@pytest.mark.legacy
@pytest.mark.parametrize(("col", "precedence"), SPECT_CASES)
def test_spect_clean_has_no_overlaps(tmp_path, col, precedence) -> None:
    s = _spect(tmp_path, col, precedence)
    assert s.opengate_overlap_check is True
    rep = run_overlap_check(s.sim, resolution=10000, max_errors=50)
    assert rep.pairs() == set()
    assert not rep.skipped


@pytest.mark.legacy
@pytest.mark.parametrize(
    ("precedence", "mode"),
    [("effective", "clean"), ("intended", "clean"), ("effective", "as_written")],
)
def test_spect_5mwb10_navigator_matches_model(tmp_path, precedence, mode) -> None:
    from inveon.spect.clean import clean_tree, macro_tree

    s = _spect(tmp_path, "5MWB10", precedence, mode)
    tree = (
        clean_tree(s.model, precedence, s.overrides)
        if mode == "clean"
        else macro_tree(s.model, s.overrides)
    )
    rng = np.random.default_rng(12)
    x0 = float(s.overrides.head_translation_mm)
    p = sample_box(rng, (x0 - 106, -45, -45), (x0 - 75, 45, 45), 120000)
    _compare_locate(s.sim, tree, np.vstack([p, p * [-1, -1, 1]]))


@pytest.mark.legacy
@pytest.mark.parametrize(("col", "precedence"), SPECT_CASES)
def test_spect_clean_pixel_centres_unchanged(tmp_path, col, precedence) -> None:
    from inveon.spect.g4checks import SPECT_STATE_KEY, spect_state_hook
    from inveon.spect.ids import pixel_centre_table

    s = _spect(tmp_path, col, precedence)
    s.sim.init_only = True
    s.sim.user_hook_after_init = spect_state_hook
    s.sim.run(start_new_process=True)
    st = hook_log_get(s.sim, SPECT_STATE_KEY)

    def tr(name):
        return [
            Transform(np.asarray(r["rotation"]), np.asarray(r["translation_mm"]))
            for r in sorted(st["placements"][name], key=lambda r: r["copy"])
        ]

    heads, (crystal,), mods, pix = (
        tr(n) for n in ("SPECThead", "crystal", "module", "pixel")
    )
    assert (len(heads), len(mods), len(pix)) == (2, 9, 576)
    g4 = np.empty((len(heads), 9, 576, 3))
    for h, th in enumerate(heads):
        for c, tm in enumerate(mods):
            base = th @ crystal @ tm
            for k, tp in enumerate(pix):
                g4[h, c, k] = (base @ tp).translation
    np.testing.assert_allclose(g4, pixel_centre_table(s.model, s.overrides), atol=1e-6)
    assert st["materials"]["pixel"]["material"] == "NaI"


@pytest.mark.legacy
def test_spect_1mgp10_clean_same_seed_identical(tmp_path) -> None:
    """No overlaps in 1MGP10: clean is the as-written build, bit for bit."""
    import uproot

    from inveon.spect.simulation import SPECTSimulation

    base = load_config(REPO / "configs/spect/combos/1MGP10_co57point_co57dig.yaml")
    base = dataclasses.replace(
        base, timing=dataclasses.replace(base.timing, intervals_s=((0.0, 0.05),))
    )
    # The opengate overlap check is held on in both modes: on opengate 10.0.3
    # it draws from the run's random stream (Geant4 samples surface points), so
    # leaving it at the per-mode default shifts the event sequence although the
    # geometry is the same. 1MGP10 as written has no overlaps, so it passes.
    base = dataclasses.replace(
        base, geometry=dataclasses.replace(base.geometry, opengate_overlap_check=True)
    )
    out = {}
    for mode in ("as_written", "clean"):
        cfg = _with_mode(base, mode) if mode == "clean" else base
        d = tmp_path / mode
        s = SPECTSimulation(cfg, output_dir=d, seed=777, verbose_level="WARNING")
        s.run(start_new_process=True)
        with uproot.open(d / "singles.root") as f:
            out[mode] = f["Singles"].arrays(library="np")
    a, b = out["as_written"], out["clean"]
    assert len(a["energy"]) > 0
    assert sorted(a) == sorted(b)
    for k in a:
        np.testing.assert_array_equal(a[k], b[k], err_msg=k)
