"""V-PET-DT: offline PET dead time vs the paralysable model (synthetic input).

Synthetic singles are fed through the complete offline PET singles chain
(:class:`inveon.pet.digitizer.SinglesChain`: adder, readout, blurring,
250-750 keV window, dead time). Each event is one 511 keV hit in one crystal;
events form a Poisson process per block with rate ``n`` (independent
exponential inter-arrival times, merged in time order, one event each). The
surviving fraction ``singles / window`` per block is compared with the
paralysable prediction ``exp(-n tau)``, ``tau = 7 us``
(``inveonDigitizer250750_simple.mac:20``, paralysable, block level).

Acceptance (VALIDATION_PLAN.md, V-PET-DT, fixed at 5 %): the plan does not
say whether the 5 % applies to the surviving fraction or to the loss, so
both relative deviations are computed and **both** must be within 5 % for a
pass. The binomial standard error of the measured fraction is reported too.

Usage::

    python validation/reports/pet_deadtime_check.py [--seed N] [--per-block N]
"""

from __future__ import annotations

import argparse
import json
import math

import numpy as np

from inveon.pet import constants as pc
from inveon.pet.digitizer import DeadTime, SinglesChain

#: n * tau values probed (n = singles rate per block before dead time).
N_TAU = (0.01, 0.05, 0.1, 0.3, 0.5, 1.0, 2.0)
BLOCKS = ((0, 0), (0, 3), (5, 1), (11, 2))  # (head, block) pairs used


def synthetic_hits(rate_per_block_hz: float, per_block: int, rng: np.random.Generator):
    """Merged Poisson streams, one 511 keV hit per event (times in ns)."""
    t, head, block = [], [], []
    for h, b in BLOCKS:
        dt = rng.exponential(1e9 / rate_per_block_hz, size=per_block)
        t.append(np.cumsum(dt))
        head.append(np.full(per_block, h))
        block.append(np.full(per_block, b))
    t = np.concatenate(t)
    head = np.concatenate(head)
    block = np.concatenate(block)
    order = np.argsort(t, kind="stable")
    t, head, block = t[order], head[order], block[order]
    n = len(t)
    return {
        "runID": np.zeros(n, dtype=np.int64),
        "eventID": np.arange(n, dtype=np.int64),
        "time": t,
        "energy": np.full(n, pc.ANNIHILATION_ENERGY_KEV * 1e-3),
        "globalPosX": np.zeros(n),
        "globalPosY": np.zeros(n),
        "globalPosZ": np.zeros(n),
        "head": head.astype(np.int64),
        "block": block.astype(np.int64),
        "crystal": np.zeros(n, dtype=np.int64),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=20261220)
    ap.add_argument("--per-block", type=int, default=200_000)
    a = ap.parse_args()
    tau_s = pc.DEADTIME_PS * 1e-12
    rows = []
    ok = True
    for i, x in enumerate(N_TAU):
        rate = x / tau_s
        rng = np.random.default_rng([a.seed, i])
        hits = synthetic_hits(rate, a.per_block, rng)
        chain = SinglesChain(
            rng=np.random.default_rng([a.seed, i, 1]),
            dead_time=DeadTime(paralysable=True),
        )
        out = chain(hits)
        win = chain.stats["window"]
        kept = chain.stats["singles"]
        frac = kept / win
        exp = math.exp(-x)
        err = math.sqrt(frac * (1 - frac) / win)
        dev = frac / exp - 1
        loss_dev = (1 - frac) / (1 - exp) - 1
        passed = abs(dev) <= 0.05 and abs(loss_dev) <= 0.05
        ok &= passed
        per_block = {
            f"{h}/{b}": int(np.count_nonzero((out["head"] == h) & (out["block"] == b)))
            for h, b in BLOCKS
        }
        rows.append(
            {
                "n_tau": x,
                "rate_per_block_cps": rate,
                "window": win,
                "survivors": kept,
                "fraction": frac,
                "fraction_stat_err": err,
                "expected_exp_minus_n_tau": exp,
                "relative_deviation": dev,
                "loss_relative_deviation": loss_dev,
                "pass_5_percent": passed,
                "survivors_per_block": per_block,
            }
        )
        print(
            f"n*tau={x:5.2f} rate/block={rate:10.1f} cps: surviving {frac:.5f} +/- {err:.5f}"
            f" vs exp(-n tau) {exp:.5f} (rel. dev {100 * dev:+.2f} %, loss {100 * loss_dev:+.2f} %) "
            f"{'PASS' if passed else 'FAIL'}"
        )
    print(json.dumps({"seed": a.seed, "tau_s": tau_s, "all_pass": ok}, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
