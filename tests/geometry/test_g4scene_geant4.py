"""inveon.core.g4scene on a real Geant4 geometry (SPECT smoke, 1MGP10 ROR 30).

Initialisation only, in a subprocess. Skipped when Geant4 cannot be
initialised here. Checks the volume-list extraction used by
``tools/render_geometry.py`` against independent sources: the
``g4inspect`` placements, the SP-1 ROR rule and a navigator section.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from inveon.core.compat import hook_log_get
from inveon.core.configuration import load_config
from inveon.core.g4scene import SCENE_KEY, Scene, record_scene_hook, section_spec
from inveon.spect.geometry import head_translation_from_ror

pytestmark = pytest.mark.geant4

CONFIG = Path(__file__).resolve().parents[2] / "configs" / "spect" / "smoke.yaml"


@pytest.fixture(scope="module")
def scene(tmp_path_factory) -> Scene:
    from inveon.spect.simulation import SPECTSimulation

    cfg = load_config(CONFIG)
    s = SPECTSimulation(
        cfg,
        output_dir=tmp_path_factory.mktemp("scene"),
        seed=1,
        verbose_level="WARNING",
    )
    s.build()
    s.sim.init_only = True
    s.sim.user_hook_after_init = record_scene_hook
    s.sim.user_hook_after_init_arg = {
        "sections": [
            section_spec(
                "ph", (30.0, 0, 0), (0, 1, 0), (0, 0, 1), (-2, 2), (-2, 2), 0.1
            )
        ]
    }
    try:
        s.sim.run(start_new_process=True)
    except Exception as e:  # pragma: no cover - environment dependent
        pytest.skip(f"Geant4 could not be initialised: {e}")
    return Scene(hook_log_get(s.sim, SCENE_KEY))


def test_volume_list(scene: Scene) -> None:
    counts = scene.count_by_lv()
    assert counts["world"] == 1
    assert counts["SPECThead"] == 2
    assert counts["module"] == 18
    assert counts["pixel"] == 2 * 9 * 576
    assert scene.material(scene.indices_of("pixel")[0]) == "NaI"
    assert scene.material(scene.indices_of("collimator")[0]) == "Tungsten"
    # Geant4 holds the solids: the pixel box and the trpd subtraction
    assert scene.state["solids"]["pixel"]["type"] == "G4Box"
    assert scene.state["solids"]["collimator"]["type"] == "G4SubtractionSolid"
    heads = scene.nodes["transform"][scene.indices_of("SPECThead")][:, :3, 3]
    t = head_translation_from_ror(30.0)
    np.testing.assert_allclose(sorted(heads[:, 0]), [-t, t], atol=1e-9)
    assert not scene.nodes["truncated"].any()


def test_navigator_section_sees_the_keel(scene: Scene) -> None:
    (sec,) = scene.state["sections"]
    keys = sec["keys"]
    lab = sec["labels"]
    centre = keys[lab[20, 20]]
    corner = keys[lab[0, 0]]
    assert centre[0] == "collimatorkeel" and centre[1] == "Air"
    assert corner[1] == "Tungsten"
