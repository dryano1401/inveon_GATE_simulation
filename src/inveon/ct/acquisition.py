"""CT acquisition (specification CT-6, decision D-013).

Legacy (``CT/mac/acquisition.mac:4-6``): ``setTimeSlice 1 s``,
``setTimeStart 0 s``, ``setTimeStop 1 s`` -> one static 1 s run. The
"360 projections" block (:11-13) is commented out and would only lengthen
the run list: no rotation of source, detector or object exists in any
shipped CT macro (``inveonCT.mac:71-73`` are commented and refer to a volume
``Body`` that is not built). **No tomographic acquisition is modelled** and
the port provides no rotation feature.

Expected primaries per run = activity x duration (no decay: the legacy
source has no half-life); the realised number is Poisson distributed
(GATE/opengate draw exponential inter-arrival times).
"""

from __future__ import annotations

from inveon.core.configuration import SimulationConfig

from .config import CTConfig

__all__ = ["expected_primaries", "validate_acquisition"]


def validate_acquisition(config: SimulationConfig) -> None:
    """Require exactly one time interval (CT-6); raise ``ValueError`` otherwise."""
    if len(config.timing.intervals_s) != 1:
        raise ValueError(
            "CT acquisition is a single static run (CT-6): exactly one timing "
            f"interval is allowed, got {len(config.timing.intervals_s)}"
        )


def expected_primaries(config: SimulationConfig) -> list[float]:
    """Expected photons per run (activity_Bq x duration_s)."""
    ct: CTConfig = config.modality_config
    return [ct.source.activity_Bq * (b - a) for a, b in config.timing.intervals_s]
