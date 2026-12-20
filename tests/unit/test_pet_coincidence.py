"""T-COINC: offline GATE v7.0 coincidence sorter on hand-built singles (exact)."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.pet import constants as pc
from inveon.pet.coincidence import (
    Coincidence,
    CoincidenceSorter,
    chain_merge,
    coincidence_table,
    digimaker,
    sector_difference,
    sort_coincidences,
)

W = pc.PROMPT_WINDOW_NS


def _pairs(coincs):
    return [c.pulses for c in coincs]


def _sort(times, sectors, energies=None, groups=None, **kw):
    e = energies if energies is not None else [0.5] * len(times)
    kw.setdefault("window_ns", W)
    return sort_coincidences(times, e, sectors, groups, **kw)


def test_sector_difference_is_cyclic() -> None:
    assert sector_difference(0, 8) == 8
    assert sector_difference(0, 15) == 1
    assert sector_difference(15, 0) == 1
    assert sector_difference(1, 14) == 3
    assert sector_difference(3, 3) == 0


def test_window_is_half_open_and_needs_a_later_single_to_close() -> None:
    assert _pairs(_sort([0.0, W - 1e-9, 100.0], [0, 8, 3])) == [(0, 1)]
    assert _pairs(_sort([0.0, W, 100.0], [0, 8, 3])) == []
    s = CoincidenceSorter(W)
    s.process([0.0, 1.0], [0.5, 0.5], [0, 8], [0, 1])
    assert s.stored == [] and s.pending == 2  # last window never flushed


def test_min_sector_difference_including_wrap() -> None:
    assert _pairs(_sort([0.0, 1.0, 100.0], [0, 1, 5])) == []
    assert _pairs(_sort([0.0, 1.0, 100.0], [0, 15, 5])) == []  # wrap 15 <-> 0
    assert _pairs(_sort([0.0, 1.0, 100.0], [0, 14, 5])) == [(0, 1)]
    assert _pairs(_sort([0.0, 1.0, 100.0], [0, 1, 5], min_sector_difference=1)) == [
        (0, 1)
    ]


def test_keep_if_all_are_goods_and_digimaker() -> None:
    t, s = [0.0, 1.0, 2.0, 100.0], [0, 8, 4, 12]
    stored = _sort(t, s)
    assert _pairs(stored) == [(0, 1, 2)]  # all pairs valid: kept as multiple
    assert digimaker(stored) == []  # ... and dropped by the DigiMaker
    assert _pairs(_sort(t, [0, 8, 9, 12])) == []  # one invalid pair: nothing


def test_take_winner_of_goods() -> None:
    t = [0.0, 1.0, 2.0, 100.0]
    e = [0.5, 0.4, 0.45, 0.5]
    out = _sort(t, [0, 8, 4, 12], e, multiples_policy="takeWinnerOfGoods")
    assert _pairs(out) == [(0, 2)]  # 0.95 MeV is the largest valid pair
    assert out[0].start_time == 0.0
    out = _sort(
        t, [0, 8, 9, 12], [0.3, 0.4, 0.45, 0.5], multiples_policy="takeWinnerOfGoods"
    )
    assert _pairs(out) == [(0, 2)]  # (8, 9) invalid; 0.75 > 0.7
    # ties: the first pair found wins (strict '<')
    out = _sort(
        t, [0, 8, 4, 12], [0.5, 0.5, 0.5, 0.5], multiples_policy="takeWinnerOfGoods"
    )
    assert _pairs(out) == [(0, 1)]
    # pair rebuilt from the earlier pulse: 3 singles in a window opened at 0
    # but the 3rd pulse is outside the window of the 2nd -> pair (1, 2) is
    # still built from pulse 1 at t=3.0, pulse 2 at t=3.4 -> inside.
    out = _sort([0.0, 3.0, 3.4, 100.0], [0, 4, 8, 12], [0.1, 0.5, 0.5, 0.1],
                multiples_policy="takeWinnerOfGoods")  # fmt: skip
    assert _pairs(out) == [(1, 2)]


def test_delayed_window_with_offset() -> None:
    kw = {"window_ns": pc.DELAY_WINDOW_NS, "offset_ns": pc.DELAY_OFFSET_NS}
    # 0 opens a window; 540 is in [535, 572); 1e6 closes it
    assert _pairs(_sort([0.0, 540.0, 1e6], [0, 8, 3], **kw)) == [(0, 1)]
    # 10 is neither in the delayed window nor after it: waiting list; 560
    # joins the window opened by 0; 10 then opens its own (single) window
    out = _sort([0.0, 10.0, 560.0, 1e6], [0, 4, 12, 3], **kw)
    assert _pairs(out) == [(0, 2)]
    assert out[0].time == pytest.approx(0.0 + 535 + 37)


def test_offset_and_window_limits() -> None:
    with pytest.raises(ValueError):
        CoincidenceSorter(W, offset_ns=100.0)
    with pytest.raises(ValueError):
        CoincidenceSorter(200.0)
    with pytest.raises(ValueError):
        CoincidenceSorter(W, multiples_policy="takeAllGoods")


def test_events_out_of_time_order_lower_the_window_start() -> None:
    # event 1 (t=8) arrives after event 0 (t=10): Verif lowers the start
    out = _sort([10.0, 8.0, 100.0], [0, 8, 3])
    assert _pairs(out) == [(0, 1)]
    assert out[0].start_time == 8.0
    # here 12 is no longer in [8, 11.432): it moves to the waiting list
    out = _sort([12.0, 8.0, 100.0], [0, 8, 3])
    assert _pairs(out) == []


def test_several_singles_per_event_and_chunked_processing() -> None:
    rng = np.random.default_rng(5)
    n = 400
    t = np.sort(rng.uniform(0, 4000, n))
    s = rng.integers(0, 16, n)
    e = rng.uniform(0.25, 0.75, n)
    g = np.repeat(np.arange(n // 2), 2)
    one = CoincidenceSorter(W)
    one.process(t, e, s, g)
    two = CoincidenceSorter(W)
    two.process(t[:150], e[:150], s[:150], g[:150])
    two.process(t[150:], e[150:], s[150:], g[150:])
    assert _pairs(one.stored) == _pairs(two.stored)
    assert len(one.stored) > 0


def test_chain_merge_orders_by_time_and_keeps_priority() -> None:
    d = [Coincidence((0, 1), 0.0, 5.0, 0), Coincidence((2, 3), 0.0, 9.0, 1)]
    p = [Coincidence((4, 5), 0.0, 3.0, 0), Coincidence((6, 7), 0.0, 9.0, 1)]
    out = chain_merge(d, p)
    assert [(k, c.pulses) for k, c in out] == [
        (1, (4, 5)),
        (0, (0, 1)),
        (0, (2, 3)),
        (1, (6, 7)),
    ]


def test_coincidence_table_columns() -> None:
    singles = {"time": np.array([1.0, 2.0, 3.0]), "rsectorID": np.array([0, 8, 15])}
    tab = coincidence_table(
        [Coincidence((0, 1), 1.0, 4.4, 0), Coincidence((0, 1, 2), 1.0, 4.4, 0)],
        singles,
        ("time", "rsectorID"),
    )
    assert tab["time1"].tolist() == [1.0] and tab["time2"].tolist() == [2.0]
    assert tab["sectorDifference"].tolist() == [8]
    empty = coincidence_table([], singles, ("time", "rsectorID"))
    assert empty["time1"].size == 0 and empty["sectorDifference"].size == 0


def test_class_default_is_gate_model_default_is_d018() -> None:
    """The low-level port keeps GATE's class default; the model default
    (``pet.coincidence.multiples_policy``) is takeWinnerOfGoods (D-018)."""
    from inveon.pet.config import CoincidenceConfig

    assert CoincidenceSorter(W).multiples_policy == pc.GATE_MULTIPLES_POLICY
    assert pc.GATE_MULTIPLES_POLICY == "keepIfAllAreGoods"
    assert CoincidenceConfig().multiples_policy == pc.MULTIPLES_POLICY
    assert pc.MULTIPLES_POLICY == "takeWinnerOfGoods"
