"""L2 Monte-Carlo checks of the CT model (VALIDATION_PLAN: T-SRC-SPEC, T-SRC-DIR,
V-SMOKE-CT, V-CT-FLAT, V-CT-ATT, V-CT-MAG).

Each ``check_*`` function runs one small opengate simulation (in a
subprocess, ``start_new_process=True``) from a YAML configuration plus
explicit overrides, analyses it, and returns a dict with the measured
numbers, the expectation, the fixed acceptance criterion of
``project/VALIDATION_PLAN.md`` and ``passed``. Criteria are constants of
this module and are never adapted to results.

Scoring: a ``PhaseSpaceActor`` records particles *entering* a volume
(``CTscanner`` for detector-plane fluence, or a thin ``probe`` box for the
source checks). A photon is counted as an **unscattered primary** if
``TrackID == 1``, its kinetic energy equals its vertex energy (no Compton)
and its straight back-projection to the source plane lands inside the
focal spot (+1e-4 mm), which excludes Rayleigh scattering by more than
~1e-6 rad.

Test objects used here (``phantom.type: test_object``) are validation
objects, **not part of the legacy model**.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from inveon.core import units
from inveon.core.configuration import SimulationConfig, config_from_dict

__all__ = [
    "CRITERIA",
    "build_config",
    "check_attenuation",
    "check_common_object",
    "check_flat_field",
    "check_magnification",
    "check_source",
    "flat_field_profile",
    "run_with_phase_space",
]

#: Fixed acceptance criteria (VALIDATION_PLAN.md).
CRITERIA = {
    "T-SRC-SPEC": "chi2 p > 0.001 at >= 1e6 samples (1 keV bins)",
    "T-SRC-DIR": "theta <= theta_max exactly; uniform in cos(theta) KS p > 0.001; axis sign as configured",
    "V-CT-FLAT": "flat field within the cone and counts vs solid-angle estimate within 5 %; "
    "edge at r = SDD tan(theta_max) (within 1 binned pixel)",
    "V-CT-ATT": "primary transmission vs spectrum-weighted Beer-Lambert (NIST mu) within 5 %",
    "V-CT-MAG": "edge of a known object projects with magnification SDD/SOD within 1 pixel (binned)",
    "V-MM": "common-object position consistent with the modality's own geometry within 1 mm",
}
P_MIN = 1e-3
REL_TOL_5PC = 0.05

PS_ATTRIBUTES = [
    "EventID",
    "TrackID",
    "KineticEnergy",
    "TrackVertexKineticEnergy",
    "PrePosition",
    "PreDirection",
    "ParticleName",
]


def _set(d: dict[str, Any], dotted: str, value: Any) -> None:
    keys = dotted.split(".")
    cur = d
    for k in keys[:-1]:
        cur = cur[k]
    cur[keys[-1]] = value


def build_config(
    yaml_path: str | Path,
    *,
    output_dir: str | Path,
    seed: int,
    activity_Bq: float | None = None,
    overrides: dict[str, Any] | None = None,
    name_suffix: str = "val",
) -> SimulationConfig:
    """Load a CT YAML, apply dotted-key overrides, drop provenance of changed keys."""
    d = yaml.safe_load(Path(yaml_path).read_text(encoding="utf-8"))
    d = copy.deepcopy(d)
    d["name"] = f"{d['name']}_{name_suffix}"
    d["seed"] = int(seed)
    d["output_dir"] = str(output_dir)
    if activity_Bq is not None:
        _set(d, "ct.source.activity_Bq", float(activity_Bq))
    for k, v in (overrides or {}).items():
        _set(d, k, v)
    changed = set(overrides or {}) | (
        {"ct.source.activity_Bq"} if activity_Bq else set()
    )
    d["provenance"] = [
        p
        for p in d.get("provenance", [])
        if not any(
            p["key"] == c
            or p["key"].startswith(c + ".")
            or c.startswith(p["key"] + ".")
            for c in changed
        )
    ]
    return config_from_dict(d)


def run_with_phase_space(
    cfg: SimulationConfig,
    *,
    attach_to: str = "CTscanner",
    probe: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run :class:`~inveon.ct.simulation.CTSimulation` with a phase-space scorer.

    ``probe = {"z_mm": z, "size_mm": [x, y, t], "material": m}`` adds a thin
    box in the world (validation scorer) and attaches the scorer to it.
    Returns the phase-space arrays, the run result and the output dir.
    """
    from inveon.core.geometry import add_box
    from inveon.ct.simulation import CTSimulation

    sim = CTSimulation(cfg, verbose_level="WARNING")
    sim.build()
    if probe is not None:
        add_box(
            sim.sim,
            "probe",
            probe["size_mm"],
            translation_mm=(0.0, 0.0, probe["z_mm"]),
            material=probe.get("material", "Vacuum"),
        )
        attach_to = "probe"
    ps = sim.sim.add_actor("PhaseSpaceActor", "PhaseSpace")
    ps.attached_to = attach_to
    ps.attributes = list(PS_ATTRIBUTES)
    ps.output_filename = "phase_space.root"
    result = sim.run(start_new_process=True)
    data = read_phase_space(Path(cfg.output_dir) / "phase_space.root")
    return {
        "ps": data,
        "result": result,
        "output_dir": Path(cfg.output_dir),
        "sim": sim,
    }


def read_phase_space(path: Path) -> dict[str, np.ndarray]:
    import uproot

    with uproot.open(path) as f:
        a = f["PhaseSpace"].arrays(library="np")
    out = {k: a[k] for k in ("EventID", "TrackID")}
    out["E_keV"] = a["KineticEnergy"] / units.keV
    out["E0_keV"] = a["TrackVertexKineticEnergy"] / units.keV
    out["pos"] = (
        np.stack([a["PrePosition_X"], a["PrePosition_Y"], a["PrePosition_Z"]], axis=1)
        / units.mm
    )
    out["dir"] = np.stack(
        [a["PreDirection_X"], a["PreDirection_Y"], a["PreDirection_Z"]], axis=1
    )
    out["particle"] = a["ParticleName"]
    return out


def unscattered_primary_mask(
    ps: dict[str, np.ndarray],
    centre_mm: tuple[float, float, float],
    half_mm: tuple[float, float],
    tol_mm: float = 1e-4,
) -> np.ndarray:
    """Primary photons that reached the scorer without any interaction."""
    pos, d = ps["pos"], ps["dir"]
    gamma = np.array([str(p) == "gamma" for p in ps["particle"]])
    t = (centre_mm[2] - pos[:, 2]) / d[:, 2]
    bx = pos[:, 0] + t * d[:, 0] - centre_mm[0]
    by = pos[:, 1] + t * d[:, 1] - centre_mm[1]
    in_spot = (np.abs(bx) <= half_mm[0] + tol_mm) & (np.abs(by) <= half_mm[1] + tol_mm)
    return gamma & (ps["TrackID"] == 1) & (ps["E_keV"] == ps["E0_keV"]) & in_spot


def _n_events(result: Any) -> int:
    return int(result.manifest["digitizer"]["generated_events"])


# --------------------------------------------------------------------- checks
def check_source(cfg: SimulationConfig, probe_z_mm: float) -> dict[str, Any]:
    """T-SRC-SPEC and T-SRC-DIR from photons entering a thin vacuum probe.

    Use a world of Vacuum so that the photons reach the probe unscattered.
    """
    from scipy.stats import chisquare, kstest

    from inveon.ct.sources import load_source_spectrum

    src = cfg.modality_config.source
    run = run_with_phase_space(
        cfg,
        probe={
            "z_mm": probe_z_mm,
            "size_mm": [200.0, 200.0, 0.1],
            "material": "Vacuum",
        },
    )
    ps = run["ps"]
    # first crossing of the primary photon in each event (later crossings are
    # photons scattered back from the detector)
    prim = np.flatnonzero(ps["TrackID"] == 1)
    _, idx = np.unique(ps["EventID"][prim], return_index=True)
    first = prim[np.sort(idx)]
    E, d, pos = ps["E_keV"][first], ps["dir"][first], ps["pos"][first]
    n_ev = _n_events(run["result"])
    spec = load_source_spectrum(src)
    edges = np.arange(np.floor(src.emin_keV), np.ceil(src.emax_keV) + 1.0)
    h, _ = np.histogram(E, edges)
    p = spec.bin_probabilities(edges)
    expected = p * h.sum()
    m = expected >= 5
    chi2 = chisquare(h[m], expected[m] * h[m].sum() / expected[m].sum())
    sign = src.axis_sign
    cos_axis = sign * d[:, 2]
    cmin = np.cos(np.deg2rad(src.theta_deg[1]))
    cmax = np.cos(np.deg2rad(src.theta_deg[0]))
    ks = kstest(cos_axis, "uniform", args=(cmin, cmax - cmin))
    phi = np.arctan2(d[:, 1], d[:, 0]) % (2 * np.pi)
    ks_phi = kstest(phi / (2 * np.pi), "uniform")
    # focal spot: back-project to the source plane
    t = (src.centre_mm[2] - pos[:, 2]) / d[:, 2]
    bx = pos[:, 0] + t * d[:, 0]
    by = pos[:, 1] + t * d[:, 1]
    hx, hy = src.focal_spot_half_mm
    ks_x = kstest((bx + hx) / (2 * hx), "uniform")
    ks_y = kstest((by + hy) / (2 * hy), "uniform")
    res = {
        "n_events": n_ev,
        "n_scored": int(first.size),
        "detector_singles": int(run["result"].manifest["digitizer"]["singles"]),
        "spectrum": {
            "chi2": float(chi2.statistic),
            "dof": int(m.sum() - 1),
            "p": float(chi2.pvalue),
            "mean_keV_measured": float(E.mean()),
            "mean_keV_expected": spec.mean_energy_keV(),
            "min_keV": float(E.min()),
            "max_keV": float(E.max()),
            "criterion": CRITERIA["T-SRC-SPEC"],
            "passed": bool(
                chi2.pvalue > P_MIN
                and first.size >= 10**6
                and E.min() >= src.emin_keV
                and E.max() <= src.emax_keV
            ),
        },
        "direction": {
            "axis_sign": sign,
            "fraction_towards_axis": float(np.mean(cos_axis > 0)),
            "cos_min_measured": float(cos_axis.min()),
            "cos_min_allowed": float(cmin),
            "ks_cos_p": float(ks.pvalue),
            "ks_phi_p": float(ks_phi.pvalue),
            "criterion": CRITERIA["T-SRC-DIR"],
            "passed": bool(
                np.all(cos_axis >= cmin - 1e-12)
                and ks.pvalue > P_MIN
                and ks_phi.pvalue > P_MIN
            ),
        },
        "focal_spot": {
            "max_abs_x_mm": float(np.abs(bx).max()),
            "max_abs_y_mm": float(np.abs(by).max()),
            "ks_x_p": float(ks_x.pvalue),
            "ks_y_p": float(ks_y.pvalue),
            "passed": bool(
                np.abs(bx).max() <= hx + 1e-6
                and np.abs(by).max() <= hy + 1e-6
                and ks_x.pvalue > P_MIN
                and ks_y.pvalue > P_MIN
            ),
        },
    }
    return res


def _detector_geometry(cfg: SimulationConfig) -> dict[str, float]:
    ct = cfg.modality_config
    zdet = ct.detector.scanner_translation_mm[2]
    zsrc = ct.source.centre_mm[2]
    entrance = zdet - 0.5 * ct.detector.scanner_size_mm[2]
    return {
        "sod_mm": -zsrc,
        "sdd_mm": zdet - zsrc,
        "entrance_mm": entrance - zsrc,
        "half_x_mm": 0.5 * ct.detector.scanner_size_mm[0],
        "half_y_mm": 0.5 * ct.detector.scanner_size_mm[1],
    }


def _counts_image(output_dir: Path) -> np.ndarray:
    import itk

    img = itk.imread(str(output_dir / "ct_counts.mha"))
    return itk.array_from_image(img)[0]


#: V-CT-FLAT profile binning: target expected relative statistical error per
#: radial bin (Poisson, ``1/sqrt(E_k)``), i.e. at least 1e4 expected counts per bin.
FLAT_BIN_REL_STAT = 0.01
#: Fewer bins than this at the target statistics: the profile check is
#: under-powered and V-CT-FLAT is reported as not passed (never skipped).
FLAT_MIN_BINS = 5


def flat_field_profile(
    image: np.ndarray,
    pitch_mm: float,
    sdd_mm: float,
    r_max_mm: float,
    rel_stat: float = FLAT_BIN_REL_STAT,
) -> dict[str, Any]:
    """Radial flat-field profile in annuli of equal *expected* counts.

    Binning rule (fixed before any deviation is computed, and depending only on
    the expected statistics):

    1. Region: pixels whose centre lies at ``r < r_max_mm`` (for V-CT-FLAT
       ``0.9 min(R, half_x, half_y)``, a geometric cut).
    2. Expectation under the model: ``E_i = C cos^3θ_i / Σ cos^3θ``, with ``C``
       the total counts in the region (the only quantity taken from the data;
       it does not depend on the shape of the profile).
    3. Number of bins ``n = floor(C rel_stat^2)``; annulus edges split the
       cumulative expectation, sorted by pixel radius, into ``n`` equal parts
       (pixels at the same radius stay in one annulus). ``n`` is reduced until
       every annulus has ``E_k >= 1 / rel_stat^2``, i.e. an expected relative
       statistical error ``1/sqrt(E_k) <= rel_stat`` (1 % by default).
       No annulus is ever dropped.

    Each annulus is compared as ``ratio_k = C_k / E_k`` (the model is averaged
    over the pixels of the annulus, not evaluated at its centre); ``sigma_k =
    sqrt(C_k) / E_k`` is the measured Poisson error next to the expected
    ``1/sqrt(E_k)``. The normalisation (``Σ ratio_k E_k = C``) is shared by all
    bins; its own error is ``1/sqrt(C)``.
    """
    from inveon.analysis.ct_profiles import flat_field_model, pixel_centres

    ny, nx = image.shape
    X, Y = pixel_centres(nx, ny, pitch_mm, pitch_mm)
    r = np.hypot(X, Y).ravel()
    counts = np.asarray(image, dtype=float).ravel()
    region = r < r_max_mm
    r, counts = r[region], counts[region]
    model = flat_field_model(r, sdd_mm)
    c_tot = float(counts.sum())
    norm_px = c_tot / float(model.sum()) if c_tot > 0 else float("nan")
    expected_px = model * norm_px  # counts per pixel expected under the model
    min_expected = 1.0 / rel_stat**2
    order = np.argsort(r, kind="stable")
    r_sorted = r[order]
    cum = np.cumsum(expected_px[order])
    n_bins = int(np.floor(c_tot / min_expected)) if c_tot > 0 else 0
    edges = np.array([0.0, r_max_mm])
    exp_k = np.array([c_tot])
    while n_bins >= 1:
        targets = c_tot * np.arange(1, n_bins) / n_bins
        j = np.searchsorted(cum, targets)  # first pixel at/after the split
        inner_edges = 0.5 * (r_sorted[np.maximum(j - 1, 0)] + r_sorted[j])
        edges = np.concatenate([[0.0], inner_edges, [r_max_mm]])
        idx = np.digitize(r, edges) - 1
        exp_k = np.bincount(idx, weights=expected_px, minlength=n_bins)
        if np.all(np.diff(edges) > 0) and exp_k.min() >= min_expected:
            break
        n_bins -= 1
    if n_bins < 1:
        n_bins = 1
        edges = np.array([0.0, r_max_mm])
        exp_k = np.array([c_tot])
    idx = np.digitize(r, edges) - 1
    c_k = np.bincount(idx, weights=counts, minlength=n_bins)
    npx = np.bincount(idx, minlength=n_bins)
    r_mean = np.bincount(idx, weights=r * expected_px, minlength=n_bins) / exp_k
    ratio = c_k / exp_k
    sigma = np.sqrt(c_k) / exp_k
    exp_rel = 1.0 / np.sqrt(exp_k)
    dev = np.abs(ratio - 1.0)
    worst = int(np.argmax(dev))
    return {
        "norm_counts_per_pixel_on_axis": norm_px,
        "total_counts": c_tot,
        "rel_stat_target": rel_stat,
        "n_bins": n_bins,
        "edges_mm": edges,
        "r_mean_mm": r_mean,
        "n_pixels": npx,
        "counts": c_k,
        "expected_counts": exp_k,
        "ratio": ratio,
        "ratio_sigma": sigma,
        "expected_rel_sigma": exp_rel,
        "max_abs_dev": float(dev.max()),
        "worst_bin": worst,
        "worst_bin_sigma": float(sigma[worst]),
        "max_expected_rel_sigma": float(exp_rel.max()),
        "max_measured_sigma": float(sigma.max()),
    }


def check_flat_field(cfg: SimulationConfig, rebin: int = 16) -> dict[str, Any]:
    """V-CT-FLAT on an air scan (``phantom.type: none``, ``extent: full``).

    The flat-field part compares the rebinned counts image with the ``cos^3θ``
    point-source model in radial annuli of equal expected counts inside
    ``r < 0.9 min(R, half_x, half_y)`` (:func:`flat_field_profile`): every
    annulus has an expected relative statistical error <= ``FLAT_BIN_REL_STAT``
    (1 %), so the fixed 5 % limit on ``max |ratio - 1|`` is a >= 5 sigma test
    in every bin. The bin layout depends only on the expected statistics, never
    on the measured deviations, and no annulus is excluded. With fewer than
    ``FLAT_MIN_BINS`` annuli the run is under-powered and is reported as not
    passed (``profile_underpowered``).
    """
    from inveon.analysis.ct_attenuation import spectrum_primary_transmission
    from inveon.analysis.ct_profiles import (
        cone_acceptance,
        cone_edge_radius,
        flat_field_model,
        radial_profile,
    )
    from inveon.ct.projections import rebin as rebin_image
    from inveon.ct.sources import load_source_spectrum

    ct = cfg.modality_config
    g = _detector_geometry(cfg)
    run = run_with_phase_space(cfg, attach_to="CTscanner")
    ps, n_ev = run["ps"], _n_events(run["result"])
    prim = unscattered_primary_mask(
        ps, ct.source.centre_mm, ct.source.focal_spot_half_mm
    )
    theta = ct.source.theta_deg[1]
    acc = cone_acceptance(theta, g["entrance_mm"], g["half_x_mm"], g["half_y_mm"])
    spec = load_source_spectrum(ct.source)
    t_air = (
        spectrum_primary_transmission(
            spec, [(cfg.world.material, g["entrance_mm"])], theta
        )
        if cfg.world.material == "Air"
        else 1.0
    )
    expected_incident = n_ev * acc * t_air
    measured_incident = int(prim.sum())
    rel_incident = measured_incident / expected_incident - 1.0
    # detected counts profile (equal-expected-count annuli, see flat_field_profile)
    img = _counts_image(run["output_dir"]).astype(float)
    pitch = ct.detector.pixel_pitch_mm[0] * rebin
    rb = rebin_image(img, rebin)
    R = cone_edge_radius(g["sdd_mm"], theta)
    r_flat = min(R, g["half_x_mm"], g["half_y_mm"])
    edge_visible = min(g["half_x_mm"], g["half_y_mm"]) - 1.0 > R
    prof = flat_field_profile(rb, pitch, g["sdd_mm"], 0.9 * r_flat)
    norm = prof["norm_counts_per_pixel_on_axis"]
    max_dev = prof["max_abs_dev"]
    underpowered = prof["n_bins"] < FLAT_MIN_BINS
    # edge: 50 % crossing of the normalised profile on a fine radial grid (native pixels)
    fine_pitch = ct.detector.pixel_pitch_mm[0]
    fe = np.arange(R - 3.0, R + 3.0, 0.05)
    frc, fmean, _fn = radial_profile(img, fine_pitch, fine_pitch, fe)
    fnorm = norm / rebin**2 * flat_field_model(frc, g["sdd_mm"])
    frel = fmean / fnorm
    edge = float("nan")
    for i in range(len(frel) - 1 if edge_visible else 0):
        if frel[i] >= 0.5 > frel[i + 1]:
            edge = float(
                frc[i]
                + (frel[i] - 0.5) / (frel[i] - frel[i + 1]) * (frc[i + 1] - frc[i])
            )
            break
    edge_ok = (
        (abs(edge - R) <= pitch and abs(edge / R - 1.0) <= REL_TOL_5PC)
        if edge_visible
        else True
    )
    return {
        "n_events": n_ev,
        "theta_max_deg": theta,
        "incident_unscattered_measured": measured_incident,
        "incident_expected": expected_incident,
        "geometric_acceptance": acc,
        "air_primary_transmission": t_air,
        "incident_rel_diff": rel_incident,
        "profile_binning": "equal expected counts, r < 0.9 min(R, half_x, half_y)",
        "profile_r_max_mm": 0.9 * r_flat,
        "profile_bin_rel_stat_target": prof["rel_stat_target"],
        "profile_n_bins": prof["n_bins"],
        "profile_total_counts": prof["total_counts"],
        "profile_bin_edges_mm": prof["edges_mm"].tolist(),
        "profile_r_mm": prof["r_mean_mm"].tolist(),
        "profile_expected_counts": prof["expected_counts"].tolist(),
        "profile_ratio": prof["ratio"].tolist(),
        "profile_ratio_sigma": prof["ratio_sigma"].tolist(),
        "profile_expected_rel_sigma": prof["expected_rel_sigma"].tolist(),
        "profile_max_expected_rel_sigma": prof["max_expected_rel_sigma"],
        "profile_max_measured_sigma": prof["max_measured_sigma"],
        "profile_max_abs_dev": max_dev,
        "profile_worst_bin_r_mm": float(prof["r_mean_mm"][prof["worst_bin"]]),
        "profile_worst_bin_sigma": prof["worst_bin_sigma"],
        "profile_underpowered": underpowered,
        "edge_visible_on_detector": edge_visible,
        "edge_expected_mm": R,
        "edge_measured_mm": edge,
        "binned_pixel_mm": pitch,
        "criterion": CRITERIA["V-CT-FLAT"],
        "passed": bool(
            abs(rel_incident) <= REL_TOL_5PC
            and not underpowered
            and max_dev <= REL_TOL_5PC
            and edge_ok
        ),
    }


def check_attenuation(cfg: SimulationConfig, slab_mm: float) -> dict[str, Any]:
    """V-CT-ATT: unscattered primaries through a slab test object (world Vacuum).

    Measured transmission = unscattered primaries entering ``CTscanner`` /
    (events x geometric acceptance of the scanner face for the cone). The
    acceptance is 1 for the shipped 6.8 deg cone and 0.738 for the default
    11.0123 deg cone (D-017), whose corners miss the 101.376 x 67.584 mm face.
    The expected value is the spectrum-weighted Beer-Lambert transmission
    averaged over the whole cone (obliquity 1/cos theta); for the clipped
    11.0123 deg cone this neglects that the largest angles do not reach the
    face, which biases the expectation low by 0.08 % for 20 mm of
    Polyethylene (computed by weighting T(theta) with the per-theta acceptance).
    """
    from inveon.analysis.ct_attenuation import (
        XCOM_SOURCE,
        spectrum_primary_transmission,
    )
    from inveon.analysis.ct_profiles import cone_acceptance
    from inveon.ct.sources import load_source_spectrum

    ct = cfg.modality_config
    g = _detector_geometry(cfg)
    if cfg.world.material != "Vacuum":
        raise ValueError(
            "V-CT-ATT is defined with a Vacuum world (primaries attenuated by the slab only)"
        )
    to = ct.phantom.test_object
    run = run_with_phase_space(cfg, attach_to="CTscanner")
    ps, n_ev = run["ps"], _n_events(run["result"])
    prim = unscattered_primary_mask(
        ps, ct.source.centre_mm, ct.source.focal_spot_half_mm
    )
    spec = load_source_spectrum(ct.source)
    theta = ct.source.theta_deg[1]
    expected = spectrum_primary_transmission(spec, [(to.material, slab_mm)], theta)
    acc = cone_acceptance(theta, g["entrance_mm"], g["half_x_mm"], g["half_y_mm"])
    n_acc = n_ev * acc
    measured = prim.sum() / n_acc
    sigma = np.sqrt(measured * (1 - measured) / n_acc)
    rel = measured / expected - 1.0
    return {
        "n_events": n_ev,
        "slab_material": to.material,
        "slab_thickness_mm": slab_mm,
        "theta_max_deg": theta,
        "geometric_acceptance": acc,
        "transmission_measured": float(measured),
        "transmission_sigma": float(sigma),
        "transmission_expected_nist": expected,
        "mu_source": XCOM_SOURCE,
        "rel_diff": float(rel),
        "criterion": CRITERIA["V-CT-ATT"],
        "passed": bool(abs(rel) <= REL_TOL_5PC),
    }


def check_magnification(
    cfg: SimulationConfig, rebin: int = 16, strip_half_mm: float = 10.0
) -> dict[str, Any]:
    """V-CT-MAG: shadow edges of a cylinder (axis along Y, through the isocentre)."""
    from inveon.analysis.ct_profiles import (
        cylinder_shadow_half_width,
        fit_cylinder_edges,
        pixel_centres,
    )
    from inveon.ct.projections import rebin as rebin_image
    from inveon.ct.simulation import CTSimulation

    ct = cfg.modality_config
    g = _detector_geometry(cfg)
    to = ct.phantom.test_object
    sim = CTSimulation(cfg, verbose_level="WARNING")
    result = sim.run(start_new_process=True)
    img = rebin_image(_counts_image(Path(cfg.output_dir)).astype(float), rebin)
    pitch = ct.detector.pixel_pitch_mm[0] * rebin
    X, Y = pixel_centres(img.shape[1], img.shape[0], pitch, pitch)
    rows = np.abs(Y[:, 0]) < strip_half_mm
    prof = img[rows].sum(axis=0)
    x = X[0]
    R = to.radius_mm
    fit = fit_cylinder_edges(x, prof, g["sod_mm"], g["sdd_mm"], R)
    exact = cylinder_shadow_half_width(R, g["sod_mm"], g["sdd_mm"])
    simple = R * g["sdd_mm"] / g["sod_mm"]
    dm = fit.edge_minus_mm + exact
    dp = fit.edge_plus_mm - exact
    return {
        "n_events": int(result.manifest["digitizer"]["generated_events"]),
        "radius_mm": R,
        "sod_mm": g["sod_mm"],
        "sdd_mm": g["sdd_mm"],
        "magnification_sdd_over_sod": g["sdd_mm"] / g["sod_mm"],
        "edge_expected_exact_mm": exact,
        "edge_expected_small_object_mm": simple,
        "edge_minus_fit_mm": fit.edge_minus_mm,
        "edge_plus_fit_mm": fit.edge_plus_mm,
        "radius_fit_mm": fit.radius_fit_mm,
        "radius_fit_err_mm": fit.radius_err_mm,
        "mu_eff_per_mm": fit.mu_eff_per_mm,
        "magnification_measured": 0.5 * (fit.edge_plus_mm - fit.edge_minus_mm) / R,
        "binned_pixel_mm": pitch,
        "criterion": CRITERIA["V-CT-MAG"],
        "dev_from_magnified_edge_mm": [
            fit.edge_minus_mm + simple,
            fit.edge_plus_mm - simple,
        ],
        "dev_from_exact_tangent_mm": [dm, dp],
        # literal criterion: edge = R * SDD/SOD within one binned pixel; the
        # exact tangent-ray edge (0.04 mm further out) is required as well
        "passed": bool(
            abs(dm) <= pitch
            and abs(dp) <= pitch
            and abs(fit.edge_minus_mm + simple) <= pitch
            and abs(fit.edge_plus_mm - simple) <= pitch
        ),
    }


def check_common_object(
    cfg: SimulationConfig,
    object_position_mm: tuple[float, float, float],
    rebin: int = 16,
    window_half_mm: float = 5.0,
) -> dict[str, Any]:
    """V-MM, CT side (MM-2): shadow position of a small opaque marker.

    ``cfg`` must hold a ``test_object`` (an opaque Lead box of a few mm, not
    part of the legacy model) whose ``translation_mm`` is the CT-world image
    of ``object_position_mm`` (given in the ``ct_object`` frame of
    :mod:`inveon.multimodality.frames`). The expected detector position is the
    central projection of that point from the focal-spot centre; the measured
    position is the deficit-weighted centroid of the shadow (binned pixels
    with fewer than half the local background counts, largest connected
    component, dilated by one pixel to include partially shadowed edge
    pixels). Criterion: 1 mm (V-MM).
    """
    from scipy import ndimage

    from inveon.analysis.ct_profiles import pixel_centres
    from inveon.ct.projections import rebin as rebin_image
    from inveon.ct.simulation import CTSimulation
    from inveon.multimodality.frames import CTProjectionGeometry, ct_object_to_ct_world

    ct = cfg.modality_config
    p_world = ct_object_to_ct_world().apply(np.asarray(object_position_mm, dtype=float))
    to = ct.phantom.test_object
    if to is None or not np.allclose(to.translation_mm, p_world, atol=1e-9):
        raise ValueError(
            f"test_object.translation_mm must equal the CT-world image {p_world.tolist()}"
        )
    geom = CTProjectionGeometry(
        source_mm=tuple(ct.source.centre_mm),
        detector_z_mm=ct.detector.scanner_translation_mm[2],
    )
    expected = geom.project(p_world)[0]

    result = CTSimulation(cfg, verbose_level="WARNING").run(start_new_process=True)
    img = rebin_image(_counts_image(Path(cfg.output_dir)).astype(float), rebin)
    pitch = ct.detector.pixel_pitch_mm[0] * rebin
    X, Y = pixel_centres(img.shape[1], img.shape[0], pitch, pitch)
    win = (np.abs(X - expected[0]) <= window_half_mm) & (
        np.abs(Y - expected[1]) <= window_half_mm
    )
    border = win & ~(
        (np.abs(X - expected[0]) <= window_half_mm - pitch)
        & (np.abs(Y - expected[1]) <= window_half_mm - pitch)
    )
    bg = float(np.median(img[border]))
    mask = win & (img < 0.5 * bg)
    labels, n_lab = ndimage.label(mask)
    if n_lab > 1:  # keep the shadow, drop isolated noise pixels
        sizes = ndimage.sum(mask, labels, index=np.arange(1, n_lab + 1))
        mask = labels == (1 + int(np.argmax(sizes)))
    mask = ndimage.binary_dilation(mask) & win
    deficit = (bg - img) * mask
    total = float(deficit.sum())
    measured = (
        np.array([(deficit * X).sum() / total, (deficit * Y).sum() / total])
        if total > 0
        else np.array([np.nan, np.nan])
    )
    dev = measured - expected
    return {
        "n_events": _n_events(result),
        "object_position_ct_object_mm": list(map(float, object_position_mm)),
        "object_position_ct_world_mm": p_world.tolist(),
        "expected_detector_xy_mm": expected.tolist(),
        "measured_detector_xy_mm": measured.tolist(),
        "deviation_mm": dev.tolist(),
        "background_counts_per_binned_pixel": bg,
        "shadow_pixels": int(mask.sum()),
        "binned_pixel_mm": pitch,
        "criterion": CRITERIA["V-MM"],
        "passed": bool(np.all(np.isfinite(dev)) and np.hypot(*dev) <= 1.0),
    }
