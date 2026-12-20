# ruff: noqa: N803, N815 -- physical unit names (keV, Bq, MeV) keep their conventional case
"""CT digitizer, offline numpy implementation (specification CT-5).

Legacy chain (``CT/mac/digitizer.mac:4-8``)::

    /gate/digitizer/Singles/insert adder
    /gate/digitizer/Singles/insert readout
    /gate/digitizer/Singles/readout/setDepth 2
    /gate/digitizer/Singles/insert thresholder
    /gate/digitizer/Singles/thresholder/setThreshold 10 keV

Semantics, read from GATE v7.0 source [v7.0 proxy, D-002]:

Hits (``GateCrystalSD::ProcessHits``): one hit per step in the sensitive
``pixel`` volume, energy = total energy deposit of the step, position = the
**post-step point**, volume = pre-step touchable for ``Transportation``
steps, post-step touchable otherwise. ``GateHitConvertor`` drops hits with
zero deposit.

Adder (``GatePulseAdder::ProcessOnePulse``): per event, hits in the same
volume ID (same pixel copy) are merged into one pulse, in order of first
appearance: energy sum, energy-weighted centroid of global and local
position (``GatePulse::CentroidMerge``), minimum time.

Readout depth 2 (``GateReadout::ProcessOnePulse``): pulses whose output
volume ID agree up to depth 2 are merged. For the ``CTscanner`` system the
output ID levels are 0 gantry (``CTscanner``), 1 module, 2 cluster, 3 pixel
(``GateCTScannerSystem.cc``: ``SetOutputIDName`` gantryID/moduleID/
clusterID/pixelID; ``GateOutputVolumeID::Top(depth)`` keeps levels
0..depth), so depth 2 merges at **cluster** level. There is one module and
one cluster, hence one pulse per event for the whole detector. The merge
rule is **not** "keep the highest-energy pulse": pulses are processed in
order and the incoming pulse replaces the stored one (position, volume ID,
time ...) iff its energy is strictly greater than the **energy accumulated
so far** in the stored pulse, after which the stored energy is set to the
sum. With two pulses this keeps the larger one (ties: the first); with
three or more it can differ from the maximum (e.g. 5, 4, 3 keV: 4 < 5 keep
first, sum 9; 3 < 9 keep first -> the first pulse wins, which is the
maximum; but 3, 2, 4 keV: 2 < 3 keep, sum 5; 4 < 5 keep -> the 3 keV pulse
wins although 4 keV is the maximum). Implemented exactly here
(:func:`readout`). (The specification's "position/pixel of the
highest-energy pixel" is a simplification of this rule.)

Thresholder (``GateThresholder::ProcessOnePulse``): pulses with energy 0
are dropped; a pulse is kept iff ``E >= threshold`` (inclusive).

Equivalence of the port: deposits are binned to legacy pixel IDs by their
post-step position (:mod:`inveon.ct.detector`). In the port the array is one
volume, so electron steps are not limited by pixel faces; a step that
crosses pixel faces is credited entirely to the pixel of its post-step point,
whereas legacy Geant4 would have split it at each face. This changes only
which pixel collects (part of) a deposit, at the scale of the secondary
electron range in silicon, never the event energy sum; it can change which
pulse wins the readout. Classification: emulation.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from .detector import PixelGrid

__all__ = [
    "Pulses",
    "adder",
    "digitize",
    "readout",
    "thresholder",
]


@dataclass
class Pulses:
    """A list of pulses (structure of arrays), energies in keV, positions mm.

    ``position`` is in the world frame; ``pixel_id`` the legacy pixelID.
    Order is meaningful (GATE processing order within an event).
    """

    event_id: NDArray[np.int64]
    energy_keV: NDArray[np.float64]
    position: NDArray[np.float64]  # (n, 3)
    time_ns: NDArray[np.float64]
    pixel_id: NDArray[np.int64]
    run_id: NDArray[np.int64] | None = None

    def __len__(self) -> int:
        return int(self.event_id.size)

    def take(self, idx: NDArray) -> Pulses:
        return Pulses(
            self.event_id[idx],
            self.energy_keV[idx],
            self.position[idx],
            self.time_ns[idx],
            self.pixel_id[idx],
            None if self.run_id is None else self.run_id[idx],
        )


def adder(hits: Pulses) -> Pulses:
    """GATE adder: merge hits of the same event and pixel (first-appearance order).

    Hits with zero deposit are dropped first (``GateHitConvertor``). Hits
    are expected grouped by event in processing order (as recorded).
    """
    keep = hits.energy_keV != 0
    h = hits.take(np.flatnonzero(keep))
    if len(h) == 0:
        return h
    key = np.stack([h.event_id, h.pixel_id], axis=1)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inverse = inverse.reshape(-1)
    n = first.size
    e = np.bincount(inverse, weights=h.energy_keV, minlength=n)
    pos = (
        np.stack(
            [
                np.bincount(
                    inverse, weights=h.energy_keV * h.position[:, k], minlength=n
                )
                for k in range(3)
            ],
            axis=1,
        )
        / e[:, None]
    )
    tmin = np.full(n, np.inf)
    np.minimum.at(tmin, inverse, h.time_ns)
    order = np.argsort(first, kind="stable")  # first-appearance order
    return Pulses(
        h.event_id[first][order],
        e[order],
        pos[order],
        tmin[order],
        h.pixel_id[first][order],
        None if h.run_id is None else h.run_id[first][order],
    )


def readout(pulses: Pulses) -> Pulses:
    """GATE readout at cluster level (whole detector): one pulse per event.

    Exact ``GateReadout::ProcessOnePulse`` rule (see module docstring):
    an incoming pulse replaces the stored one iff ``E_in > E_stored_sum``;
    the stored energy becomes the running sum.
    """
    n = len(pulses)
    if n == 0:
        return pulses
    ev = pulses.event_id
    starts = np.flatnonzero(np.concatenate([[True], ev[1:] != ev[:-1]]))
    if np.unique(ev[starts]).size != starts.size:
        raise ValueError("pulses of an event must be contiguous")
    ends = np.concatenate([starts[1:], [n]])
    winner = starts.copy()
    esum = pulses.energy_keV[starts].copy()
    multi = np.flatnonzero(ends - starts > 1)
    e = pulses.energy_keV
    for m in multi:  # few events have more than one pulse
        w, s = starts[m], e[starts[m]]
        for j in range(starts[m] + 1, ends[m]):
            if e[j] > s:
                w = j
            s = s + e[j]
        winner[m], esum[m] = w, s
    out = pulses.take(winner)
    out.energy_keV = esum
    return out


def thresholder(pulses: Pulses, threshold_keV: float) -> Pulses:
    """Keep pulses with ``E != 0`` and ``E >= threshold`` (inclusive)."""
    keep = (pulses.energy_keV != 0) & (pulses.energy_keV >= threshold_keV)
    return pulses.take(np.flatnonzero(keep))


def digitize(
    event_id: ArrayLike,
    edep_keV: ArrayLike,
    post_position_mm: ArrayLike,
    time_ns: ArrayLike,
    grid: PixelGrid,
    detector_origin_mm: ArrayLike,
    threshold_keV: float,
    run_id: ArrayLike | None = None,
) -> dict[str, Pulses]:
    """Full CT-5 chain from a hits table.

    ``post_position_mm`` is in the world frame; ``detector_origin_mm`` is the
    ``CTscanner`` translation (the detector frame is the world frame shifted,
    no rotation). Returns ``{"hits", "adder", "readout", "singles"}``.
    Hits outside the pixel array (not possible for hits recorded in the
    sensitive volume, except for round-off on its faces) are clamped into
    the array edge pixel and counted in ``hits`` with their binned ID.
    """
    pos = np.asarray(post_position_mm, dtype=float).reshape(-1, 3)
    origin = np.asarray(detector_origin_mm, dtype=float).reshape(3)
    local = pos - origin
    ix, iy, _ = grid.locate(local[:, 0], local[:, 1])
    ix = np.clip(ix, 0, grid.nx - 1)
    iy = np.clip(iy, 0, grid.ny - 1)
    hits = Pulses(
        np.asarray(event_id, dtype=np.int64),
        np.asarray(edep_keV, dtype=float),
        pos,
        np.asarray(time_ns, dtype=float),
        grid.pixel_id(ix, iy),
        None if run_id is None else np.asarray(run_id, dtype=np.int64),
    )
    a = adder(hits)
    r = readout(a)
    s = thresholder(r, threshold_keV)
    return {"hits": hits, "adder": a, "readout": r, "singles": s}
