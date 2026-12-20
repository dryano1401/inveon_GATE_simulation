"""D-020: atomic de-excitation of the shipped configurations.

``legacy_off`` is the general default (D-004); the shipped low-energy SPECT
configurations (every I-125 configuration and every I-123 configuration with
the 25-45 keV window digitizer ``I123_digitizer_LO.mac``) use ``on``, each
with a ``decision`` provenance entry citing D-020.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from inveon.core.configuration import (
    ConfigError,
    PhysicsConfig,
    config_from_dict,
    load_config,
)

REPO = Path(__file__).resolve().parents[2]
ALL_CONFIGS = sorted((REPO / "configs").rglob("*.yaml"))
SPECT_CONFIGS = sorted((REPO / "configs" / "spect").rglob("*.yaml"))
LOW_ENERGY_DIGITIZERS = (
    "SPECT/mac/I125_digitizer.mac",
    "SPECT/mac/I123_digitizer_LO.mac",
)
COLLIMATORS = ("1MGP10", "1MHR05", "1MHR05_30", "1MME30", "5MWB10")
EXPECTED_ON = sorted(
    f"{c}_{combo}.yaml"
    for c in COLLIMATORS
    for combo in ("i125hist_i125dig", "i125sphere_i125dig", "i123hist_i123lo")
)


def _is_low_energy(path: Path) -> bool:
    cfg = load_config(path)
    macros = [m.split(":")[0] for m in cfg.modality_config.macros]
    return any(d in macros for d in LOW_ENERGY_DIGITIZERS)


def test_schema_default_is_legacy_off() -> None:
    assert PhysicsConfig().atomic_deexcitation == "legacy_off"


def test_exactly_the_low_energy_combos_are_on() -> None:
    on = sorted(
        p.name
        for p in ALL_CONFIGS
        if load_config(p).physics.atomic_deexcitation == "on"
    )
    assert on == EXPECTED_ON
    assert all((REPO / "configs/spect/combos" / n).is_file() for n in EXPECTED_ON)


@pytest.mark.parametrize("path", SPECT_CONFIGS, ids=lambda p: str(p.relative_to(REPO)))
def test_spect_config_follows_d020(path: Path) -> None:
    cfg = load_config(path)
    entries = [e for e in cfg.provenance if e.key == "physics.atomic_deexcitation"]
    if _is_low_energy(path):
        assert cfg.physics.atomic_deexcitation == "on"
        assert len(entries) == 1
        assert entries[0].kind == "decision"
        assert "D-020" in entries[0].source
    else:
        # Tc-99m, Co-57, I-123 high window and paper configs: legacy physics
        assert cfg.physics.atomic_deexcitation == "legacy_off"
        assert not entries


@pytest.mark.parametrize(
    "name",
    [
        "1MGP10_i123hist_i123hi.yaml",
        "1MGP10_i123hist2_i123hi.yaml",
        "1MGP10_i123sphere_i123hi.yaml",
        "1MGP10_co57point_co57dig.yaml",
        "1MGP10_nemamouse_tc99mdig.yaml",
    ],
)
def test_high_energy_combos_stay_off(name: str) -> None:
    cfg = load_config(REPO / "configs/spect/combos" / name)
    assert cfg.physics.atomic_deexcitation == "legacy_off"


def test_decision_log_has_d020() -> None:
    text = (REPO / "project/DECISION_LOG.md").read_text(encoding="utf-8")
    assert "| D-020 |" in text


def test_unquoted_yaml_on_gets_a_hint(minimal_config_dict) -> None:
    minimal_config_dict["physics"] = {"atomic_deexcitation": True}
    with pytest.raises(ConfigError, match='write "on"'):
        config_from_dict(minimal_config_dict)
