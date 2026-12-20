"""Analytic helpers used by the CT validation checks."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.analysis.ct_attenuation import (
    MU_RHO_CM2_G,
    cone_average_transmission,
    mu_linear_per_mm,
    spectrum_primary_transmission,
)
from inveon.analysis.ct_profiles import (
    cone_acceptance,
    cone_edge_radius,
    cylinder_shadow_half_width,
    fit_cylinder_edges,
    flat_field_model,
    pixel_centres,
)
from inveon.ct.spectrum import load_spectrum


def test_mu_values_and_monotonic() -> None:
    e = np.arange(9.0, 83.0)
    mu = mu_linear_per_mm("Polyethylene", e)
    assert np.all(np.diff(mu) < 0)
    # at table energies the value is the tabulated XCOM mu/rho x density
    e_tab, mr, rho = MU_RHO_CM2_G["Polyethylene"]
    np.testing.assert_allclose(
        mu_linear_per_mm("Polyethylene", e_tab), mr * rho / 10.0, rtol=1e-12
    )
    assert mu_linear_per_mm("Polyethylene", 40.0) == pytest.approx(
        0.2275 * 0.96 / 10.0, rel=1e-12
    )
    # log-log interpolation lies between the neighbouring table values
    m = mu_linear_per_mm("Polyethylene", 40.5)
    assert (
        mu_linear_per_mm("Polyethylene", 41.0)
        < m
        < mu_linear_per_mm("Polyethylene", 40.0)
    )
    assert mu_linear_per_mm("Air", 40.0) < 1e-4
    with pytest.raises(ValueError):
        mu_linear_per_mm("Air", 8.0)


def test_cone_average_transmission_limits() -> None:
    mu = np.array([0.01, 0.02])
    t0 = cone_average_transmission(mu, 20.0, 1e-6)
    np.testing.assert_allclose(t0, np.exp(-mu * 20.0), rtol=1e-9)
    t = cone_average_transmission(mu, 20.0, 6.8)
    assert np.all(t < t0) and np.all(t > np.exp(-mu * 20.0 / np.cos(np.deg2rad(6.8))))


def test_spectrum_transmission_between_mono_limits() -> None:
    s = load_spectrum()
    t = spectrum_primary_transmission(s, [("Polyethylene", 20.0)], 6.8)
    lo = np.exp(-mu_linear_per_mm("Polyethylene", 9.0) * 20.0)
    hi = np.exp(-mu_linear_per_mm("Polyethylene", 82.0) * 20.0)
    assert lo < t < hi


def test_geometry_helpers() -> None:
    assert cone_edge_radius(275.0, 6.8) == pytest.approx(
        275.0 * np.tan(np.deg2rad(6.8))
    )
    assert flat_field_model(np.array([0.0]), 275.0)[0] == pytest.approx(1.0)
    w = cylinder_shadow_half_width(10.0, 150.0, 275.0)
    assert w == pytest.approx(275.0 * 10.0 / np.sqrt(150.0**2 - 10.0**2))
    X, Y = pixel_centres(4, 2, 1.0, 2.0)
    np.testing.assert_allclose(X[0], [-1.5, -0.5, 0.5, 1.5])
    np.testing.assert_allclose(Y[:, 0], [-1.0, 1.0])
    acc = cone_acceptance(6.8, 275.0, 50.688, 33.792)
    assert acc == pytest.approx(1.0)


def test_fit_cylinder_edges_on_synthetic_profile() -> None:
    sod, sdd, R = 150.0, 275.0, 10.0
    x = np.linspace(-40, 40, 801)
    # chord length through the cylinder along the ray of each detector x
    s = x * sod / sdd
    chord = 2 * np.sqrt(np.clip(R**2 - s**2, 0, None))
    prof = 1000 * np.exp(-0.03 * chord)
    fit = fit_cylinder_edges(x, prof, sod, sdd, R)
    exact = cylinder_shadow_half_width(R, sod, sdd)
    assert abs(fit.edge_plus_mm - exact) < 0.2 and abs(fit.edge_minus_mm + exact) < 0.2
