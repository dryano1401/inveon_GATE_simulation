"""PET-3: offline singles chain, a numpy port of the GATE v7.0 pulse processors.

Classification: **emulation**. The simulation records raw LSO hits with an
opengate ``DigitizerHitsCollectionActor``; every stage of the legacy chain
(``inveonDigitizer250750_simple.mac:5-22``) is then applied here, offline,
deterministically (blurring uses a seeded ``numpy`` generator):

1. hit conversion (``GateHitConvertor.cc:84``): hits with zero deposited
   energy are ignored. Hit time = post-step global time, hit position =
   post-step position (``GateCrystalSD.cc:117,148``); the hit volume is the
   pre-step volume (``GateCrystalSD.cc`` picks the pre-step touchable for
   transportation steps, the post-step one otherwise, which is the same
   volume) = opengate ``PreStepUniqueVolumeID``; opengate ``GlobalTime`` is
   the post-step time and ``PostPosition`` the post-step position
   (opengate ``GateDigiAttributeList.cpp:72-73``).
2. **adder** (``GatePulseAdder.cc:43-45``, ``GatePulse.cc:29-50``): per event,
   per crystal (full volume ID): energy sum, energy-weighted centroid of the
   global position, *minimum* time; output order = order of first hit.
3. **readout depth 1** (``GateReadout.cc:39-59``): per event, per ``head``
   (``Top(1)`` of the output volume ID = base + rsector). Running rule,
   applied in pulse order: ``energySum = current.E + new.E; if new.E >
   current.E: current = new (all attributes: time, position, IDs);
   current.E = energySum``. Because ``current.E`` is already the running sum
   after the first merge, a third pulse replaces the winner only if its
   energy exceeds the sum of all previous pulses of that head. For two
   pulses this is "highest energy wins"; for three or more it is **not**
   (specification PET-3 says "highest-energy pulse"; the v7.0 code is
   reproduced, see the handoff). Ties keep the earlier pulse. The number of
   crystal pulses merged is kept as the diagnostic column ``nCrystals``
   (not a legacy attribute; 1 = no inter-crystal scatter within the head).
4. **blurring** (``GateBlurring.cc:39``, ``GateInverseSquareBlurringLaw.cc:41``):
   ``E' ~ N(E, R(E) E / 2.35482)`` with ``R(E) = R0 sqrt(Eref / E)``.
5. **thresholder** (``GateThresholder.cc:49``): drop ``E == 0``; keep
   ``E >= 250 keV`` (inclusive).
6. **upholder** (``GateUpholder.cc:49``): drop ``E == 0``; keep ``E <= 750 keV``
   (inclusive).
7. **dead time** (``GateDeadTime.cc:90-173``): element = ``block`` of the
   pulse's volume ID (after readout this is the *winner* crystal's block):
   ``id = block + 4*head`` (+ higher levels, always copy 0). Times are
   truncated to integer picoseconds (``(unsigned long long)(t/picosecond)``);
   a pulse is kept iff ``t_ps >= rebirth[id]`` (initially 0); a kept pulse
   sets ``rebirth = t_ps + tau``; with ``paralysable`` a rejected pulse also
   sets ``rebirth = t_ps + tau``. The table persists across events and runs
   (it is never reset in v7.0).

Why not the native opengate actors (checked in opengate 10.1.2 source,
``core/opengate_core/opengate_lib/digitizer``):

* ``GateDigitizerReadoutActor``/``GateDigiAdderInVolume.cpp:44-63`` with
  ``EnergyWinnerPosition`` keeps the winner's *position* but the *earliest
  time* of the group, while GATE v7.0 keeps all winner attributes
  (including its time), and uses "max edep" instead of the running-sum rule;
* ``GateDigitizerEnergyWindowsActor.cpp:133`` keeps ``min <= E < max``
  (upper bound exclusive) whereas the legacy upholder keeps ``E <= 750``;
* ``GateDigitizerDeadTimeActor.cpp:110`` keeps a digi iff ``t > end``
  (strict, double precision, after time sorting) whereas v7.0 keeps
  ``t_ps >= rebirth`` on truncated integer picoseconds in event order.

Each difference is tiny in practice, but none of them can be shown to be
identical, so the offline port is the reference path (correctness over
nativeness).

Units of the tables: energy MeV, time ns, position mm (opengate units).
"""

# Unit suffixes (Bq, keV, MeV) and legacy GATE branch names (rsectorID, ...)
# keep their conventional case, as in inveon.core.units.
# ruff: noqa: N803, N815

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from . import constants as pc
from .ids import legacy_ids, parse_unique_volume_ids

__all__ = [
    "PICOSECOND_NS",
    "SINGLES_COLUMNS",
    "DeadTime",
    "SinglesChain",
    "adder",
    "blurring",
    "energy_window",
    "event_groups",
    "hits_from_opengate",
    "readout",
    "table_take",
]

Table = dict[str, NDArray]

#: CLHEP ``picosecond = 1.e-12*second``, ``second = 1.e+9*nanosecond``
#: (same double arithmetic as Geant4, so truncation matches).
PICOSECOND_NS: float = 1.0e-12 * 1.0e9

#: Columns of a pulse table (singles).
SINGLES_COLUMNS: tuple[str, ...] = (
    "runID",
    "eventID",
    "time",
    "energy",
    "globalPosX",
    "globalPosY",
    "globalPosZ",
    "head",
    "block",
    "crystal",
)


def table_take(t: Mapping[str, NDArray], idx: NDArray) -> Table:
    """Row selection of every column."""
    return {k: np.asarray(v)[idx] for k, v in t.items()}


def _len(t: Mapping[str, NDArray]) -> int:
    return len(next(iter(t.values()))) if t else 0


def hits_from_opengate(arrays: Mapping[str, NDArray]) -> Table:
    """Convert opengate hits arrays (uproot ``library="np"``) to a hits table.

    Needs ``RunID``, ``EventID``, ``TotalEnergyDeposit``, ``GlobalTime``,
    ``PostPosition_X/Y/Z`` and ``PreStepUniqueVolumeID``. Copy numbers of
    world, ``cylindricalPET`` and ``LSO`` must be 0 (single placements).
    """
    cn = parse_unique_volume_ids(arrays["PreStepUniqueVolumeID"])
    if cn.size and np.any(cn[:, [0, 1, 5]] != 0):
        raise ValueError("unexpected non-zero copy number of world/cylindricalPET/LSO")
    return {
        "runID": np.asarray(arrays["RunID"], dtype=np.int64),
        "eventID": np.asarray(arrays["EventID"], dtype=np.int64),
        "time": np.asarray(arrays["GlobalTime"], dtype=np.float64),
        "energy": np.asarray(arrays["TotalEnergyDeposit"], dtype=np.float64),
        "globalPosX": np.asarray(arrays["PostPosition_X"], dtype=np.float64),
        "globalPosY": np.asarray(arrays["PostPosition_Y"], dtype=np.float64),
        "globalPosZ": np.asarray(arrays["PostPosition_Z"], dtype=np.float64),
        "head": cn[:, 2].copy(),
        "block": cn[:, 3].copy(),
        "crystal": cn[:, 4].copy(),
    }


def event_groups(t: Mapping[str, NDArray]) -> NDArray[np.int64]:
    """Sequential group number of consecutive rows with equal ``(runID, eventID)``."""
    n = _len(t)
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    r, e = np.asarray(t["runID"]), np.asarray(t["eventID"])
    change = np.ones(n, dtype=bool)
    change[1:] = (r[1:] != r[:-1]) | (e[1:] != e[:-1])
    return np.cumsum(change) - 1


def _crystal_key(t: Mapping[str, NDArray]) -> NDArray[np.int64]:
    return np.asarray(t["crystal"]) + pc.N_CRYSTALS_PER_BLOCK * (
        np.asarray(t["block"]) + pc.N_BLOCKS * np.asarray(t["head"])
    )


def adder(hits: Mapping[str, NDArray]) -> Table:
    """GATE adder: one pulse per (event, crystal), ordered by first hit."""
    keep = np.asarray(hits["energy"]) != 0.0
    h = table_take(hits, np.nonzero(keep)[0])
    n = _len(h)
    if n == 0:
        return {k: v[:0] for k, v in h.items()}
    g = event_groups(h)
    key = g * pc.N_CRYSTALS_TOTAL + _crystal_key(h)
    _, first, inv = np.unique(key, return_index=True, return_inverse=True)
    order = np.argsort(first, kind="stable")  # pulses in order of first hit
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order))
    pid = rank[inv.reshape(-1)]
    m = len(order)
    e = np.bincount(pid, weights=h["energy"], minlength=m)
    out = table_take(h, first[order])
    out["energy"] = e
    for ax in ("globalPosX", "globalPosY", "globalPosZ"):
        out[ax] = np.bincount(pid, weights=h["energy"] * h[ax], minlength=m) / e
    tmin = np.full(m, np.inf)
    np.minimum.at(tmin, pid, h["time"])
    out["time"] = tmin
    return out


def readout(pulses: Mapping[str, NDArray]) -> Table:
    """GATE readout at depth 1 (head): running-sum winner rule (see module doc)."""
    n = _len(pulses)
    if n == 0:
        return {k: np.asarray(v)[:0] for k, v in pulses.items()}
    g = event_groups(pulses)
    key = g * pc.N_HEADS + np.asarray(pulses["head"])
    _, first, inv = np.unique(key, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    order = np.argsort(first, kind="stable")
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order))
    gid = rank[inv]
    m = len(order)
    counts = np.bincount(gid, minlength=m)
    energy = np.asarray(pulses["energy"])
    winner = first[order].copy()
    total = np.bincount(gid, weights=energy, minlength=m)
    multi = np.nonzero(counts > 1)[0]
    if multi.size:
        members: dict[int, list[int]] = {int(x): [] for x in multi}
        for i in np.nonzero(counts[gid] > 1)[0]:
            members[int(gid[i])].append(int(i))
        for grp, rows in members.items():
            w = rows[0]
            s = energy[w]
            for i in rows[1:]:
                if energy[i] > s:  # GateReadout.cc:57 compares with the running sum
                    w = i
                s = s + energy[i]
            winner[grp] = w
            total[grp] = s
    out = table_take(pulses, winner)
    out["energy"] = total
    # diagnostic (not a GATE attribute): number of crystal pulses merged
    out["nCrystals"] = counts.astype(np.int64)
    return out


def blurring(
    pulses: Mapping[str, NDArray],
    rng: np.random.Generator,
    resolution: float = pc.BLUR_RESOLUTION,
    reference_MeV: float = pc.BLUR_EREF_KEV * 1e-3,
) -> Table:
    """Inverse-square-law Gaussian energy blurring (seeded)."""
    out = {k: np.asarray(v).copy() for k, v in pulses.items()}
    e = out["energy"]
    if e.size == 0:
        return out
    sigma = resolution * np.sqrt(reference_MeV) / np.sqrt(e) * e / pc.FWHM_TO_SIGMA
    out["energy"] = rng.normal(e, sigma)
    return out


def energy_window(
    pulses: Mapping[str, NDArray], low_MeV: float, high_MeV: float
) -> Table:
    """Thresholder then upholder: drop E == 0, keep ``low <= E <= high``."""
    e = np.asarray(pulses["energy"])
    keep = (e != 0.0) & (e >= low_MeV)
    keep &= (e != 0.0) & (e <= high_MeV)
    return table_take(pulses, np.nonzero(keep)[0])


@dataclass
class DeadTime:
    """Stateful GATE v7.0 dead time on the ``block`` level (see module doc)."""

    dead_time_ns: float = pc.DEADTIME_PS * PICOSECOND_NS
    paralysable: bool = True
    rebirth_ps: dict[int, int] = field(default_factory=dict)

    @property
    def tau_ps(self) -> int:
        """``(unsigned long long)(deadTime/picosecond)`` (``GateDeadTime.hh:61``)."""
        return int(self.dead_time_ns / PICOSECOND_NS)

    @staticmethod
    def element_id(head: NDArray, block: NDArray) -> NDArray[np.int64]:
        """``GateDeadTime.cc:111-120``: block + 4*head (+64*cyl + 64*world, both 0)."""
        return np.asarray(block, dtype=np.int64) + pc.N_BLOCKS * np.asarray(
            head, dtype=np.int64
        )

    def __call__(self, pulses: Mapping[str, NDArray]) -> Table:
        """Apply to pulses in processing order; returns the surviving pulses."""
        n = _len(pulses)
        if n == 0:
            return {k: np.asarray(v)[:0] for k, v in pulses.items()}
        ids = self.element_id(pulses["head"], pulses["block"])
        tps = [int(t / PICOSECOND_NS) for t in np.asarray(pulses["time"]).tolist()]
        tau = self.tau_ps
        keep = np.zeros(n, dtype=bool)
        reb = self.rebirth_ps
        for i, (d, t) in enumerate(zip(ids.tolist(), tps, strict=True)):
            if t >= reb.get(d, 0):
                keep[i] = True
                reb[d] = t + tau
            elif self.paralysable:
                reb[d] = t + tau
        return table_take(pulses, np.nonzero(keep)[0])


def add_legacy_ids(pulses: Mapping[str, NDArray]) -> Table:
    """Append ``rsectorID, moduleID, submoduleID, crystalID, layerID`` (PET-2)."""
    out = dict(pulses)
    out.update(legacy_ids(pulses["head"], pulses["block"], pulses["crystal"]))
    return out


@dataclass
class SinglesChain:
    """The complete PET-3 chain; stateful (dead time) so it can stream chunks.

    Chunks must contain whole events, in simulation order.
    """

    rng: np.random.Generator
    low_MeV: float = pc.THRESHOLD_KEV * 1e-3
    high_MeV: float = pc.UPHOLD_KEV * 1e-3
    resolution: float = pc.BLUR_RESOLUTION
    reference_MeV: float = pc.BLUR_EREF_KEV * 1e-3
    dead_time: DeadTime = field(default_factory=DeadTime)
    stats: dict[str, int] = field(
        default_factory=lambda: dict.fromkeys(
            ("hits", "adder", "readout", "window", "singles"), 0
        )
    )

    def __call__(self, hits: Mapping[str, NDArray]) -> Table:
        """Hits table -> Singles table (with legacy ID columns)."""
        self.stats["hits"] += _len(hits)
        p = adder(hits)
        self.stats["adder"] += _len(p)
        p = readout(p)
        self.stats["readout"] += _len(p)
        p = blurring(p, self.rng, self.resolution, self.reference_MeV)
        p = energy_window(p, self.low_MeV, self.high_MeV)
        self.stats["window"] += _len(p)
        p = self.dead_time(p)
        self.stats["singles"] += _len(p)
        return add_legacy_ids(p)
