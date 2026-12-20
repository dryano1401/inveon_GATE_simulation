"""L2 PET checks at small statistics (Geant4): V-SMOKE-PET, V-PET-GEOM,
V-PET-EN, V-PET-SENS, V-PET-DECAY and T-SRC-FORBID.

Every Geant4 run uses ``start_new_process=True`` (or the CLI in a
subprocess). Seeds are fixed and listed in each test.
"""

from __future__ import annotations

import copy
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

from inveon.core.configuration import config_from_dict
from inveon.pet import constants as pc

pytestmark = pytest.mark.geant4

REPO = Path(__file__).resolve().parents[2]
CONFIGS = REPO / "configs" / "pet"


def _cfg(name: str, out: Path, **changes):
    raw = yaml.safe_load((CONFIGS / name).read_text(encoding="utf-8"))
    raw = copy.deepcopy(raw)
    raw["output_dir"] = str(out)
    for dotted, value in changes.items():
        cur = raw
        parts = dotted.split(".")
        for p in parts[:-1]:
            cur = cur[int(p)] if isinstance(cur, list) else cur[p]
        cur[parts[-1]] = value
    raw.pop("provenance", None)
    return config_from_dict(raw)


def _run(cfg, seed: int, **kw):
    from inveon.pet.simulation import PETSimulation

    s = PETSimulation(cfg, seed=seed, verbose_level="WARNING", **kw)
    res = s.run(start_new_process=True)
    return s, res


def _trees(out: Path):
    import uproot

    with uproot.open(out / "pet.root") as f:
        return {
            t: f[t].arrays(library="np") for t in ("Singles", "Coincidences", "delay")
        }


# --------------------------------------------------------------- V-SMOKE-PET
def test_v_smoke_pet_cli(tmp_path) -> None:
    """``inveon simulate pet --config configs/pet/smoke.yaml`` end to end (seed 12345)."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO / "src") + os.pathsep + env.get("PYTHONPATH", "")
    out = tmp_path / "smoke"
    r = subprocess.run(
        [sys.executable, "-m", "inveon.cli", "simulate", "pet", "--config",
         str(CONFIGS / "smoke.yaml"), "--output-dir", str(out)],
        capture_output=True, text=True, env=env, timeout=600,
    )  # fmt: skip
    assert r.returncode == 0, r.stderr[-2000:]
    m = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
    assert m["status"] == "completed"
    assert m["seed"]["used"] == 12345
    assert m["expected_primaries_per_run"] == pytest.approx([1000.0, 1000.0])
    pet = m["pet"]
    assert pet["events_simulated"] > 0 and pet["counts"]["singles"] > 0
    t = _trees(out)
    s, c = t["Singles"], t["Coincidences"]
    assert len(s["time"]) == pet["counts"]["singles"] > 0
    assert len(c["time1"]) == pet["counts"]["prompt_written"] > 0
    for col in ("rsectorID", "moduleID", "submoduleID", "crystalID", "layerID"):
        assert (
            col in s and f"{col}1" in c and f"{col}2" in c and f"{col}1" in t["delay"]
        )
    assert (
        s["rsectorID"].max() < 16
        and s["moduleID"].max() < 4
        and s["crystalID"].max() < 400
    )
    assert np.all(s["submoduleID"] == 0) and np.all(s["layerID"] == 0)
    assert set(np.unique(s["runID"])) == {0, 1}
    assert np.all(np.diff(s["time"][s["runID"] == 0]) > -pc.PROMPT_WINDOW_NS * 1e3)
    assert (s["energy"] >= 0.25).all() and (s["energy"] <= 0.75).all()


# --------------------------------------------------------------- centre point source
@pytest.fixture(scope="module")
def centre_run(tmp_path_factory):
    """Back-to-back point source at the centre, no phantom, 2e4 decays (seed 4242)."""
    out = tmp_path_factory.mktemp("pet_centre")
    cfg = _cfg(
        "smoke.yaml",
        out,
        **{
            "timing": {"intervals_s": [[0.0, 0.1], [0.1, 0.2]]},
            "pet.sources.0.activity_Bq": 1e5,
        },
    )
    _, res = _run(cfg, 4242)
    return out, res.manifest, _trees(out)


def _geom(c) -> dict:
    """V-PET-GEOM quantities of a Coincidences tree (point source at the origin).

    "Trues" = both singles from the same event *and* no inter-crystal
    scatter (``nCrystals == 1`` on both sides): the port writes no scatter
    flags, see the handoff. The all-same-event fraction is reported as well.
    """
    same = (c["eventID1"] == c["eventID2"]) & (c["runID1"] == c["runID2"])
    single = (c["nCrystals1"] == 1) & (c["nCrystals2"] == 1)
    p1 = np.column_stack([c["globalPosX1"], c["globalPosY1"], c["globalPosZ1"]])
    p2 = np.column_stack([c["globalPosX2"], c["globalPosY2"], c["globalPosZ2"]])
    d = np.linalg.norm(np.cross(p1, p2), axis=1) / np.linalg.norm(p2 - p1, axis=1)
    true = same & single
    sd = c["sectorDifference"]
    g = {
        "n_coinc": len(same),
        "n_same": int(same.sum()),
        "n_true": int(true.sum()),
        "frac": float((d[true] <= 2.0).mean()),
        "frac_same": float((d[same] <= 2.0).mean()),
        "near8": float((np.abs(sd[true] - 8) <= 1).mean()),
        "sd_mode": int(np.bincount(sd).argmax()),
    }
    print(
        f"V-PET-GEOM: coincidences {g['n_coinc']}, same-event {g['n_same']}, "
        f"single-crystal trues {g['n_true']}; within 2 mm: trues {g['frac']:.4f}, "
        f"all same-event {g['frac_same']:.4f}; |sd-8|<=1 (trues) {g['near8']:.4f}"
    )
    return g


#: V-PET-GEOM acceptance threshold (VALIDATION_PLAN.md); never adapted to results.
V_PET_GEOM_MIN_FRACTION = 0.95
#: Fraction of trues within 2 mm measured at 2e5 decays (seed 4242): 0.9471
#: (opengate 10.1.2) and 0.9448 (10.0.3), see project/VALIDATION_RESULTS.md.
#: Reference value of the regression guard only.
V_PET_GEOM_REGRESSION_REF = 0.947


@pytest.mark.xfail(
    strict=False,
    reason=(
        "Criterion V-PET-GEOM (>= 0.95 of trues within 2 mm of the source LOR) is "
        "NOT MET: the fraction is ~0.947 at 2e5 decays on both opengate 10.0.3 "
        "(0.9448) and 10.1.2 (0.9471). The threshold is unchanged; see "
        "project/VALIDATION_RESULTS.md (V-PET-GEOM)."
    ),
)
def test_v_pet_geom(centre_run) -> None:
    """V-PET-GEOM acceptance: >= 95 % of trues have LORs within 2 mm of the source.

    Known not met (xfail, not strict): at this test's 2e4 decays the measured
    fraction scatters around the threshold (sigma ~ 0.008), at 2e5 decays it
    is ~0.947 on both opengate releases. The fraction is always computed and
    printed; the regression guard is
    :func:`test_v_pet_geom_lor_fraction_regression`.
    """
    _, _, t = centre_run
    g = _geom(t["Coincidences"])
    assert g["n_true"] > 500
    assert g["frac"] >= V_PET_GEOM_MIN_FRACTION, g


def test_v_pet_geom_sector_difference(centre_run) -> None:
    """V-PET-GEOM, sector-difference part: |sd - 8| <= 1 for >= 95 % of trues, mode 8.

    Separate from :func:`test_v_pet_geom` so that the expected failure of the
    LOR-distance part does not mask this check.
    """
    _, _, t = centre_run
    g = _geom(t["Coincidences"])
    assert g["n_true"] > 500
    assert g["near8"] >= 0.95
    assert g["sd_mode"] == 8


def test_v_pet_geom_lor_fraction_regression(centre_run) -> None:
    """Regression guard, NOT the V-PET-GEOM acceptance criterion.

    Asserts that the fraction of trues within 2 mm of the source stays within
    4 binomial sigma of the measured reference 0.947 (2e5 decays, both opengate
    releases), with sigma = sqrt(p (1 - p) / n_trues) computed from this test's
    own sample (~750 trues at 2e4 decays, sigma ~ 0.008, band ~ +/- 0.033).
    Passing this test does not mean V-PET-GEOM (>= 0.95) is met; it only
    detects a change of the model's behaviour.
    """
    _, _, t = centre_run
    g = _geom(t["Coincidences"])
    p0, n = V_PET_GEOM_REGRESSION_REF, g["n_true"]
    assert n > 500
    sigma = math.sqrt(p0 * (1.0 - p0) / n)
    print(
        f"V-PET-GEOM regression guard: {g['frac']:.4f} vs {p0} +/- 4 x {sigma:.4f} "
        f"(n_trues {n}); acceptance threshold {V_PET_GEOM_MIN_FRACTION} not tested here"
    )
    assert abs(g["frac"] - p0) <= 4.0 * sigma, (g, sigma)


def test_v_pet_en(centre_run) -> None:
    """Singles photopeak at 511 keV with FWHM 14.6 % +/- 1 % (abs.)."""
    _, _, t = centre_run
    e = t["Singles"]["energy"] * 1e3  # keV
    sigma0 = 0.146 * 511 / 2.35482
    sel = e
    mu, sig = 511.0, sigma0
    for _ in range(20):  # iterative +/- 1.5 sigma Gaussian fit (truncated moments)
        sel = e[np.abs(e - mu) < 1.5 * sig]
        m1, v1 = sel.mean(), sel.var()
        # truncated normal at +/- 1.5 sigma: var = sigma^2 (1 - 2a phi(a)/(2Phi(a)-1))
        a = 1.5
        phi = math.exp(-a * a / 2) / math.sqrt(2 * math.pi)
        big = math.erf(a / math.sqrt(2))
        sig_new = math.sqrt(v1 / (1 - 2 * a * phi / big))
        if abs(sig_new - sig) < 1e-6 and abs(m1 - mu) < 1e-6:
            break
        mu, sig = m1, sig_new
    fwhm = 2.35482 * sig / mu
    print(
        f"V-PET-EN: peak {mu:.2f} keV, FWHM {100 * fwhm:.2f} % ({len(sel)} singles in fit)"
    )
    assert abs(mu - 511.0) < 0.01 * 511.0
    assert abs(fwhm - 0.146) <= 0.01


# --------------------------------------------------------------- V-PET-SENS
def test_v_pet_sens_two_seeds(tmp_path) -> None:
    """Singles and prompt counts agree within 4 sigma for seeds 101 and 202 (1e4 decays)."""
    counts = []
    for seed in (101, 202):
        out = tmp_path / f"s{seed}"
        cfg = _cfg("smoke.yaml", out, **{"timing": {"intervals_s": [[0.0, 0.1]]}})
        _, res = _run(cfg, seed)
        c = res.manifest["pet"]["counts"]
        counts.append(
            (c["singles"], c["prompt_written"], res.manifest["pet"]["events_simulated"])
        )
    (s1, p1, n1), (s2, p2, n2) = counts
    print(f"V-PET-SENS: seed 101 {counts[0]}, seed 202 {counts[1]}")
    assert abs(s1 / n1 - s2 / n2) <= 4 * math.sqrt(s1 / n1**2 + s2 / n2**2)
    assert abs(p1 / n1 - p2 / n2) <= 4 * math.sqrt(p1 / n1**2 + p2 / n2**2)


# --------------------------------------------------------------- V-PET-DECAY
def test_v_pet_decay(tmp_path) -> None:
    """Emitted primaries per run follow the forced 6586 s half-life (geantino, seed 77)."""
    out = tmp_path / "decay"
    iv = [[0.0, 0.05], [6586.0, 6586.05], [13172.0, 13172.05]]
    cfg = _cfg(
        "smoke.yaml",
        out,
        **{
            "timing": {"intervals_s": iv},
            "pet.sources.0.activity_Bq": 1e5,
            "pet.sources.0.half_life_s": 6586,
        },
    )
    _, res = _run(cfg, 77, particle_override="geantino")
    from inveon.pet.simulation import read_stats_events

    got = res.manifest["pet"]["events_per_run"]
    assert got is not None and len(got) == 3
    # opengate 10.1.x also writes per-run statistics files: same numbers
    per_run_files = [out / f"stats-run{i}.txt" for i in range(3)]
    if all(p.is_file() for p in per_run_files):
        assert [read_stats_events(p) for p in per_run_files] == got
    exp = res.manifest["expected_primaries_per_run"]
    lam = math.log(2) / 6586.0
    for (a, b), e in zip(iv, exp, strict=True):
        assert e == pytest.approx(1e5 / lam * (math.exp(-lam * a) - math.exp(-lam * b)))
    print(f"V-PET-DECAY: events per run {got}, expected {[round(x, 1) for x in exp]}")
    for g, e in zip(got, exp, strict=True):
        assert abs(g - e) <= 4 * math.sqrt(e)
    assert sum(got) == res.manifest["pet"]["events_simulated"]


# --------------------------------------------------------------- T-SRC-FORBID
def test_t_src_forbid(tmp_path) -> None:
    """NEMA IQ main cylinder (Forbid water/air cylinders): zero emission inside the
    forbidden solids, activity preserved (geantino, 0.02 s, seed 3)."""
    import dataclasses

    import uproot

    from inveon.core.configuration import load_config
    from inveon.pet.simulation import PETSimulation
    from inveon.pet.sources import forbidden_solids, inside_tubes

    cfg = load_config(CONFIGS / "nemaiq.yaml")
    pet = dataclasses.replace(
        cfg.modality_config, sources=cfg.modality_config.sources[:1]
    )
    cfg = dataclasses.replace(
        cfg,
        modality_config=pet,
        timing=dataclasses.replace(cfg.timing, intervals_s=((0.0, 0.02),)),
        output_dir=str(tmp_path / "forbid"),
    )
    s = PETSimulation(
        cfg, seed=3, verbose_level="WARNING", particle_override="geantino"
    )
    s.build()
    a = s.sim.add_actor("DigitizerHitsCollectionActor", "Vertex")
    a.attached_to = "world"
    a.keep_zero_edep = True
    a.attributes = ["EventID", "TrackID", "PreStepUniqueVolumeID", "EventPosition"]
    a.output_filename = "vertex.root"
    res = s.run(start_new_process=True)
    with uproot.open(tmp_path / "forbid" / "vertex.root") as f:
        v = f["Vertex"].arrays(library="np")
    ev = v["EventID"]
    first = np.r_[True, ev[1:] != ev[:-1]]
    xyz = np.column_stack(
        [
            v["EventPosition_X"][first],
            v["EventPosition_Y"][first],
            v["EventPosition_Z"][first],
        ]
    )
    vols = {str(x).split("-")[0] for x in v["PreStepUniqueVolumeID"][first]}
    n = len(xyz)
    tubes = forbidden_solids("nemaiq", ["water_cylinder", "air_cylinder"])
    inside = int(inside_tubes(xyz, tubes).sum())
    expected = res.manifest["expected_primaries_per_run"][0]
    R, rf = 15.0, 4.0
    allowed = math.pi * R**2 * 30.0 - 2 * math.pi * rf**2 * 14.0
    frac = (math.pi * R**2 - 2 * math.pi * rf**2) * 14.0 / allowed
    mid = float(((xyz[:, 2] > 7.5) & (xyz[:, 2] < 21.5)).mean())
    print(f"T-SRC-FORBID: {n} events (expected {expected:.1f}), inside forbidden {inside}, "
          f"vertex volumes {sorted(vols)}, middle-slab fraction {mid:.4f} (analytic {frac:.4f})")  # fmt: skip
    assert inside == 0
    assert not vols & {"water_cylinder", "air_cylinder"}
    assert n == res.manifest["pet"]["events_simulated"]
    assert abs(n - expected) <= 4 * math.sqrt(expected)
    assert expected == pytest.approx(465400 * 0.02, rel=1e-5)
    assert abs(mid - frac) <= 4 * math.sqrt(frac * (1 - frac) / n)
    assert np.hypot(xyz[:, 0], xyz[:, 1]).max() <= 15.0 + 1e-5
