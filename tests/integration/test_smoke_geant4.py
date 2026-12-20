"""V-SMOKE (core): a real opengate run through BaseSimulation, and read-back of
what Geant4 built (materials, rotations, repeated placements, EM switches,
production cuts). Every run uses start_new_process=True because Geant4 can
be initialised only once per process.
"""

from __future__ import annotations

import json
from importlib import metadata

import numpy as np
import pytest

from inveon.core import units
from inveon.core.compat import hook_log_get, set_number_of_primaries
from inveon.core.configuration import config_from_dict
from inveon.core.g4inspect import STATE_KEY, record_state_hook
from inveon.core.geometry import add_box, set_placements
from inveon.core.simulation import BaseSimulation
from inveon.core.transforms import cubic_array_transforms, legacy_rotation

pytestmark = pytest.mark.geant4

N_PRIMARIES = 100


class SmokeSimulation(BaseSimulation):
    """World + Water box + rotated/repeated boxes + 100 gamma primaries."""

    modality = "pet"

    def build_geometry(self) -> None:
        add_box(self.sim, "waterbox", (100, 100, 100), material="Water")
        add_box(
            self.sim,
            "rotated",
            (10, 20, 30),
            mother="waterbox",
            translation_mm=(-30, 0, 0),
            rotation=((0, 1, 0), 90),
            material="Lead",
        )
        rep = add_box(
            self.sim, "repeated", (1, 1.5, 1.5), mother="waterbox", material="LSO"
        )
        set_placements(rep, cubic_array_transforms((1, 3, 2), (0, 1.6, 1.6), base=None))
        self.sim.user_hook_after_init = record_state_hook

    def build_sources(self) -> None:
        src = self.sim.add_source("GenericSource", "gamma")
        src.particle = "gamma"
        src.energy.mono = 140 * units.keV
        src.position.type = "point"
        src.direction.type = "iso"
        set_number_of_primaries(src, N_PRIMARIES)

    def build_digitizer(self) -> None:
        self.stats = self.sim.add_actor("SimulationStatisticsActor", "stats")

    def expected_primaries(self) -> list[float]:
        return [float(N_PRIMARIES)]


def _cfg(tmp_path, modality="pet", deex="legacy_off", region_cuts=None):
    return config_from_dict(
        {
            "name": "smoke",
            "modality": modality,
            "seed": 987654,
            "output_dir": str(tmp_path / "out"),
            "world": {"size_mm": [500, 500, 500]},
            "physics": {
                "atomic_deexcitation": deex,
                "region_cuts_mm": region_cuts or {},
            },
            "timing": {"intervals_s": [[0, 1]]},
        }
    )


def test_smoke_run_writes_manifest(tmp_path) -> None:
    s = SmokeSimulation(_cfg(tmp_path), verbose_level="WARNING")
    res = s.run(start_new_process=True)
    m = json.loads(res.manifest_path.read_text(encoding="utf-8"))
    assert m["status"] == "completed"
    assert m["seed"]["used"] == 987654 == m["seed"]["opengate_current_random_seed"]
    if metadata.version("opengate").startswith("10.0."):
        # opengate 10.0.x: GateSourceManager.GetExpectedNumberOfEvents() returns
        # 0 for every source (checked with n- and activity-based sources); the
        # manifest records opengate's value as reported. 10.1.x computes it.
        assert m["opengate_expected_number_of_events"] == 0
    else:
        assert m["opengate_expected_number_of_events"] == N_PRIMARIES
    assert m["expected_primaries_total"] == N_PRIMARIES
    assert m["wall_time_s"] > 0
    assert s.stats.counts.events == N_PRIMARIES
    assert s.stats.counts.runs == 1

    state = hook_log_get(s.sim, STATE_KEY)
    # materials built by Geant4 from InveonMaterials.db
    assert state["materials"]["world"]["material"] == "worldDefaultAir"
    assert state["materials"]["world"]["density_g_cm3"] == pytest.approx(
        1.290e-3, rel=1e-9
    )
    assert state["materials"]["waterbox"]["density_g_cm3"] == pytest.approx(
        1.00, rel=1e-9
    )
    assert state["materials"]["rotated"]["density_g_cm3"] == pytest.approx(
        11.4, rel=1e-9
    )
    assert state["materials"]["repeated"]["density_g_cm3"] == pytest.approx(
        7.4, rel=1e-9
    )
    # SH-2: Geant4 object rotation of the daughter = active +90 deg about Y
    (rot,) = state["placements"]["rotated"]
    np.testing.assert_allclose(rot["rotation"], legacy_rotation("y", 90), atol=1e-12)
    np.testing.assert_allclose(rot["translation_mm"], [-30, 0, 0], atol=1e-9)
    assert rot["mother"] == "waterbox"
    # SH-3 cubicArray copies: copy number = legacy index, positions as computed
    rows = state["placements"]["repeated"]
    assert [r["copy"] for r in rows] == list(range(6))
    expected = [t.translation for t in cubic_array_transforms((1, 3, 2), (0, 1.6, 1.6))]
    np.testing.assert_allclose([r["translation_mm"] for r in rows], expected, atol=1e-9)
    # D-004 legacy_off is in force after the physics constructors ran
    assert state["em_parameters"] == {"fluo": False, "auger": False, "pixe": False}
    world_cuts = state["regions"]["DefaultRegionForTheWorld"]
    assert world_cuts == pytest.approx({"gamma": 1.0, "e-": 1.0, "e+": 1.0})


def test_penelope_deexcitation_on_and_region_cuts(tmp_path) -> None:
    cfg = _cfg(
        tmp_path,
        modality="spect",
        deex="on",
        region_cuts={"waterbox": {"gamma": 1.0, "electron": 10.0}},
    )

    class _Spect(SmokeSimulation):
        modality = "spect"

    s = _Spect(cfg, verbose_level="WARNING")
    s.run(start_new_process=True)
    state = hook_log_get(s.sim, STATE_KEY)
    assert s.sim.physics_manager.physics_list_name == "G4EmPenelopePhysics"
    assert state["em_parameters"] == {"fluo": True, "auger": True, "pixe": True}
    assert state["regions"]["waterbox_region"] == pytest.approx(
        {"gamma": 1.0, "e-": 10.0, "e+": 1.0}
    )
