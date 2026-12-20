"""T-SRC-SPEC / T-SRC-FORBID for the SPECT sources (SP-6, F-SP7, F-SP10)."""

from __future__ import annotations

import numpy as np
import pytest
from scipy import stats

from inveon.phantoms.spect_phantoms import (
    ARCHIVE_TC99M_UNIFORM_CYLINDER,
    PAPER_TC99M_SPHERE,
    forbid_partition,
    locate,
)
from inveon.spect.legacy import interpret
from inveon.spect.sources import (
    add_sources,
    gps_user_histogram_components,
    sample_gps_user_histogram,
)

HEAD = "SPECT/mac/template_1MGP10.mac:44-62"
NEMA_IQ = (
    "SPECT/mac/NEMA_NU_4_IQ_SOURCE_part1.mac",
    "SPECT/mac/NEMA_NU_4_IQ_SOURCE_part2.mac",
)
SPECTIQ = ("SPECT/mac/SPECTIQ_part1.mac", "SPECT/mac/SPECTIQ_part2.mac")


def _sim():
    import opengate

    from inveon.core.materials import register_materials

    sim = opengate.Simulation()
    register_materials(sim)
    return sim


def test_i123_hist_discrete_lines() -> None:
    m = interpret(HEAD, "SPECT/mac/I123_hist.mac")
    (spec,) = m.sources.values()
    pts = [c.value for c in spec.histpoints]
    energies = sorted({e for e, w in pts if w > 0})
    assert energies == pytest.approx(
        [27.202, 27.472, 30.944, 30.995, 158.97, 346.35, 440.02, 505.33, 528.96, 538.54]
    )
    sim = _sim()
    (rec,) = add_sources(sim, m, histogram_semantics="discrete")
    assert rec.activity_bq == pytest.approx(3 * 37000)
    (sub,) = rec.sub_sources
    assert all(lo == hi for lo, hi, _ in sub["energy_kev"])
    assert sum(w for *_, w in sub["energy_kev"]) == pytest.approx(
        sum(w for _, w in pts)
    )
    src = sim.source_manager.get_source(sub["name"])  # opengate source object
    assert src.energy.type == "spectrum_discrete"
    assert sum(src.energy.spectrum_weights) == pytest.approx(1.0)


def test_gps_9_4_semantics_smears_the_irregular_pair() -> None:
    """F-SP7: in Geant4 9.4 storage order the 30.995 keV weight is spread over
    [30.944, 30.995] (I123_hist.mac:63-64); the 528.96 pair stays discrete."""
    m = interpret(HEAD, "SPECT/mac/I123_hist.mac")
    pts = [c.value for c in next(iter(m.sources.values())).histpoints]
    comps = gps_user_histogram_components(pts, "geant4_9.4")
    band = [c for c in comps if not c.discrete]
    assert len(band) == 1
    assert (band[0].lo_kev, band[0].hi_kev) == pytest.approx((30.944, 30.995))
    assert band[0].weight == pytest.approx(0.0135856)
    assert any(c.discrete and c.lo_kev == pytest.approx(528.96) for c in comps)
    # Geant4 11 sorted storage gives the opposite result for the 528.96 pair
    c11 = gps_user_histogram_components(pts, "geant4_11")
    band11 = [c for c in c11 if not c.discrete]
    assert [(round(c.lo_kev, 3), round(c.hi_kev, 3)) for c in band11] == [
        (505.33, 528.96)
    ]


def test_gps_sampler_matches_components_chi2() -> None:
    m = interpret(HEAD, "SPECT/mac/I123_hist.mac")
    pts = [c.value for c in next(iter(m.sources.values())).histpoints]
    comps = gps_user_histogram_components(pts, "geant4_9.4")
    rng = np.random.default_rng(2024)
    n = 1_000_000
    e = sample_gps_user_histogram(pts, n, rng, "geant4_9.4")
    wsum = sum(c.weight for c in comps)
    obs, exp = [], []
    for c in comps:
        if c.discrete:
            sel = np.isclose(e, c.lo_kev, atol=1e-9, rtol=0)
        else:
            sel = (e > c.lo_kev + 1e-9) & (e < c.hi_kev - 1e-9)
        obs.append(int(sel.sum()))
        exp.append(n * c.weight / wsum)
    assert sum(obs) == pytest.approx(n, abs=n * 1e-4)
    chi2 = sum((o - x) ** 2 / x for o, x in zip(obs, exp, strict=True))
    p = stats.chi2.sf(chi2, len(obs) - 1)
    assert p > 1e-3
    # inside the band the distribution is uniform (KS)
    b = next(c for c in comps if not c.discrete)
    sel = e[(e > b.lo_kev + 1e-9) & (e < b.hi_kev - 1e-9)]
    assert (
        stats.kstest(sel, stats.uniform(b.lo_kev, b.hi_kev - b.lo_kev).cdf).pvalue
        > 1e-3
    )


def test_i123_sphere_eight_sources_at_full_activity() -> None:
    """F-SP10: setIntensity ignored, every line at 30 uCi."""
    m = interpret(HEAD, "SPECT/mac/I123_sphere.mac")
    sim = _sim()
    recs = add_sources(sim, m)
    assert len(recs) == 8
    assert all(r.activity_bq == pytest.approx(30 * 37000) for r in recs)
    assert all(any("setIntensity" in n for n in r.notes) for r in recs)


@pytest.mark.parametrize(
    ("macros", "allowed"),
    [
        (NEMA_IQ, {"upper": 17577.21, "upper_top": 2120.58}),
        (SPECTIQ, {"upper": 3031.73, "upper_top": 363.68, "world": 3636.79}),
    ],
)
def test_forbid_partition_volumes(macros, allowed) -> None:
    m = interpret(HEAD, *macros)
    spec = m.sources["maincylinder"]
    regions = forbid_partition(m, spec)
    got = {r.volume: r.volume_mm3 for r in regions if not r.forbidden}
    assert got == pytest.approx(allowed, abs=0.01)
    assert {r.volume for r in regions if r.forbidden} == {
        "water_cylinder",
        "air_cylinder",
    }
    assert sum(r.fraction for r in regions) == pytest.approx(1.0, abs=1e-12)
    assert all(r.fraction == 0 for r in regions if r.forbidden)


@pytest.mark.parametrize("macros", [NEMA_IQ, SPECTIQ])
def test_forbid_emulation_mc(macros) -> None:
    """Zero emission in forbidden solids; total activity preserved (T-SRC-FORBID).

    Points are drawn uniformly in the source cylinder, located with the
    navigator emulation, and rejected if forbidden (GATE re-samples). The
    located fractions must match the partition the confined sub-sources use
    (Poisson 4 sigma), and the sub-source activities sum to the source activity.
    """
    m = interpret(HEAD, *macros)
    spec = m.sources["maincylinder"]
    r = float(spec.params["radius_mm"].value)
    hz = float(spec.params["halfz_mm"].value)
    c = np.asarray(spec.params["centre_mm"].value, dtype=float)
    rng = np.random.default_rng(99)
    n = 400_000
    rr = r * np.sqrt(rng.random(n))
    ph = 2 * np.pi * rng.random(n)
    pts = np.stack([rr * np.cos(ph), rr * np.sin(ph), rng.uniform(-hz, hz, n)], 1) + c
    loc = locate(m, pts)
    forb = {str(f.value) for f in spec.forbid}
    kept = loc[~np.isin(loc, list(forb))]
    regions = {x.volume: x for x in forbid_partition(m, spec)}
    for name, reg in regions.items():
        k = int(np.count_nonzero(kept == name))
        if reg.forbidden:
            assert k == 0
            continue
        exp = reg.fraction * len(kept)
        assert abs(k - exp) < 4 * np.sqrt(exp)
    sim = _sim()
    recs = {x.name: x for x in add_sources(sim, m)}
    rec = recs["maincylinder"]
    subs = rec.sub_sources
    assert sum(s["activity_bq"] for s in subs) == pytest.approx(rec.activity_bq)
    assert {s["confine"] for s in subs} == {
        v for v, x in regions.items() if not x.forbidden
    }
    assert not ({s["confine"] for s in subs} & forb)


def test_paper_tc99m_sphere_constants() -> None:
    d = PAPER_TC99M_SPHERE
    assert d["activity_bq"] == pytest.approx(200e-6 * 3.7e10)
    assert d["energy_kev"] == 140.0
    assert d["radius_mm"] == 3.91
    # 250 uL sphere
    assert 4 / 3 * np.pi * d["radius_mm"] ** 3 == pytest.approx(250.0, rel=0.01)


#: The GPS block quoted in the development archive
#: (T99M_UNIFORM_CYLINDER_SPECIFICATION.DOC, "Actual Macro"), comments dropped.
ARCHIVE_UNIFORM_CYLINDER_BLOCK = """\
/gate/source/addSource T99M
/gate/source/T99M/setActivity 0.00020 Ci
/gate/source/T99M/gps/particle gamma
/gate/source/T99M/gps/energytype Mono
/gate/source/T99M/gps/monoenergy 140 keV
/gate/source/T99M/gps/type Volume
/gate/source/T99M/gps/shape Cylinder
/gate/source/T99M/gps/radius 1.28 cm
/gate/source/T99M/gps/centre 0. 0. 0. cm
/gate/source/T99M/gps/halfz 2.54 cm
/gate/source/T99M/gps/angtype iso
"""


def test_archive_uniform_cylinder_constants() -> None:
    d = ARCHIVE_TC99M_UNIFORM_CYLINDER
    assert "not a shipped legacy macro" in str(d["label"])
    assert d["activity_bq"] == pytest.approx(7.4e6)
    assert d["energy_kev"] == 140.0
    assert (d["radius_mm"], d["halfz_mm"]) == (12.8, 25.4)
    assert d["centre_mm"] == (0.0, 0.0, 0.0)


def _gps_cylinder_source(sim, name):
    src = sim.source_manager.get_source(name)
    p = src.position
    return (
        p.type,
        p.radius,
        p.dz,
        tuple(p.translation),
        src.energy.type,
        src.energy.mono,
        src.direction.type,
        src.activity,
        src.particle,
    )


def test_archive_uniform_cylinder_matches_the_legacy_gps_block(tmp_path) -> None:
    """The reconstructed source equals what the interpreter builds from the
    quoted GPS block (same legacy GPS Volume/Cylinder semantics)."""
    import opengate

    mac = tmp_path / "T99M_uniform_cylinder.mac"
    mac.write_text(ARCHIVE_UNIFORM_CYLINDER_BLOCK, encoding="latin-1")
    key = "SPECT/mac/T99M_uniform_cylinder_archive.mac"
    m = interpret(HEAD, key, user_files={key: mac})
    sim_legacy = _sim()
    (rec_legacy,) = add_sources(sim_legacy, m)
    sim_archive = _sim()
    (rec,) = add_sources(
        sim_archive, interpret(HEAD), paper_sources=["tc99m_uniform_cylinder"]
    )
    assert "development archive" in rec.origin
    assert rec.activity_bq == pytest.approx(rec_legacy.activity_bq)
    (sub,) = rec.sub_sources
    (sub_legacy,) = rec_legacy.sub_sources
    got = _gps_cylinder_source(sim_archive, sub["name"])
    want = _gps_cylinder_source(sim_legacy, sub_legacy["name"])
    assert got == want
    mm, keV = opengate.g4_units.mm, opengate.g4_units.keV
    assert got[:3] == ("cylinder", 12.8 * mm, 25.4 * mm)
    assert got[4:7] == ("mono", 140 * keV, "iso")
