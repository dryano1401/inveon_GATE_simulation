"""T-CFG (core part): YAML loader, strict validation, provenance, schema hook."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from inveon.core import configuration as cfgmod
from inveon.core.configuration import (
    ConfigError,
    config_from_dict,
    load_config,
    verify_provenance,
)


@pytest.fixture
def pet_schema_unregistered(monkeypatch):
    """Behave as if no ``pet:`` schema were registered (PET now registers one).

    Keeps the core behaviour under test (a built-in modality without a schema)
    independent of the modality packages.
    """
    real = cfgmod.get_modality_schema
    monkeypatch.setattr(
        cfgmod,
        "get_modality_schema",
        lambda m: None if m.lower() == "pet" else real(m),
    )


def test_good_config(minimal_config_dict, pet_schema_unregistered) -> None:
    cfg = config_from_dict(minimal_config_dict)
    assert cfg.name == "unit_test" and cfg.modality == "pet"
    assert cfg.seed == 1234
    assert cfg.world.size_mm == (500.0, 500.0, 500.0)
    assert cfg.world.material == "worldDefaultAir"
    # PET-6: setTimeSlice 1 s, start 0, stop 10 -> ten 1 s runs
    assert cfg.timing.intervals_s == tuple((float(i), float(i + 1)) for i in range(10))
    assert cfg.geometry.mode == "as_written"
    assert len(cfg.provenance) == 2
    d = cfg.to_dict()
    assert d["timing"]["intervals_s"][9] == [9.0, 10.0]
    assert d["pet"] is None


def test_registered_pet_schema_fills_defaults(minimal_config_dict) -> None:
    cfg = config_from_dict(minimal_config_dict)
    assert cfg.modality_validated and cfg.modality_config is not None


def test_defaults_applied(minimal_config_dict) -> None:
    d = minimal_config_dict
    for k in (
        "seed",
        "physics",
        "geometry",
        "provenance",
        "description",
        "number_of_threads",
        "output_dir",
    ):
        d.pop(k)
    cfg = config_from_dict(d)
    assert cfg.seed == "auto"
    assert cfg.physics.atomic_deexcitation == "legacy_off"
    assert cfg.physics.production_cut_mm == 1.0
    assert cfg.geometry.mode == "as_written"
    assert cfg.number_of_threads == 1


def test_load_yaml_file(tmp_path: Path, minimal_config_dict) -> None:
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(minimal_config_dict), encoding="utf-8")
    cfg = load_config(p)
    assert cfg.source_path == str(p.resolve())


@pytest.mark.parametrize(
    ("path", "value", "match"),
    [
        ((), ("unknown_top", 1), "unknown key"),
        (("world",), ("colour", "red"), "unknown key"),
        (("physics",), ("fluo", True), "unknown key"),
        (("timing",), ("dt", 1), "unknown key"),
        (("geometry",), ("clean", True), "unknown key"),
    ],
)
def test_unknown_keys_raise(minimal_config_dict, path, value, match) -> None:
    d = copy.deepcopy(minimal_config_dict)
    target = d
    for k in path:
        target = target[k]
    target[value[0]] = value[1]
    with pytest.raises(ConfigError, match=match):
        config_from_dict(d)


def test_clean_geometry_rejected_where_not_implemented(minimal_config_dict) -> None:
    """clean is opt-in and implemented for PET v1_1 only (D-022): the archived
    variant, CT, and ``clean_precedence`` without ``mode: clean`` raise."""
    d = copy.deepcopy(minimal_config_dict)
    d["geometry"]["mode"] = "clean"
    d["pet"] = {"geometry_variant": "archive_2012_07"}
    with pytest.raises(ConfigError, match="D-022"):
        config_from_dict(d)
    d = copy.deepcopy(minimal_config_dict)
    d["geometry"]["clean_precedence"] = "effective"
    with pytest.raises(ConfigError, match="only allowed with mode 'clean'"):
        config_from_dict(d)
    d = copy.deepcopy(minimal_config_dict)
    d["geometry"] = {"mode": "clean", "clean_precedence": "best"}
    with pytest.raises(ConfigError, match="clean_precedence"):
        config_from_dict(d)


def test_clean_geometry_accepted_for_pet_v1_1(minimal_config_dict) -> None:
    d = copy.deepcopy(minimal_config_dict)
    d["geometry"]["mode"] = "clean"
    cfg = config_from_dict(d)
    assert (cfg.geometry.mode, cfg.geometry.clean_precedence) == ("clean", "effective")
    # default unchanged
    assert config_from_dict(minimal_config_dict).geometry.mode == "as_written"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("seed", -1),
        ("seed", 1.5),
        ("seed", True),
        ("seed", "random"),
        ("number_of_threads", 0),
        ("name", "has space"),
        ("modality", "mri"),
        ("world", {"size_mm": [1, 2]}),
        ("world", {"size_mm": [1, 2, -3]}),
        ("physics", {"atomic_deexcitation": "off"}),
        ("physics", {"production_cut_mm": 0}),
        ("timing", {"start_s": 0, "stop_s": 10, "slice_s": 3}),
        ("timing", {"start_s": 0, "stop_s": 10}),
        ("timing", {"intervals_s": [[0, 1], [0.5, 2]]}),
        ("timing", {"intervals_s": [[1, 1]]}),
        ("timing", {"intervals_s": [[0, 1]], "start_s": 0}),
    ],
)
def test_bad_values_raise(minimal_config_dict, key, value) -> None:
    minimal_config_dict[key] = value
    with pytest.raises(ConfigError):
        config_from_dict(minimal_config_dict)


@pytest.mark.parametrize("missing", ["name", "modality", "world", "timing"])
def test_missing_required(minimal_config_dict, missing) -> None:
    minimal_config_dict.pop(missing)
    with pytest.raises(ConfigError):
        config_from_dict(minimal_config_dict)


def test_provenance_validation(minimal_config_dict) -> None:
    d = copy.deepcopy(minimal_config_dict)
    d["provenance"].append(
        {"key": "world.nonexistent", "source": "PET/mac/inveonPET.mac:1"}
    )
    with pytest.raises(ConfigError, match="does not exist"):
        config_from_dict(d)
    d = copy.deepcopy(minimal_config_dict)
    d["provenance"].append({"key": "seed", "source": "inveonPET.mac line 3"})
    with pytest.raises(ConfigError, match="<file>:<line>"):
        config_from_dict(d)
    d = copy.deepcopy(minimal_config_dict)
    d["provenance"].append(
        {"key": "seed", "source": "GateTrpd.cc constructor", "kind": "gate_v7_proxy"}
    )
    assert config_from_dict(d).provenance[-1].kind == "gate_v7_proxy"
    d["provenance"].append(
        {"key": "world.size_mm.0", "source": "x:1", "kind": "rumour"}
    )
    with pytest.raises(ConfigError, match="kind"):
        config_from_dict(d)


def test_verify_provenance_on_synthetic_tree(
    tmp_path: Path, minimal_config_dict
) -> None:
    mac = tmp_path / "PET" / "mac"
    mac.mkdir(parents=True)
    lines = ["#"] * 300
    lines[28] = "/gate/world/geometry/setXLength       50. cm"
    (mac / "inveonPET.mac").write_text("\n".join(lines) + "\n", encoding="utf-8")
    cfg = config_from_dict(minimal_config_dict)
    assert verify_provenance(cfg, tmp_path) == []
    lines[28] = "/gate/world/geometry/setXLength 40. cm"
    (mac / "inveonPET.mac").write_text("\n".join(lines) + "\n", encoding="utf-8")
    problems = verify_provenance(cfg, tmp_path)
    assert len(problems) == 1 and "not found" in problems[0]
    (mac / "inveonPET.mac").write_text("short\n", encoding="utf-8")
    assert any("outside" in p for p in verify_provenance(cfg, tmp_path))


@pytest.mark.legacy
def test_verify_provenance_against_legacy(
    legacy_dir: Path, minimal_config_dict
) -> None:
    cfg = config_from_dict(minimal_config_dict)
    assert verify_provenance(cfg, legacy_dir) == []


# ----------------------------------------------------------- schema hook


@dataclass(frozen=True)
class _Section:
    ring_radius_mm: float


def _validate_dummy(section: dict) -> _Section:
    unknown = set(section) - {"ring_radius_mm"}
    if unknown:
        raise ConfigError(f"unknown key(s) {sorted(unknown)}")
    return _Section(float(section.get("ring_radius_mm", 85.5)))


@pytest.fixture
def dummy_modality():
    cfgmod.register_modality_schema("dummymod", _validate_dummy)
    yield "dummymod"
    cfgmod._MODALITY_SCHEMAS.pop("dummymod", None)


def test_registered_schema_validates_section(
    minimal_config_dict, dummy_modality
) -> None:
    d = minimal_config_dict
    d["modality"] = dummy_modality
    d[dummy_modality] = {"ring_radius_mm": 90}
    cfg = config_from_dict(d)
    assert cfg.modality_config == _Section(90.0)
    assert cfg.modality_validated
    assert cfg.to_dict()[dummy_modality] == {"ring_radius_mm": 90.0}
    d[dummy_modality] = {"ring_radius": 90}
    with pytest.raises(ConfigError, match="dummymod"):
        config_from_dict(d)
    with pytest.raises(ConfigError, match="already registered"):
        cfgmod.register_modality_schema(dummy_modality, _validate_dummy)


def test_unregistered_section_passes_through_with_warning(
    minimal_config_dict, caplog, pet_schema_unregistered
) -> None:
    minimal_config_dict["pet"] = {"anything": 1}
    with caplog.at_level("WARNING"):
        cfg = config_from_dict(minimal_config_dict)
    assert cfg.modality_config == {"anything": 1}
    assert not cfg.modality_validated
    assert "unvalidated" in caplog.text
    with pytest.raises(ConfigError, match="no schema"):
        config_from_dict(minimal_config_dict, strict_modality=True)


def test_other_modality_section_is_unknown_key(minimal_config_dict) -> None:
    minimal_config_dict["spect"] = {}
    with pytest.raises(ConfigError, match="unknown key"):
        config_from_dict(minimal_config_dict)


def test_overrides(minimal_config_dict) -> None:
    cfg = config_from_dict(minimal_config_dict)
    c2 = cfg.with_overrides(seed="auto", output_dir="/tmp/x")
    assert (c2.seed, c2.output_dir) == ("auto", "/tmp/x")
    with pytest.raises(ConfigError):
        cfg.with_overrides(seed=-3)


def test_example_configs_in_repository_validate() -> None:
    root = Path(__file__).resolve().parents[2]
    files = sorted((root / "configs").rglob("*.yaml"))
    for f in files:
        load_config(f)
