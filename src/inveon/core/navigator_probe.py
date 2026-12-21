"""Locate points with the real Geant4 navigator (geometry tests, report B6).

:func:`locate_points` initialises a simulation once (``init_only``) and asks
``G4Navigator::LocateGlobalPointAndSetup`` for the physical volume at each
point. It returns, per point, the physical-volume name, its copy number and
the material name. Used to check the locate emulation of
:mod:`inveon.core.solid_model` and the clean geometries (D-022) against
Geant4 itself, including the boolean solids built by
:func:`inveon.core.clean_geometry.build_tree`.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import ArrayLike

from . import units
from .compat import hook_log_get, hook_log_set

__all__ = ["locate_points"]


def _locate_hook(simulation_engine: Any, arg: dict[str, Any]) -> None:
    """opengate ``user_hook_after_init``; module level so that it pickles."""
    import opengate_core as g4

    world = simulation_engine.simulation.world.name
    vm = simulation_engine.simulation.volume_manager
    world_pv = vm.volumes[world].g4_physical_volume
    nav = g4.G4Navigator()
    nav.SetWorldVolume(world_pv)
    names: list[str] = []
    copies: list[int] = []
    mats: list[str] = []
    mm = float(units.mm)
    zero = g4.G4ThreeVector(0.0, 0.0, 0.0)
    for x, y, z in arg["points"]:
        pv = nav.LocateGlobalPointAndSetup(
            g4.G4ThreeVector(x * mm, y * mm, z * mm), zero, False, True
        )
        if pv is None:
            names.append("")
            copies.append(-1)
            mats.append("")
            continue
        names.append(str(pv.GetName()))
        copies.append(int(pv.GetCopyNo()))
        mats.append(str(pv.GetLogicalVolume().GetMaterial().GetName()))
    hook_log_set(
        simulation_engine,
        "inveon_locate_points",
        {"names": names, "copies": copies, "materials": mats},
    )


def locate_points(
    sim: Any, points: ArrayLike, *, start_new_process: bool = True
) -> dict[str, Any]:
    """Physical volume, copy number and material at each point (mm).

    ``sim`` must be fully defined (geometry; physics as for a run). Returns
    ``{"names": ndarray[str], "copies": ndarray[int], "materials": ndarray[str]}``;
    names are opengate physical-volume names (``head_rep_3`` for copy 3 of a
    repeated volume).
    """
    p = np.asarray(points, dtype=float).reshape(-1, 3)
    saved = (
        sim.init_only,
        sim.check_volumes_overlap,
        sim.user_hook_after_init,
        sim.user_hook_after_init_arg,
    )
    sim.init_only = True
    sim.check_volumes_overlap = False
    sim.user_hook_after_init = _locate_hook
    sim.user_hook_after_init_arg = {"points": [tuple(map(float, q)) for q in p]}
    try:
        sim.run(start_new_process=start_new_process)
    finally:
        (
            sim.init_only,
            sim.check_volumes_overlap,
            sim.user_hook_after_init,
            sim.user_hook_after_init_arg,
        ) = saved
    d = hook_log_get(sim, "inveon_locate_points")
    return {
        "names": np.array(d["names"]),
        "copies": np.array(d["copies"], dtype=int),
        "materials": np.array(d["materials"]),
    }
