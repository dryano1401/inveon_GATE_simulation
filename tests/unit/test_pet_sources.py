"""T-SRC-*: PET-5 source planning (no Geant4)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from inveon.core.configuration import load_config
from inveon.pet.sources import (
    expected_primaries_per_run,
    fluor18_pdf,
    forbidden_solids,
    inside_tubes,
    plan_sources,
    sample_cylinder_minus,
    sample_fluor18_kinetic,
)

CONFIGS = Path(__file__).resolve().parents[2] / "configs" / "pet"


def test_fluor18_pdf_is_the_gate_polynomial() -> None:
    k = np.array([-0.1, 0.0, 0.2, 0.4, 0.633, 0.7])
    E = k + 0.511
    poly = 10.2088 * E**3 - 30.4551 * E**2 + 28.4376 * E - 7.9828
    expect = np.where((E >= 0.511) & (E <= 1.144), np.clip(poly, 0, 0.5209), 0.0)
    assert np.allclose(fluor18_pdf(k), expect)
    assert fluor18_pdf(np.array([0.2]))[0] > 0


def test_cylinder_minus_forbidden_solids_is_uniform_and_excludes_them() -> None:
    cfg = load_config(CONFIGS / "nemaiq.yaml")
    main = cfg.modality_config.sources[0]
    tubes = forbidden_solids("nemaiq", main.forbid)
    assert [t.name for t in tubes] == ["water_cylinder", "air_cylinder"]
    rng = np.random.default_rng(11)
    n = 200_000
    p = sample_cylinder_minus(
        rng, n, main.centre_mm, main.radius_mm, main.half_z_mm, tubes
    )
    assert p.shape == (n, 3)
    assert not inside_tubes(p, tubes).any()
    assert np.hypot(p[:, 0], p[:, 1]).max() <= 15.0
    assert p[:, 2].min() >= -5.0 and p[:, 2].max() <= 25.0
    # uniform over the allowed volume: fraction in the middle slab
    R, rf = 15.0, 4.0
    allowed = math.pi * R**2 * 30.0 - 2 * math.pi * rf**2 * 14.0
    frac = (math.pi * R**2 - 2 * math.pi * rf**2) * 14.0 / allowed
    mid = ((p[:, 2] > 7.5) & (p[:, 2] < 21.5)).mean()
    assert abs(mid - frac) < 4 * math.sqrt(frac * (1 - frac) / n)
    with pytest.raises(ValueError):
        forbidden_solids("nemaiq", ["lower"])  # daughter of Body: unsupported
    with pytest.raises(ValueError):
        forbidden_solids("nemaiq", ["nonexistent"])


def test_fluor18_sampling_matches_pdf() -> None:
    k = sample_fluor18_kinetic(np.random.default_rng(2), 200_000)
    assert k.min() >= 0 and k.max() <= 1.144 - 0.511
    hist, edges = np.histogram(k, bins=20, range=(0, 0.633))
    centres = 0.5 * (edges[1:] + edges[:-1])
    grid = np.linspace(0, 0.633, 20001)
    pdf = fluor18_pdf(grid)
    cdf = np.concatenate([[0], np.cumsum(0.5 * (pdf[1:] + pdf[:-1]) * np.diff(grid))])
    cdf /= cdf[-1]
    expect = np.diff(np.interp(edges, grid, cdf)) * len(k)
    chi2 = ((hist - expect) ** 2 / expect).sum()
    assert chi2 < 45.3  # chi2(19 dof) p = 0.001
    assert centres.size == 20


def test_plan_sources_nemaiq_writes_phase_space(tmp_path) -> None:
    import uproot

    cfg = load_config(CONFIGS / "nemaiq.yaml")
    pet = cfg.modality_config
    plans, files, conv = plan_sources(
        pet, legacy_dir=None, cache_dir=tmp_path, intervals_s=[(0.0, 0.001)], seed=5
    )
    assert files == []
    assert [p.kind for p in plans] == ["phsp"] + ["cylinder"] * 6
    assert sum(p.activity_Bq for p in plans) == pytest.approx(
        465400 + 210.7895 + 374.7394 + 843.1581 + 45.9074 + 93.6867 + 3384
    )
    main = conv["maincylinder"]
    expected = (
        465400 / (math.log(2) / 6586) * (1 - math.exp(-math.log(2) / 6586 * 0.001))
    )
    assert main["entries"] == math.ceil(expected + 8 * math.sqrt(expected) + 100)
    assert main["inside_forbidden_float32"] == 0
    with uproot.open(main["file"]) as f:
        assert f["PhaseSpace"].num_entries == main["entries"]
    with pytest.raises(ValueError, match="intervals_s"):
        plan_sources(pet, legacy_dir=None, cache_dir=tmp_path)


def test_expected_primaries_follow_f18_decay() -> None:
    cfg = load_config(CONFIGS / "nema_mouse_line.yaml")
    plans, _, _ = plan_sources(cfg.modality_config, legacy_dir=None, cache_dir=None)
    n = expected_primaries_per_run(plans, cfg.timing.intervals_s)
    lam = math.log(2) / 6586.0
    for i, v in enumerate(n):
        assert v == pytest.approx(
            925000 / lam * (math.exp(-lam * i) - math.exp(-lam * (i + 1)))
        )
    assert n[0] > n[-1]
    flat = expected_primaries_per_run(
        load_config_plans("smoke.yaml"), [(0.0, 0.01), (0.01, 0.02)]
    )
    assert flat == pytest.approx([1000.0, 1000.0])


def load_config_plans(name: str):
    cfg = load_config(CONFIGS / name)
    return plan_sources(cfg.modality_config, legacy_dir=None, cache_dir=None)[0]


def test_voxel_source_requires_legacy_dir() -> None:
    cfg = load_config(CONFIGS / "default.yaml")
    with pytest.raises(ValueError, match="legacy_dir"):
        plan_sources(cfg.modality_config, legacy_dir=None, cache_dir=None)
