"""T-DIG-*: PET-3 offline singles chain on synthetic pulses (deterministic)."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.pet import constants as pc
from inveon.pet.digitizer import (
    PICOSECOND_NS,
    DeadTime,
    SinglesChain,
    adder,
    blurring,
    energy_window,
    hits_from_opengate,
    readout,
)


def _hits(rows):
    """rows: (run, event, time, energy, x, y, z, head, block, crystal)."""
    a = np.array(rows, dtype=float).reshape(-1, 10)
    cols = (
        "runID",
        "eventID",
        "time",
        "energy",
        "globalPosX",
        "globalPosY",
        "globalPosZ",
    )
    t = {c: a[:, i] for i, c in enumerate(cols)}
    t["runID"] = t["runID"].astype(np.int64)
    t["eventID"] = t["eventID"].astype(np.int64)
    for i, c in enumerate(("head", "block", "crystal")):
        t[c] = a[:, 7 + i].astype(np.int64)
    return t


def test_hits_from_opengate_parses_ids() -> None:
    arrays = {
        "RunID": np.array([0, 0]),
        "EventID": np.array([3, 3]),
        "GlobalTime": np.array([1.0, 2.0]),
        "TotalEnergyDeposit": np.array([0.1, 0.2]),
        "PostPosition_X": np.zeros(2),
        "PostPosition_Y": np.zeros(2),
        "PostPosition_Z": np.zeros(2),
        "PreStepUniqueVolumeID": np.array(["LSO-0_0_13_2_58_0", "LSO-0_0_1_3_399_0"]),
    }
    h = hits_from_opengate(arrays)
    assert h["head"].tolist() == [13, 1]
    assert h["block"].tolist() == [2, 3]
    assert h["crystal"].tolist() == [58, 399]
    arrays["PreStepUniqueVolumeID"] = np.array(
        ["LSO-0_1_13_2_58_0", "LSO-0_0_1_3_399_0"]
    )
    with pytest.raises(ValueError):
        hits_from_opengate(arrays)


def test_adder_sum_centroid_min_time_and_zero_edep() -> None:
    h = _hits(
        [
            (0, 0, 5.0, 0.1, 1, 0, 0, 2, 1, 7),
            (0, 0, 3.0, 0.3, 3, 0, 0, 2, 1, 7),  # same crystal, earlier
            (0, 0, 4.0, 0.0, 9, 9, 9, 2, 1, 8),  # zero edep: ignored
            (0, 0, 6.0, 0.2, 0, 1, 0, 5, 0, 0),
            (0, 1, 1.0, 0.4, 0, 0, 1, 2, 1, 7),  # next event: separate pulse
        ]
    )
    p = adder(h)
    assert len(p["energy"]) == 3
    np.testing.assert_allclose(p["energy"], [0.4, 0.2, 0.4])
    np.testing.assert_allclose(p["globalPosX"][0], (0.1 * 1 + 0.3 * 3) / 0.4)
    assert p["time"].tolist() == [3.0, 6.0, 1.0]
    assert p["crystal"].tolist() == [7, 0, 7]


def test_readout_running_sum_winner_rule() -> None:
    # head 4, three pulses 0.2, 0.15, 0.3 MeV in this order:
    # 0.15 < 0.2 keeps the first; 0.3 is compared with the running sum 0.35
    # (GateReadout.cc:57) and does NOT win although it is the largest.
    p = _hits(
        [
            (0, 0, 1.0, 0.20, 0, 0, 0, 4, 0, 10),
            (0, 0, 2.0, 0.15, 0, 0, 0, 4, 1, 20),
            (0, 0, 3.0, 0.30, 0, 0, 0, 4, 2, 30),
            (0, 0, 4.0, 0.10, 0, 0, 0, 9, 3, 40),
        ]
    )
    r = readout(p)
    assert r["energy"].tolist() == pytest.approx([0.65, 0.10])
    assert r["crystal"].tolist() == [10, 40]
    assert r["time"].tolist() == [1.0, 4.0]
    # two pulses: the larger one wins and carries its own time and IDs
    q = readout(
        _hits(
            [(0, 0, 1.0, 0.1, 0, 0, 0, 4, 0, 10), (0, 0, 2.0, 0.3, 5, 0, 0, 4, 1, 20)]
        )
    )
    assert q["crystal"].tolist() == [20]
    assert q["block"].tolist() == [1]
    assert q["time"].tolist() == [2.0]
    assert q["globalPosX"].tolist() == [5.0]
    assert q["energy"].tolist() == pytest.approx([0.4])
    # a fourth pulse exceeding the running sum wins
    w = readout(
        _hits(
            [
                (0, 0, 1.0, 0.1, 0, 0, 0, 4, 0, 1),
                (0, 0, 2.0, 0.05, 0, 0, 0, 4, 0, 2),
                (0, 0, 3.0, 0.2, 0, 0, 0, 4, 0, 3),
            ]
        )
    )
    assert w["crystal"].tolist() == [3]


def test_blurring_sigma_within_one_percent() -> None:
    n = 100_000
    e0 = 0.511
    p = {"energy": np.full(n, e0)}
    out = blurring(p, np.random.default_rng(1))
    sigma = pc.BLUR_RESOLUTION * e0 / pc.FWHM_TO_SIGMA
    assert np.std(out["energy"]) == pytest.approx(sigma, rel=0.01)
    assert np.mean(out["energy"]) == pytest.approx(e0, abs=4 * sigma / np.sqrt(n))
    # inverse-square law: R(E) = R0 sqrt(Eref/E)
    e1 = 0.2555
    out1 = blurring({"energy": np.full(n, e1)}, np.random.default_rng(2))
    sigma1 = pc.BLUR_RESOLUTION * np.sqrt(0.511 / e1) * e1 / pc.FWHM_TO_SIGMA
    assert np.std(out1["energy"]) == pytest.approx(sigma1, rel=0.01)
    # seeded: reproducible
    a = blurring(p, np.random.default_rng(7))["energy"][:10]
    b = blurring(p, np.random.default_rng(7))["energy"][:10]
    assert np.array_equal(a, b)


def test_energy_window_inclusive_bounds() -> None:
    e = np.array([0.0, 0.24999, 0.25, 0.5, 0.75, 0.75001])
    out = energy_window({"energy": e}, 0.25, 0.75)
    assert out["energy"].tolist() == [0.25, 0.5, 0.75]
    assert energy_window({"energy": np.array([0.0])}, 0.0, 1.0)["energy"].size == 0


def _pulses(times, heads, blocks):
    n = len(times)
    return {
        "time": np.asarray(times, dtype=float),
        "head": np.asarray(heads, dtype=np.int64),
        "block": np.asarray(blocks, dtype=np.int64),
        "energy": np.full(n, 0.5),
    }


def test_dead_time_paralysable_per_block() -> None:
    dt = DeadTime()
    assert dt.tau_ps == 7_000_000
    tau = 7000.0
    p = _pulses(
        [0.0, 100.0, tau + 50.0, 2 * tau + 200.0, 10.0, 0.0],
        [0, 0, 0, 0, 1, 0],
        [0, 0, 0, 0, 0, 1],
    )
    out = dt(p)
    # head0/block0: 0 kept; 100 dead (rebirth -> 7100); 7050 dead (rebirth ->
    # 14050); 14200 kept. head1/block0 and head0/block1 independent.
    assert out["time"].tolist() == [0.0, 2 * tau + 200.0, 10.0, 0.0]


def test_dead_time_boundary_is_inclusive_on_integer_ps() -> None:
    tau = 7000.0
    out = DeadTime()(_pulses([0.0, tau], [0, 0], [0, 0]))
    assert out["time"].tolist() == [0.0, tau]  # t_ps >= rebirth
    # truncation to integer picoseconds: 7000 ns - 0.0004 ns -> 6999999 ps < rebirth
    out = DeadTime()(_pulses([0.0, tau - 0.0004], [0, 0], [0, 0]))
    assert out["time"].tolist() == [0.0]
    # 0.0009 ps above 0 truncates to 0 ps: still kept by a fresh element
    assert int(0.0009 * 1e-3 / PICOSECOND_NS) == 0


def test_dead_time_nonparalysable_and_state_across_calls() -> None:
    dt = DeadTime(paralysable=False)
    out = dt(_pulses([0.0, 100.0, 7050.0], [0, 0, 0], [0, 0, 0]))
    assert out["time"].tolist() == [0.0, 7050.0]
    dt2 = DeadTime()
    dt2(_pulses([0.0], [3], [2]))
    assert dt2(_pulses([6999.0], [3], [2]))["time"].size == 0  # state persists
    assert DeadTime.element_id(np.array([3]), np.array([2])).tolist() == [14]


def test_singles_chain_end_to_end_deterministic() -> None:
    h = _hits(
        [
            (0, 0, 1.0, 0.511, 0, 0, 0, 0, 0, 0),
            (0, 0, 1.1, 0.511, 0, 0, 0, 8, 0, 0),
            (0, 1, 50.0, 0.1, 0, 0, 0, 2, 0, 0),  # below threshold
        ]
    )
    a = SinglesChain(rng=np.random.default_rng(3))(h)
    b = SinglesChain(rng=np.random.default_rng(3))(h)
    assert np.array_equal(a["energy"], b["energy"])
    assert a["rsectorID"].tolist() == [0, 8]
    assert set(a) >= {"rsectorID", "moduleID", "submoduleID", "crystalID", "layerID"}
    c = SinglesChain(rng=np.random.default_rng(3), resolution=0.0)
    out = c(h)
    assert out["energy"].tolist() == [0.511, 0.511]
    assert c.stats == {"hits": 3, "adder": 3, "readout": 3, "window": 2, "singles": 2}
