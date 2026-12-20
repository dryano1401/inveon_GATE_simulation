"""Geant4 runs proving that the opengate compatibility layer gives the same
result on every tested release: total activity in multi-threaded runs and the
per-run event counter (inveon.core.run_events)."""

from __future__ import annotations

import math
import os
import sys

import pytest

from inveon.core import units
from inveon.core.configuration import config_from_dict
from inveon.core.run_events import RUN_EVENTS_FILE, add_run_event_counter
from inveon.core.simulation import BaseSimulation

pytestmark = pytest.mark.geant4

ACTIVITY_BQ = 1000.0
INTERVALS = [[0.0, 1.0], [1.0, 3.0]]


class _Geantino(BaseSimulation):
    modality = "pet"

    def build_geometry(self) -> None:
        pass

    def build_sources(self) -> None:
        src = self.sim.add_source("GenericSource", "g")
        src.particle = "geantino"
        src.energy.mono = 100 * units.keV
        src.position.type = "point"
        src.direction.type = "iso"
        src.activity = ACTIVITY_BQ * units.Bq

    def build_digitizer(self) -> None:
        self.sim.add_actor("SimulationStatisticsActor", "stats")
        add_run_event_counter(self.sim)


def _cfg(tmp_path, threads: int):
    return config_from_dict(
        {
            "name": "compat",
            "modality": "pet",
            "seed": 24680,
            "output_dir": str(tmp_path / "out"),
            "number_of_threads": threads,
            "world": {"size_mm": [100.0, 100.0, 100.0], "material": "G4_Galactic"},
            "timing": {"intervals_s": INTERVALS},
        }
    )


def _events(sim: _Geantino) -> int:
    stats = sim.sim.get_actor("stats")
    counts = stats.counts
    return int(counts["events"] if isinstance(counts, dict) else counts.events)


def test_single_thread_events_per_run(tmp_path) -> None:
    s = _Geantino(_cfg(tmp_path, 1), verbose_level="WARNING")
    res = s.run(start_new_process=True)
    import json

    per_run = json.loads((res.output_dir / RUN_EVENTS_FILE).read_text(encoding="utf-8"))
    assert len(per_run) == 2 and all(isinstance(n, int) for n in per_run)
    for n, (a, b) in zip(per_run, INTERVALS, strict=True):
        e = ACTIVITY_BQ * (b - a)
        assert abs(n - e) <= 4 * math.sqrt(e)
    assert sum(per_run) == _events(s)


@pytest.mark.skipif(
    os.name == "nt" or sys.platform == "win32",
    reason="opengate runs are single-threaded on Windows",
)
def test_multi_thread_total_activity(tmp_path) -> None:
    """Two threads simulate the configured total activity (opengate 10.0.x
    alone would give every thread the full activity, i.e. twice as many)."""
    s = _Geantino(_cfg(tmp_path, 2), verbose_level="WARNING")
    s.run(start_new_process=True)
    e = ACTIVITY_BQ * sum(b - a for a, b in INTERVALS)
    n = _events(s)
    assert abs(n - e) <= 4 * math.sqrt(e), (n, e)
