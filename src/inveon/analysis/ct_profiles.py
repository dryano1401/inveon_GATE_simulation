"""Geometry-based analysis of CT projections (V-CT-FLAT, V-CT-MAG).

Pure numpy/scipy; works on the ``(ny, nx)`` counts images of
:mod:`inveon.ct.projections` (or rebinned copies) with pixel-centre
coordinates in the detector frame.

Point-source flat-field model: photons uniform in solid angle inside the
cone; the number crossing a detector element of area ``A`` at distance
``SDD`` on the axis and polar angle θ is ``N A cos^3 θ / (Ω SDD^2)`` with
``Ω = 2π (1 - cos θmax)``. The detection probability of a 1 mm Si layer
changes with path ``1/cos θ`` by < 1 % within 6.8° (not modelled).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

__all__ = [
    "CylinderEdgeFit",
    "cone_acceptance",
    "cone_edge_radius",
    "cylinder_shadow_half_width",
    "fit_cylinder_edges",
    "flat_field_model",
    "pixel_centres",
    "radial_profile",
]


def pixel_centres(
    nx: int, ny: int, pitch_x: float, pitch_y: float
) -> tuple[NDArray, NDArray]:
    """Centred pixel-centre coordinate grids ``(X, Y)`` of shape ``(ny, nx)``."""
    x = (np.arange(nx) - 0.5 * (nx - 1)) * pitch_x
    y = (np.arange(ny) - 0.5 * (ny - 1)) * pitch_y
    return np.meshgrid(x, y)


def cone_edge_radius(sdd_mm: float, theta_max_deg: float) -> float:
    """Radius of the illuminated disc on the detector plane: SDD·tan θmax."""
    return float(sdd_mm * np.tan(np.deg2rad(theta_max_deg)))


def flat_field_model(r_mm: NDArray, sdd_mm: float) -> NDArray:
    """Relative fluence per unit area ``cos^3 θ`` at radius r (1 on axis)."""
    r = np.asarray(r_mm, dtype=float)
    return (sdd_mm / np.sqrt(sdd_mm**2 + r * r)) ** 3


def cone_acceptance(
    theta_max_deg: float, z_mm: float, half_x_mm: float, half_y_mm: float, n: int = 2000
) -> float:
    """Fraction of a cone (uniform in cos θ) hitting a centred rectangle at
    distance ``z_mm`` (deterministic midpoint integration in cos θ and φ)."""
    c0 = np.cos(np.deg2rad(theta_max_deg))
    c = c0 + (1 - c0) * (np.arange(n) + 0.5) / n
    phi = 2 * np.pi * (np.arange(n) + 0.5) / n
    t = np.sqrt(1 - c * c) / c * z_mm
    X = t[:, None] * np.cos(phi)[None, :]
    Y = t[:, None] * np.sin(phi)[None, :]
    return float(np.mean((np.abs(X) <= half_x_mm) & (np.abs(Y) <= half_y_mm)))


def radial_profile(
    image: NDArray, pitch_x: float, pitch_y: float, edges_mm: NDArray
) -> tuple[NDArray, NDArray, NDArray]:
    """Mean counts per pixel in radial annuli: ``(r_centre, mean, n_pixels)``."""
    ny, nx = image.shape
    X, Y = pixel_centres(nx, ny, pitch_x, pitch_y)
    r = np.hypot(X, Y).ravel()
    idx = np.digitize(r, edges_mm) - 1
    ok = (idx >= 0) & (idx < len(edges_mm) - 1)
    nb = len(edges_mm) - 1
    s = np.bincount(idx[ok], weights=image.ravel()[ok].astype(float), minlength=nb)
    n = np.bincount(idx[ok], minlength=nb)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = s / n
    return 0.5 * (edges_mm[1:] + edges_mm[:-1]), mean, n


def cylinder_shadow_half_width(radius_mm: float, sod_mm: float, sdd_mm: float) -> float:
    """Exact half-width of the shadow of a cylinder (axis ⟂ beam, through the
    isocentre) on the detector: tangent rays from the focal point,
    ``SDD·R / sqrt(SOD² - R²)``. The small-object limit is ``R·SDD/SOD``."""
    return float(sdd_mm * radius_mm / np.sqrt(sod_mm**2 - radius_mm**2))


@dataclass
class CylinderEdgeFit:
    """Result of :func:`fit_cylinder_edges`."""

    edge_minus_mm: float
    edge_plus_mm: float
    radius_fit_mm: float
    radius_err_mm: float
    mu_eff_per_mm: float


def fit_cylinder_edges(
    x_mm: NDArray,
    counts: NDArray,
    sod_mm: float,
    sdd_mm: float,
    r_guess_mm: float,
    window_mm: tuple[float, float] = (5.0, 4.0),
) -> CylinderEdgeFit:
    """Fit ``A cos^3θ exp(-μ chord)`` to a profile across a cylinder shadow.

    The profile ``counts(x)`` is taken perpendicular to the cylinder axis
    (axis along y, through the isocentre). A ray reaching detector
    coordinate ``x`` passes the axis at distance ``d = SOD |x| /
    sqrt(x² + SDD²)``; the chord is ``2 sqrt(R² - d²)``, scaled by
    ``sqrt(x² + SDD²)/SDD`` ... ``1`` (in-plane rays). Only points within
    ``window_mm = (inside, outside)`` of the expected edges are fitted,
    where a single effective μ describes the polychromatic transmission
    adequately. Each side (x < 0, x > 0) is fitted independently with free
    A, μ_eff, R; the projected edges are returned per side.
    """
    from scipy.optimize import curve_fit

    x = np.asarray(x_mm, dtype=float)
    y = np.asarray(counts, dtype=float)
    e0 = cylinder_shadow_half_width(r_guess_mm, sod_mm, sdd_mm)
    sel = (np.abs(x) > e0 - window_mm[0]) & (np.abs(x) < e0 + window_mm[1]) & (y > 0)

    def model(xx: NDArray, a: float, mu: float, r: float) -> NDArray:
        d = sod_mm * np.abs(xx) / np.sqrt(xx * xx + sdd_mm**2)
        chord = 2.0 * np.sqrt(np.clip(r * r - d * d, 0.0, None))
        return a * (sdd_mm / np.sqrt(sdd_mm**2 + xx * xx)) ** 3 * np.exp(-mu * chord)

    out = {}
    for side in (-1.0, 1.0):
        m = sel & (np.sign(x) == side)
        outer = m & (np.abs(x) > e0 + 0.5)
        a0 = float(np.median(y[outer])) if np.any(outer) else float(y[m].max())
        p, cov = curve_fit(
            model,
            x[m],
            y[m],
            p0=[a0, 0.02, r_guess_mm],
            sigma=np.sqrt(np.maximum(y[m], 1.0)),
            absolute_sigma=True,
        )
        out[side] = (float(p[2]), float(np.sqrt(cov[2, 2])), float(p[1]))
    em = -cylinder_shadow_half_width(out[-1.0][0], sod_mm, sdd_mm)
    ep = cylinder_shadow_half_width(out[1.0][0], sod_mm, sdd_mm)
    r = 0.5 * (out[-1.0][0] + out[1.0][0])
    rerr = 0.5 * float(np.hypot(out[-1.0][1], out[1.0][1]))
    mu = 0.5 * (out[-1.0][2] + out[1.0][2])
    return CylinderEdgeFit(em, ep, r, rerr, mu)
