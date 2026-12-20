"""T-CFG (SPECT): transcription and configurations against the legacy archive."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from inveon.core.configuration import load_config, verify_provenance
from inveon.spect.constants import (
    LEGACY_ROR_FIXTURES,
    MACRO_COMMANDS,
    PROTOCOL_MACROS,
    UNTRANSCRIBED_MACROS,
)
from inveon.spect.legacy import interpret

REPO = Path(__file__).resolve().parents[2]
CONFIGS = sorted((REPO / "configs" / "spect").rglob("*.yaml"))


def _expected(text: str, protocol: bool) -> list[tuple[int, str]]:
    """The transcription rules of inveon.spect.constants, re-implemented."""
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        s = line.split("#")[0].strip()
        if not s or not re.match(r"^/(gate|control)/", s):
            continue
        if "/vis/" in s or "verbose" in s.lower() or "/dump" in s or "describe" in s:
            continue
        if "setFileName" in s:
            continue
        if protocol and "/gate/physics/" in s and "SetCutInRegion" not in s:
            continue
        if not protocol and ("attachPhantomSD" in s or "attachCrystalSD" in s):
            continue
        out.append((i, " ".join(s.split())))
    return out


@pytest.mark.legacy
@pytest.mark.parametrize("key", sorted(MACRO_COMMANDS))
def test_transcription_matches_archive(key: str, legacy_dir: Path) -> None:
    text = (legacy_dir / key).read_text(encoding="latin-1")
    exp = _expected(text, key in PROTOCOL_MACROS)
    assert list(MACRO_COMMANDS[key]) == exp


@pytest.mark.legacy
def test_untranscribed_macros_are_absent_or_visual(legacy_dir: Path) -> None:
    for key, why in UNTRANSCRIBED_MACROS.items():
        exists = (legacy_dir / key).is_file()
        if "missing" in why:
            assert not exists, key
        else:
            assert exists, key


@pytest.mark.legacy
def test_ror_fixture_comments(legacy_dir: Path) -> None:
    for where, (ror, comment) in LEGACY_ROR_FIXTURES.items():
        key, line = comment.rsplit(":", 1)
        text = (legacy_dir / key).read_text(encoding="latin-1").splitlines()
        assert f"ROR({ror:g}mm)" in text[int(line) - 1], where


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: str(p.relative_to(REPO)))
def test_config_loads_and_interprets(path: Path) -> None:
    cfg = load_config(path, strict_modality=True)
    sc = cfg.modality_config
    m = interpret(*sc.macros, user_files=sc.user_files)
    assert m.volumes  # every config builds a model
    if "paper" in path.parts:
        text = path.read_text(encoding="utf-8")
        assert "PAPER-RECONSTRUCTED" in text or "ARCHIVE-RECONSTRUCTED" in text
        if "ARCHIVE-RECONSTRUCTED" in text:
            assert "not a shipped legacy macro" in text


@pytest.mark.legacy
@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: str(p.relative_to(REPO)))
def test_config_provenance(path: Path, legacy_dir: Path) -> None:
    cfg = load_config(path)
    assert verify_provenance(cfg, legacy_dir) == []


@pytest.mark.parametrize(
    "name",
    [
        "inveonSPECT_ror360.yaml",
        "calibration_1MGP10_ror30_co57.yaml",
        "calibration_5MWB10_ror30_co57.yaml",
    ],
)
def test_blocked_protocols_fail_with_q_files(name: str, tmp_path: Path) -> None:
    from inveon.spect.simulation import MissingLegacyInputError, SPECTSimulation

    cfg = load_config(REPO / "configs" / "spect" / name)
    s = SPECTSimulation(cfg, output_dir=tmp_path)
    with pytest.raises(
        MissingLegacyInputError, match=r"missing legacy input \(Q-FILES\)"
    ):
        s.build()


def test_user_files_unblock_a_protocol(tmp_path: Path) -> None:
    """A supplied replacement macro is interpreted like a shipped one."""
    import dataclasses

    from inveon.spect.simulation import SPECTSimulation

    src = tmp_path / "T99M_sphere.mac"
    src.write_text(
        "/gate/source/addSource tc\n"
        "/gate/source/tc/setActivity 1. MBq\n"
        "/gate/source/tc/gps/particle gamma\n"
        "/gate/source/tc/gps/energytype Mono\n"
        "/gate/source/tc/gps/monoenergy 140. keV\n"
        "/gate/source/tc/gps/type Point\n"
        "/gate/source/tc/gps/centre 0. 0. 0. mm\n"
        "/gate/source/tc/gps/angtype iso\n",
        encoding="utf-8",
    )
    dig = tmp_path / "T99M_digitizer.mac"
    dig.write_text(
        "\n".join(t for _, t in MACRO_COMMANDS["SPECT/mac/T99M_digitizersp20.mac"])
        + "\n",
        encoding="utf-8",
    )
    cfg = load_config(REPO / "configs" / "spect" / "inveonSPECT_ror360.yaml")
    sc = dataclasses.replace(
        cfg.modality_config,
        user_files={
            "SPECT/mac/T99M_sphere.mac": str(src),
            "SPECT/mac/T99M_digitizer.mac": str(dig),
        },
    )
    cfg = dataclasses.replace(cfg, modality_config=sc)
    s = SPECTSimulation(cfg, output_dir=tmp_path / "out")
    assert s.model.sources["tc"].params["activity_bq"].value == pytest.approx(1e6)
    assert s.chain is not None and s.chain.e_ref_kev == 140.0
    s.build()  # no Q-FILES error any more
