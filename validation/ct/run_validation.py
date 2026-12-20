"""Run the CT L2 checks and write a JSON report (not committed).

Usage::

    python validation/ct/run_validation.py --output-dir output/ct_validation [--only flat,att]

Checks (seeds and photon numbers as in tests/integration/test_ct_validation_geant4.py):
``src+1``, ``src-1``, ``flat`` (shipped 6.8 deg cone on the full detector),
``flat_default`` (model default: full detector, 11.0123 deg, D-007/D-017),
``att``, ``mag``, ``mm``. All use ``configs/ct/air_scan.yaml`` (default
detector and source).
Each runs one opengate simulation (single thread, < 1 min on one core).
The report is written to ``<output-dir>/ct_validation_report.json``.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from inveon.analysis import ct_validation as v
from inveon.multimodality.frames import ct_object_to_ct_world

REPO = Path(__file__).resolve().parents[2]
CFG = REPO / "configs" / "ct"
AIR = CFG / "air_scan.yaml"
PE_CYL = {
    "shape": "cylinder",
    "material": "Polyethylene",
    "radius_mm": 10.0,
    "height_mm": 60.0,
    "rotation": {"axis": [1, 0, 0], "angle_deg": 90},
}
P_OBJ = (3.0, -2.0, 8.0)


def _checks(out: Path) -> dict:
    def cfg(name, yaml_path, seed, n, overrides):
        return v.build_config(
            yaml_path,
            output_dir=out / name,
            seed=seed,
            activity_Bq=n,
            overrides=overrides,
            name_suffix=name,
        )

    return {
        "src+1": lambda: v.check_source(
            cfg(
                "src_p",
                AIR,
                11,
                1.1e6,
                {"world.material": "Vacuum", "ct.source.axis_sign": 1},
            ),
            -140.0,
        ),
        "src-1": lambda: v.check_source(
            cfg(
                "src_m",
                AIR,
                11,
                1.1e6,
                {"world.material": "Vacuum", "ct.source.axis_sign": -1},
            ),
            -160.0,
        ),
        "flat": lambda: v.check_flat_field(
            cfg(
                "flat",
                AIR,
                101,
                4e6,
                {"ct.detector.extent": "full", "ct.source.theta_deg": [0.0, 6.8]},
            )
        ),
        "flat_default": lambda: v.check_flat_field(
            cfg("flat_default", AIR, 101, 4e6, {})
        ),
        "att": lambda: v.check_attenuation(
            cfg(
                "att",
                AIR,
                202,
                1e6,
                {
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
            ),
            20.0,
        ),
        "mag": lambda: v.check_magnification(
            cfg(
                "mag",
                AIR,
                303,
                4e6,
                {
                    "ct.phantom": {"type": "test_object", "test_object": PE_CYL},
                },
            )
        ),
        "mm": lambda: v.check_common_object(
            cfg(
                "mm",
                AIR,
                404,
                4e6,
                {
                    "ct.phantom": {
                        "type": "test_object",
                        "test_object": {
                            "shape": "box",
                            "material": "Lead",
                            "size_mm": [2.0, 2.0, 2.0],
                            "translation_mm": ct_object_to_ct_world()
                            .apply(P_OBJ)
                            .tolist(),
                        },
                    },
                },
            ),
            P_OBJ,
        ),
    }


def _strip(r):
    if isinstance(r, dict):
        return {
            k: _strip(x)
            for k, x in r.items()
            if not k.startswith("profile_r")
            and k != "profile_ratio"
            and k != "profile_ratio_sigma"
        }
    return r


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--output-dir", default="output/ct_validation")
    ap.add_argument("--only", default="", help="comma-separated subset of the checks")
    args = ap.parse_args()
    out = Path(args.output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    checks = _checks(out)
    names = [n for n in args.only.split(",") if n] or list(checks)
    report = {}
    for n in names:
        t = time.time()
        r = _strip(checks[n]())
        r["wall_time_s"] = time.time() - t
        report[n] = r
        status = r.get(
            "passed",
            all(x.get("passed", True) for x in r.values() if isinstance(x, dict)),
        )
        print(f"{n:12s} {'PASS' if status else 'FAIL'}  ({r['wall_time_s']:.0f} s)")
    (out / "ct_validation_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(f"report: {out / 'ct_validation_report.json'}")


if __name__ == "__main__":
    main()
