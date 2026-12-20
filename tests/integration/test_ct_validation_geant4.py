"""L2 Monte-Carlo checks of the CT model (VALIDATION_PLAN).

T-SRC-SPEC / T-SRC-DIR (both axis signs), V-CT-FLAT (model default: full
extent and the 11.0123 deg cone, D-007/D-017; and the shipped 6.8 deg cone on
the full detector), V-CT-ATT, V-CT-MAG and the CT side of V-MM. All runs use
``air_scan.yaml``, i.e. the default detector and source. Criteria are fixed in :mod:`inveon.analysis.ct_validation`. Seeds
and photon numbers are fixed so the results are reproducible.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from inveon.analysis.ct_validation import (
    build_config,
    check_attenuation,
    check_common_object,
    check_flat_field,
    check_magnification,
    check_source,
)
from inveon.multimodality.frames import ct_object_to_ct_world

pytestmark = pytest.mark.geant4

CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs" / "ct"
AIR = CONFIG_DIR / "air_scan.yaml"


@pytest.mark.parametrize("sign, probe_z", [(1, -140.0), (-1, -160.0)])
def test_source_spectrum_direction_and_spot(
    sign: int, probe_z: float, tmp_path: Path
) -> None:
    cfg = build_config(
        AIR,
        output_dir=tmp_path,
        seed=11,
        activity_Bq=1.1e6,
        overrides={"world.material": "Vacuum", "ct.source.axis_sign": sign},
        name_suffix="src",
    )
    r = check_source(cfg, probe_z_mm=probe_z)
    assert r["n_scored"] >= 10**6
    assert r["spectrum"]["passed"], r["spectrum"]
    assert r["direction"]["passed"], r["direction"]
    assert r["direction"]["fraction_towards_axis"] == 1.0
    assert r["focal_spot"]["passed"], r["focal_spot"]
    if sign == -1:  # F-CT2: the literal macro reading never reaches the detector
        assert r["detector_singles"] == 0
    else:
        assert r["detector_singles"] > 0


def test_flat_field_6p8deg_full_extent(tmp_path: Path) -> None:
    cfg = build_config(
        AIR,
        output_dir=tmp_path,
        seed=101,
        activity_Bq=4e6,
        # shipped cone (source_80v.mac:112) on the full detector: edge visible
        overrides={"ct.detector.extent": "full", "ct.source.theta_deg": [0.0, 6.8]},
        name_suffix="flat",
    )
    r = check_flat_field(cfg)
    _print_flat("6.8 deg, full extent", r)
    assert r["edge_visible_on_detector"]
    assert r["passed"], {k: v for k, v in r.items() if not k.startswith("profile")}


def _print_flat(label: str, r: dict) -> None:
    print(
        f"V-CT-FLAT ({label}): {r['profile_n_bins']} equal-expected-count annuli "
        f"(r < {r['profile_r_max_mm']:.2f} mm, {r['profile_total_counts']:.0f} counts), "
        f"max |ratio-1| {r['profile_max_abs_dev']:.4f} at r = "
        f"{r['profile_worst_bin_r_mm']:.2f} mm (sigma there {r['profile_worst_bin_sigma']:.4f}); "
        f"worst expected per-bin rel. stat. error {r['profile_max_expected_rel_sigma']:.4f}; "
        f"incident rel. diff {r['incident_rel_diff']:+.2e}"
    )
    for lo, hi, q, s in zip(
        r["profile_bin_edges_mm"][:-1],
        r["profile_bin_edges_mm"][1:],
        r["profile_ratio"],
        r["profile_ratio_sigma"],
        strict=True,
    ):
        print(f"  [{lo:6.2f}, {hi:6.2f}) mm: ratio {q:.4f} +/- {s:.4f}")


def test_flat_field_default(tmp_path: Path) -> None:
    """Model default (D-007 full, D-017 11.0123 deg): the air scan as shipped in configs.

    The 5 % flat-field limit is applied in annuli of equal expected counts,
    each with an expected relative statistical error <= 1 %
    (``check_flat_field`` / ``flat_field_profile``); the binning is fixed by
    the expected statistics alone and no annulus is dropped.
    """
    cfg = build_config(
        AIR,
        output_dir=tmp_path,
        seed=101,
        activity_Bq=4e6,
        name_suffix="flat",
    )
    ct = cfg.modality_config
    assert ct.detector.extent == "full" and ct.source.theta_deg == (0.0, 11.0123)
    r = check_flat_field(cfg)
    _print_flat("default 11.0123 deg", r)
    assert r["profile_bin_rel_stat_target"] == 0.01
    assert not r["profile_underpowered"]
    assert r["profile_max_expected_rel_sigma"] <= 0.01
    assert not r[
        "edge_visible_on_detector"
    ]  # R = 53.5 mm lies outside the 101 x 68 mm detector
    assert r["passed"], {k: v for k, v in r.items() if not k.startswith("profile")}


def test_attenuation_polyethylene_slab(tmp_path: Path) -> None:
    cfg = build_config(
        AIR,
        output_dir=tmp_path,
        seed=202,
        activity_Bq=1e6,
        overrides={
            "world.material": "Vacuum",
            "ct.phantom": {
                "type": "test_object",
                "test_object": {
                    "shape": "box",
                    "material": "Polyethylene",
                    "size_mm": [200.0, 200.0, 20.0],
                },
            },
        },
        name_suffix="att",
    )
    r = check_attenuation(cfg, 20.0)
    assert r["passed"], r


def test_magnification_cylinder(tmp_path: Path) -> None:
    cfg = build_config(
        AIR,
        output_dir=tmp_path,
        seed=303,
        activity_Bq=4e6,
        overrides={
            "ct.phantom": {
                "type": "test_object",
                "test_object": {
                    "shape": "cylinder",
                    "material": "Polyethylene",
                    "radius_mm": 10.0,
                    "height_mm": 60.0,
                    "rotation": {"axis": [1, 0, 0], "angle_deg": 90},
                },
            },
        },
        name_suffix="mag",
    )
    r = check_magnification(cfg)
    assert r["passed"], r


def test_common_object_ct_side(tmp_path: Path) -> None:
    """V-MM (CT side): a Lead marker at a ct_object position projects where frames.py says."""
    p_obj = (3.0, -2.0, 8.0)
    p_world = ct_object_to_ct_world().apply(p_obj).tolist()
    cfg = build_config(
        AIR,
        output_dir=tmp_path,
        seed=404,
        activity_Bq=4e6,
        overrides={
            "ct.phantom": {
                "type": "test_object",
                "test_object": {
                    "shape": "box",
                    "material": "Lead",
                    "size_mm": [2.0, 2.0, 2.0],
                    "translation_mm": p_world,
                },
            },
        },
        name_suffix="mm",
    )
    r = check_common_object(cfg, p_obj)
    assert r["passed"], r
