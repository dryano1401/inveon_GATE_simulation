"""Validation of the ``spect:`` configuration section."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from inveon.core.configuration import ConfigError, config_from_dict
from inveon.spect.config import SPECTConfig, validate_spect_section

REPO = Path(__file__).resolve().parents[2]
SMOKE = yaml.safe_load((REPO / "configs/spect/smoke.yaml").read_text(encoding="utf-8"))


def _cfg(**spect):
    d = copy.deepcopy(SMOKE)
    d["spect"].update(spect)
    return config_from_dict(d)


def test_smoke_section_is_validated() -> None:
    c = _cfg()
    assert isinstance(c.modality_config, SPECTConfig)
    assert c.modality_config.ror_mm == 30
    assert c.modality_config.histogram_semantics == "discrete"
    assert c.to_dict()["spect"]["macros"][0] == "SPECT/mac/template_1MGP10.mac:44-62"


@pytest.mark.parametrize(
    ("change", "msg"),
    [
        ({"macros": []}, "macros"),
        ({"macros": ["SPECT/mac/nothere.mac"]}, "not a transcribed macro"),
        ({"ror_mm": -1}, "ror_mm"),
        ({"heads": 0}, "heads"),
        ({"paper_sources": ["co57"]}, "paper_sources"),
        ({"paper_phantoms": ["x"]}, "paper_phantoms"),
        ({"histogram_semantics": "smooth"}, "histogram_semantics"),
        ({"force_crystal_sd": "yes"}, "force_crystal_sd"),
        ({"acceptance_angle": 10}, "acceptance_angle"),
    ],
)
def test_invalid_values_rejected(change, msg) -> None:
    base = copy.deepcopy(SMOKE["spect"])
    base.update(change)
    with pytest.raises(ConfigError, match=msg):
        validate_spect_section(base)


def test_test_source_requires_fields() -> None:
    c = _cfg(
        test_source={"position_mm": [0, 5, 0], "energy_kev": 140, "activity_bq": 1e6}
    )
    ts = c.modality_config.test_source
    assert ts.position_mm == (0, 5, 0) and ts.replace_legacy_sources is True
    with pytest.raises(ConfigError):
        _cfg(test_source={"position_mm": [0, 5, 0], "energy_kev": 140})


def test_absent_section_gives_defaults_but_cannot_build(tmp_path) -> None:
    from inveon.spect.simulation import SPECTSimulation

    d = copy.deepcopy(SMOKE)
    del d["spect"]
    d["provenance"] = d["provenance"][:1]
    c = config_from_dict(d)
    assert c.modality_config.macros == ()
    with pytest.raises(ConfigError, match=r"spect\.macros"):
        SPECTSimulation(c, output_dir=tmp_path)
