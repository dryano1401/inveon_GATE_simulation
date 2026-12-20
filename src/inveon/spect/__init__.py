"""Inveon SPECT model (specification section 3, milestones M4-M5).

The model is the legacy macro set replayed as written: the commands of every
shipped SPECT macro are transcribed with their line numbers in
:mod:`inveon.spect.constants`, interpreted by :mod:`inveon.spect.legacy` and
turned into opengate volumes (:mod:`~inveon.spect.geometry`), sources
(:mod:`~inveon.spect.sources`) and an offline digitizer
(:mod:`~inveon.spect.digitizer`) with ID-binned and position-binned
projections (:mod:`~inveon.spect.projections`). See ``docs/spect.md``.

Public API::

    from inveon.spect import SPECTSimulation, interpret, SIMULATION_CLASS
"""

from __future__ import annotations

from . import config as _config  # noqa: F401  (registers the spect schema)
from .legacy import MacroModel, interpret

__all__ = ["SIMULATION_CLASS", "MacroModel", "SPECTSimulation", "interpret"]


def __getattr__(name: str):  # lazy: avoid importing opengate-heavy modules eagerly
    if name in ("SPECTSimulation", "SIMULATION_CLASS"):
        from . import simulation

        return getattr(simulation, name)
    raise AttributeError(name)
