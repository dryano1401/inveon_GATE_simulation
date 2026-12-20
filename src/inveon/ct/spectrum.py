# ruff: noqa: N803, N815 -- physical unit names (keV, Bq, MeV) keep their conventional case
"""CT X-ray spectrum (specification CT-2): table, PDF and GPS-exact sampling.

Legacy definition (``CT/mac/source_80v.mac``)::

    /gate/source/xraygun/gps/energytype Arb          # :8
    /gate/source/xraygun/gps/histname arb             # :9
    /gate/source/xraygun/gps/emin 9.00 keV            # :10
    /gate/source/xraygun/gps/emax 82.00 keV           # :11
    /gate/source/xraygun/gps/histpoint <E MeV> <w>    # :13-96 (84 points)
    /gate/source/xraygun/gps/arbint Lin               # :99

The 84 points are stored verbatim in the package data file
``inveon/data/spectra/inveon_ct_80kVp.csv`` (SHA-256 in
:data:`SPECTRUM_SHA256`, checked on load).

Geant4 GPS semantics (``G4SPSEneDistribution``, Geant4 v11.2.0 source, read
for this port; the algorithm is unchanged in substance since 9.x):

* ``LinearInterpolation()`` builds, for every segment ``i`` between points
  ``i-1`` and ``i``, the straight line through the two points (``Arb_grad``,
  ``Arb_cept``), its area ``Area_seg[i]`` and the normalised cumulative area
  ``IPDFArbEnergyH``. The PDF is therefore the **piecewise-linear function
  through the points**, normalised to unit area.
* ``GenArbPointEnergies()`` draws ``u`` and binary-searches the segment with
  ``cum[i-1] <= u < cum[i]``, then ``GenerateLinearEnergies(true)`` draws a
  *second* uniform number and inverts the linear CDF inside that segment
  exactly (root of ``g/2 E^2 + c E = ...``).
* ``emin``/``emax``: for ``Arb`` the rejection loop of ``GenerateOne`` uses
  ``ArbEmin/ArbEmax`` = first/last histogram point (0 and 83 keV), not the
  user ``emin``/``emax``. The tabulated weights are zero below 10 keV except
  for the linear ramp from 9 to 10 keV and zero from 82 keV on, so the
  support of the PDF is exactly [9, 82] keV: applying or ignoring
  ``emin 9 keV``/``emax 82 keV`` gives the **same** distribution. The port
  restricts the support to [emin, emax] and asserts that no probability is
  lost by doing so (:func:`XRaySpectrum.mass_outside`).

OpenGATE 10.1.2 does not expose GPS ``Arb``. Its ``spectrum_histogram`` with
``linear`` interpolation is a different construction (bin-centre segments
and a modified area formula, ``GateGenericSource.cpp``/
``GateSPSEneDistribution.cpp``) and it rescales the source activity by the
integral of the weights. The port therefore feeds opengate's ``CDF`` energy
mode (linear interpolation of the inverse CDF between knots,
``GateSPSEneDistribution::GenerateFromCDF``) with the **exact** CDF of the
piecewise-linear PDF evaluated on a fine knot grid (:meth:`cdf_knots`). The
probability of every interval between knots is exact; inside each
sub-interval of width ``1 keV / knots_per_keV`` the density is uniform
instead of linear. :meth:`cdf_knots_max_error` bounds the resulting CDF
error (< 1e-6 with the default 64 knots per keV).

:func:`sample_gps_arb_lin` is a numpy re-implementation of the GPS algorithm
itself (two uniforms, segment search, quadratic root), used by tests.
Energies are in keV in this module.
"""

from __future__ import annotations

import csv
import hashlib
import itertools
from dataclasses import dataclass
from decimal import Decimal
from importlib import resources
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

__all__ = [
    "DEFAULT_SPECTRUM",
    "SPECTRUM_SHA256",
    "XRaySpectrum",
    "load_spectrum",
    "sample_gps_arb_lin",
    "spectrum_path",
]

#: Package data file name of the 80 kVp spectrum (CT-2).
DEFAULT_SPECTRUM = "inveon_ct_80kVp.csv"
#: SHA-256 of the packaged CSV; any edit of the table must update this value.
SPECTRUM_SHA256 = {
    DEFAULT_SPECTRUM: "7579c604b1cae40176ab02a564f226c7d6f55874c1ab08a0c6d7aa4157d89366",
}


def spectrum_path(name: str = DEFAULT_SPECTRUM) -> Path:
    """Path of a packaged spectrum table (``inveon/data/spectra/<name>``)."""
    p = resources.files("inveon").joinpath("data", "spectra", name)
    return Path(str(p))


@dataclass(frozen=True)
class XRaySpectrum:
    """A GPS ``Arb`` point-wise spectrum with ``Lin`` interpolation.

    ``energies_keV`` strictly increasing, ``weights`` >= 0 (unnormalised).
    ``emin_keV``/``emax_keV`` restrict the support (see module docstring).
    """

    energies_keV: NDArray[np.float64]
    weights: NDArray[np.float64]
    emin_keV: float
    emax_keV: float
    source_lines: tuple[str, ...] = ()
    path: str | None = None
    sha256: str | None = None

    def __post_init__(self) -> None:
        e = np.asarray(self.energies_keV, dtype=float)
        w = np.asarray(self.weights, dtype=float)
        if e.ndim != 1 or e.shape != w.shape or e.size < 2:
            raise ValueError("energies and weights must be 1-D of equal length >= 2")
        if np.any(np.diff(e) <= 0):
            raise ValueError("spectrum energies must be strictly increasing")
        if np.any(w < 0):
            raise ValueError("spectrum weights must be >= 0")
        if not (e[0] <= self.emin_keV < self.emax_keV <= e[-1]):
            raise ValueError("need e[0] <= emin < emax <= e[-1]")
        object.__setattr__(self, "energies_keV", e)
        object.__setattr__(self, "weights", w)

    # ---------------------------------------------------------------- PDF
    def segment_areas(self) -> NDArray[np.float64]:
        """Trapezoid area of every segment (GPS ``Area_seg[1:]``), unnormalised."""
        e, w = self.energies_keV, self.weights
        return 0.5 * (w[1:] + w[:-1]) * np.diff(e)

    def total_area(self) -> float:
        """Integral of the piecewise-linear function over the whole table."""
        return float(self.segment_areas().sum())

    def pdf(self, energy_keV: NDArray[np.float64] | float) -> NDArray[np.float64]:
        """Normalised piecewise-linear PDF (1/keV); zero outside [emin, emax]."""
        x = np.asarray(energy_keV, dtype=float)
        y = np.interp(x, self.energies_keV, self.weights, left=0.0, right=0.0)
        y = np.where((x < self.emin_keV) | (x > self.emax_keV), 0.0, y)
        return y / self._support_area()

    def unnormalised_cdf(self, energy_keV: NDArray[np.float64] | float) -> NDArray:
        """Integral of the piecewise-linear function from the first point to E."""
        e, w = self.energies_keV, self.weights
        x = np.clip(np.asarray(energy_keV, dtype=float), e[0], e[-1])
        cum = np.concatenate([[0.0], np.cumsum(self.segment_areas())])
        i = np.clip(np.searchsorted(e, x, side="right") - 1, 0, e.size - 2)
        dx = x - e[i]
        slope = (w[i + 1] - w[i]) / (e[i + 1] - e[i])
        return cum[i] + w[i] * dx + 0.5 * slope * dx * dx

    def _support_area(self) -> float:
        a = self.unnormalised_cdf(np.array([self.emin_keV, self.emax_keV]))
        return float(a[1] - a[0])

    def cdf(self, energy_keV: NDArray[np.float64] | float) -> NDArray[np.float64]:
        """Normalised CDF on the support [emin, emax]."""
        x = np.clip(np.asarray(energy_keV, dtype=float), self.emin_keV, self.emax_keV)
        lo = self.unnormalised_cdf(self.emin_keV)
        return (self.unnormalised_cdf(x) - lo) / self._support_area()

    def mass_outside(self) -> float:
        """Fraction of the table's area outside [emin, emax] (0 for CT-2)."""
        return 1.0 - self._support_area() / self.total_area()

    def bin_probabilities(self, edges_keV: NDArray[np.float64]) -> NDArray:
        """Exact probability of each bin ``[edges[k], edges[k+1])``."""
        c = self.cdf(np.asarray(edges_keV, dtype=float))
        return np.diff(c)

    def mean_energy_keV(self) -> float:
        """Mean energy of the normalised PDF (exact for piecewise-linear)."""
        e = np.linspace(self.emin_keV, self.emax_keV, 200001)
        p = self.pdf(e)
        return float(np.trapezoid(e * p, e))

    # ---------------------------------------------------------------- CDF knots
    def cdf_knots(self, knots_per_keV: int = 64) -> tuple[NDArray, NDArray]:
        """(energies_keV, cdf) knots for opengate's ``CDF`` energy mode.

        Knots are the table points inside [emin, emax] plus the support ends
        plus ``knots_per_keV`` equally spaced knots per table segment; the
        CDF is exact at every knot and strictly increasing (zero-density
        stretches inside the support do not occur for CT-2 and raise).
        """
        if knots_per_keV < 1:
            raise ValueError("knots_per_keV must be >= 1")
        e = self.energies_keV
        pts = [self.emin_keV]
        inner = e[(e > self.emin_keV) & (e < self.emax_keV)]
        bounds = np.concatenate([[self.emin_keV], inner, [self.emax_keV]])
        for a, b in itertools.pairwise(bounds):
            n = max(1, int(np.ceil((b - a) * knots_per_keV - 1e-9)))
            pts.extend(np.linspace(a, b, n + 1)[1:].tolist())
        x = np.asarray(pts, dtype=float)
        c = self.cdf(x)
        c[0], c[-1] = 0.0, 1.0
        if np.any(np.diff(c) <= 0):
            raise ValueError("CDF not strictly increasing on the knot grid")
        return x, c

    def cdf_knots_max_error(self, knots_per_keV: int = 64) -> float:
        """Max |CDF_knot-interpolated - CDF_exact| (dense numerical bound)."""
        x, c = self.cdf_knots(knots_per_keV)
        fine = np.linspace(self.emin_keV, self.emax_keV, 2_000_001)
        return float(np.max(np.abs(np.interp(fine, x, c) - self.cdf(fine))))


def load_spectrum(
    path: str | Path | None = None,
    *,
    emin_keV: float = 9.0,
    emax_keV: float = 82.0,
    verify_checksum: bool = True,
) -> XRaySpectrum:
    """Load a spectrum CSV (``energy_MeV,weight,source_line``; ``#`` comments).

    ``path=None`` loads the packaged 80 kVp table. Energies are converted
    from the MeV strings of the macro to keV exactly (decimal arithmetic).
    With ``verify_checksum`` a packaged table must match
    :data:`SPECTRUM_SHA256`.
    """
    p = spectrum_path() if path is None else Path(path)
    raw = p.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    expected = SPECTRUM_SHA256.get(p.name)
    if verify_checksum and expected is not None and digest != expected:
        raise ValueError(f"{p}: SHA-256 {digest} differs from expected {expected}")
    rows = [
        r
        for r in csv.reader(raw.decode("utf-8").splitlines())
        if r and not r[0].lstrip().startswith("#")
    ]
    if rows[0][:2] != ["energy_MeV", "weight"]:
        raise ValueError(f"{p}: unexpected header {rows[0]}")
    e = [float(Decimal(r[0]) * 1000) for r in rows[1:]]
    w = [float(r[1]) for r in rows[1:]]
    lines = tuple(r[2] if len(r) > 2 else "" for r in rows[1:])
    return XRaySpectrum(
        np.asarray(e),
        np.asarray(w),
        float(emin_keV),
        float(emax_keV),
        lines,
        str(p),
        digest,
    )


def sample_gps_arb_lin(
    spectrum: XRaySpectrum, n: int, rng: np.random.Generator
) -> NDArray[np.float64]:
    """Sample like ``G4SPSEneDistribution`` Arb + Lin (numpy re-implementation).

    Step 1: ``u1`` selects segment ``i`` by the normalised cumulative area of
    the *whole* table (GPS ``IPDFArbEnergyH``); step 2: ``u2`` inverts the
    linear CDF in that segment. Draws outside ``[ArbEmin, ArbEmax]`` cannot
    occur. The result is then restricted to [emin, emax] by rejection, which
    removes nothing for CT-2 (see module docstring).
    """
    e, w = spectrum.energies_keV, spectrum.weights
    cum = np.concatenate([[0.0], np.cumsum(spectrum.segment_areas())])
    cum /= cum[-1]
    out = np.empty(0)
    while out.size < n:
        m = n - out.size
        u1 = rng.random(m)
        i = np.clip(np.searchsorted(cum, u1, side="right"), 1, e.size - 1)
        x0, x1, y0, y1 = e[i - 1], e[i], w[i - 1], w[i]
        g = (y1 - y0) / (x1 - x0)
        c = y1 - g * x1
        u2 = rng.random(m)
        area = 0.5 * g * (x1 * x1 - x0 * x0) + c * (x1 - x0)
        target = u2 * area + 0.5 * g * x0 * x0 + c * x0
        with np.errstate(divide="ignore", invalid="ignore"):
            s = np.sqrt(np.maximum(c * c + 2.0 * g * target, 0.0))
            r1 = (-c + s) / g
            r2 = (-c - s) / g
        # GPS keeps the root inside the segment (root2 wins if both are)
        root = np.where((r2 > x0) & (r2 < x1), r2, r1)
        flat = g == 0.0
        x = np.where(flat, target / np.where(c != 0, c, 1.0), root)
        keep = (x >= spectrum.emin_keV) & (x <= spectrum.emax_keV)
        out = np.concatenate([out, x[keep]])
    return out[:n]
