"""Shared core of the Inveon port (milestone M1).

Importing :mod:`inveon.core` does not import Geant4; opengate is imported only
when a simulation is instantiated or a volume is built.

Modules
-------
units
    Explicit unit constants consistent with ``opengate.g4_units``.
transforms
    Legacy GATE placement, cubicArray, ring and orbit maths (pure numpy).
materials
    Packaged ``InveonMaterials.db``, parser, registration in a simulation.
physics
    SH-5 physics lists, atomic de-excitation switch, production cuts.
configuration
    YAML schema, loader, validation, provenance, modality-schema registry.
geometry
    Legacy-style volume builders (box, tube, cone, sphere, trpd), repeated
    placements and a structured overlap check.
simulation
    :class:`BaseSimulation` (world, materials, physics, RNG, timing,
    manifest) and the modality dispatch used by the CLI.
manifest
    OUT-2 run manifest helpers.
"""

from __future__ import annotations

from .configuration import (
    ConfigError,
    SimulationConfig,
    config_from_dict,
    load_config,
    register_modality_schema,
    verify_provenance,
)
from .materials import read_material_db, register_materials
from .physics import configure_physics
from .simulation import BaseSimulation, RunResult
from .transforms import (
    Transform,
    cubic_array_positions,
    legacy_rotation,
    orbit_transform,
    ring_transforms,
)

__all__ = [
    "BaseSimulation",
    "ConfigError",
    "RunResult",
    "SimulationConfig",
    "Transform",
    "config_from_dict",
    "configure_physics",
    "cubic_array_positions",
    "legacy_rotation",
    "load_config",
    "orbit_transform",
    "read_material_db",
    "register_materials",
    "register_modality_schema",
    "ring_transforms",
    "verify_provenance",
]
