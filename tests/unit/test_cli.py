"""CLI: help, info, validate-config, simulate dispatch, convert voxel."""

from __future__ import annotations

import json
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import numpy as np
import pytest
import yaml

from inveon.cli import EXIT_NOT_IMPLEMENTED, EXIT_OK, EXIT_USAGE, main
from inveon.core.compat import TESTED_OPENGATE_VERSIONS

# EXIT_NOT_IMPLEMENTED, EXIT_OK, EXIT_USAGE, main
from inveon.phantoms.voxel_io import write_gate_ascii_image


def test_help_exits_zero(capsys) -> None:
    with pytest.raises(SystemExit) as e:
        main(["--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    for cmd in ("info", "validate-config", "simulate", "convert"):
        assert cmd in out


def test_console_script_help() -> None:
    r = subprocess.run(
        [sys.executable, "-m", "inveon.cli", "simulate", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0 and "--dry-run" in r.stdout


def test_info(capsys) -> None:
    assert main(["info"]) == EXIT_OK
    out = capsys.readouterr().out
    installed = metadata.version("opengate")
    assert installed in TESTED_OPENGATE_VERSIONS
    assert f"opengate         {installed}\n" in out and "InveonMaterials.db" in out
    assert "tested opengate  " + ", ".join(TESTED_OPENGATE_VERSIONS) in out
    assert main(["info", "--json"]) == EXIT_OK
    info = json.loads(capsys.readouterr().out)
    assert info["opengate"] == installed
    assert info["opengate_core"] == metadata.version("opengate-core")
    assert info["opengate_is_tested_version"] is True


def test_validate_config(
    tmp_path: Path, minimal_config_dict, capsys, monkeypatch
) -> None:
    monkeypatch.delenv("INVEON_LEGACY_DIR", raising=False)
    good = tmp_path / "good.yaml"
    good.write_text(yaml.safe_dump(minimal_config_dict), encoding="utf-8")
    assert main(["validate-config", str(good)]) == EXIT_OK
    assert "OK: unit_test (pet), 10 run(s)" in capsys.readouterr().out
    # clean geometry is implemented for PET v1_1 but not for this variant (D-022)
    minimal_config_dict["geometry"]["mode"] = "clean"
    minimal_config_dict["pet"] = {"geometry_variant": "archive_2012_07"}
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(minimal_config_dict), encoding="utf-8")
    assert main(["validate-config", str(bad)]) == EXIT_USAGE
    assert "D-022" in capsys.readouterr().err
    assert main(["validate-config", str(tmp_path / "missing.yaml")]) == EXIT_USAGE


def test_simulate_not_implemented(
    tmp_path: Path, minimal_config_dict, capsys, monkeypatch
) -> None:
    # All three modalities are implemented now; emulate a missing modality
    # package by resolving the simulation class of a non-existent module.
    from inveon.core import simulation as simmod

    real = simmod.simulation_class_for
    monkeypatch.setattr(
        simmod, "simulation_class_for", lambda m: real(f"{m}_not_installed")
    )
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(minimal_config_dict), encoding="utf-8")
    assert (
        main(["simulate", "pet", "--config", str(p), "--dry-run"])
        == EXIT_NOT_IMPLEMENTED
    )
    assert "not implemented yet" in capsys.readouterr().err


def test_simulate_modality_mismatch(
    tmp_path: Path, minimal_config_dict, capsys
) -> None:
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(minimal_config_dict), encoding="utf-8")
    assert main(["simulate", "ct", "--config", str(p), "--dry-run"]) == EXIT_USAGE
    assert "configuration modality is 'pet'" in capsys.readouterr().err


def test_convert_voxel(tmp_path: Path, capsys) -> None:
    data = np.arange(24, dtype=np.int32).reshape(2, 3, 4)
    src = write_gate_ascii_image(tmp_path / "v.gate", data, (1, 1, 2))
    out = tmp_path / "v.mhd"
    assert (
        main(["convert", "voxel", str(src), str(out), "--centre", "0", "0", "10"])
        == EXIT_OK
    )
    summary = json.loads(capsys.readouterr().out)
    assert summary["shape_xyz"] == [4, 3, 2]
    assert summary["origin_mm"] == [-1.5, -1.0, 9.0]
    assert out.is_file()
    assert main(["convert", "voxel", str(tmp_path / "nope.gate"), str(out)]) == 1


def test_cli_output_survives_cp1252_console(tmp_path: Path) -> None:
    """`inveon info` under a cp1252 console encoding (Windows default)."""
    import os

    env = dict(os.environ, PYTHONIOENCODING="cp1252")
    r = subprocess.run(
        [sys.executable, "-m", "inveon.cli", "info"],
        capture_output=True,
        check=False,
        env=env,
        cwd=tmp_path,
    )
    assert r.returncode == 0, r.stderr
    r.stdout.decode("cp1252")  # everything printed is cp1252-encodable
