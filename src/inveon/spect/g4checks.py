"""Geant4 read-back hooks used by the SPECT geometry tests.

Module-level so opengate can pickle them for ``start_new_process=True``.
:func:`spect_state_hook` stores, in ``user_hook_log["inveon_spect_state"]``,
the core state of :func:`inveon.core.g4inspect.record_state_hook` plus, for
every logical volume, the names of its daughter physical volumes in Geant4
daughter-index order (the order the navigator iterates, reversed) and the
solid type.
"""

from __future__ import annotations

from typing import Any

from inveon.core.compat import hook_log_get, hook_log_set
from inveon.core.g4inspect import STATE_KEY, record_state_hook

__all__ = ["SPECT_STATE_KEY", "spect_state_hook"]

SPECT_STATE_KEY = "inveon_spect_state"


def spect_state_hook(simulation_engine: Any, arg: Any = None) -> None:
    record_state_hook(simulation_engine, arg)
    state = dict(hook_log_get(simulation_engine, STATE_KEY))
    daughters: dict[str, list[str]] = {}
    solids: dict[str, str] = {}
    for vol in simulation_engine.simulation.volume_manager.volumes.values():
        lv = getattr(vol, "g4_logical_volume", None)
        if lv is None:
            continue
        name = str(lv.GetName())
        daughters[name] = [
            str(lv.GetDaughter(i).GetName()) for i in range(lv.GetNoDaughters())
        ]
        solid = lv.GetSolid()
        solids[name] = str(solid.GetEntityType()) if solid is not None else "?"
    state["daughters"] = daughters
    state["solids"] = solids
    hook_log_set(simulation_engine, SPECT_STATE_KEY, state)
