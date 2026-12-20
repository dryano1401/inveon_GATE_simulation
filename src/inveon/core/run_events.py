"""Number of Geant4 events per run, identical on every tested opengate release.

opengate 10.1.x writes per-run statistics files (``stats-run<i>.txt``) next
to the merged statistics of a ``SimulationStatisticsActor``; opengate 10.0.x
writes only the merged file. The per-run counts are needed, e.g., to check
that the primaries emitted in each run follow the source decay (V-PET-DECAY).

:func:`add_run_event_counter` adds a small run-level actor that, at the end
of every run (master thread), asks Geant4 for ``G4Run::GetNumberOfEvent()``
and rewrites :data:`RUN_EVENTS_FILE` (JSON list, one entry per run) in the
simulation output directory. It has no step, track or event callbacks, so it
costs nothing per event. The file is written from the process that runs
Geant4, so it also works with ``start_new_process=True``.

Limitation: in multi-threaded runs the master ``G4MTRunManager`` is not
exposed with its current run by opengate-core, the entries are then
``null`` (single-threaded runs only; Windows runs are single-threaded).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

__all__ = [
    "RUN_EVENTS_FILE",
    "RunEventCounter",  # noqa: F822 -- created lazily by module __getattr__
    "add_run_event_counter",
    "read_run_events",
]

#: File written in the simulation output directory.
RUN_EVENTS_FILE = "events_per_run.json"

_CLASS: type | None = None


def _make_class() -> type:
    import opengate_core as g4
    from opengate.actors.base import ActorBase
    from opengate.base import process_cls

    class RunEventCounterImpl(ActorBase, g4.GateVActor):
        """Run-level actor writing the number of events of each run."""

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            ActorBase.__init__(self, *args, **kwargs)
            self.__initcpp__()

        def __initcpp__(self) -> None:
            g4.GateVActor.__init__(self, {"name": self.name})
            self.AddActions(
                {"BeginOfRunActionMasterThread", "EndOfRunActionMasterThread"}
            )

        def _path(self) -> Path:
            return Path(self.simulation.output_dir) / RUN_EVENTS_FILE

        def BeginOfRunActionMasterThread(self, run_id: int) -> None:
            if int(run_id) == 0:
                self._events: list[int | None] = []

        def EndOfRunActionMasterThread(self, run_id: int) -> int:
            rm = g4.G4RunManager.GetRunManager()
            try:
                n: int | None = int(rm.GetCurrentRun().GetNumberOfEvent())
            except AttributeError:  # G4MTRunManager: current run not exposed
                n = None
            events = getattr(self, "_events", [])
            events.append(n)
            self._events = events
            path = self._path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(events) + "\n", encoding="utf-8")
            return 0

    RunEventCounterImpl.__name__ = "RunEventCounter"
    RunEventCounterImpl.__qualname__ = "RunEventCounter"
    RunEventCounterImpl.__module__ = __name__
    process_cls(RunEventCounterImpl)
    return RunEventCounterImpl


def _counter_class() -> type:
    global _CLASS
    if _CLASS is None:
        _CLASS = _make_class()
    return _CLASS


def __getattr__(name: str) -> Any:  # lazy class attribute (avoids importing opengate)
    if name == "RunEventCounter":
        return _counter_class()
    raise AttributeError(name)


def add_run_event_counter(sim: Any, name: str = "RunEvents") -> Any:
    """Add the per-run event counter to an ``opengate.Simulation``."""
    actor = _counter_class()(name=name)
    sim.add_actor(actor, name)
    return actor


def read_run_events(output_dir: str | Path) -> list[int | None] | None:
    """Events per run written by the counter; ``None`` if the file is missing."""
    p = Path(output_dir) / RUN_EVENTS_FILE
    if not p.is_file():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    return [None if x is None else int(x) for x in data]
