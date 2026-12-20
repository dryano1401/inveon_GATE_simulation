# ruff: noqa: N803 -- physical unit names (keV, Bq, MeV) keep their conventional case
"""Spectrum-weighted Beer-Lambert expectations for the CT checks (V-CT-ATT, V-CT-FLAT).

Mass attenuation coefficients (total, **with** coherent scattering, cm²/g)
from NIST XCOM (M.J. Berger et al., XCOM: Photon Cross Sections Database,
https://physics.nist.gov/cgi-bin/Xcom/xcom3_2 and xcom3_3), retrieved
2026-12-20 for the energies 9-82 keV in 1 keV steps, for

* ``Polyethylene``: formula C2H4 (XCOM mass fractions H 0.143715,
  C 0.856285; the material DB defines Polyethylene as H2 C1, 0.96 g/cm³),
* ``Air``: the DB composition by mass N 0.755268, O 0.231781, Ar 0.012827,
  C 0.000124 (1.29 mg/cm³).

"Primary transmission" = probability that a photon crosses the material
without any interaction (photoelectric, Compton or Rayleigh), hence the
total cross section with coherent scattering.
Between table energies μ/ρ is interpolated log-log.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from inveon.ct.spectrum import XRaySpectrum

__all__ = [
    "MU_RHO_CM2_G",
    "XCOM_SOURCE",
    "cone_average_transmission",
    "mu_linear_per_mm",
    "spectrum_primary_transmission",
]

XCOM_SOURCE = "NIST XCOM, physics.nist.gov/cgi-bin/Xcom (retrieved 2026-12-20)"

_E = np.arange(9.0, 83.0)
# fmt: off
_PE = [2.817, 2.087, 1.606, 1.276, 1.042, 0.8722, 0.7455, 0.6492, 0.5747, 0.5161,
       0.4693, 0.4316, 0.4007, 0.3752, 0.3539, 0.3360, 0.3207, 0.3077, 0.2964, 0.2867,
       0.2782, 0.2707, 0.2640, 0.2581, 0.2529, 0.2481, 0.2438, 0.2400, 0.2364, 0.2332,
       0.2302, 0.2275, 0.2250, 0.2226, 0.2204, 0.2184, 0.2165, 0.2147, 0.2130, 0.2114,
       0.2099, 0.2084, 0.2070, 0.2057, 0.2045, 0.2033, 0.2021, 0.2010, 0.2000, 0.1989,
       0.1979, 0.1970, 0.1961, 0.1952, 0.1943, 0.1934, 0.1926, 0.1918, 0.1910, 0.1903,
       0.1895, 0.1888, 0.1881, 0.1874, 0.1867, 0.1860, 0.1854, 0.1847, 0.1841, 0.1835,
       0.1829, 0.1823, 0.1817, 0.1811]
_AIR = [6.989, 5.120, 3.874, 3.012, 2.398, 1.949, 1.614, 1.358, 1.160, 1.003,
        0.8787, 0.7780, 0.6957, 0.6278, 0.5713, 0.5239, 0.4837, 0.4496, 0.4202, 0.3949,
        0.3730, 0.3538, 0.3370, 0.3222, 0.3090, 0.2974, 0.2869, 0.2776, 0.2692, 0.2616,
        0.2547, 0.2485, 0.2428, 0.2375, 0.2328, 0.2283, 0.2243, 0.2205, 0.2170, 0.2138,
        0.2108, 0.2080, 0.2053, 0.2028, 0.2005, 0.1983, 0.1963, 0.1943, 0.1925, 0.1907,
        0.1891, 0.1875, 0.1860, 0.1845, 0.1832, 0.1818, 0.1806, 0.1794, 0.1782, 0.1771,
        0.1760, 0.1750, 0.1740, 0.1730, 0.1721, 0.1712, 0.1703, 0.1694, 0.1686, 0.1678,
        0.1670, 0.1662, 0.1655, 0.1648]
# fmt: on

#: ``{material: (energies_keV, mu_over_rho_cm2_per_g, density_g_cm3)}``
MU_RHO_CM2_G: dict[str, tuple[NDArray, NDArray, float]] = {
    "Polyethylene": (_E, np.asarray(_PE), 0.96),
    "Air": (_E, np.asarray(_AIR), 1.29e-3),
}


def mu_linear_per_mm(material: str, energy_keV: NDArray | float) -> NDArray:
    """Linear attenuation coefficient (1/mm), log-log interpolation in XCOM."""
    e, mr, rho = MU_RHO_CM2_G[material]
    x = np.asarray(energy_keV, dtype=float)
    if np.any(x < e[0]) or np.any(x > e[-1]):
        raise ValueError("energy outside the 9-82 keV XCOM table")
    return np.exp(np.interp(np.log(x), np.log(e), np.log(mr))) * rho / 10.0


def cone_average_transmission(
    mu_per_mm: NDArray, path_mm: float, theta_max_deg: float, n_cos: int = 2001
) -> NDArray:
    """⟨exp(-μ L / cos θ)⟩ for directions uniform in cos θ ∈ [cos θmax, 1].

    ``path_mm`` is the thickness along the cone axis (slab normal to it).
    Returns one value per μ.
    """
    c = np.linspace(np.cos(np.deg2rad(theta_max_deg)), 1.0, n_cos)
    m = np.asarray(mu_per_mm, dtype=float)[:, None]
    return np.trapezoid(np.exp(-m * path_mm / c[None, :]), c, axis=1) / (c[-1] - c[0])


def spectrum_primary_transmission(
    spectrum: XRaySpectrum,
    layers: list[tuple[str, float]],
    theta_max_deg: float = 0.0,
    n_energy: int = 7301,
) -> float:
    """Spectrum-weighted primary transmission through slabs ``[(material, mm)]``.

    With ``theta_max_deg > 0`` the path is averaged over the cone (uniform in
    cos θ); the layers are slabs normal to the cone axis.
    """
    e = np.linspace(spectrum.emin_keV, spectrum.emax_keV, n_energy)
    p = spectrum.pdf(e)
    mu_l = sum(mu_linear_per_mm(m, e) * t for m, t in layers)
    if theta_max_deg > 0:
        t = cone_average_transmission(mu_l, 1.0, theta_max_deg)
    else:
        t = np.exp(-mu_l)
    return float(np.trapezoid(p * t, e) / np.trapezoid(p, e))
