"""CT-1/CT-3 volume trees (pure data; no Geant4)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from inveon.core.configuration import load_config
from inveon.ct.geometry import (
    PIXEL_VOLUME,
    detector_volume_specs,
    phantom_volume_specs,
    resolve_legacy_path,
    sensitive_half_extent_mm,
)

CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs" / "ct"


def _ct(name: str):
    return load_config(CONFIG_DIR / f"{name}.yaml").modality_config


def test_as_written_tree_125mm() -> None:
    det = _ct("as_shipped").detector
    specs = {s.name: s for s in detector_volume_specs(det)}
    assert list(specs) == ["CTscanner", "module", "cluster", PIXEL_VOLUME]
    assert specs["CTscanner"].translation_mm == (0.0, 0.0, 125.0)
    assert specs["module"].material == "Silicon" and not specs["module"].sensitive
    assert specs["cluster"].size_mm == (10.1376, 6.7584, 1.0)
    px = specs[PIXEL_VOLUME]
    assert px.mother == "cluster" and px.sensitive and px.material == "Silicon"
    assert px.size_mm == (10.1376, 6.7584, 1.0)
    assert [s.name for s in detector_volume_specs(det) if s.sensitive] == [PIXEL_VOLUME]
    assert sensitive_half_extent_mm(det) == pytest.approx((5.0688, 3.3792))


def test_full_extent_tree_125mm() -> None:
    det = _ct("default").detector  # model default, D-007
    specs = {s.name: s for s in detector_volume_specs(det)}
    assert list(specs) == ["CTscanner", "module", PIXEL_VOLUME]
    assert specs[PIXEL_VOLUME].mother == "module"
    assert specs[PIXEL_VOLUME].size_mm == pytest.approx((101.376, 67.584, 1.0))


def test_as_written_tree_165mm() -> None:
    det = dataclasses.replace(_ct("165mm").detector, extent="as_written")
    specs = {s.name: s for s in detector_volume_specs(det)}
    assert specs["CTscanner"].translation_mm == (0.0, 0.0, 165.0)
    assert specs[PIXEL_VOLUME].size_mm == (13.5168, 13.5168, 1.0)
    full = {s.name: s for s in detector_volume_specs(_ct("165mm").detector)}
    assert full[PIXEL_VOLUME].size_mm == pytest.approx((135.168, 135.168, 1.0))


def test_phantom_tree() -> None:
    specs = phantom_volume_specs(_ct("default").phantom)
    assert [(s.name, s.mother) for s in specs] == [
        ("Phantom_rotate", "world"),
        ("Phantom", "Phantom_rotate"),
    ]
    assert specs[0].rotation == ((0.0, 1.0, 0.0), 90.0) and specs[0].size_mm == (
        100.0,
        100.0,
        100.0,
    )
    assert specs[1].rotation == ((0.0, 0.0, 1.0), 30.0) and specs[1].size_mm == (
        40.0,
        40.0,
        80.0,
    )
    assert specs[0].material is None and specs[1].material is None  # legacy default
    assert phantom_volume_specs(_ct("air_scan").phantom) == []


def test_resolve_legacy_path(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("INVEON_LEGACY_DIR", str(tmp_path))
    assert resolve_legacy_path("CT/data/x.raw") == tmp_path / "CT" / "data" / "x.raw"
    assert resolve_legacy_path(str(tmp_path / "a")) == tmp_path / "a"
