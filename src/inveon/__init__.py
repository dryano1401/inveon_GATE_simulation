"""Inveon OpenGATE port.

Python port of the Siemens Inveon PET/SPECT/CT GATE v6 macro model
(``siemens_inveon_gate_model_v1.1``) to OpenGATE 10.

Status: early development. Nothing in this package has been validated against
the legacy GATE model or against measured data. See ``project/`` for the
scientific specification, decision log and validation plan.

Sub-packages
------------
core
    Shared conventions: units, configuration, legacy placement/repeater maths,
    materials, physics, geometry helpers, simulation base class and manifest.
pet, spect, ct
    Modality models (to be implemented at milestones M2-M7).
phantoms
    Phantom helpers and GATE ASCII voxel image I/O.
analysis
    Post-processing (to be implemented).
"""

from __future__ import annotations

from importlib import metadata as _metadata

try:
    __version__: str = _metadata.version("inveon-opengate")
except _metadata.PackageNotFoundError:  # running from a source tree, not installed
    __version__ = "0.1.0.dev0+unknown"

__all__ = ["__version__"]
