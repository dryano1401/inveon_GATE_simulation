"""Inveon CT model (specification section 4, milestones M6-M7).

Modules
-------
config
    ``ct:`` configuration schema (registered with the core loader).
geometry
    CT-1 detector tree (D-007 ``extent`` switch) and CT-3 phantom tree.
spectrum, sources
    CT-2 80 kVp spectrum (GPS Arb/Lin semantics) and the X-ray cone source
    (D-008 ``axis_sign`` switch).
detector
    Position -> legacy pixel index binning (T-CT-BIN).
digitizer
    CT-5 adder / readout depth 2 / 10 keV thresholder, offline numpy.
projections
    Counts and summed-energy images, rebinning, ``toRaw`` adapter.
acquisition
    CT-6 single static run.
simulation
    :class:`CTSimulation` (``SIMULATION_CLASS`` for the CLI).

Importing this package does not import Geant4.
"""

from __future__ import annotations

from . import config as config  # registers the "ct" schema
from .detector import PixelGrid, pixel_grid_from_config
from .digitizer import digitize
from .simulation import SIMULATION_CLASS, CTSimulation

__all__ = [
    "SIMULATION_CLASS",
    "CTSimulation",
    "PixelGrid",
    "digitize",
    "pixel_grid_from_config",
]
