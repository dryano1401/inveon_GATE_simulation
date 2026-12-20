"""GUI configuration discovery, form schema and composition (no Geant4)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from inveon.core.configuration import load_config
from inveon.gui import configs as gcfg

REPO = Path(__file__).resolve().parents[2]
CONFIGS = REPO / "configs"


@pytest.fixture(scope="module")
def catalogue() -> gcfg.ProtocolCatalogue:
    return gcfg.ProtocolCatalogue([CONFIGS])


def _by_rel(cat: gcfg.ProtocolCatalogue, rel: str) -> gcfg.ProtocolInfo:
    for m in gcfg.MODALITIES:
        for i in cat.list(m):
            if i.relpath == rel:
                return i
    raise KeyError(rel)


def test_discovery_finds_all_modalities(catalogue: gcfg.ProtocolCatalogue) -> None:
    for m in gcfg.MODALITIES:
        items = catalogue.list(m)
        assert items, m
        assert items[0].relpath == f"{m}/smoke.yaml"  # smoke tests first
        assert all(i.modality == m for i in items)
    assert catalogue.get(catalogue.list("ct")[0].id).modality == "ct"
    with pytest.raises(KeyError):
        catalogue.get("nope")


def test_every_protocol_gives_a_form(catalogue: gcfg.ProtocolCatalogue) -> None:
    for m in gcfg.MODALITIES:
        for info in catalogue.list(m):
            d = gcfg.protocol_detail(info)
            assert d["ok"], (info.relpath, d["errors"])
            ids = {f["id"] for f in d["fields"]}
            assert {"seed", "number_of_threads", "physics.atomic_deexcitation"} <= ids


def test_tags_and_legacy_flags(catalogue: gcfg.ProtocolCatalogue) -> None:
    assert "smoke" in _by_rel(catalogue, "pet/smoke.yaml").tags
    assert (
        "paper-reconstructed"
        in _by_rel(catalogue, "pet/paper/sensitivity_350_650.yaml").tags
    )
    uc = _by_rel(catalogue, "spect/paper/uniform_cylinder_1MGP10_ror30.yaml").tags
    assert "archive-reconstructed" in uc
    assert "paper-reconstructed" not in uc
    na22 = _by_rel(catalogue, "pet/paper/archive_na22_sensitivity_350_650.yaml").tags
    assert "archive-reconstructed" in na22
    assert "paper-reconstructed" not in na22
    assert "as-shipped" in _by_rel(catalogue, "ct/as_shipped.yaml").tags
    assert "as-shipped" in _by_rel(catalogue, "pet/as_shipped.yaml").tags
    assert (
        "combination"
        in _by_rel(catalogue, "spect/combos/1MGP10_co57point_co57dig.yaml").tags
    )
    assert _by_rel(catalogue, "pet/default.yaml").needs_legacy == "yes"
    assert _by_rel(catalogue, "ct/smoke.yaml").needs_legacy == "yes"
    assert _by_rel(catalogue, "ct/air_scan.yaml").needs_legacy == "no"
    assert _by_rel(catalogue, "spect/smoke.yaml").needs_legacy == "no"


def test_pet_schema_fields(catalogue: gcfg.ProtocolCatalogue) -> None:
    d = gcfg.protocol_detail(_by_rel(catalogue, "pet/smoke.yaml"))
    f = {x["id"]: x for x in d["fields"]}
    assert f["pet.digitizer.energy_window_keV.0"]["default"] == 250
    assert f["pet.digitizer.energy_window_keV.1"]["default"] == 750
    assert f["pet.coincidence.multiples_policy"]["options"] == [
        "keepIfAllAreGoods",
        "takeWinnerOfGoods",
    ]
    assert f["pet.sources.0.activity_Bq"]["default"] == 100000
    assert "pet.coincidence.prompt_window_ns" in f
    assert f["physics.physics_list"]["readonly"]
    assert f["timing.intervals_s"]["type"] == "intervals"


def test_spect_schema_fields(catalogue: gcfg.ProtocolCatalogue) -> None:
    d = gcfg.protocol_detail(_by_rel(catalogue, "spect/smoke.yaml"))
    f = {x["id"]: x for x in d["fields"]}
    assert f["spect.collimator"]["default"] == "1MGP10"
    assert "5MWB10" in f["spect.collimator"]["options"]
    assert f["spect.digitizer"]["default"] == "COBALT57_digitizer"
    assert f["spect.ror_mm"]["default"] == 30
    assert f["spect.ror_mm"]["nullable"]
    assert "spect.head_orbit_speed_deg_per_s" in f


def test_ct_schema_fields(catalogue: gcfg.ProtocolCatalogue) -> None:
    d = gcfg.protocol_detail(_by_rel(catalogue, "ct/air_scan.yaml"))
    f = {x["id"]: x for x in d["fields"]}
    assert f["ct.detector.extent"]["options"] == ["as_written", "full"]
    assert f["ct.source.theta_deg.1"]["default"] == pytest.approx(11.0123)
    assert f["ct.source.axis_sign"]["options"] == [1, -1]
    assert f["ct.detector.variant"]["readonly"]
    assert {"timing.start_s", "timing.stop_s", "timing.slice_s"} <= set(f)
    assert d["estimate"]["value"] == pytest.approx(9.25e8)
    assert d["estimate"]["large"]


def test_override_round_trip_pet(
    catalogue: gcfg.ProtocolCatalogue, tmp_path: Path
) -> None:
    info = _by_rel(catalogue, "pet/smoke.yaml")
    out = tmp_path / "run" / "config.yaml"
    r = gcfg.compose(
        info,
        overrides={
            "pet.digitizer.energy_window_keV.0": "350",
            "pet.coincidence.multiples_policy": "keepIfAllAreGoods",
            "seed": "auto",
            "number_of_threads": "1",  # equal to the default: not a change
        },
        output_dir=str(tmp_path / "out"),
        write_to=out,
    )
    assert r.ok, r.errors
    cfg = load_config(out)
    assert cfg.modality_config.digitizer.energy_window_keV == (350.0, 750.0)
    assert cfg.modality_config.coincidence.multiples_policy == "keepIfAllAreGoods"
    assert cfg.seed == "auto"
    assert cfg.output_dir == str(tmp_path / "out")
    paths = {m["path"] for m in r.modified}
    assert paths == {
        "pet.digitizer.energy_window_keV",
        "pet.coincidence.multiples_policy",
        "seed",
    }
    text = out.read_text(encoding="utf-8")
    assert "# Modified from protocol default:" in text
    assert "pet.digitizer.energy_window_keV: [250.0, 750.0] -> [350, 750.0]" in text
    assert "provenance" in yaml.safe_load(text)  # provenance kept


def test_override_spect_macro_swap(
    catalogue: gcfg.ProtocolCatalogue, tmp_path: Path
) -> None:
    info = _by_rel(catalogue, "spect/smoke.yaml")
    r = gcfg.compose(
        info,
        overrides={
            "spect.collimator": "5MWB10",
            "spect.digitizer": "T99M_digitizersp20",
        },
        write_to=tmp_path / "c.yaml",
    )
    assert r.ok, r.errors
    macros = load_config(tmp_path / "c.yaml").modality_config.macros
    assert "SPECT/mac/5MWB10.mac" in macros
    assert "SPECT/mac/5MWB10_inveonHousing.mac" in macros
    assert "SPECT/mac/T99M_digitizersp20.mac" in macros
    assert "SPECT/mac/1MGP10.mac" not in macros
    assert macros[0] == "SPECT/mac/template_1MGP10.mac:44-62"  # line ranges kept


def test_validation_error_is_surfaced(catalogue: gcfg.ProtocolCatalogue) -> None:
    info = _by_rel(catalogue, "pet/smoke.yaml")
    r = gcfg.compose(info, overrides={"pet.digitizer.energy_window_keV.0": 900})
    assert not r.ok
    assert "high must be > low" in r.errors[0]
    assert "pet.digitizer.energy_window_keV.0" in r.field_errors
    ct = _by_rel(catalogue, "ct/air_scan.yaml")
    r = gcfg.compose(ct, overrides={"ct.source.theta_deg.1": 200})
    assert not r.ok and "theta_deg" in r.errors[0]
    assert "ct.source.theta_deg.1" in r.field_errors


def test_bad_form_values_and_readonly(catalogue: gcfg.ProtocolCatalogue) -> None:
    info = _by_rel(catalogue, "ct/air_scan.yaml")
    r = gcfg.compose(
        info,
        overrides={
            "ct.output.rebin": "2.5",
            "seed": "-1",
            "physics.physics_list": "X",
            "unknown": 1,
            "ct.source.axis_sign": "7",
        },
    )
    assert not r.ok
    assert set(r.field_errors) == {
        "ct.output.rebin",
        "seed",
        "physics.physics_list",
        "unknown",
        "ct.source.axis_sign",
    }


def test_yaml_editor_path(catalogue: gcfg.ProtocolCatalogue, tmp_path: Path) -> None:
    info = _by_rel(catalogue, "ct/air_scan.yaml")
    raw = yaml.safe_load(info.path.read_text(encoding="utf-8"))
    raw["ct"]["source"]["activity_Bq"] = 1000.0
    r = gcfg.compose(info, yaml_text=yaml.safe_dump(raw), write_to=tmp_path / "c.yaml")
    assert r.ok, r.errors
    assert [m["path"] for m in r.modified] == ["ct.source.activity_Bq"]
    assert "advanced editor" in r.yaml_text
    assert r.estimate["value"] == pytest.approx(1000.0)
    bad = gcfg.compose(info, yaml_text="name: [unclosed")
    assert not bad.ok and "invalid YAML" in bad.errors[0]
    other = gcfg.compose(info, yaml_text=yaml.safe_dump({**raw, "modality": "pet"}))
    assert not other.ok and "modality must stay" in other.errors[0]


def test_estimate_spect_needs_dry_run(catalogue: gcfg.ProtocolCatalogue) -> None:
    d = gcfg.protocol_detail(_by_rel(catalogue, "spect/smoke.yaml"))
    assert d["estimate"]["value"] is None
    assert "Dry run" in d["estimate"]["note"]


def test_default_config_roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    extra = tmp_path / "mine"
    (extra / "pet").mkdir(parents=True)
    roots = gcfg.default_config_roots([extra], None, cwd=tmp_path)
    assert roots[0] == extra.resolve()
    assert CONFIGS.resolve() in roots  # the checkout's configs/ (run_gui.py mode)
    env_root = tmp_path / "envroot"
    env_root.mkdir()
    roots = gcfg.default_config_roots([], str(env_root), cwd=tmp_path)
    assert roots[0] == env_root.resolve()
    assert gcfg.default_config_roots([tmp_path / "missing"], None, cwd=tmp_path) == [
        CONFIGS.resolve()
    ]


def test_explicit_path_registration(tmp_path: Path) -> None:
    cat = gcfg.ProtocolCatalogue([])
    assert cat.list("pet") == []
    src = (CONFIGS / "pet" / "smoke.yaml").read_text(encoding="utf-8")
    p = tmp_path / "mine.yaml"
    p.write_text(src, encoding="utf-8")
    info = cat.add_explicit(p)
    assert cat.get(info.id).path == p.resolve()
    bad = tmp_path / "bad.yaml"
    bad.write_text("just: text\n", encoding="utf-8")
    with pytest.raises(gcfg.ConfigError):
        cat.add_explicit(bad)


def test_header_comment() -> None:
    assert gcfg.header_comment("\n# one\n#two\nname: x\n# later\n") == "one\ntwo"


def test_legacy_status(tmp_path: Path) -> None:
    assert not gcfg.legacy_status(None, None)["valid"]
    assert not gcfg.legacy_status(str(tmp_path / "x"), "session")["valid"]
    assert not gcfg.legacy_status(str(tmp_path), "session")["valid"]
    (tmp_path / "PET" / "data").mkdir(parents=True)
    (tmp_path / "PET" / "data" / "GateMaterials.db").write_text("", encoding="utf-8")
    st = gcfg.legacy_status(str(tmp_path), "session")
    assert st["valid"] and st["found"] == ["PET"]
