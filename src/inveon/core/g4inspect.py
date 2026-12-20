"""Read back what Geant4 actually built, for tests and diagnostics.

:func:`record_state_hook` is an opengate ``user_hook_after_init`` that stores
in ``simulation_engine.user_hook_log`` under ``"inveon_g4_state"`` (through
:func:`inveon.core.compat.hook_log_set`, which handles the list-type log of
opengate 10.0.x):

* ``em_parameters``: ``G4EmParameters`` ``Fluo``, ``Auger``, ``Pixe`` after
  initialisation (i.e. after the physics constructors ran),
* ``regions``: production cuts (mm) of every ``G4Region`` for gamma, e-, e+,
* ``placements``: for every opengate volume, each ``G4PVPlacement`` with copy
  number, mother logical volume, translation (mm) and the *object* rotation
  (the active rotation of the daughter in the mother frame, SH-2),
* ``materials``: name and density (g/cm3) of the material of each logical
  volume.

These data let tests compare analytic tables (transforms, ID maps, materials)
with the Geant4 geometry without parsing text output. The hook is a
module-level function so it can be pickled when opengate runs the engine in a
subprocess (``start_new_process=True``). Usage::

    sim.user_hook_after_init = record_state_hook
    sim.run(start_new_process=True)
    state = hook_log_get(sim, "inveon_g4_state")  # inveon.core.compat
"""

from __future__ import annotations

from typing import Any

from .compat import hook_log_set

__all__ = ["STATE_KEY", "record_state_hook"]

STATE_KEY = "inveon_g4_state"


def _rotation_as_list(rot: Any) -> list[list[float]]:
    return [
        [rot.xx(), rot.xy(), rot.xz()],
        [rot.yx(), rot.yy(), rot.yz()],
        [rot.zx(), rot.zy(), rot.zz()],
    ]


def record_state_hook(simulation_engine: Any, arg: Any = None) -> None:
    """opengate ``user_hook_after_init`` recording the built Geant4 state."""
    import opengate_core as g4
    from opengate import g4_units

    p = g4.G4EmParameters.Instance()
    state: dict[str, Any] = {
        "em_parameters": {
            "fluo": bool(p.Fluo()),
            "auger": bool(p.Auger()),
            "pixe": bool(p.Pixe()),
        },
        "regions": {},
        "placements": {},
        "materials": {},
    }
    store = g4.G4RegionStore.GetInstance()
    for i in range(store.size()):
        region = store.Get(i)
        cuts = region.GetProductionCuts()
        if cuts is None:
            continue
        state["regions"][str(region.GetName())] = {
            name: float(cuts.GetProductionCut(name)) / g4_units.mm
            for name in ("gamma", "e-", "e+")
        }
    g_cm3 = g4_units.g / g4_units.cm3
    for vol in simulation_engine.simulation.volume_manager.volumes.values():
        lv = getattr(vol, "g4_logical_volume", None)
        if lv is not None and lv.GetMaterial() is not None:
            mat = lv.GetMaterial()
            state["materials"][vol.name] = {
                "material": str(mat.GetName()),
                "density_g_cm3": float(mat.GetDensity()) / g_cm3,
            }
        rows = []
        for pv in getattr(vol, "g4_physical_volumes", []) or []:
            if not hasattr(pv, "GetObjectRotationValue"):
                continue
            t = pv.GetObjectTranslation()
            mother = pv.GetMotherLogical()
            rows.append(
                {
                    "name": str(pv.GetName()),
                    "copy": int(pv.GetCopyNo()),
                    "mother": str(mother.GetName()) if mother is not None else None,
                    "translation_mm": [
                        t.x / g4_units.mm,
                        t.y / g4_units.mm,
                        t.z / g4_units.mm,
                    ],
                    "rotation": _rotation_as_list(pv.GetObjectRotationValue()),
                }
            )
        if rows:
            state["placements"][vol.name] = rows
    hook_log_set(simulation_engine, STATE_KEY, state)
