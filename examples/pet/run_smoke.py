"""Run the PET smoke configuration and summarise the output trees.

Usage (from the repository root)::

    PYTHONPATH=src python examples/pet/run_smoke.py [OUTPUT_DIR]

Equivalent to ``inveon simulate pet --config configs/pet/smoke.yaml
--output-dir OUTPUT_DIR`` followed by reading ``pet.root`` with uproot.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def main(output_dir: str = "output/pet_smoke") -> int:
    import uproot

    from inveon.core.configuration import load_config
    from inveon.pet import PETSimulation

    cfg = load_config(REPO / "configs" / "pet" / "smoke.yaml")
    sim = PETSimulation(cfg, output_dir=output_dir, verbose_level="WARNING")
    result = sim.run()
    pet = result.manifest["pet"]
    print(f"seed {result.seed}, events {pet['events_simulated']}")
    print("counts:", {k: v for k, v in pet["counts"].items() if isinstance(v, int)})
    with uproot.open(pet["output_file"]) as f:
        for tree in pet["trees"]:
            t = f[tree]
            print(f"{tree:>13}: {t.num_entries} entries, branches {t.keys()[:6]} ...")
    print(f"manifest: {result.manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))
