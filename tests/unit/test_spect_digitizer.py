"""T-DIG-* for the SPECT offline singles chain (SP-5)."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.spect.constants import DIGITIZER_MACROS
from inveon.spect.digitizer import (
    FWHM_TO_SIGMA_BLURRING,
    FWHM_TO_SIGMA_SPBLURRING,
    PULSE_FIELDS,
    adder,
    blurring,
    chain_from_spec,
    empty_pulses,
    energy_resolution,
    readout,
    run_chain,
    spblurring,
    threshold,
    uphold,
)
from inveon.spect.legacy import interpret


def pulses(rows: list[tuple]) -> dict[str, np.ndarray]:
    """rows of (run, event, head, crystal, pixel, E, x, y, z, t)."""
    a = np.array(rows, dtype=float).reshape(-1, len(PULSE_FIELDS))
    out = {}
    for i, k in enumerate(PULSE_FIELDS):
        out[k] = a[:, i].astype(np.int64) if i < 5 else a[:, i]
    return out


def test_adder_merges_same_pixel_same_event() -> None:
    h = pulses(
        [
            (0, 1, 0, 4, 10, 100.0, 0, 0, 0, 5.0),
            (0, 1, 0, 4, 10, 20.0, 6, 0, 0, 3.0),
            (0, 1, 0, 4, 11, 30.0, 1, 1, 1, 4.0),  # other pixel
            (0, 2, 0, 4, 10, 50.0, 2, 2, 2, 1.0),  # other event
            (1, 1, 0, 4, 10, 40.0, 3, 3, 3, 1.0),  # other run
        ]
    )
    a = adder(h)
    assert len(a["event"]) == 4
    first = {
        k: a[k][0] for k in ("run", "event", "pixel", "energy_kev", "x", "time_ns")
    }
    assert first == {
        "run": 0,
        "event": 1,
        "pixel": 10,
        "energy_kev": 120.0,
        "x": pytest.approx(1.0),  # (100*0 + 20*6) / 120
        "time_ns": 3.0,
    }
    assert list(a["energy_kev"]) == [120.0, 30.0, 50.0, 40.0]
    assert len(adder(empty_pulses())["event"]) == 0


def test_readout_depth_2_is_a_noop_after_adder() -> None:
    rng = np.random.default_rng(1)
    n = 2000
    h = {
        "run": np.zeros(n, dtype=np.int64),
        "event": rng.integers(0, 300, n),
        "head": rng.integers(0, 2, n),
        "crystal": rng.integers(0, 9, n),
        "pixel": rng.integers(0, 576, n),
        "energy_kev": rng.uniform(1, 140, n),
        "x": rng.normal(size=n),
        "y": rng.normal(size=n),
        "z": rng.normal(size=n),
        "time_ns": rng.uniform(0, 10, n),
    }
    a = adder(h)
    r = readout(a, 2)
    for k in PULSE_FIELDS:
        np.testing.assert_array_equal(r[k], a[k])


def test_readout_depth_1_takes_highest_energy_pulse() -> None:
    p = pulses(
        [
            (0, 1, 0, 4, 10, 30.0, 0, 0, 0, 1.0),
            (0, 1, 0, 4, 11, 90.0, 5, 5, 5, 2.0),
            (0, 1, 0, 5, 11, 10.0, 9, 9, 9, 2.0),
        ]
    )
    r = readout(p, 1)
    assert list(r["energy_kev"]) == [120.0, 10.0]
    assert list(r["pixel"]) == [11, 11]
    assert r["x"][0] == 5.0


def test_blurring_inverse_square_sigma() -> None:
    """σ(E) = R0 sqrt(Eref/E) E / 2.35482 within 1 % at 1e5 samples."""
    rng = np.random.default_rng(12345)
    for e0, r0, eref in ((122.0, 0.14, 122.0), (140.0, 0.14, 140.0), (27.0, 0.44, 27.0),
                         (140.0, 0.14, 122.0)):  # fmt: skip
        n = 100_000
        p = pulses([(0, i, 0, 0, 0, e0, 0, 0, 0, 0) for i in range(n)])
        b = blurring(p, r0, eref, rng)
        sigma = r0 * np.sqrt(eref / e0) * e0 / FWHM_TO_SIGMA_BLURRING
        assert np.std(b["energy_kev"]) == pytest.approx(sigma, rel=0.01)
        assert np.mean(b["energy_kev"]) == pytest.approx(e0, abs=4 * sigma / n**0.5)


def test_spblurring_changes_position_only() -> None:
    rng = np.random.default_rng(7)
    n = 100_000
    p = pulses([(0, i, 1, 3, 77, 120.0, 10, 20, 30, 0) for i in range(n)])
    rot = np.tile(np.diag([1.0, -1.0, -1.0]), (n, 1, 1))
    s = spblurring(p, 2.0, rng, rot)
    for k in ("head", "crystal", "pixel", "energy_kev"):
        np.testing.assert_array_equal(s[k], p[k])
    sig = 2.0 / FWHM_TO_SIGMA_SPBLURRING
    for ax, c in (("x", 10), ("y", 20), ("z", 30)):
        assert np.std(s[ax]) == pytest.approx(sig, rel=0.01)
        assert np.mean(s[ax]) == pytest.approx(c, abs=4 * sig / n**0.5)


def test_window_bounds_inclusive_and_zero_dropped() -> None:
    p = pulses(
        [(0, i, 0, 0, 0, e, 0, 0, 0, 0)
         for i, e in enumerate([0.0, 109.999, 110.0, 122.0, 134.0, 134.001])]
    )  # fmt: skip
    t = threshold(p, 110.0)
    assert list(t["energy_kev"]) == [110.0, 122.0, 134.0, 134.001]
    u = uphold(t, 134.0)
    assert list(u["energy_kev"]) == [110.0, 122.0, 134.0]
    assert list(uphold(p, 1000.0)["energy_kev"]) == [
        109.999,
        110.0,
        122.0,
        134.0,
        134.001,
    ]


SP5_TABLE = {
    "SPECT/mac/COBALT57_digitizer.mac": (0.14, 122, 2.0, 110, 134),
    "SPECT/mac/COBALT57_digitizer15.mac": (0.15, 122, 2.0, 110, 134),
    "SPECT/mac/COBALT57_digitizer16.mac": (0.16, 122, 2.0, 110, 134),
    "SPECT/mac/T99M_digitizersp20.mac": (0.14, 140, 2.0, 126, 154),
    "SPECT/mac/I123_digitizer_HI.mac": (0.079, 159, 0.8, 147.87, 170.13),
    "SPECT/mac/I123_digitizer_LO.mac": (0.14, 159, 0.8, 25, 45),
    "SPECT/mac/I125_digitizer.mac": (0.44, 27, 0.8, 25, 45),
}


@pytest.mark.parametrize("macro", DIGITIZER_MACROS)
def test_digitizer_macros_match_sp5(macro: str) -> None:
    m = interpret("SPECT/mac/template_1MGP10.mac:44-62", macro)
    c = chain_from_spec(m.digitizer)
    assert c.stages == (
        "adder",
        "readout",
        "blurring",
        "spblurring",
        "thresholder",
        "upholder",
    )
    assert c.readout_depth == 2
    got = (c.resolution, c.e_ref_kev, c.spblur_mm, c.threshold_kev, c.uphold_kev)
    assert got == pytest.approx(SP5_TABLE[macro])
    assert all(src.startswith(macro + ":") for src in c.sources.values())


def test_run_chain_exposes_pre_window_and_singles() -> None:
    m = interpret("SPECT/mac/template_1MGP10.mac:44-62", DIGITIZER_MACROS[0])
    c = chain_from_spec(m.digitizer)
    rng = np.random.default_rng(3)
    n = 50_000
    h = pulses([(0, i, 0, 0, 0, 122.0, 0, 0, 0, 0) for i in range(n)])
    out = run_chain(h, c, rng)
    assert set(out) == {"hits", *c.stages, "Singles"}
    pre = out["spblurring"]["energy_kev"]
    fin = out["Singles"]["energy_kev"]
    assert len(pre) == n
    assert fin.min() >= 110 and fin.max() <= 134
    assert len(fin) == np.count_nonzero((pre >= 110) & (pre <= 134))
    res = energy_resolution(pre, (90, 150))
    assert res["fwhm_percent"] == pytest.approx(14.0, abs=0.2)
    assert res["peak_kev"] == pytest.approx(122.0, abs=0.2)
