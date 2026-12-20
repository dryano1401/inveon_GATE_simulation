"""CT-5 digitizer (offline): adder, readout (exact GATE rule), thresholder."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.ct.detector import PixelGrid
from inveon.ct.digitizer import Pulses, adder, digitize, readout, thresholder


def _pulses(ev, e, x=None, t=None, pid=None) -> Pulses:
    n = len(ev)
    pos = (
        np.zeros((n, 3))
        if x is None
        else np.column_stack([x, np.zeros(n), np.zeros(n)])
    )
    return Pulses(
        np.asarray(ev, dtype=np.int64),
        np.asarray(e, dtype=float),
        pos,
        np.zeros(n) if t is None else np.asarray(t, dtype=float),
        np.zeros(n, dtype=np.int64) if pid is None else np.asarray(pid, dtype=np.int64),
    )


def test_adder_centroid_min_time_and_order() -> None:
    p = _pulses(
        [0, 0, 0, 1],
        [1.0, 2.0, 3.0, 5.0],
        x=[0.0, 9.0, 4.0, 1.0],
        t=[3.0, 1.0, 2.0, 0.0],
        pid=[7, 5, 7, 7],
    )
    a = adder(p)
    assert len(a) == 3
    np.testing.assert_array_equal(a.pixel_id, [7, 5, 7])  # first-appearance order
    np.testing.assert_array_equal(a.event_id, [0, 0, 1])
    np.testing.assert_allclose(a.energy_keV, [4.0, 2.0, 5.0])
    assert a.position[0, 0] == pytest.approx((1 * 0 + 3 * 4) / 4)  # energy-weighted
    np.testing.assert_allclose(a.time_ns, [2.0, 1.0, 0.0])  # min time


def test_adder_drops_zero_deposits() -> None:
    a = adder(_pulses([0, 0, 1], [0.0, 2.0, 0.0], pid=[1, 2, 3]))
    np.testing.assert_array_equal(a.pixel_id, [2])
    assert len(adder(_pulses([0], [0.0]))) == 0


def test_readout_running_sum_rule_not_max() -> None:
    """GateReadout: replace iff E_in > accumulated sum (3, 2, 4 keV -> first wins)."""
    p = _pulses([0, 0, 0], [3.0, 2.0, 4.0], pid=[10, 11, 12])
    r = readout(p)
    assert len(r) == 1
    assert r.pixel_id[0] == 10  # a "highest-energy pixel" rule would pick 12
    assert r.energy_keV[0] == pytest.approx(9.0)
    r2 = readout(_pulses([0, 0], [2.0, 3.0], pid=[1, 2]))
    assert r2.pixel_id[0] == 2 and r2.energy_keV[0] == pytest.approx(5.0)
    r3 = readout(
        _pulses([0, 0, 1], [1.0, 1.0, 4.0], pid=[1, 2, 3])
    )  # tie: no replacement
    np.testing.assert_array_equal(r3.pixel_id, [1, 3])


def test_readout_requires_contiguous_events() -> None:
    with pytest.raises(ValueError):
        readout(_pulses([0, 1, 0], [1.0, 1.0, 1.0]))


def test_thresholder_inclusive() -> None:
    s = thresholder(_pulses([0, 1, 2, 3], [9.999, 10.0, 10.001, 0.0]), 10.0)
    np.testing.assert_array_equal(s.event_id, [1, 2])
    z = thresholder(_pulses([0], [0.0]), 0.0)
    assert len(z) == 0  # E == 0 always dropped


def test_digitize_chain_and_pixel_binning() -> None:
    g = PixelGrid(8, 4, 1.0, 1.0)
    origin = (0.0, 0.0, 125.0)
    # event 0: two hits in pixel (4,2) + one in (0,0); event 1: below threshold
    pos = [[0.5, 0.5, 125.2], [0.2, 0.7, 125.1], [-3.5, -1.5, 125.0], [0.5, 0.5, 125.0]]
    out = digitize(
        [0, 0, 0, 1], [6.0, 6.0, 20.0, 5.0], pos, [0, 0, 0, 0], g, origin, 10.0
    )
    assert len(out["hits"]) == 4 and len(out["adder"]) == 3 and len(out["readout"]) == 2
    s = out["singles"]
    np.testing.assert_array_equal(s.event_id, [0])
    # adder pulse (4,2) has 12 keV, then (0,0) 20 keV > 12 replaces it; sum 32 keV
    assert s.pixel_id[0] == g.pixel_id(0, 0) and s.energy_keV[0] == pytest.approx(32.0)
    assert g.pixel_id(4, 2) == out["adder"].pixel_id[0]
