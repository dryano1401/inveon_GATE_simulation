"""CT configuration schema, shipped configs and acquisition (CT-6)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from inveon.core.configuration import (
    ConfigError,
    config_from_dict,
    get_modality_schema,
    load_config,
)
from inveon.ct.acquisition import expected_primaries, validate_acquisition
from inveon.ct.config import CTConfig, validate_ct_section

CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs" / "ct"
CONFIGS = ["default", "165mm", "air_scan", "smoke", "paper"]


@pytest.fixture(scope="module")
def default_dict() -> dict:
    return yaml.safe_load((CONFIG_DIR / "default.yaml").read_text())


def test_schema_registered() -> None:
    assert get_modality_schema("ct") is validate_ct_section


@pytest.mark.parametrize("name", CONFIGS)
def test_shipped_configs_load(name: str) -> None:
    cfg = load_config(CONFIG_DIR / f"{name}.yaml", strict_modality=True)
    assert cfg.modality == "ct"
    ct = cfg.modality_config
    assert isinstance(ct, CTConfig)
    assert ct.digitizer.readout_depth == 2 and ct.digitizer.threshold_keV == 10.0
    assert ct.source.centre_mm == (0.0, 0.0, -150.0)
    assert ct.source.focal_spot_half_mm == (0.025, 0.025)
    assert ct.source.axis_sign == 1  # D-008
    assert ct.dose.enabled is False
    validate_acquisition(cfg)


def test_default_values(default_dict: dict) -> None:
    cfg = load_config(CONFIG_DIR / "default.yaml", strict_modality=True)
    ct = cfg.modality_config
    assert ct.detector.extent == "as_written"
    assert ct.detector.pixel_repeat == (3072, 2048, 1)
    assert ct.detector.scanner_translation_mm == (0.0, 0.0, 125.0)
    assert ct.source.theta_deg == (0.0, 6.8)
    assert ct.source.activity_Bq == 925e6
    assert expected_primaries(cfg) == [925e6]
    assert ct.phantom.type == "voxel"


def test_variants() -> None:
    c165 = load_config(CONFIG_DIR / "165mm.yaml").modality_config
    assert c165.detector.pixel_repeat == (4096, 4096, 1)
    assert c165.detector.scanner_translation_mm == (0.0, 0.0, 165.0)
    paper = load_config(CONFIG_DIR / "paper.yaml").modality_config
    assert paper.detector.extent == "full" and paper.source.theta_deg == (0.0, 11.0123)
    air = load_config(CONFIG_DIR / "air_scan.yaml").modality_config
    assert air.phantom.type == "none"
    smoke = load_config(CONFIG_DIR / "smoke.yaml")
    assert expected_primaries(smoke) == [1e5]
    assert smoke.modality_config.output.toraw is not None


@pytest.mark.parametrize(
    "path, value",
    [
        ("digitizer.readout_depth", 1),
        ("source.interpolation", "Exp"),
        ("source.particle", "e-"),
        ("source.axis_sign", 0),
        ("source.theta_deg", [7.0, 6.8]),
        ("detector.pixel_repeat", [3072, 2048, 2]),
        ("detector.auto_center", False),
        ("detector.extent", "half"),
        ("phantom.type", "mouse"),
    ],
)
def test_invalid_values_rejected(default_dict: dict, path: str, value: object) -> None:
    ct = copy.deepcopy(default_dict["ct"])
    node = ct
    *head, last = path.split(".")
    for k in head:
        node = node[k]
    node[last] = value
    with pytest.raises(ConfigError):
        validate_ct_section(ct)


def test_unknown_key_rejected(default_dict: dict) -> None:
    ct = copy.deepcopy(default_dict["ct"])
    ct["source"]["focus"] = 1
    with pytest.raises(ConfigError):
        validate_ct_section(ct)


def test_dose_needs_phantom(default_dict: dict) -> None:
    ct = copy.deepcopy(default_dict["ct"])
    ct["phantom"] = {"type": "none"}
    ct["dose"] = {"enabled": True}
    with pytest.raises(ConfigError):
        validate_ct_section(ct)


def test_multiple_runs_rejected(default_dict: dict) -> None:
    d = copy.deepcopy(default_dict)
    d["timing"] = {"start_s": 0, "stop_s": 2, "slice_s": 1}
    d["provenance"] = []
    with pytest.raises(ValueError):
        validate_acquisition(config_from_dict(d))
