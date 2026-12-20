"""BaseSimulation without a Geant4 run: common settings, seed policy, manifest (OUT-2)."""

from __future__ import annotations

import json
from importlib import metadata
from pathlib import Path

import pytest

from inveon.core import units
from inveon.core.compat import BUNDLED_GEANT4, TESTED_OPENGATE_VERSIONS
from inveon.core.configuration import config_from_dict
from inveon.core.manifest import file_sha256, input_file_records, write_manifest
from inveon.core.simulation import BaseSimulation, draw_seed, simulation_class_for


class _NoGeometry(BaseSimulation):
    modality = "pet"
    calls: list[str]

    def build_geometry(self) -> None:
        self.calls = ["geometry"]

    def build_sources(self) -> None:
        self.calls.append("sources")

    def build_digitizer(self) -> None:
        self.calls.append("digitizer")

    def expected_primaries(self) -> list[float]:
        return [100.0] * len(self.config.timing.intervals_s)


@pytest.fixture
def cfg(minimal_config_dict, tmp_path):
    minimal_config_dict["output_dir"] = str(tmp_path / "out")
    return config_from_dict(minimal_config_dict)


def test_common_settings_applied(cfg) -> None:
    s = _NoGeometry(cfg)
    sim = s.build()
    assert s.calls == ["geometry", "sources", "digitizer"]
    assert sim.random_engine == "MersenneTwister"
    assert sim.random_seed == 1234
    assert list(sim.world.size) == [500 * units.mm] * 3
    assert sim.world.material == "worldDefaultAir"
    assert len(sim.run_timing_intervals) == 10
    assert sim.run_timing_intervals[3] == [3 * units.s, 4 * units.s]
    assert sim.physics_manager.physics_list_name == "G4EmStandardPhysics_option4"
    assert Path(sim.output_dir) == Path(cfg.output_dir).resolve()
    s.build()  # idempotent
    assert s.calls == ["geometry", "sources", "digitizer"]


def test_auto_seed_is_drawn_and_recorded(cfg) -> None:
    s = _NoGeometry(cfg, seed="auto")
    assert s.requested_seed == "auto"
    assert isinstance(s.seed, int) and 1 <= s.seed < 2**31
    res = s.run(dry_run=True)
    m = json.loads(res.manifest_path.read_text(encoding="utf-8"))
    assert m["seed"] == {
        "requested": "auto",
        "used": s.seed,
        "random_engine": "MersenneTwister",
        "opengate_current_random_seed": None,
    }
    assert s.sim.random_seed == s.seed


def test_draw_seed_range() -> None:
    seeds = {draw_seed() for _ in range(200)}
    assert all(1 <= x <= 2**31 - 1 for x in seeds) and len(seeds) > 190


def test_dry_run_manifest_content(cfg, tmp_path) -> None:
    res = _NoGeometry(cfg, output_dir=tmp_path / "o2").run(dry_run=True)
    m = json.loads(res.manifest_path.read_text(encoding="utf-8"))
    assert res.manifest_path == (tmp_path / "o2" / "run_manifest.json").resolve()
    assert m["status"] == "built"
    assert m["manifest_schema_version"] == 1
    og = metadata.version("opengate")
    assert m["environment"]["opengate"] == og
    assert og in TESTED_OPENGATE_VERSIONS
    assert m["environment"]["opengate_is_tested_version"] is True
    assert m["environment"]["geant4"].startswith(BUNDLED_GEANT4[og])
    assert m["environment"]["package"]["name"] == "inveon-opengate"
    assert m["config"]["name"] == "unit_test"
    assert m["run_timing_intervals_s"][0] == [0.0, 1.0]
    assert m["expected_primaries_per_run"] == [100.0] * 10
    assert m["expected_primaries_total"] == 1000.0
    assert m["physics"]["atomic_deexcitation"] == "legacy_off"
    files = {Path(f["path"]).name: f for f in m["input_files"]}
    assert files["InveonMaterials.db"]["sha256"] == file_sha256(
        Path(files["InveonMaterials.db"]["path"])
    )


def test_modality_mismatch(cfg) -> None:
    class _Spect(_NoGeometry):
        modality = "spect"

    with pytest.raises(ValueError, match="modality"):
        _Spect(cfg)


def test_simulation_class_for_unimplemented_modality() -> None:
    # a modality package that does not exist
    with pytest.raises(NotImplementedError, match="not implemented"):
        simulation_class_for("nomodality")


def test_simulation_class_for_module_without_simulation_class(
    monkeypatch,
) -> None:
    import sys
    import types

    mod = types.ModuleType("inveon.fakemod.simulation")
    monkeypatch.setitem(sys.modules, "inveon.fakemod.simulation", mod)
    with pytest.raises(NotImplementedError, match="SIMULATION_CLASS"):
        simulation_class_for("fakemod")


@pytest.mark.parametrize("modality", ["pet", "spect", "ct"])
def test_simulation_class_for_implemented_modalities(modality) -> None:
    cls = simulation_class_for(modality)
    assert issubclass(cls, BaseSimulation) and cls.modality == modality


def test_input_file_records_and_manifest_writer(tmp_path: Path) -> None:
    f = tmp_path / "a.txt"
    f.write_bytes(b"abc")
    recs = input_file_records([f, f, tmp_path / "missing.txt"])
    assert len(recs) == 2
    assert (
        recs[0]["sha256"]
        == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    assert recs[1] == {
        "path": str((tmp_path / "missing.txt").resolve()),
        "exists": False,
        "sha256": None,
    }
    p = write_manifest(tmp_path / "m" / "x.json", {"a": (1, 2), "b": Path("/x")})
    assert json.loads(p.read_text(encoding="utf-8")) == {
        "manifest_schema_version": 1,
        "a": [1, 2],
        "b": str(Path("/x")),  # paths are recorded in native form ("\\x" on Windows)
    }


def test_opengate_overlap_check_default_and_override(
    minimal_config_dict, tmp_path
) -> None:
    minimal_config_dict["output_dir"] = str(tmp_path / "o")
    s = _NoGeometry(config_from_dict(minimal_config_dict))
    assert s.opengate_overlap_check is True
    assert s.build().check_volumes_overlap is True

    class _AsWritten(_NoGeometry):
        OPENGATE_OVERLAP_CHECK = False

    assert (
        _AsWritten(config_from_dict(minimal_config_dict)).build().check_volumes_overlap
        is False
    )
    minimal_config_dict["geometry"]["opengate_overlap_check"] = True
    cfg = config_from_dict(minimal_config_dict)
    assert cfg.to_dict()["geometry"]["opengate_overlap_check"] is True
    assert _AsWritten(cfg).build().check_volumes_overlap is True
    minimal_config_dict["geometry"]["opengate_overlap_check"] = "no"
    from inveon.core.configuration import ConfigError

    with pytest.raises(ConfigError, match="opengate_overlap_check"):
        config_from_dict(minimal_config_dict)


def test_modalities_disable_fatal_overlap_check_by_default() -> None:
    for m in ("pet", "spect", "ct"):
        assert simulation_class_for(m).OPENGATE_OVERLAP_CHECK is False


class _FakeSim:
    """Stand-in for opengate.Simulation.run (no Geant4)."""

    current_random_seed = None

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def run(self, start_new_process: bool = False) -> None:
        if self.fail:
            raise RuntimeError("engine failed")


def test_post_run_hook_merged_into_manifest(cfg, tmp_path) -> None:
    class _Post(_NoGeometry):
        def post_run(self):
            return {"extra_block": {"n": 3}}

    s = _Post(cfg, output_dir=tmp_path / "p")
    s.build()
    real = s.sim
    real.run = _FakeSim().run  # type: ignore[method-assign]
    res = s.run()
    m = json.loads(res.manifest_path.read_text(encoding="utf-8"))
    assert m["status"] == "completed" and m["extra_block"] == {"n": 3}
    assert res.manifest["extra_block"] == {"n": 3}


def test_post_run_failure_marks_manifest(cfg, tmp_path) -> None:
    class _Broken(_NoGeometry):
        def post_run(self):
            raise ValueError("offline step failed")

    s = _Broken(cfg, output_dir=tmp_path / "b")
    s.build()
    s.sim.run = _FakeSim().run  # type: ignore[method-assign]
    with pytest.raises(ValueError, match="offline"):
        s.run()
    m = json.loads((tmp_path / "b" / "run_manifest.json").read_text(encoding="utf-8"))
    assert m["status"] == "failed_postprocessing"
