"""Run a small CT simulation and print what it produced.

Usage::

    # air scan, no legacy files needed (about 5 s)
    python examples/ct/run_smoke.py --output-dir output/ct_example

    # the default model with the voxel phantom (about 25 s);
    # needs INVEON_LEGACY_DIR pointing at the extracted legacy inveon/ directory
    python examples/ct/run_smoke.py --config configs/ct/smoke.yaml --output-dir output/ct_smoke

    # the shipped-macro detector extent (cluster footprint only, F-CT1)
    python examples/ct/run_smoke.py --extent as_written

Equivalent command line: ``inveon simulate ct --config <yaml> --output-dir <dir>``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from inveon.analysis.ct_validation import build_config
from inveon.ct.simulation import CTSimulation

REPO = Path(__file__).resolve().parents[2]


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--config", default=str(REPO / "configs" / "ct" / "air_scan.yaml"))
    ap.add_argument("--output-dir", default="output/ct_example")
    ap.add_argument(
        "--photons", type=float, default=2e5, help="activity in Bq for the 1 s run"
    )
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument(
        "--extent",
        choices=("full", "as_written"),
        default=None,
        help="override ct.detector.extent (configs default: full, D-007; "
        "as_written = shipped macro)",
    )
    args = ap.parse_args()

    overrides = {"ct.detector.extent": args.extent} if args.extent else {}
    cfg = build_config(
        args.config,
        output_dir=args.output_dir,
        seed=args.seed,
        activity_Bq=args.photons,
        overrides=overrides,
        name_suffix="example",
    )
    result = CTSimulation(cfg, verbose_level="WARNING").run(start_new_process=True)
    m = result.manifest
    print(
        json.dumps(
            {
                "digitizer": m["digitizer"],
                "model_notes": m["model_notes"],
                "outputs": m["outputs"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
