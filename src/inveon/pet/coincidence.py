"""PET-4: offline port of the GATE v7.0 coincidence sorter and coincidence chain.

Classification: **emulation** (decision D-009). The algorithm is a line-by-line
port of ``digits_hits/src/GateCoincidenceSorter.cc`` (v7.0) with the pulse
list semantics of ``GateCoincidencePulse.cc`` / ``GatePulse.cc``:

* The sorter is called once per event with that event's Singles list, in
  list order (``GateDigitizer.cc:383-388``). Its state (current window
  ``C`` and waiting list ``W``) persists across events **and runs** (nothing
  resets it; GATE time is absolute), and the window still open at the end of
  the acquisition is never flushed (lost).
* ``IsInCoincidence(p)`` = ``C`` empty, or
  ``start + offset <= t < start + offset + window`` (``GateCoincidencePulse.cc:45-53``);
  ``IsAfterWindow(p)`` = ``t >= start + offset + window`` (``:54-57``);
  ``push_back`` lowers ``start`` to ``t`` if earlier (``:22-29``).
* ``ProcessSinglePulseList`` (``GateCoincidenceSorter.cc:123-313``):
  ``Init`` (``:319-347``) or ``Verif`` (``:353-401``), then ``Dispatch``
  (``:407-436``): each pulse joins ``C`` if in coincidence, otherwise goes to
  ``W`` and, if after the window, marks ``C`` finished. When finished, ``C``
  is judged and the waiting list is reprocessed (the tail recursion of
  ``:307-312`` is a loop here). The first pulse dispatched into an empty
  ``C`` always joins it (``size()==0``), which is how a window opens; with an
  offset (delayed sorter) the opening pulse's own neighbours inside
  ``(t0, t0+offset)`` go to ``W`` and later open their own windows, while
  pulses that joined a delayed window never open one.
* Validity (``:452-476``, ``:555-619``): >= 2 pulses and no pair with
  cyclic sector difference ``< minSectorDifference``. Sector ID at depth 1
  of ``cylindricalPET`` = ``(base % 1)*16 + rsector % 16`` = ``rsectorID``
  (``ComputeSectorID``, ``:514-549``).
* Multiples (``:201-304``): ``keepIfAllAreGoods`` (GATE class default, so
  the policy of the shipped macro; default of :class:`CoincidenceSorter`): windows
  with <= 2 pulses are stored if valid; windows with > 2 pulses are stored if
  *all* pairs are valid, and then dropped by ``GateCoincidenceDigiMaker``
  (``GateCoincidenceDigiMaker.cc:53-59``, only 2-pulse coincidences are
  written). ``takeWinnerOfGoods`` (used in the published paper, not in the
  shipped macro; the **model default** of ``pet.coincidence.multiples_policy``
  by owner decision D-018): for > 2 pulses every pair ``(k1 < k2)`` is rebuilt as a
  window opened by the earlier pulse; pairs that form a 2-pulse coincidence
  and are valid compete, the one with the largest summed energy (strict
  ``<``: first found wins ties) is stored.
* The offset and window checks of ``:145-151`` (``offset >= 500 ns`` if
  ``> 0``; ``window <= 125 ns``) are enforced.
* Window and offset jitters are 0 (defaults), so ``CreateNewCoincidencePulse``
  is deterministic.

``finalCoinc`` (``GateCoincidencePulseProcessorChain.cc`` ``MakeInputList``):
per event, the coincidences stored by the input sorters (in input order:
``delay`` then ``Coincidences``) are merged by insertion sorted on
``GetTime() = start + offset + window`` (``GateCoincidencePulse.hh``); with
``usePriority true`` equal times keep input order. No processing module is
inserted, so this is the whole chain.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from . import constants as pc

__all__ = [
    "Coincidence",
    "CoincidenceSorter",
    "chain_merge",
    "coincidence_table",
    "sector_difference",
    "sort_coincidences",
]

_INF = float("inf")


def sector_difference(s1: int, s2: int, n_sectors: int = pc.N_HEADS) -> int:
    """Cyclic sector difference ``min((s1-s2) mod n, (s2-s1) mod n)`` (``:603-609``)."""
    d1 = s1 - s2
    if d1 < 0:
        d1 += n_sectors
    d2 = s2 - s1
    if d2 < 0:
        d2 += n_sectors
    return min(d1, d2)


class _Pulses:
    """A ``GateCoincidencePulse`` holding pulse indices."""

    __slots__ = ("items", "offset", "start", "window")

    def __init__(self, window: float, offset: float) -> None:
        self.items: list[int] = []
        self.start = _INF  # m_startTime(DBL_MAX)
        self.window = window
        self.offset = offset


@dataclass(frozen=True)
class Coincidence:
    """A stored coincidence pulse.

    ``pulses``: indices into the singles table, in coincidence-list order;
    ``start_time``: window start (ns); ``time``: ``GetTime()`` =
    start + offset + window (ns, used by the chain); ``step``: index of the
    sorter call (event) during which it was stored.
    """

    pulses: tuple[int, ...]
    start_time: float
    time: float
    step: int


@dataclass
class CoincidenceSorter:
    """Stateful GATE v7.0 ``GateCoincidenceSorter`` on a singles table."""

    window_ns: float
    offset_ns: float = 0.0
    min_sector_difference: int = pc.MIN_SECTOR_DIFFERENCE
    multiples_policy: str = pc.GATE_MULTIPLES_POLICY  # GATE class default
    n_sectors: int = pc.N_HEADS
    name: str = "Coincidences"
    stored: list[Coincidence] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.multiples_policy not in ("keepIfAllAreGoods", "takeWinnerOfGoods"):
            raise ValueError(f"unsupported multiples policy {self.multiples_policy!r}")
        if self.offset_ns > 0.0 and self.offset_ns < pc.MIN_COINC_OFFSET_NS:
            raise ValueError(
                "delayed offset must be >= 500 ns (GateCoincidenceSorter.cc:145)"
            )
        if self.window_ns > pc.MIN_COINC_OFFSET_NS / 4:
            raise ValueError("window must be <= 125 ns (GateCoincidenceSorter.cc:148)")
        self._t: list[float] = []
        self._e: list[float] = []
        self._s: list[int] = []
        self._C: _Pulses | None = None
        self._W: _Pulses | None = None
        self._finished = False
        self._step = 0

    # ------------------------------------------------------------ data
    def add_singles(
        self, time: Sequence[float], energy: Sequence[float], sector: Sequence[int]
    ) -> int:
        """Register singles (appended); returns the index of the first new one."""
        first = len(self._t)
        self._t.extend(float(x) for x in time)
        self._e.extend(float(x) for x in energy)
        self._s.extend(int(x) for x in sector)
        return first

    # ------------------------------------------------------------ pulse list helpers
    def _new(self) -> _Pulses:
        return _Pulses(self.window_ns, self.offset_ns)

    def _push(self, c: _Pulses, i: int) -> None:
        if self._t[i] < c.start:
            c.start = self._t[i]
        c.items.append(i)

    def _in(self, c: _Pulses, i: int) -> bool:
        if not c.items:
            return True
        t = self._t[i]
        return (t >= c.start + c.offset) and (t < c.start + c.offset + c.window)

    def _after(self, c: _Pulses, i: int) -> bool:
        return self._t[i] >= c.start + c.offset + c.window

    def _compute_start(self, items: Iterable[int]) -> float:
        best = _INF
        for i in items:  # FindFirstPulse: strict '<', first minimum
            if self._t[i] < best:
                best = self._t[i]
        return best

    # ------------------------------------------------------------ validity
    def _forbidden(self, i: int, j: int) -> bool:
        return (
            sector_difference(self._s[i], self._s[j], self.n_sectors)
            < self.min_sector_difference
        )

    def _valid(self, items: Sequence[int]) -> bool:
        if len(items) < 2:
            return False
        for a in range(len(items)):
            for b in range(a + 1, len(items)):
                if self._forbidden(items[a], items[b]):
                    return False
        return True

    def _energy(self, items: Sequence[int]) -> float:
        return float(sum(self._e[i] for i in items))

    def _store(
        self, items: Sequence[int], start: float, offset: float, window: float
    ) -> None:
        self.stored.append(
            Coincidence(tuple(items), start, start + offset + window, self._step)
        )

    # ------------------------------------------------------------ algorithm
    def _init(self, inp: list[int]) -> None:
        self._C = self._new()
        self._finished = False
        if self._W is not None:
            start = min(self._compute_start(self._W.items), self._compute_start(inp))
            self._C.start = start
            was = self._W
            self._W = None
            self._dispatch(was.items)
        else:
            self._C.start = self._compute_start(inp)

    def _verif(self, inp: list[int]) -> None:
        C = self._C
        assert C is not None
        first_t = self._compute_start(inp)
        if first_t < C.start:
            C.start = first_t
            to_wait = [k for k, i in enumerate(C.items) if not self._in(C, i)]
            if self._W is not None:
                W = self._W
                to_current = [k for k, i in enumerate(W.items) if self._in(C, i)]
                moved = [W.items[k] for k in reversed(to_current)]
                for k in reversed(to_current):
                    del W.items[k]
                for i in moved:
                    self._push(C, i)
            elif to_wait:
                self._W = self._new()
            waiting = [C.items[k] for k in reversed(to_wait)]
            for k in reversed(to_wait):
                del C.items[k]
            for i in waiting:
                assert self._W is not None
                self._push(self._W, i)
            self._finished = False
            if self._W is not None and not self._W.items:
                self._W = None
            if self._W is not None:
                for i in self._W.items:
                    if self._after(C, i):
                        self._finished = True
                self._W.start = self._compute_start(self._W.items)

    def _dispatch(self, inp: list[int]) -> None:
        C = self._C
        assert C is not None
        for i in inp:
            if self._in(C, i):
                self._push(C, i)
            else:
                if self._W is None:
                    self._W = self._new()
                self._push(self._W, i)
                if self._after(C, i):
                    self._finished = True
        C.start = self._compute_start(C.items)

    def _judge(self, out: _Pulses) -> None:
        items = out.items
        if len(items) <= 2:
            if self._valid(items):
                self._store(items, out.start, out.offset, out.window)
            return
        if self.multiples_policy == "keepIfAllAreGoods":
            if self._valid(items):
                self._store(items, out.start, out.offset, out.window)
            return
        # takeWinnerOfGoods (GateCoincidenceSorter.cc:243-302)
        best: tuple[list[int], float] | None = None
        best_e = -_INF
        for k1 in range(len(items)):
            for k2 in range(k1 + 1, len(items)):
                a, b = items[k1], items[k2]
                gp = _Pulses(out.window, out.offset)
                if self._t[a] < self._t[b]:
                    self._push(gp, a)
                    gp.start = self._t[a]
                    if self._in(gp, b):
                        self._push(gp, b)
                else:
                    self._push(gp, b)
                    gp.start = self._t[b]
                    if self._in(gp, a):
                        self._push(gp, a)
                if len(gp.items) == 2 and self._valid(gp.items):
                    e = self._energy(gp.items)
                    if best is None or best_e < e:
                        best = (list(gp.items), gp.start)
                        best_e = e
        if best is not None:
            self._store(best[0], best[1], out.offset, out.window)

    def process_event(self, indices: Sequence[int]) -> None:
        """``ProcessSinglePulseList`` for one event's singles (list order)."""
        inp = list(indices)
        while True:
            if not inp:
                break
            self._finished = False
            if self._C is None:
                self._init(inp)
            else:
                self._verif(inp)
            self._dispatch(inp)
            if not self._finished:
                break
            out = self._C
            assert out is not None
            self._C = None
            self._judge(out)
            if self._W is None:
                break
            was = self._W
            self._W = None
            inp = was.items
        self._step += 1

    def process(
        self,
        time: Sequence[float],
        energy: Sequence[float],
        sector: Sequence[int],
        event_group: Sequence[int],
    ) -> list[Coincidence]:
        """Register a chunk of singles and sort them event by event.

        ``event_group`` is non-decreasing (one value per event, simulation
        order). Returns the coincidences stored during this call.
        """
        n0 = len(self.stored)
        first = self.add_singles(time, energy, sector)
        g = np.asarray(event_group)
        if g.size:
            bounds = np.nonzero(np.diff(g))[0] + 1
            starts = np.concatenate([[0], bounds])
            ends = np.concatenate([bounds, [g.size]])
            for a, b in zip(starts.tolist(), ends.tolist(), strict=True):
                self.process_event(range(first + a, first + b))
        return self.stored[n0:]

    def advance_steps(self, n: int) -> None:
        """Count ``n`` events with no singles (keeps ``step`` = event index)."""
        self._step += int(n)

    @property
    def pending(self) -> int:
        """Number of singles still held (current window + waiting list)."""
        return (len(self._C.items) if self._C else 0) + (
            len(self._W.items) if self._W else 0
        )


def sort_coincidences(
    time: Sequence[float],
    energy: Sequence[float],
    sector: Sequence[int],
    event_group: Sequence[int] | None = None,
    **kw,
) -> list[Coincidence]:
    """Convenience: run a fresh :class:`CoincidenceSorter` over a singles list.

    ``event_group`` defaults to one event per single.
    """
    s = CoincidenceSorter(**kw)
    g = np.arange(len(time)) if event_group is None else event_group
    return s.process(time, energy, sector, g)


def digimaker(coincidences: Iterable[Coincidence]) -> list[Coincidence]:
    """``GateCoincidenceDigiMaker``: keep only 2-pulse coincidences."""
    return [c for c in coincidences if len(c.pulses) <= 2]


def chain_merge(
    *inputs: Sequence[Coincidence],
    use_priority: bool = True,
    rng: np.random.Generator | None = None,
) -> list[tuple[int, Coincidence]]:
    """``finalCoinc``: per-event time-ordered merge of coincidence streams.

    ``inputs`` in ``addInputName`` order (``delay``, ``Coincidences``). Returns
    ``[(input_index, coincidence)]``. Within one event (same ``step``) each
    pulse is inserted before the first entry with a larger ``time``; equal
    times keep input order with ``use_priority`` (else a coin flip, as GATE).
    """
    by_step: dict[int, list[tuple[int, Coincidence]]] = {}
    for k, stream in enumerate(inputs):
        for c in stream:
            by_step.setdefault(c.step, []).append((k, c))
    out: list[tuple[int, Coincidence]] = []
    for step in sorted(by_step):
        ans: list[tuple[int, Coincidence]] = []
        for k, c in by_step[step]:
            if not c.pulses:
                continue
            pos = len(ans)
            for j, (_, other) in enumerate(ans):
                if other.time > c.time:
                    pos = j
                    break
                if not use_priority and other.time == c.time:
                    r = (rng or np.random.default_rng()).random()
                    if r < 0.5:
                        pos = j
                        break
            ans.insert(pos, (k, c))
        out.extend(ans)
    return out


def coincidence_table(
    coincidences: Sequence[Coincidence],
    singles: Mapping[str, NDArray],
    columns: Sequence[str],
) -> dict[str, NDArray]:
    """Two-pulse coincidences -> columns ``<col>1``, ``<col>2`` (legacy layout)."""
    two = [c for c in coincidences if len(c.pulses) == 2]
    i1 = np.array([c.pulses[0] for c in two], dtype=np.int64)
    i2 = np.array([c.pulses[1] for c in two], dtype=np.int64)
    out: dict[str, NDArray] = {}
    for col in columns:
        v = np.asarray(singles[col])
        out[f"{col}1"] = v[i1] if len(two) else v[:0]
        out[f"{col}2"] = v[i2] if len(two) else v[:0]
    out["coincStartTime"] = np.array([c.start_time for c in two], dtype=np.float64)
    out["sectorDifference"] = (
        np.array(
            [
                sector_difference(int(a), int(b))
                for a, b in zip(
                    out.get("rsectorID1", []), out.get("rsectorID2", []), strict=True
                )
            ],
            dtype=np.int64,
        )
        if "rsectorID1" in out
        else np.zeros(len(two), dtype=np.int64)
    )
    return out
