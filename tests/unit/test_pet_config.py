"""T-CFG: PET configurations load and validate; cited numbers match the macros."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from inveon.core.configuration import (
    ConfigError,
    config_from_dict,
    get_modality_schema,
    load_config,
    verify_provenance,
)
from inveon.pet import constants as pc
from inveon.pet.config import PETConfig, validate_pet_section

CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs" / "pet"
CONFIGS = sorted(CONFIG_DIR.rglob("*.yaml"))
LEGACY_CONFIGS = [p for p in CONFIGS if "paper" not in p.parts]

# unit conversion to the unit named by the key suffix
_UNITS = {
    "mm": {"mm": 1.0, "cm": 10.0},
    "Bq": {"Bq": 1.0, "becquerel": 1.0, "Ci": 3.7e10},
    "s": {"s": 1.0},
    "keV": {"keV": 1.0, "MeV": 1000.0},
}
_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def _get(data, dotted):
    cur = data
    for part in dotted.split("."):
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    return cur


def test_schema_is_registered() -> None:
    assert get_modality_schema("pet") is validate_pet_section


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: str(p.relative_to(CONFIG_DIR)))
def test_config_loads(path: Path) -> None:
    cfg = load_config(path, strict_modality=True)
    assert cfg.modality == "pet" and isinstance(cfg.modality_config, PETConfig)
    assert cfg.modality_validated
    assert cfg.modality_config.sources
    if "paper" in path.parts:
        text = path.read_text(encoding="utf-8")
        if "ARCHIVE-RECONSTRUCTED" in text:
            # development-archive reconstructions (B5), not the paper text
            assert "not a shipped legacy macro" in text
            assert path.name.startswith("archive_")
        else:
            assert "reconstructed from paper text" in text


def test_defaults_are_legacy_except_d018() -> None:
    pet = validate_pet_section({})
    assert pet.digitizer.energy_window_keV == (250.0, 750.0)
    assert pet.digitizer.dead_time_ns == 7000.0
    assert pet.digitizer.dead_time_mode == "paralysable"
    # the one deliberate deviation: owner decision D-018 (paper policy)
    assert pet.coincidence.multiples_policy == "takeWinnerOfGoods"
    assert pc.c("MULTIPLES_POLICY").source == "D-018"
    assert pc.c("MULTIPLES_POLICY").kind == "decision"
    assert pet.coincidence.prompt_window_ns == pc.PROMPT_WINDOW_NS == 3.432
    assert (pet.coincidence.delay_window_ns, pet.coincidence.delay_offset_ns) == (
        37.0,
        535.0,
    )
    assert pet.coincidence.min_sector_difference == 2


@pytest.mark.parametrize(
    "section",
    [
        {"bogus": 1},
        {"phantom": {"type": "nemaiq", "colour": "red"}},
        {
            "sources": [
                {
                    "name": "a",
                    "kind": "point",
                    "particle": "e+",
                    "activity_Bq": 1,
                    "x": 0,
                }
            ]
        },
        {"digitizer": {"energy_window_keV": [250, 750], "gain": 2}},
        {"coincidence": {"multiples_policy": "takeAllGoods"}},
        {"coincidence": {"window": 3}},
        {"output": {"hits": True}},
        {"digitizer": {"energy_window_keV": [750, 250]}},
        {
            "sources": [
                {"name": "a", "kind": "voxel", "particle": "e+", "activity_Bq": 1}
            ]
        },
        {
            "sources": [
                {"name": "a", "kind": "point", "particle": "gamma", "activity_Bq": 1}
            ]
        },
        {"phantom": {"type": "cube"}},
    ],
)
def test_bad_sections_raise(section) -> None:
    with pytest.raises(ConfigError):
        validate_pet_section(section)


def test_unknown_key_raises_through_loader(minimal_config_dict) -> None:
    d = dict(minimal_config_dict)
    d["pet"] = {"sources": [], "unknown": 1}
    with pytest.raises(ConfigError, match="unknown"):
        config_from_dict(d)
    d["pet"] = {"coincidence": {"multiples_policy": "takeWinnerOfGoods"}}
    assert config_from_dict(d).modality_config.coincidence.multiples_policy == (
        "takeWinnerOfGoods"
    )


def _numbers_with_units(text: str, unit_kind: str) -> list[float]:
    """Numbers of ``text`` converted with the unit word that follows them."""
    out = []
    toks = text.split()
    units = _UNITS[unit_kind]
    pending: list[float] = []
    for tok in toks:
        if re.fullmatch(_NUM, tok):
            pending.append(float(tok))
        elif tok in units and pending:
            out += [v * units[tok] for v in pending]
            pending = []
        else:
            pending = [] if not re.fullmatch(_NUM, tok) else pending
    return out


def _cited_lines(root: Path, source: str) -> str:
    """The cited legacy line(s), comments (after '#') removed."""
    file, _, rng = source.rpartition(":")
    a, _, b = rng.partition("-")
    lines = (root / file).read_text(encoding="latin-1").splitlines()
    sel = lines[int(a) - 1 : int(b or a)]
    return " ".join(line.split("#", 1)[0] for line in sel)


@pytest.mark.legacy
@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.name)
def test_provenance_text_and_numbers_match_legacy(path: Path, legacy_dir: Path) -> None:
    cfg = load_config(path)
    assert verify_provenance(cfg, legacy_dir) == []
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    checked = 0
    for e in cfg.provenance:
        if e.kind != "legacy" or e.text is None:
            continue
        value = _get(raw, e.key)
        suffix = e.key.rsplit(".", 1)[-1].rsplit("_", 1)[-1]
        nums = None
        if suffix in _UNITS:
            nums = _numbers_with_units(_cited_lines(legacy_dir, e.source), suffix)
            expected = value if isinstance(value, list) else [value]
            assert nums, f"{path.name}: no number with a {suffix} unit in {e.text!r}"
            assert nums == pytest.approx([float(v) for v in expected], rel=1e-12), (
                f"{path.name}: {e.key} = {value} vs {e.text!r}"
            )
            checked += 1
        elif (
            e.key.endswith(".name")
            or e.key.endswith(".image")
            or e.key.endswith(".label_table")
        ):
            assert Path(str(value)).name in e.text
            checked += 1
        elif e.key.endswith(".particle"):
            words = {
                "back_to_back": ("particle gamma", "backtoback"),
                "e+": ("particle e+",),
            }
            assert any(w in e.text for w in words[value])
            checked += 1
        elif e.key.endswith(".scale_Bq_per_value"):
            assert f"setScale {value:g} Bq" in e.text
            checked += 1
        elif e.key.endswith(".forbid"):
            assert all(f"Forbid {v}" in e.text for v in value)
            checked += 1
    assert checked >= 1


def test_timing_of_legacy_configs_is_ten_one_second_runs() -> None:
    for path in LEGACY_CONFIGS:
        if path.name == "smoke.yaml":
            continue
        cfg = load_config(path)
        assert cfg.timing.intervals_s == tuple(
            (float(i), float(i + 1)) for i in range(10)
        )


def test_multiples_policy_of_the_shipped_configs() -> None:
    """D-018: every config representing the model default writes takeWinnerOfGoods
    with a decision citation; ``as_shipped.yaml`` keeps the policy the shipped
    macro ran with (GATE class default, ``GateCoincidenceSorter.cc:49``)."""
    for path in CONFIGS:
        cfg = load_config(path)
        cited = {e.key: e for e in cfg.provenance}
        e = cited["pet.coincidence.multiples_policy"]
        policy = cfg.modality_config.coincidence.multiples_policy
        if path.name == "as_shipped.yaml" or path.name.startswith("archive_"):
            # as_shipped: the shipped macro; archive_*: the archived 2012 macro
            # (B5) sets no policy either -> GATE class default
            assert policy == "keepIfAllAreGoods" == pc.GATE_MULTIPLES_POLICY
            assert e.kind == "gate_v7_proxy"
            assert e.source == pc.c("GATE_MULTIPLES_POLICY").source
        else:
            assert policy == "takeWinnerOfGoods", path
            if "paper" not in path.parts:
                assert (e.kind, e.source) == ("decision", "D-018"), path
    shipped = load_config(CONFIG_DIR / "as_shipped.yaml").modality_config
    default = load_config(CONFIG_DIR / "default.yaml").modality_config
    assert shipped.coincidence != default.coincidence
    assert (shipped.phantom, shipped.sources, shipped.digitizer) == (
        default.phantom,
        default.sources,
        default.digitizer,
    )


def test_geometry_variant_and_ion_particle() -> None:
    ion = {"name": "na", "kind": "point", "particle": "ion 11 22", "activity_Bq": 1}
    pet = validate_pet_section(
        {"sources": [ion], "geometry_variant": "archive_2012_07"}
    )
    assert pet.geometry_variant == "archive_2012_07"
    assert pet.sources[0].particle == "ion 11 22"
    with pytest.raises(ConfigError, match="geometry_variant"):
        validate_pet_section({"geometry_variant": "early"})
    for bad in ("ion 11", "ion Na 22", "Na22", "ion 0 22"):
        with pytest.raises(ConfigError, match="particle"):
            validate_pet_section({"sources": [{**ion, "particle": bad}]})


def test_archive_configs_follow_the_archived_macro() -> None:
    """B5 configs: the numbers of run_NA22_sensitivity1.mac (older package)."""
    for name, window in (
        ("archive_na22_sensitivity_350_650.yaml", (350.0, 650.0)),
        ("archive_na22_sensitivity_250_750.yaml", (250.0, 750.0)),
    ):
        path = CONFIG_DIR / "paper" / name
        cfg = load_config(path, strict_modality=True)
        pet = cfg.modality_config
        assert pet.geometry_variant == "archive_2012_07"
        assert pet.phantom.type == "none"
        (src,) = pet.sources
        assert (src.kind, src.particle, src.centre_mm) == (
            "point",
            "ion 11 22",
            (0.0, 0.0, 0.0),
        )
        assert src.activity_Bq == pytest.approx(0.000020 * 3.7e10)
        assert src.half_life_s == 984680064.0
        d, c = pet.digitizer, pet.coincidence
        assert d.energy_window_keV == window
        assert (d.blur_resolution, d.blur_reference_keV) == (0.146, 511.0)
        assert (d.dead_time_ns, d.dead_time_mode) == (3000.0, "paralysable")
        assert (c.prompt_window_ns, c.delay_window_ns, c.delay_offset_ns) == (
            3.432,
            10.0,
            500.0,
        )
        assert c.write_final_coinc
        assert cfg.timing.intervals_s == ((0.0, 5.0),)
        text = path.read_text(encoding="utf-8")
        assert "ARCHIVE-RECONSTRUCTED" in text
        if window == (250.0, 750.0):
            assert "EXTRAPOLATION" in text
