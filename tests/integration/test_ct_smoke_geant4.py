"""V-SMOKE-CT: the CT model runs end to end and writes all outputs."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from inveon.analysis.ct_validation import build_config
from inveon.ct.simulation import CTSimulation

pytestmark = pytest.mark.geant4

REPO = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO / "configs" / "ct"


def _read_singles(path: Path) -> dict[str, np.ndarray]:
    import uproot

    with uproot.open(path) as f:
        return {k: np.asarray(v) for k, v in f["Singles"].arrays(library="np").items()}


@pytest.mark.legacy
def test_cli_smoke_default_model(tmp_path: Path) -> None:
    """``inveon simulate ct --config configs/ct/smoke.yaml`` (voxel phantom, 1e5 photons).

    Model default: full detector (D-007), 11.0123 deg cone (D-017).
    """
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "inveon.cli",
            "simulate",
            "ct",
            "--config",
            str(CONFIG_DIR / "smoke.yaml"),
            "--output-dir",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        timeout=600,
        cwd=REPO,
    )
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    m = json.loads((tmp_path / "run_manifest.json").read_text(encoding="utf-8"))
    assert m["modality"] == "ct" and m["seed"]["used"] == 20261220
    assert m["expected_primaries_total"] == pytest.approx(1e5)
    dig = m["digitizer"]
    # Poisson number of events around 1e5 (opengate activity mode)
    assert abs(dig["generated_events"] - 1e5) < 5 * np.sqrt(1e5)
    assert (
        dig["hits"]
        >= dig["adder_pulses"]
        >= dig["readout_pulses"]
        >= dig["singles"]
        > 0
    )
    assert dig["readout_pulses"] == dig["events_with_hits"]
    assert m["image_conversion"]["protrusion"]["outside_nonzero_voxels"] == 581
    for f in (
        "singles.root",
        "hits.root",
        "ct_counts.mha",
        "ct_energy_keV.mha",
        "ct_counts_rebin16.mha",
        "projections.json",
        "position.txt",
        "output.raw",
    ):
        assert (tmp_path / f).is_file(), f
    # cache of the converted phantom lives in the output dir, not the repo
    assert any((tmp_path / "cache").glob("*.mhd"))
    s = _read_singles(tmp_path / "singles.root")
    assert s["energy"].size == dig["singles"]
    assert np.all(s["energy"] >= 0.010)  # MeV, threshold 10 keV inclusive
    # default extent full (D-007): singles anywhere on the 101.376 x 67.584 mm
    # array, most of them outside the as-written cluster footprint
    assert m["model_notes"]["detector_extent"] == "full"
    assert np.all(np.abs(s["globalPosX"]) <= 101.376 / 2 + 1e-6)
    assert np.all(np.abs(s["globalPosY"]) <= 67.584 / 2 + 1e-6)
    outside = (np.abs(s["globalPosX"]) > 10.1376 / 2) | (
        np.abs(s["globalPosY"]) > 6.7584 / 2
    )
    assert outside.mean() > 0.5
    assert np.all((s["pixelX"] >= 0) & (s["pixelX"] <= 3071))
    assert np.all((s["pixelY"] >= 0) & (s["pixelY"] <= 2047))
    np.testing.assert_array_equal(s["pixelID"], s["pixelX"] + 3072 * s["pixelY"])
    raw = np.frombuffer((tmp_path / "output.raw").read_bytes(), dtype=">i4")
    assert raw.size == 1201 * 1201 and raw.sum() == dig["singles"]
    proj = json.loads((tmp_path / "projections.json").read_text(encoding="utf-8"))
    assert proj["total_counts"] == dig["singles"]


@pytest.mark.legacy
def test_smoke_as_shipped(tmp_path: Path) -> None:
    """``as_shipped.yaml`` (extent as_written, 6.8 deg) at the smoke settings
    (seed 20261220, 1e5 photons, toRaw 10/60): singles only in the cluster
    footprint (F-CT1)."""
    cfg = build_config(
        CONFIG_DIR / "as_shipped.yaml",
        output_dir=tmp_path,
        seed=20261220,
        activity_Bq=1e5,
        overrides={"ct.output.toraw": {"binsize": 10, "maxsize": 60}},
        name_suffix="smoke",
    )
    res = CTSimulation(cfg, verbose_level="WARNING").run(start_new_process=True)
    m = res.manifest
    dig = m["digitizer"]
    assert m["model_notes"]["detector_extent"] == "as_written"
    assert abs(dig["generated_events"] - 1e5) < 5 * np.sqrt(1e5)
    assert dig["singles"] > 0
    s = _read_singles(tmp_path / "singles.root")
    assert s["energy"].size == dig["singles"]
    # as written (F-CT1): every single lies within the cluster footprint
    assert np.all(np.abs(s["globalPosX"]) <= 10.1376 / 2 + 1e-6)
    assert np.all(np.abs(s["globalPosY"]) <= 6.7584 / 2 + 1e-6)
    assert np.all((s["pixelX"] >= 1382) & (s["pixelX"] <= 1689))
    assert np.all((s["pixelY"] >= 921) & (s["pixelY"] <= 1126))
    np.testing.assert_array_equal(s["pixelID"], s["pixelX"] + 3072 * s["pixelY"])
    raw = np.frombuffer((tmp_path / "output.raw").read_bytes(), dtype=">i4")
    assert raw.size == 1201 * 1201 and raw.sum() == dig["singles"]


def test_air_scan_smoke_without_legacy(tmp_path: Path) -> None:
    """Air scan (no phantom, no legacy files), default detector and cone, 2e5 photons."""
    cfg = build_config(
        CONFIG_DIR / "air_scan.yaml",
        output_dir=tmp_path,
        seed=1,
        activity_Bq=2e5,
        name_suffix="smoke",
    )
    res = CTSimulation(cfg, verbose_level="WARNING").run(start_new_process=True)
    dig = res.manifest["digitizer"]
    assert dig["singles"] > 0.1 * dig["generated_events"]
    s = _read_singles(tmp_path / "singles.root")
    # cone of 11.0123 deg (D-017) at SDD 275 mm: r <= 53.52 mm (+ rare air scatter)
    r = np.hypot(s["globalPosX"], s["globalPosY"])
    assert np.mean(r <= 275 * np.tan(np.deg2rad(11.0123)) + 0.1) > 0.995
    assert np.mean(r > 275 * np.tan(np.deg2rad(6.8)) + 0.1) > 0.3  # beyond 6.8 deg
    assert res.manifest["model_notes"]["detector_extent"] == "full"


def test_optional_dose_actor_smoke(tmp_path: Path) -> None:
    """Optional, NOT validated DoseActor (off by default, CT-7): it runs and writes output."""
    cfg = build_config(
        CONFIG_DIR / "air_scan.yaml",
        output_dir=tmp_path,
        seed=5,
        activity_Bq=1e5,
        overrides={
            "ct.phantom": {
                "type": "test_object",
                "test_object": {
                    "shape": "cylinder",
                    "material": "Polyethylene",
                    "radius_mm": 12.5,
                    "height_mm": 70.0,
                    "rotation": {"axis": [0, 1, 0], "angle_deg": 90},
                },
            },
            "ct.dose": {"enabled": True, "attached_to": "test_object"},
        },
        name_suffix="dose",
    )
    res = CTSimulation(cfg, verbose_level="WARNING").run(start_new_process=True)
    files = res.manifest["outputs"]["dose"]["files"]
    assert any(f.endswith("dose_dose.mhd") for f in files)
    assert res.manifest["model_notes"]["dose_actor"].startswith(
        "enabled, NOT validated"
    )
