"""SPECT runs through opengate/Geant4: V-SMOKE-SPECT, V-SPECT-PIN, V-SPECT-EN,
T-MOTION (Geant4 part) and the SP-7b Interfile orientation.

The point sources used here are *test sources* (``spect.test_source``), not
legacy sources; they emit isotropically into 4 pi (no acceptance cone).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest
import yaml

from inveon.core.configuration import config_from_dict, load_config
from inveon.spect.collimators import COLLIMATORS, apertures, project_point
from inveon.spect.constants import DIGITIZER_MACROS
from inveon.spect.digitizer import chain_from_spec, energy_resolution, run_chain
from inveon.spect.legacy import interpret
from inveon.spect.projections import read_id_projection
from inveon.spect.simulation import SPECTSimulation, load_hits

pytestmark = pytest.mark.geant4

REPO = Path(__file__).resolve().parents[2]
SMOKE = yaml.safe_load((REPO / "configs/spect/smoke.yaml").read_text(encoding="utf-8"))
HEAD = "SPECT/mac/template_1MGP10.mac:44-62"
SD = "SPECT/mac/template_1MGP10.mac:110-144"


def _config(
    col, *, seed, intervals, test_source, digitizer=DIGITIZER_MACROS[0], **spect
):
    d = copy.deepcopy(SMOKE)
    housing, collimator, _ = COLLIMATORS[col]
    d["name"] = f"spect_test_{col}"
    d["seed"] = seed
    d["timing"] = {"intervals_s": intervals}
    d["spect"]["macros"] = [HEAD, housing, collimator, digitizer, SD]
    d["spect"]["test_source"] = test_source
    d["spect"].update(spect)
    return config_from_dict(d)


def _run(cfg, out: Path) -> SPECTSimulation:
    s = SPECTSimulation(cfg, output_dir=out, verbose_level="WARNING")
    s.run(start_new_process=True)
    return s


def _centroid(img: np.ndarray) -> tuple[float, float]:
    """Count-weighted (row, col) in continuous units (pixel k covers [k, k+1))."""
    r, c = np.mgrid[0 : img.shape[0], 0 : img.shape[1]]
    n = img.sum()
    return float((img * r).sum() / n) + 0.5, float((img * c).sum() / n) + 0.5


def _window(img, row, col, half=6):
    r0, r1 = max(0, int(row) - half), min(72, int(row) + half + 1)
    c0, c1 = max(0, int(col) - half), min(72, int(col) + half + 1)
    sub = np.zeros_like(img, dtype=float)
    sub[r0:r1, c0:c1] = img[r0:r1, c0:c1]
    return sub


# ------------------------------------------------------------- V-SMOKE-SPECT


def test_smoke(tmp_path: Path) -> None:
    cfg = load_config(REPO / "configs/spect/smoke.yaml")
    s = SPECTSimulation(cfg, output_dir=tmp_path, verbose_level="WARNING")
    res = s.run(start_new_process=True)
    m = json.loads(res.manifest_path.read_text(encoding="utf-8"))
    assert m["status"] == "completed"
    assert m["seed"]["used"] == 12345
    out = m["spect"]["outputs"]
    assert out["hits"] > 0
    assert out["counts"]["Singles"] > 0
    for f in (
        "hits.root",
        "singles.root",
        "projection_run0.bin",
        "projection_merged.bin",
    ):
        assert (tmp_path / f).stat().st_size > 0
    img = read_id_projection(tmp_path / "projection_run0.bin")
    assert int(img.sum()) == out["counts"]["Singles"]
    assert (tmp_path / "spect_outputs.json").is_file()


# ------------------------------------------------------------- V-SPECT-PIN

ISO = {"position_mm": [0, 0, 0], "energy_kev": 122.0, "activity_bq": 1.0e7}
OFF = {"position_mm": [0, 4, 6], "energy_kev": 122.0, "activity_bq": 1.0e7}


@pytest.mark.slow
@pytest.mark.parametrize("col", sorted(COLLIMATORS))
def test_pinhole_projection_positions(col: str, tmp_path: Path) -> None:
    """Centroid of each pinhole image within 1 pixel of the central-ray
    prediction, for a point at the isocentre and (single pinholes) off centre;
    the measured magnification is reported in the assertion message."""
    points = [ISO] if col == "5MWB10" else [ISO, OFF]
    # primaries: 1e6 per 0.1 s at 1e7 Bq; more for the 0.5 mm and 5-hole plates
    scale = {"1MHR05": 3.0, "5MWB10": 2.0}.get(col, 1.0)
    measured = {}
    for k, src in enumerate(points):
        src = dict(src, activity_bq=src["activity_bq"] * scale)
        cfg = _config(col, seed=1000 + k, intervals=[[0.0, 0.1]], test_source=src)
        s = _run(cfg, tmp_path / f"p{k}")
        img = read_id_projection(tmp_path / f"p{k}" / "projection_run0.bin")
        for ap in apertures(s.model, s.overrides):
            pred = project_point(
                s.model, np.array(src["position_mm"], float), ap, s.overrides
            )
            w = _window(img[ap.head], pred.row, pred.col)
            assert w.sum() >= 30, (col, ap.keel, ap.head, w.sum())
            row, cc = _centroid(w)
            assert abs(row - pred.row) < 1.0 and abs(cc - pred.col) < 1.0, (
                col, ap.keel, ap.head, (row, cc), (pred.row, pred.col)
            )  # fmt: skip
            measured[(k, ap.head, ap.keel)] = (row, cc, pred.magnification)
    if col != "5MWB10":
        for h in (0, 1):
            r0, c0, mag = measured[(0, h, "collimatorkeel")]
            r1, c1, _ = measured[(1, h, "collimatorkeel")]
            m_meas = np.hypot(r1 - r0, c1 - c0) * 2.2 / np.hypot(4, 6)
            assert m_meas == pytest.approx(mag, rel=0.15), (col, h, m_meas, mag)


# ------------------------------------------------------------- V-SPECT-EN

#: test source in the air of HousingInterior of head 0, 20 mm in front of the
#: crystal: geometric efficiency ~0.4, so 2e5 photons give a clean photopeak
NEAR = [100.0, 0.0, 0.0]


@pytest.mark.slow
@pytest.mark.parametrize("energy", [27.0, 122.0, 140.0, 159.0])
def test_energy_resolution_per_digitizer(energy: float, tmp_path: Path) -> None:
    src = {"position_mm": NEAR, "energy_kev": energy, "activity_bq": 2.0e6}
    cfg = _config(
        "1MGP10", seed=2000 + int(energy), intervals=[[0.0, 0.1]], test_source=src
    )
    s = _run(cfg, tmp_path)
    hits = load_hits(tmp_path / "hits.root")
    tested = 0
    for k, macro in enumerate(DIGITIZER_MACROS):
        c = chain_from_spec(interpret(HEAD, macro).digitizer)
        if abs(c.e_ref_kev - energy) > 1e-9:
            continue
        stages = run_chain(hits, c, np.random.default_rng(k))
        res = energy_resolution(
            stages["blurring"]["energy_kev"], (0.8 * energy, 1.2 * energy)
        )
        assert res["peak_kev"] == pytest.approx(energy, rel=0.01), (macro, res)
        assert res["fwhm_percent"] == pytest.approx(100 * c.resolution, abs=1.0), (
            macro,
            res,
        )
        tested += 1
    assert tested >= 1
    assert s.chain is not None


# ------------------------------------------------------------- T-MOTION + SP-7b


@pytest.mark.slow
def test_orbit_moves_off_axis_point_and_interfile_orientation(tmp_path: Path) -> None:
    """Two views, heads at 0 and 90 deg: the off-axis point's image moves as
    predicted (1 pixel); the head-frame Interfile image (SP-7b, plane YZ)
    has the same orientation as the ID image (SP-7a)."""
    src = {"position_mm": [0, 8, 4], "energy_kev": 122.0, "activity_bq": 1.0e7}
    cfg = _config(
        "1MGP10",
        seed=3000,
        intervals=[[0.0, 0.1], [0.1, 0.2]],
        test_source=src,
        head_orbit_speed_deg_per_s=900.0,  # 90 deg at the start of run 1
        outputs={"interfile": {"pixel_number": [72, 72], "pixel_size_mm": [2.0, 2.0],
                               "plane": "YZ", "frame": "head"}},
    )  # fmt: skip
    s = _run(cfg, tmp_path)
    assert [a["SPECThead"] for a in s.run_angles] == pytest.approx([0.0, 90.0])
    inter = np.fromfile(tmp_path / "projection_interfile.sin", dtype="<u2").reshape(
        4, 72, 72
    )
    for run, angle in enumerate((0.0, 90.0)):
        img = read_id_projection(tmp_path / f"projection_run{run}.bin")
        for ap in apertures(s.model, s.overrides, angle):
            pred = project_point(
                s.model, np.array(src["position_mm"], float), ap, s.overrides, angle
            )
            w = _window(img[ap.head], pred.row, pred.col)
            row, col = _centroid(w)
            assert abs(row - pred.row) < 1 and abs(col - pred.col) < 1, (run, ap.head)
            # Interfile pixel (v, u) = (z, y) / 2 mm + 36 in the head frame
            yz = pred.head_yz_mm
            wi = _window(inter[2 * run + ap.head], yz[1] / 2 + 36, yz[0] / 2 + 36)
            vi, ui = _centroid(wi)
            assert abs(ui - (yz[0] / 2 + 36)) < 1 and abs(vi - (yz[1] / 2 + 36)) < 1
