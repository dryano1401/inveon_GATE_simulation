"""Offline PET pipeline: hits -> Singles -> Coincidences / delay (PET-3, PET-4, PET-7).

Streams the opengate hits ROOT file in chunks of whole events, applies the
stateful :class:`~inveon.pet.digitizer.SinglesChain`, feeds both sorters
(prompt ``Coincidences``: window 3.432 ns; ``delay``: window 37 ns, offset
535 ns) and writes the legacy trees with uproot (OUT-1):

* ``Singles``: ``runID eventID time energy globalPosX/Y/Z rsectorID moduleID
  submoduleID crystalID layerID`` + opengate copy numbers
  ``headCopyNo blockCopyNo crystalCopyNo`` (the legacy IDs are derived from
  them by :func:`inveon.pet.ids.legacy_ids`) and the diagnostic
  ``nCrystals`` (crystal pulses merged by the readout; not a legacy branch);
* ``Coincidences`` and ``delay``: the same columns with suffixes ``1``/``2``
  (pulse order of the coincidence list), plus ``coincStartTime`` and
  ``sectorDifference``;
* optional ``finalCoinc`` (union, PET-4 chain), with ``inputIndex``
  (0 = delay, 1 = Coincidences).

Units (stored in the ``metadata`` string of the file): time ns, energy MeV,
position mm (opengate units).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from . import constants as pc
from .coincidence import (
    Coincidence,
    CoincidenceSorter,
    chain_merge,
    coincidence_table,
    digimaker,
)
from .digitizer import DeadTime, SinglesChain, event_groups, hits_from_opengate

__all__ = [
    "HITS_ATTRIBUTES",
    "PETOutputs",
    "Pipeline",
    "iterate_hits",
    "process_hits_file",
    "write_pet_root",
]

#: Attributes recorded by the hits actor on ``LSO``.
HITS_ATTRIBUTES: tuple[str, ...] = (
    "RunID",
    "EventID",
    "TotalEnergyDeposit",
    "GlobalTime",
    "PostPosition",
    "PreStepUniqueVolumeID",
)
_READ = (
    "RunID",
    "EventID",
    "TotalEnergyDeposit",
    "GlobalTime",
    "PostPosition_X",
    "PostPosition_Y",
    "PostPosition_Z",
    "PreStepUniqueVolumeID",
)
PULSE_COLUMNS: tuple[str, ...] = (
    "runID",
    "eventID",
    "time",
    "energy",
    "globalPosX",
    "globalPosY",
    "globalPosZ",
    "rsectorID",
    "moduleID",
    "submoduleID",
    "crystalID",
    "layerID",
    "headCopyNo",
    "blockCopyNo",
    "crystalCopyNo",
    "nCrystals",
)
UNITS = {"time": "ns", "energy": "MeV", "position": "mm"}


def iterate_hits(
    path: str | Path, tree: str = "Hits", step_size: int = 500_000
) -> Iterable[dict[str, NDArray]]:
    """Yield hits arrays in chunks that contain only whole events."""
    import uproot

    with uproot.open(path) as f:
        if tree not in f:
            return
        t = f[tree]
        if t.num_entries == 0:
            return
        carry: dict[str, NDArray] | None = None
        for arr in t.iterate(list(_READ), step_size=step_size, library="np"):
            if carry is not None:
                arr = {k: np.concatenate([carry[k], arr[k]]) for k in arr}
            r, e = arr["RunID"], arr["EventID"]
            same = (r == r[-1]) & (e == e[-1])
            # trailing rows of the last event are kept for the next chunk
            cut = len(r)
            while cut > 0 and same[cut - 1]:
                cut -= 1
            carry = {k: v[cut:] for k, v in arr.items()}
            if cut:
                yield {k: v[:cut] for k, v in arr.items()}
        if carry is not None and len(carry["RunID"]):
            yield carry


def _rename(singles: Mapping[str, NDArray]) -> dict[str, NDArray]:
    out = {k: v for k, v in singles.items() if k not in ("head", "block", "crystal")}
    out["headCopyNo"] = singles["head"]
    out["blockCopyNo"] = singles["block"]
    out["crystalCopyNo"] = singles["crystal"]
    return {k: np.asarray(out[k]) for k in PULSE_COLUMNS}


@dataclass
class PETOutputs:
    """Result of the offline pipeline."""

    singles: dict[str, NDArray]
    prompts: list[Coincidence]
    delays: list[Coincidence]
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class Pipeline:
    """Hits -> singles -> sorters; feed chunks with :meth:`feed`."""

    pet_cfg: Any
    seed: int
    chain: SinglesChain = field(init=False)
    prompt: CoincidenceSorter = field(init=False)
    delay: CoincidenceSorter = field(init=False)

    def __post_init__(self) -> None:
        d, c = self.pet_cfg.digitizer, self.pet_cfg.coincidence
        self.rng_seed = [int(self.seed), 0x50455433]  # "PET3"
        self.chain = SinglesChain(
            rng=np.random.default_rng(self.rng_seed),
            low_MeV=d.energy_window_keV[0] * 1e-3,
            high_MeV=d.energy_window_keV[1] * 1e-3,
            resolution=d.blur_resolution,
            reference_MeV=d.blur_reference_keV * 1e-3,
            dead_time=DeadTime(d.dead_time_ns, d.dead_time_mode == "paralysable"),
        )
        self.prompt = CoincidenceSorter(
            c.prompt_window_ns,
            pc.PROMPT_OFFSET_NS,
            c.min_sector_difference,
            c.multiples_policy,
            name="Coincidences",
        )
        self.delay = CoincidenceSorter(
            c.delay_window_ns,
            c.delay_offset_ns,
            c.min_sector_difference,
            c.multiples_policy,
            name="delay",
        )
        self._singles: list[dict[str, NDArray]] = []
        self._group_base = 0

    def feed_hits(self, hits: Mapping[str, NDArray]) -> None:
        """Process a hits table (whole events, simulation order)."""
        s = self.chain(hits)
        if not len(s["time"]):
            return
        g = event_groups(s) + self._group_base
        self._group_base = int(g[-1]) + 1
        for sorter in (self.prompt, self.delay):
            sorter.process(s["time"], s["energy"], s["rsectorID"], g)
        self._singles.append(_rename(s))

    def feed_opengate(self, arrays: Mapping[str, NDArray]) -> None:
        """Process a chunk of opengate hits arrays."""
        self.feed_hits(hits_from_opengate(arrays))

    def finish(self) -> PETOutputs:
        """Concatenate the singles; the open windows are dropped (as GATE)."""
        if self._singles:
            singles = {
                k: np.concatenate([s[k] for s in self._singles]) for k in PULSE_COLUMNS
            }
        else:
            singles = {k: np.zeros(0) for k in PULSE_COLUMNS}
        prompts = digimaker(self.prompt.stored)
        delays = digimaker(self.delay.stored)
        stats = dict(self.chain.stats)
        stats.update(
            {
                "prompt_stored": len(self.prompt.stored),
                "prompt_written": len(prompts),
                "delay_stored": len(self.delay.stored),
                "delay_written": len(delays),
                "prompt_pending_at_end": self.prompt.pending,
                "delay_pending_at_end": self.delay.pending,
                "blurring_rng_seed": self.rng_seed,
            }
        )
        return PETOutputs(singles, prompts, delays, stats)


def process_hits_file(
    path: str | Path, pet_cfg: Any, seed: int, tree: str = "Hits"
) -> PETOutputs:
    """Run the offline chain on an existing hits file (e.g. other window/policy)."""
    pipe = Pipeline(pet_cfg, seed)
    if Path(path).is_file():
        for chunk in iterate_hits(path, tree=tree):
            pipe.feed_opengate(chunk)
    return pipe.finish()


def write_pet_root(
    path: str | Path,
    out: PETOutputs,
    *,
    final_coinc: bool = False,
    metadata: dict | None = None,
) -> Path:
    """Write ``Singles``, ``Coincidences``, ``delay`` (and ``finalCoinc``)."""
    import uproot

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    trees: dict[str, dict[str, NDArray]] = {
        "Singles": out.singles,
        "Coincidences": coincidence_table(out.prompts, out.singles, PULSE_COLUMNS),
        "delay": coincidence_table(out.delays, out.singles, PULSE_COLUMNS),
    }
    if final_coinc:
        merged = chain_merge(
            out.delays, out.prompts, use_priority=pc.CHAIN_USE_PRIORITY
        )
        tab = coincidence_table([c for _, c in merged], out.singles, PULSE_COLUMNS)
        tab["inputIndex"] = np.array([k for k, _ in merged], dtype=np.int64)
        trees["finalCoinc"] = tab
    with uproot.recreate(p) as f:
        for name, cols in trees.items():
            cols = {k: np.ascontiguousarray(v) for k, v in cols.items()}
            if len(next(iter(cols.values()))) == 0:
                f.mktree(name, {k: v.dtype for k, v in cols.items()})
            else:
                f[name] = cols
        meta = {"units": UNITS, **(metadata or {})}
        f["metadata"] = json.dumps(meta, sort_keys=True, default=str)
    return p
