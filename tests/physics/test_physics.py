"""SH-5 physics settings (D-003, D-004) applied to an opengate.Simulation (T-PHY-CUT)."""

from __future__ import annotations

import pytest

from inveon.core import units
from inveon.core.compat import find_region
from inveon.core.physics import configure_physics, physics_settings


@pytest.mark.parametrize(
    ("modality", "plist"),
    [
        ("pet", "G4EmStandardPhysics_option4"),
        ("spect", "G4EmPenelopePhysics"),
        ("ct", "G4EmPenelopePhysics"),
    ],
)
def test_default_lists(modality: str, plist: str) -> None:
    s = physics_settings(modality)
    assert s.physics_list == plist and s.physics_list_is_default
    assert (s.fluo, s.auger, s.pixe) == (False, False, False)
    assert s.production_cut_mm == 1.0


def test_deexcitation_on() -> None:
    s = physics_settings("spect", atomic_deexcitation="on")
    assert (s.fluo, s.auger, s.pixe) == (True, True, True)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"modality": "mri"},
        {"modality": "pet", "atomic_deexcitation": "off"},
        {"modality": "pet", "production_cut_mm": 0},
        {"modality": "pet", "region_cuts": {"SPECThead": {"neutron": 1.0}}},
        {"modality": "pet", "region_cuts": {"SPECThead": {"gamma": -1.0}}},
    ],
)
def test_invalid(kwargs) -> None:
    with pytest.raises(ValueError):
        physics_settings(**kwargs)


def test_configure_physics_sets_opengate_attributes() -> None:
    import opengate

    sim = opengate.Simulation()
    s = configure_physics(
        sim,
        "spect",
        region_cuts={
            "SPECThead": {"gamma": 1.0, "electron": 10.0}
        },  # inveonSPECT.mac:202-203
    )
    pm = sim.physics_manager
    assert pm.physics_list_name == "G4EmPenelopePhysics"
    assert (pm.em_parameters.fluo, pm.em_parameters.auger, pm.em_parameters.pixe) == (
        False,
        False,
        False,
    )
    for p in ("gamma", "electron", "positron"):
        assert pm.global_production_cuts[p] == pytest.approx(1.0 * units.mm)
    region = find_region(pm, "SPECThead")
    assert region is not None
    assert region.production_cuts["gamma"] == pytest.approx(1.0 * units.mm)
    assert region.production_cuts["electron"] == pytest.approx(10.0 * units.mm)
    d = s.to_dict()
    assert d["region_cuts_mm"] == {"SPECThead": {"gamma": 1.0, "electron": 10.0}}


def test_non_default_list_is_flagged(caplog) -> None:
    import opengate

    sim = opengate.Simulation()
    with caplog.at_level("WARNING"):
        s = configure_physics(sim, "pet", physics_list="G4EmLivermorePhysics")
    assert not s.physics_list_is_default
    assert "deviation" in caplog.text
