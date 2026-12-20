"""CT-2 spectrum: packaged table, GPS Arb/Lin PDF, CDF knots, offline sampler."""

from __future__ import annotations

import hashlib

import numpy as np
import pytest
from scipy import stats

from inveon.ct.spectrum import (
    SPECTRUM_SHA256,
    XRaySpectrum,
    load_spectrum,
    sample_gps_arb_lin,
    spectrum_path,
)


@pytest.fixture(scope="module")
def spec() -> XRaySpectrum:
    return load_spectrum()


def test_packaged_table_checksum_and_shape(spec: XRaySpectrum) -> None:
    assert (
        hashlib.sha256(spectrum_path().read_bytes()).hexdigest()
        == SPECTRUM_SHA256["inveon_ct_80kVp.csv"]
    )
    assert spec.energies_keV.size == 84  # source_80v.mac lines 13-96
    assert spec.energies_keV[0] == 0.0 and spec.energies_keV[-1] == 83.0
    assert np.all(np.diff(spec.energies_keV) == 1.0)
    assert (spec.emin_keV, spec.emax_keV) == (9.0, 82.0)


def test_support_is_exactly_9_to_82_keV(spec: XRaySpectrum) -> None:
    w = spec.weights
    nz = np.flatnonzero(w > 0)
    assert spec.energies_keV[nz[0]] == 10.0 and spec.energies_keV[nz[-1]] == 81.0
    # Lin interpolation: density > 0 on (9, 82) only, so emin/emax cut nothing
    assert spec.mass_outside() < 1e-12
    assert spec.pdf(8.999) == 0.0 and spec.pdf(82.001) == 0.0


def test_pdf_is_piecewise_linear_and_normalised(spec: XRaySpectrum) -> None:
    e = np.linspace(0, 83, 200001)
    pdf = spec.pdf(e)
    assert np.trapezoid(pdf, e) == pytest.approx(1.0, abs=1e-8)
    # at the table points the pdf is proportional to the weights
    k = spec.pdf(spec.energies_keV) * spec.total_area()
    np.testing.assert_allclose(k, spec.weights, rtol=1e-12, atol=1e-12)


def test_cdf_and_bin_probabilities(spec: XRaySpectrum) -> None:
    assert spec.cdf(9.0) == pytest.approx(0.0, abs=1e-15)
    assert spec.cdf(82.0) == pytest.approx(1.0, abs=1e-12)
    p = spec.bin_probabilities(np.arange(9.0, 83.0, 1.0))
    assert p.sum() == pytest.approx(1.0, abs=1e-12)
    assert np.all(p >= 0)
    assert spec.mean_energy_keV() == pytest.approx(42.9108, abs=1e-3)


def test_cdf_knots_error_bound(spec: XRaySpectrum) -> None:
    e, c = spec.cdf_knots(64)
    assert e[0] == pytest.approx(9.0) and e[-1] == pytest.approx(82.0)
    assert c[0] == 0.0 and c[-1] == 1.0 and np.all(np.diff(c) >= 0)
    assert spec.cdf_knots_max_error(64) < 1e-6


def test_offline_gps_sampler_matches_pdf(spec: XRaySpectrum) -> None:
    rng = np.random.default_rng(20261220)
    x = sample_gps_arb_lin(spec, 400_000, rng)
    assert x.min() >= 9.0 and x.max() <= 82.0
    edges = np.arange(9.0, 83.0, 1.0)
    obs, _ = np.histogram(x, edges)
    exp = spec.bin_probabilities(edges) * x.size
    keep = exp > 5
    chi2 = ((obs[keep] - exp[keep]) ** 2 / exp[keep]).sum()
    assert stats.chi2.sf(chi2, keep.sum() - 1) > 1e-3


def test_invalid_tables_rejected() -> None:
    with pytest.raises(ValueError):
        XRaySpectrum(np.array([0.0, 0.0]), np.array([1.0, 1.0]), 0.0, 0.0)
    with pytest.raises(ValueError):
        XRaySpectrum(np.array([0.0, 1.0]), np.array([1.0, -1.0]), 0.0, 1.0)
    with pytest.raises(ValueError):
        XRaySpectrum(np.array([0.0, 1.0]), np.array([1.0, 1.0]), 0.0, 2.0)
