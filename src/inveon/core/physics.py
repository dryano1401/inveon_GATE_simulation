"""Physics configuration (specification SH-5, decisions D-003 and D-004).

Legacy GATE selected a model per process; OpenGATE 10 exposes Geant4
reference EM constructors only, so the legacy mixtures cannot be reproduced
exactly. Mapping (D-003, *semantic change*):

============  ===========================  =====================================
Modality      Physics list                 Rationale
============  ===========================  =====================================
pet           ``G4EmStandardPhysics_option4``  Standard Compton class, e+ transport
spect, ct     ``G4EmPenelopePhysics``      Penelope Compton and Rayleigh as legacy
============  ===========================  =====================================

Atomic de-excitation (D-004, provisional): ``"legacy_off"`` (default) sets
fluorescence, Auger and PIXE **off**; ``"on"`` sets all three **on**. Both
reference constructors switch fluorescence on in their own constructors;
opengate applies ``physics_manager.em_parameters`` after constructing the
list, so the value set here is the one in force (checked at run time by
``tests/physics/test_physics_geant4.py`` through ``G4EmParameters``).

Production cuts: one global range cut (default 1 mm) for gamma, e- and e+;
optional per-volume region cuts (e.g. ``SPECThead``: gamma 1 mm, e- 10 mm in
``inveonSPECT.mac:202-203``).

Attribute names used (verified in the installed opengate 10.1.2 source,
``opengate/managers.py`` ``PhysicsManager.user_info_defaults``):
``physics_list_name``, ``global_production_cuts`` (keys ``all``, ``gamma``,
``electron``, ``positron``, ``proton``), ``em_parameters`` (keys ``fluo``,
``auger``, ``auger_cascade``, ``pixe``, ``deexcitation_ignore_cut``) and the
method ``set_production_cut(volume_name, particle_name, value)``.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from . import units

__all__ = [
    "ATOMIC_DEEXCITATION_MODES",
    "DEFAULT_PHYSICS_LISTS",
    "PhysicsSettings",
    "configure_physics",
    "physics_settings",
]

log = logging.getLogger(__name__)

#: D-003 physics list per modality.
DEFAULT_PHYSICS_LISTS: dict[str, str] = {
    "pet": "G4EmStandardPhysics_option4",
    "spect": "G4EmPenelopePhysics",
    "ct": "G4EmPenelopePhysics",
}

#: D-004 switch values: (fluo, auger, pixe).
ATOMIC_DEEXCITATION_MODES: dict[str, tuple[bool, bool, bool]] = {
    "legacy_off": (False, False, False),
    "on": (True, True, True),
}

#: Particles receiving the global production cut (SH-5).
CUT_PARTICLES: tuple[str, ...] = ("gamma", "electron", "positron")
#: Particle names accepted in region cuts (opengate names).
REGION_CUT_PARTICLES: tuple[str, ...] = ("gamma", "electron", "positron", "proton")


@dataclass(frozen=True)
class PhysicsSettings:
    """Resolved physics settings, recorded in the run manifest."""

    modality: str
    physics_list: str
    physics_list_is_default: bool
    atomic_deexcitation: str
    fluo: bool
    auger: bool
    pixe: bool
    production_cut_mm: float
    region_cuts_mm: dict[str, dict[str, float]]

    def to_dict(self) -> dict[str, Any]:
        """Plain-dict form for JSON."""
        return {
            "modality": self.modality,
            "physics_list": self.physics_list,
            "physics_list_is_default": self.physics_list_is_default,
            "atomic_deexcitation": self.atomic_deexcitation,
            "em_parameters": {
                "fluo": self.fluo,
                "auger": self.auger,
                "pixe": self.pixe,
            },
            "production_cut_mm": {p: self.production_cut_mm for p in CUT_PARTICLES},
            "region_cuts_mm": {k: dict(v) for k, v in self.region_cuts_mm.items()},
        }


def physics_settings(
    modality: str,
    atomic_deexcitation: str = "legacy_off",
    production_cut_mm: float = 1.0,
    region_cuts: Mapping[str, Mapping[str, float]] | None = None,
    physics_list: str | None = None,
) -> PhysicsSettings:
    """Validate and resolve physics options without touching a simulation.

    Parameters
    ----------
    modality:
        ``"pet"``, ``"spect"`` or ``"ct"``.
    atomic_deexcitation:
        ``"legacy_off"`` (default, D-004) or ``"on"``.
    production_cut_mm:
        Global range cut in mm for gamma, e- and e+ (default 1.0, SH-5).
    region_cuts:
        ``{volume_name: {particle: cut_mm}}`` with particles among
        ``gamma, electron, positron, proton``.
    physics_list:
        Override of the D-003 list (for sensitivity studies V-PHY only);
        ``None`` uses the modality default. A non-default list is logged as a
        deviation.
    """
    modality = modality.lower()
    if modality not in DEFAULT_PHYSICS_LISTS:
        raise ValueError(
            f"unknown modality {modality!r}; expected one of "
            f"{sorted(DEFAULT_PHYSICS_LISTS)}"
        )
    if atomic_deexcitation not in ATOMIC_DEEXCITATION_MODES:
        raise ValueError(
            f"atomic_deexcitation must be one of {sorted(ATOMIC_DEEXCITATION_MODES)}, "
            f"got {atomic_deexcitation!r}"
        )
    cut = float(production_cut_mm)
    if not cut > 0:
        raise ValueError(f"production_cut_mm must be > 0, got {production_cut_mm!r}")
    resolved_regions: dict[str, dict[str, float]] = {}
    for vol, cuts in (region_cuts or {}).items():
        if not isinstance(cuts, Mapping):
            raise ValueError(f"region_cuts[{vol!r}] must be a mapping particle->mm")
        resolved_regions[str(vol)] = {}
        for particle, value in cuts.items():
            if particle not in REGION_CUT_PARTICLES:
                raise ValueError(
                    f"region_cuts[{vol!r}]: unknown particle {particle!r}; "
                    f"expected one of {REGION_CUT_PARTICLES}"
                )
            v = float(value)
            if not v > 0:
                raise ValueError(f"region_cuts[{vol!r}][{particle!r}] must be > 0")
            resolved_regions[str(vol)][particle] = v
    default_list = DEFAULT_PHYSICS_LISTS[modality]
    plist = default_list if physics_list is None else str(physics_list)
    fluo, auger, pixe = ATOMIC_DEEXCITATION_MODES[atomic_deexcitation]
    return PhysicsSettings(
        modality=modality,
        physics_list=plist,
        physics_list_is_default=plist == default_list,
        atomic_deexcitation=atomic_deexcitation,
        fluo=fluo,
        auger=auger,
        pixe=pixe,
        production_cut_mm=cut,
        region_cuts_mm=resolved_regions,
    )


def configure_physics(
    sim: Any,
    modality: str,
    atomic_deexcitation: str = "legacy_off",
    production_cut_mm: float = 1.0,
    region_cuts: Mapping[str, Mapping[str, float]] | None = None,
    physics_list: str | None = None,
) -> PhysicsSettings:
    """Apply SH-5 physics to an ``opengate.Simulation`` and return the settings.

    See :func:`physics_settings` for the parameters. Region cuts refer to
    volume names; the volumes need not exist yet (opengate resolves the
    region-volume association at initialisation).
    """
    settings = physics_settings(
        modality, atomic_deexcitation, production_cut_mm, region_cuts, physics_list
    )
    pm = sim.physics_manager
    pm.physics_list_name = settings.physics_list
    if not settings.physics_list_is_default:
        log.warning(
            "physics list %s differs from the D-003 default %s for %s "
            "(deviation; for sensitivity studies only)",
            settings.physics_list,
            DEFAULT_PHYSICS_LISTS[settings.modality],
            settings.modality,
        )
    pm.em_parameters.fluo = settings.fluo
    pm.em_parameters.auger = settings.auger
    pm.em_parameters.pixe = settings.pixe
    cut = settings.production_cut_mm * units.mm
    for particle in CUT_PARTICLES:
        pm.global_production_cuts[particle] = cut
    for volume, cuts in settings.region_cuts_mm.items():
        for particle, value in cuts.items():
            pm.set_production_cut(volume, particle, value * units.mm)
    log.info(
        "physics: %s, atomic de-excitation %s, cut %.3g mm, %d region(s)",
        settings.physics_list,
        settings.atomic_deexcitation,
        settings.production_cut_mm,
        len(settings.region_cuts_mm),
    )
    return settings
