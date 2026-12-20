"""Inveon PET model (specification section 2, tasks I-10/I-11/I-90).

Modules:

* :mod:`inveon.pet.constants` - legacy numbers with ``file:line`` citations;
* :mod:`inveon.pet.config` - schema of the ``pet:`` configuration section;
* :mod:`inveon.pet.geometry` - PET-1 detector tree (as written);
* :mod:`inveon.pet.ids` - PET-2 identifiers and crystal centres;
* :mod:`inveon.pet.digitizer` - PET-3 singles chain (offline port of GATE v7.0);
* :mod:`inveon.pet.coincidence` - PET-4 sorters (offline port of GATE v7.0);
* :mod:`inveon.pet.sources` - PET-5 sources;
* :mod:`inveon.pet.processing` - hits -> ROOT trees (PET-7);
* :mod:`inveon.pet.simulation` - :class:`PETSimulation` (``SIMULATION_CLASS``).

``PETSimulation`` is imported lazily so that ``import inveon.pet`` does not
import opengate.
"""

from __future__ import annotations

from typing import Any

__all__ = ["PETSimulation"]


def __getattr__(name: str) -> Any:
    if name == "PETSimulation":
        from .simulation import PETSimulation

        return PETSimulation
    raise AttributeError(name)
