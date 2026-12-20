"""Frame conventions between the PET, SPECT and CT models (specification §6).

The legacy package has no inter-modality registration and none is
introduced (MM-3); :mod:`inveon.multimodality.frames` provides the documented
native frames and the pure-maths CT object <-> world transform (MM-1).
"""

from __future__ import annotations

from .frames import (
    FRAME_DESCRIPTIONS,
    CTProjectionGeometry,
    ct_object_to_ct_world,
    ct_world_to_ct_object,
    ct_world_to_pet_world,
    transform_between,
)

__all__ = [
    "FRAME_DESCRIPTIONS",
    "CTProjectionGeometry",
    "ct_object_to_ct_world",
    "ct_world_to_ct_object",
    "ct_world_to_pet_world",
    "transform_between",
]
