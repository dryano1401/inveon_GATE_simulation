"""T-OVERLAP (CT): Geant4 overlap check of the ported CT trees.

Expected finding list: the only overlap of the CT model (default and
as_shipped) is F-CT3,
the voxel image ``MOUSE`` (330 x 330 x 768 voxels of 0.105771 mm = 34.9 x
34.9 x 81.2 mm) protruding through its mother ``Phantom`` (40 x 40 x 80 mm)
along z by 0.616 mm per side. The detector trees (both extents) and the
phantom boxes do not overlap.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from inveon.analysis.ct_validation import build_config
from inveon.core.configuration import load_config
from inveon.core.geometry import run_overlap_check
from inveon.ct.simulation import CTSimulation

pytestmark = pytest.mark.geant4

CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs" / "ct"


def _report(name: str, tmp_path: Path, extent: str | None = None):
    if extent is None:
        cfg = load_config(CONFIG_DIR / f"{name}.yaml").with_overrides(
            output_dir=tmp_path
        )
    else:
        cfg = build_config(
            CONFIG_DIR / f"{name}.yaml",
            output_dir=tmp_path,
            seed=1,
            overrides={"ct.detector.extent": extent},
            name_suffix="ovl",
        )
    sim = CTSimulation(cfg, verbose_level="WARNING")
    sim.build()
    return run_overlap_check(sim.sim, resolution=2000)


def _names(rep) -> set[str]:
    return {k.split(":")[0] for k in rep.checked}


@pytest.mark.legacy
@pytest.mark.parametrize("name", ["default", "as_shipped"])
def test_voxel_models_have_only_the_fct3_overlap(name: str, tmp_path: Path) -> None:
    rep = _report(name, tmp_path)
    expected = {"CTscanner", "module", "pixel", "Phantom_rotate", "Phantom", "MOUSE"}
    if name == "as_shipped":  # extent as_written; the default is full (D-007)
        expected.add("cluster")
    assert _names(rep) == expected
    assert rep.skipped == []
    assert rep.pairs() == {("MOUSE", "Phantom", "mother")}
    depth = max(o.depth_mm for o in rep.overlaps if o.volume == "MOUSE")
    # z half-extent 768 * 0.105771 / 2 = 40.616 mm vs mother half-length 40 mm
    assert depth == pytest.approx(768 * 0.105771 / 2 - 40.0, abs=0.01)


@pytest.mark.parametrize("extent", ["as_written", "full"])
def test_detector_trees_have_no_overlaps(extent: str, tmp_path: Path) -> None:
    rep = _report("air_scan", tmp_path, extent)
    assert {"CTscanner", "module", "pixel"} <= _names(rep)
    assert ("cluster" in _names(rep)) == (extent == "as_written")
    assert rep.skipped == []
    assert rep.pairs() == set()
