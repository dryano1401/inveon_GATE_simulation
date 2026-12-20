"""V-PET-DT (offline part): paralysable block dead time vs exp(-n tau).

Synthetic Poisson singles per block are fed through the complete offline
PET singles chain; the surviving fraction and the loss must both agree with
the paralysable model within 5 % (VALIDATION_PLAN.md, criterion fixed).
The same check with more statistics is
``validation/reports/pet_deadtime_check.py``.
"""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

from inveon.pet import constants as pc
from inveon.pet.digitizer import DeadTime, SinglesChain

_SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "validation"
    / "reports"
    / "pet_deadtime_check.py"
)
_spec = importlib.util.spec_from_file_location("pet_deadtime_check", _SCRIPT)
assert _spec is not None and _spec.loader is not None
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)


@pytest.mark.parametrize("n_tau", [0.05, 0.3, 1.0, 2.0])
def test_paralysable_dead_time_follows_exp_minus_n_tau(n_tau: float) -> None:
    tau_s = pc.DEADTIME_PS * 1e-12
    rng = np.random.default_rng([20261220, int(n_tau * 100)])
    hits = _mod.synthetic_hits(n_tau / tau_s, 40_000, rng)
    chain = SinglesChain(
        rng=np.random.default_rng(1), dead_time=DeadTime(paralysable=True)
    )
    chain(hits)
    assert chain.stats["window"] == len(hits["time"])  # 511 keV always in window
    frac = chain.stats["singles"] / chain.stats["window"]
    expected = math.exp(-n_tau)
    assert abs(frac / expected - 1) <= 0.05
    assert abs((1 - frac) / (1 - expected) - 1) <= 0.05
