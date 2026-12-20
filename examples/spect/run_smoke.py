"""Run the SPECT smoke configuration and print what it produced.

    PYTHONPATH=src python examples/spect/run_smoke.py [output_dir]

Equivalent to ``inveon simulate spect --config configs/spect/smoke.yaml
--output-dir <output_dir>``. Geant4 runs in a subprocess, so this script
can be imported or re-run safely.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from inveon.core.configuration import load_config
from inveon.spect import SPECTSimulation
from inveon.spect.projections import read_id_projection

REPO = Path(__file__).resolve().parents[2]


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("output/spect_smoke")
    cfg = load_config(REPO / "configs" / "spect" / "smoke.yaml")
    sim = SPECTSimulation(cfg, output_dir=out, verbose_level="WARNING")
    res = sim.run(start_new_process=True)
    info = json.loads((out / "spect_outputs.json").read_text(encoding="utf-8"))
    print(f"manifest: {res.manifest_path}  (seed {res.seed})")
    print("counts per digitizer stage:", info["outputs"]["counts"])
    img = read_id_projection(out / "projection_run0.bin")
    for head in range(img.shape[0]):
        n = int(img[head].sum())
        if n:
            r, c = np.unravel_index(int(img[head].argmax()), img[head].shape)
            print(f"head {head}: {n} singles, brightest pixel row {r} col {c}")
        else:
            print(f"head {head}: no singles")


if __name__ == "__main__":
    main()
