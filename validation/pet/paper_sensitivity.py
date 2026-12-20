"""Paper sensitivity comparison (reported, not pass/fail).

Runs ``configs/pet/paper/sensitivity_250_750.yaml`` once (one Geant4 run;
back-to-back 511 keV point source in a 10 mm Plastic/PMMA cube), then
applies the offline PET-3/PET-4 chain to the same hits for both energy
windows (250-750, 350-650 keV) and both multiples policies. Sensitivity =
prompt coincidences / decays (decays = events counted by the statistics
actor), error = binomial ``sqrt(p (1 - p) / N)``. The delayed-window count
(37 ns, scaled by 3.432/37, F-PET6) is printed as a randoms estimate.

Published (Lee, Gregor, Osborne, Mol Imaging 2013;12(7):434-445):
simulated 9.1 +/- 0.2 % (250-750 keV), 6.6 +/- 0.3 % (350-650 keV);
measured 9.32 % / 6.72 %.

Usage::

    PYTHONPATH=src python validation/pet/paper_sensitivity.py OUTPUT_DIR [--seed N]
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
from pathlib import Path

from inveon.core.configuration import load_config
from inveon.pet.processing import process_hits_file
from inveon.pet.simulation import HITS_FILE, PETSimulation

REPO = Path(__file__).resolve().parents[2]
CONFIG = REPO / "configs" / "pet" / "paper" / "sensitivity_250_750.yaml"
PUBLISHED = {
    (250.0, 750.0): {"simulated": (9.1, 0.2), "measured": 9.32},
    (350.0, 650.0): {"simulated": (6.6, 0.3), "measured": 6.72},
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("output_dir", type=Path)
    ap.add_argument("--seed", type=int, default=None)
    args = ap.parse_args()
    cfg = load_config(CONFIG)
    sim = PETSimulation(
        cfg, output_dir=args.output_dir, seed=args.seed, verbose_level="WARNING"
    )
    res = sim.run()
    decays = res.manifest["pet"]["events_simulated"]
    rows = []
    for window in PUBLISHED:
        for policy in ("keepIfAllAreGoods", "takeWinnerOfGoods"):
            pet = dataclasses.replace(
                sim.pet,
                digitizer=dataclasses.replace(
                    sim.pet.digitizer, energy_window_keV=window
                ),
                coincidence=dataclasses.replace(
                    sim.pet.coincidence, multiples_policy=policy
                ),
            )
            out = process_hits_file(res.output_dir / HITS_FILE, pet, sim.seed)
            n = len(out.prompts)
            p = n / decays
            err = math.sqrt(p * (1 - p) / decays)
            rows.append(
                {
                    "window_keV": list(window),
                    "multiples_policy": policy,
                    "decays": decays,
                    "singles": out.stats["singles"],
                    "prompts": n,
                    "delayed": len(out.delays),
                    "randoms_estimate": len(out.delays) * 3.432 / 37.0,
                    "sensitivity_percent": 100 * p,
                    "error_percent": 100 * err,
                    "published": PUBLISHED[window],
                }
            )
    report = {"seed": sim.seed, "config": str(CONFIG.relative_to(REPO)), "rows": rows}
    path = res.output_dir / "paper_sensitivity.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for r in rows:
        pub = r["published"]
        print(
            f"{r['window_keV'][0]:.0f}-{r['window_keV'][1]:.0f} keV {r['multiples_policy']:>18}: "
            f"{r['sensitivity_percent']:.3f} +/- {r['error_percent']:.3f} % "
            f"({r['prompts']} / {r['decays']}; delayed {r['delayed']}) | paper sim "
            f"{pub['simulated'][0]} +/- {pub['simulated'][1]} %, measured {pub['measured']} %"
        )
    print(f"report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
