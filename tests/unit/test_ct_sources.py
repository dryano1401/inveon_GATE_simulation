"""CT-2 directions (T-SRC-DIR offline part) and the D-008 axis switch."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy as np
from scipy import stats

from inveon.core.configuration import load_config
from inveon.ct.sources import (
    gps_theta_range_deg,
    load_source_spectrum,
    sample_gps_iso_directions,
)

CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs" / "ct"


def _src(name: str = "as_shipped"):
    return load_config(CONFIG_DIR / f"{name}.yaml").modality_config.source


def test_theta_mapping_both_signs() -> None:
    src = _src()  # shipped macro, maxtheta 6.8 deg
    assert gps_theta_range_deg(src) == (180.0 - 6.8, 180.0)  # +1: toward +Z (D-008)
    lit = dataclasses.replace(src, axis_sign=-1)
    assert gps_theta_range_deg(lit) == (0.0, 6.8)  # literal macro: toward -Z (F-CT2)
    dflt = _src("default")  # model default, 11.0123 deg (D-017)
    assert gps_theta_range_deg(dflt) == (180.0 - 11.0123, 180.0)


def test_gps_iso_literal_points_away_from_detector() -> None:
    """F-CT2: GPS iso momentum is -(sin cos, sin sin, cos) -> theta 0..6.8 goes to -Z."""
    rng = np.random.default_rng(3)
    d = sample_gps_iso_directions((0.0, 6.8), (0.0, 360.0), 100_000, rng)
    assert np.all(d[:, 2] < 0)
    np.testing.assert_allclose(np.linalg.norm(d, axis=1), 1.0, atol=1e-12)
    cmin = np.cos(np.deg2rad(6.8))
    assert np.all(-d[:, 2] >= cmin - 1e-12)


def test_gps_iso_mirrored_points_to_detector_and_is_uniform_in_cos() -> None:
    src = _src()
    rng = np.random.default_rng(4)
    d = sample_gps_iso_directions(gps_theta_range_deg(src), src.phi_deg, 200_000, rng)
    assert np.all(d[:, 2] > 0)
    cmin = np.cos(np.deg2rad(6.8))
    u = (d[:, 2] - cmin) / (1 - cmin)
    assert stats.kstest(u, "uniform").pvalue > 1e-3
    phi = np.mod(np.arctan2(d[:, 1], d[:, 0]), 2 * np.pi) / (2 * np.pi)
    assert stats.kstest(phi, "uniform").pvalue > 1e-3


def test_source_spectrum_loads() -> None:
    s = load_source_spectrum(_src())
    assert s.energies_keV.size == 84 and s.emin_keV == 9.0
