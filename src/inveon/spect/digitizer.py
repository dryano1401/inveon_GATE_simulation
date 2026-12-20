"""Offline SPECT singles chain (SP-5), deterministic and unit-tested.

All stages run in numpy on the pixel hits written by an opengate
``DigitizerHitsCollectionActor`` (the only *native* part: Geant4 energy
deposits in the NaI ``pixel`` volume with ``edep > 0``, as GATE's
``GateCrystalSD``/``GateHitConvertor`` keep). Everything downstream is
*offline* and follows the GATE v7.0 source [v7.0 proxy, D-002]:

=============  ===========================================================
stage          semantics
=============  ===========================================================
adder          ``GatePulseAdder``: per event, hits with the same full volume
               ID are merged: energy summed, global (and local) position
               energy-weighted centroid, time = earliest hit.
readout        ``GateReadout`` depth ``d``: pulses whose output volume ID
               agrees on components ``0..d`` are merged, energy summed, the
               attributes of the highest-energy pulse kept. For the
               ``SPECThead`` system the components are (head, crystal,
               pixel); depth 2 is the pixel level, i.e. a no-op after the
               adder (SP-5).
blurring       ``GateBlurring`` with the inverse-square law (default,
               ``GateBlurring.cc:23``; ``GateInverseSquareBlurringLaw.cc:41``):
               ``R(E) = R0 * sqrt(Eref / E)``,
               ``E' = Gauss(E, R(E) * E / 2.35482)``.
spblurring     ``GateSpblurring``: Gaussian with σ = resolution / **2.35**
               (``GateSpblurring.cc:40-57``) added to x, y, z of the
               position in the pixel frame, mapped back to world; IDs are
               unchanged.
thresholder    ``GateThresholder``: keep ``E >= threshold`` (``E == 0``
               pulses are dropped).
upholder       ``GateUpholder``: keep ``E <= uphold``.
=============  ===========================================================

:func:`run_chain` returns every stage, in particular ``spblurring`` (after
energy blurring, before the window: the ``setOutFileSinglesBlurringFlag``
collection of the calibration macros) and the final ``Singles`` (after the
window). The random generator is ``numpy.random.Generator(PCG64(seed))``,
seeded from the simulation seed (recorded in the manifest).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from .legacy import DigitizerSpec, MacroError

__all__ = [
    "FWHM_TO_SIGMA_BLURRING",
    "FWHM_TO_SIGMA_SPBLURRING",
    "PULSE_FIELDS",
    "ChainSettings",
    "adder",
    "blurring",
    "chain_from_spec",
    "empty_pulses",
    "energy_resolution",
    "readout",
    "run_chain",
    "spblurring",
    "threshold",
    "uphold",
]

#: GateBlurring: sigma = R * E / 2.35482 [v7.0 proxy, GateBlurring.cc:39].
FWHM_TO_SIGMA_BLURRING = 2.35482
#: GateSpblurring: sigma = resolution / 2.35 [v7.0 proxy, GateSpblurring.cc:49-51].
FWHM_TO_SIGMA_SPBLURRING = 2.35

#: Pulse arrays (all 1-D, same length). Energies in keV, positions mm, time ns.
PULSE_FIELDS = (
    "run",
    "event",
    "head",
    "crystal",
    "pixel",
    "energy_kev",
    "x",
    "y",
    "z",
    "time_ns",
)

Pulses = dict[str, NDArray[Any]]


def empty_pulses() -> Pulses:
    ints = ("run", "event", "head", "crystal", "pixel")
    return {
        k: np.zeros(0, dtype=np.int64 if k in ints else float) for k in PULSE_FIELDS
    }


def _take(p: Pulses, idx: NDArray[Any]) -> Pulses:
    return {k: v[idx] for k, v in p.items()}


def _group(keys: list[NDArray[Any]]) -> tuple[NDArray[Any], NDArray[Any], NDArray[Any]]:
    """Stable grouping: returns (order, group start indices, group id per sorted row)."""
    n = len(keys[0])
    if n == 0:
        z = np.zeros(0, dtype=np.int64)
        return z, z, z
    order = np.lexsort(keys[::-1])  # stable; keys[0] is the primary key
    sk = np.stack([k[order] for k in keys], axis=1)
    new = np.ones(n, dtype=bool)
    new[1:] = np.any(sk[1:] != sk[:-1], axis=1)
    starts = np.flatnonzero(new)
    gid = np.cumsum(new) - 1
    return order, starts, gid


def adder(hits: Pulses) -> Pulses:
    """``GatePulseAdder``: merge hits of one event in the same pixel."""
    n = len(hits["event"])
    if n == 0:
        return empty_pulses()
    keys = [hits[k] for k in ("run", "event", "head", "crystal", "pixel")]
    order, starts, _gid = _group(keys)
    h = _take(hits, order)
    e = h["energy_kev"]
    esum = np.add.reduceat(e, starts)
    out = {k: h[k][starts] for k in ("run", "event", "head", "crystal", "pixel")}
    out["energy_kev"] = esum
    for ax in ("x", "y", "z"):
        num = np.add.reduceat(e * h[ax], starts)
        with np.errstate(invalid="ignore", divide="ignore"):
            out[ax] = np.where(
                esum > 0, num / np.where(esum > 0, esum, 1), h[ax][starts]
            )
    out["time_ns"] = np.minimum.reduceat(h["time_ns"], starts)
    # restore event order (first occurrence) for readability
    first = np.minimum.reduceat(order, starts)
    o2 = np.argsort(first, kind="stable")
    return _take(out, o2)


def readout(pulses: Pulses, depth: int) -> Pulses:
    """``GateReadout`` at ``depth`` (0 = head, 1 = crystal, 2 = pixel)."""
    if depth < 0:
        raise ValueError("readout depth must be >= 0")
    levels = ("head", "crystal", "pixel")[: min(depth, 2) + 1]
    n = len(pulses["event"])
    if n == 0:
        return empty_pulses()
    keys = [pulses["run"], pulses["event"]] + [pulses[k] for k in levels]
    order, starts, _gid = _group(keys)
    p = _take(pulses, order)
    esum = np.add.reduceat(p["energy_kev"], starts)
    # winner: highest energy pulse of each group (first one on ties)
    n_groups = len(starts)
    winner = np.empty(n_groups, dtype=np.int64)
    ends = np.append(starts[1:], n)
    for g in range(n_groups):
        a, b = starts[g], ends[g]
        winner[g] = a + int(np.argmax(p["energy_kev"][a:b]))
    out = _take(p, winner)
    out["energy_kev"] = esum
    o2 = np.argsort(order[winner], kind="stable")
    return _take(out, o2)


def blurring(
    pulses: Pulses,
    resolution: float,
    e_ref_kev: float,
    rng: np.random.Generator,
) -> Pulses:
    """Inverse-square-law Gaussian energy blurring (``GateBlurring``)."""
    out = dict(pulses)
    e = pulses["energy_kev"]
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(e > 0, resolution * np.sqrt(e_ref_kev / np.where(e > 0, e, 1)), 0)
    sigma = r * e / FWHM_TO_SIGMA_BLURRING
    out["energy_kev"] = e + sigma * rng.standard_normal(len(e))
    return out


def spblurring(
    pulses: Pulses,
    resolution_mm: float,
    rng: np.random.Generator,
    pixel_rotations: NDArray[np.float64] | None = None,
) -> Pulses:
    """``GateSpblurring``: position blur in the pixel frame (IDs unchanged).

    ``pixel_rotations`` (N, 3, 3) are the world rotations of the pixel of
    each pulse (pixel frame → world); identity if ``None``.
    """
    out = dict(pulses)
    n = len(pulses["event"])
    sigma = resolution_mm / FWHM_TO_SIGMA_SPBLURRING
    d_local = sigma * rng.standard_normal((n, 3))
    if pixel_rotations is not None:
        d = np.einsum("nij,nj->ni", pixel_rotations, d_local)
    else:
        d = d_local
    out["x"] = pulses["x"] + d[:, 0]
    out["y"] = pulses["y"] + d[:, 1]
    out["z"] = pulses["z"] + d[:, 2]
    return out


def threshold(pulses: Pulses, e_min_kev: float) -> Pulses:
    """``GateThresholder``: keep pulses with ``0 < E`` and ``E >= threshold``."""
    e = pulses["energy_kev"]
    return _take(pulses, np.flatnonzero((e != 0) & (e >= e_min_kev)))


def uphold(pulses: Pulses, e_max_kev: float) -> Pulses:
    """``GateUpholder``: keep pulses with ``0 < E`` and ``E <= uphold``."""
    e = pulses["energy_kev"]
    return _take(pulses, np.flatnonzero((e != 0) & (e <= e_max_kev)))


@dataclass(frozen=True)
class ChainSettings:
    """Parameters of one legacy digitizer macro, with their sources."""

    stages: tuple[str, ...]
    readout_depth: int | None = None
    resolution: float | None = None
    e_ref_kev: float | None = None
    spblur_mm: float | None = None
    threshold_kev: float | None = None
    uphold_kev: float | None = None
    sources: dict[str, str] = field(default_factory=dict)


_KNOWN = ("adder", "readout", "blurring", "spblurring", "thresholder", "upholder")


def chain_from_spec(spec: DigitizerSpec) -> ChainSettings:
    """Build :class:`ChainSettings` from an interpreted digitizer macro."""
    stages = tuple(str(c.value) for c in spec.modules)
    for s in stages:
        if s not in _KNOWN:
            raise MacroError(f"digitizer module {s!r} is not supported")
    p = spec.params

    def val(k: str) -> float | None:
        return None if k not in p else float(p[k].value)

    if "blurring" in stages:
        law = p.get("blurring.setLaw")
        if law is not None:
            raise MacroError("only the default inverse-square blurring law is ported")
    depth = val("readout.setDepth")
    return ChainSettings(
        stages=stages,
        readout_depth=None if depth is None else int(depth),
        resolution=val("blurring.setResolution"),
        e_ref_kev=val("blurring.setEnergyOfReference"),
        spblur_mm=val("spblurring.setSpresolution"),
        threshold_kev=val("thresholder.setThreshold"),
        uphold_kev=val("upholder.setUphold"),
        sources={k: c.source for k, c in p.items()},
    )


def run_chain(
    hits: Pulses,
    settings: ChainSettings,
    rng: np.random.Generator,
    pixel_rotations_fn: Any = None,
) -> dict[str, Pulses]:
    """Run the stages in macro order; returns ``{stage: pulses}`` + ``Singles``.

    ``pixel_rotations_fn(pulses) -> (N, 3, 3)`` gives the pixel-frame
    rotation of each pulse for ``spblurring``. GATE's readout default depth
    is 1 [v7.0 proxy] when ``setDepth`` is absent.
    """
    out: dict[str, Pulses] = {"hits": hits}
    cur = hits
    for s in settings.stages:
        if s == "adder":
            cur = adder(cur)
        elif s == "readout":
            cur = readout(
                cur, 1 if settings.readout_depth is None else settings.readout_depth
            )
        elif s == "blurring":
            if settings.resolution is None or settings.e_ref_kev is None:
                raise MacroError(
                    "blurring needs setResolution and setEnergyOfReference"
                )
            cur = blurring(cur, settings.resolution, settings.e_ref_kev, rng)
        elif s == "spblurring":
            if settings.spblur_mm is None:
                raise MacroError("spblurring needs setSpresolution")
            rot = pixel_rotations_fn(cur) if pixel_rotations_fn is not None else None
            cur = spblurring(cur, settings.spblur_mm, rng, rot)
        elif s == "thresholder":
            cur = threshold(cur, float(settings.threshold_kev or 0.0))
        elif s == "upholder":
            cur = uphold(cur, float(settings.uphold_kev or np.inf))
        out[s] = cur
    out["Singles"] = cur
    return out


def energy_resolution(
    energies_kev: NDArray[np.float64],
    peak_window_kev: tuple[float, float],
) -> dict[str, float]:
    """FWHM/peak of a photopeak by a Gaussian fit of the counts in a window.

    Moments estimate refined by an unweighted least-squares fit of a
    Gaussian to a 1 keV histogram restricted to ``peak ± 2σ`` of the moment
    estimate. Returns peak, sigma, FWHM (keV), FWHM/peak (%) and the number
    of counts used. Used by V-SPECT-EN and the paper comparison.
    """
    from scipy.optimize import curve_fit

    e = np.asarray(energies_kev, dtype=float)
    lo, hi = peak_window_kev
    sel = e[(e >= lo) & (e <= hi)]
    if len(sel) < 20:
        raise ValueError(f"only {len(sel)} counts in the peak window")
    mu, sd = float(np.mean(sel)), float(np.std(sel))
    for _ in range(3):
        sel2 = e[(e >= mu - 2 * sd) & (e <= mu + 2 * sd)]
        edges = np.arange(mu - 2 * sd, mu + 2 * sd + 1.0, 1.0)
        h, ed = np.histogram(sel2, bins=edges)
        c = 0.5 * (ed[1:] + ed[:-1])

        def g(
            x: NDArray[np.float64], a: float, m: float, s: float
        ) -> NDArray[np.float64]:
            return a * np.exp(-0.5 * ((x - m) / s) ** 2)

        popt, pcov = curve_fit(g, c, h, p0=(h.max(), mu, sd))
        mu, sd = float(popt[1]), abs(float(popt[2]))
    fwhm = 2.0 * np.sqrt(2.0 * np.log(2.0)) * sd
    perr = np.sqrt(np.diag(pcov))
    return {
        "peak_kev": mu,
        "sigma_kev": sd,
        "fwhm_kev": float(fwhm),
        "fwhm_percent": float(100.0 * fwhm / mu),
        "fwhm_percent_err": float(
            100.0 * 2.0 * np.sqrt(2.0 * np.log(2.0)) * perr[2] / mu
        ),
        "n_counts": float(len(sel)),
    }
