"""CT X-ray source (specification CT-2, decision D-008).

Legacy (``CT/mac/source_80v.mac``): gamma, 925 MBq (:3), Arb spectrum (:8-99,
see :mod:`inveon.ct.spectrum`), ``type Plane`` / ``shape Rectangle`` with
``halfx = halfy = 0.025 mm`` (:101-106), ``centre 0 0 -150 mm`` (:118),
``angtype iso`` (:120) with ``mintheta 0`` (:110) and ``maxtheta 6.8 deg``
active (:112; ``configs/ct/as_shipped.yaml``) while ``maxtheta 11.0123 deg`` is
the commented line :111, the model default by owner decision D-017 (the paper
states an 11° cone covering the active field of view); phi left at its
default 0-360°.

Direction convention (Geant4 v11.2.0 ``G4SPSAngDistribution::
GenerateIsotropicFlux``, read for this port)::

    cos θ = cos θmin - u (cos θmin - cos θmax)          # uniform in cos θ
    φ     = φmin + v (φmax - φmin)
    p     = -(sin θ cos φ, sin θ sin φ, cos θ)

rotated by the plane source's side reference vectors, which are the identity
axes when ``/gps/pos/rot1``/``rot2`` are not given (they are not). θ = 0 is
therefore the **−Z** direction: as written, the cone points from z = −150
away from the detector (F-CT2). OpenGATE 10.1.2 ``direction.type = "iso"``
calls the same Geant4 code (``GateGenericSource::InitializeDirection`` sets
``SetAngDistType("iso")``, ``SetMin/MaxTheta``, ``SetMin/MaxPhi``).

``axis_sign = -1`` reproduces the literal reading (θ ∈ [θmin, θmax]).
``axis_sign = +1`` (default, D-008) uses θ' = 180° − θ, i.e. θ' ∈
[180° − θmax, 180° − θmin]: this is exactly the mirror image z → −z of the
literal distribution (same φ, |p_z| = cos θ), so the cone is the legacy cone
pointing towards +Z. Supporting evidence for +1: Lee et al., Mol Imaging
2013;12(7):434-445, Fig. 5A shows the cone opening towards the detector.

Position: opengate ``position.type = "box"`` with size (2·halfx, 2·halfy, 0)
maps to GPS ``Volume``/``Para`` with zero half-z: x, y uniform in the focal
spot, z = centre. GPS ``Plane``/``Rectangle`` draws x, y uniform in the same
rectangle at the same z. The only difference is the position type string,
which affects ``iso`` only through the side reference vectors, identity in
both cases. Distribution identical.

Energy: :class:`XRaySource` loads the exact CDF of the piecewise-linear
spectrum into opengate's ``CDF`` energy mode (see :mod:`inveon.ct.spectrum`).
Activity is not rescaled (unlike opengate's ``spectrum_*`` modes).
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import NDArray

from inveon.core import units

from .config import SourceConfig
from .spectrum import DEFAULT_SPECTRUM, XRaySpectrum, load_spectrum, spectrum_path

__all__ = [
    "SOURCE_NAME",
    "XRaySource",  # noqa: F822 -- created lazily by module __getattr__
    "add_xray_source",
    "gps_theta_range_deg",
    "load_source_spectrum",
    "sample_gps_iso_directions",
]

#: Legacy source name (``source_80v.mac:1``).
SOURCE_NAME = "xraygun"


def gps_theta_range_deg(src: SourceConfig) -> tuple[float, float]:
    """GPS (θmin, θmax) passed to Geant4 for the configured ``axis_sign``."""
    t0, t1 = src.theta_deg
    if src.axis_sign == -1:
        return (t0, t1)
    return (180.0 - t1, 180.0 - t0)


def load_source_spectrum(src: SourceConfig) -> XRaySpectrum:
    """Spectrum of the source: packaged file name or path."""
    path = spectrum_path(src.spectrum) if "/" not in src.spectrum else src.spectrum
    if src.spectrum == DEFAULT_SPECTRUM:
        path = spectrum_path()
    return load_spectrum(path, emin_keV=src.emin_keV, emax_keV=src.emax_keV)


def sample_gps_iso_directions(
    theta_deg: tuple[float, float],
    phi_deg: tuple[float, float],
    n: int,
    rng: np.random.Generator,
) -> NDArray[np.float64]:
    """numpy re-implementation of GPS ``iso`` (momentum = −(...)), ``(n, 3)``."""
    tmin, tmax = np.deg2rad(theta_deg)
    pmin, pmax = np.deg2rad(phi_deg)
    cos_t = np.cos(tmin) - rng.random(n) * (np.cos(tmin) - np.cos(tmax))
    sin_t = np.sqrt(1.0 - cos_t * cos_t)
    phi = pmin + (pmax - pmin) * rng.random(n)
    return -np.stack([sin_t * np.cos(phi), sin_t * np.sin(phi), cos_t], axis=1)


def _xray_source_class() -> type:
    """Create (once) the opengate GenericSource subclass; opengate imported lazily."""
    global _XRAY_CLASS
    if _XRAY_CLASS is None:
        _XRAY_CLASS = _make_class()
    return _XRAY_CLASS


_XRAY_CLASS: type | None = None


def _make_class() -> type:
    from opengate.sources.generic import GenericSource

    from inveon.core.compat import source_has_separate_g4_source

    separate_g4_source = source_has_separate_g4_source(GenericSource)

    class XRaySourceImpl(GenericSource):
        """GenericSource whose energy is drawn from an exact spectrum CDF."""

        user_info_defaults = {  # noqa: RUF012 -- opengate class-attribute convention
            "cdf_energies_MeV": ([], {"doc": "CDF knots: energies (Geant4 units)"}),
            "cdf_probabilities": ([], {"doc": "CDF knots: cumulative probability"}),
        }

        def _set_cdf(self, g4_source: Any) -> None:
            if len(self.cdf_energies_MeV) < 2:
                raise ValueError("XRaySource: CDF knots not set")
            self.energy.is_cdf = True
            g4_source.SetEnergyCDF(list(map(float, self.cdf_energies_MeV)))
            g4_source.SetProbabilityCDF(list(map(float, self.cdf_probabilities)))

        # opengate 10.1.x: a separate C++ source per thread is configured here
        def initialize_g4_source(
            self, g4_source: Any, run_timing_intervals: Any
        ) -> None:
            self._set_cdf(g4_source)
            super().initialize_g4_source(g4_source, run_timing_intervals)

        # opengate 10.0.x: the Python source *is* the C++ GateGenericSource and
        # initialize() forwards user_info to it (no initialize_g4_source)
        def initialize(self, run_timing_intervals: Any) -> None:
            if not separate_g4_source:
                self._set_cdf(self)
            super().initialize(run_timing_intervals)

    XRaySourceImpl.__name__ = "XRaySource"
    XRaySourceImpl.__qualname__ = "XRaySource"
    return XRaySourceImpl


def __getattr__(name: str) -> Any:  # lazy class attribute (avoids importing opengate)
    if name == "XRaySource":
        return _xray_source_class()
    raise AttributeError(name)


def add_xray_source(sim: Any, src: SourceConfig, *, name: str = SOURCE_NAME) -> Any:
    """Add the CT-2 source to ``sim`` and return it."""
    spectrum = load_source_spectrum(src)
    if spectrum.mass_outside() > 1e-12:
        raise ValueError(
            "spectrum has weight outside [emin, emax]; GPS semantics differ"
        )
    e_keV, cdf = spectrum.cdf_knots(src.cdf_knots_per_keV)
    cls = _xray_source_class()
    s = cls(name=name)
    sim.add_source(s, name)
    s.particle = src.particle
    s.activity = src.activity_Bq * units.Bq
    s.energy.type = "mono"  # placeholder; overridden by the CDF mode (is_cdf)
    s.energy.mono = float(e_keV[-1]) * units.keV
    s.cdf_energies_MeV = list(e_keV * units.keV)
    s.cdf_probabilities = list(cdf)
    hx, hy = src.focal_spot_half_mm
    s.position.type = "box"
    s.position.size = [2 * hx * units.mm, 2 * hy * units.mm, 0.0]
    s.position.translation = [c * units.mm for c in src.centre_mm]
    s.direction.type = "iso"
    t0, t1 = gps_theta_range_deg(src)
    s.direction.theta = [t0 * units.deg, t1 * units.deg]
    s.direction.phi = [src.phi_deg[0] * units.deg, src.phi_deg[1] * units.deg]
    return s
