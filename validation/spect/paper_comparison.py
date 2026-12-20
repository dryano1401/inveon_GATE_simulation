"""Comparison of the port with the published Inveon SPECT numbers.

Runs the PAPER-RECONSTRUCTED sensitivity configurations
(``configs/spect/paper/paper_sensitivity_*.yaml``, Lee et al., Mol Imaging
2013;12(7):434-445) and reports, per head and summed:

* sensitivity in cps/MBq = window counts / (duration x activity) with its
  Poisson error (window 126-154 keV of T99M_digitizersp20.mac);
* FWHM/peak of the 140 keV photopeak in the singles *after* energy blurring
  and *before* the window (``Singles_spblurring``);
* the geometric pinhole sensitivity d^2 / (16 h^2) per aperture for an
  on-axis point at the pinhole distance h (no penetration, no detector
  efficiency), for orientation only.

This is a comparison, not an acceptance gate: nothing is tuned. Usage::

    PYTHONPATH=src python validation/spect/paper_comparison.py \
        --out /path/to/scratch [--configs 1MGP10_ror30 5MWB10_ror30]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from inveon.core.configuration import load_config
from inveon.spect.collimators import apertures
from inveon.spect.digitizer import energy_resolution
from inveon.spect.simulation import SPECTSimulation

REPO = Path(__file__).resolve().parents[2]
PUBLISHED = {
    "1MGP10_ror30": "214 cps/MBq simulated, 219 measured (single pinhole, ROR 30); "
    "Fig. 8 ~210 -> ~120 over ROR 25 -> 35; FWHM 14.53 %",
    "5MWB10_ror30": "Fig. 8 ~540 -> ~390 over ROR 30 -> 40; FWHM 14.44 %",
}


def run_one(tag: str, out: Path) -> dict:
    import uproot

    cfg = load_config(REPO / f"configs/spect/paper/paper_sensitivity_{tag}.yaml")
    s = SPECTSimulation(cfg, output_dir=out / tag, verbose_level="WARNING")
    res = s.run(start_new_process=True)
    (a, b) = cfg.timing.intervals_s[0]
    dur = b - a
    act_mbq = sum(r.activity_bq for r in s.source_records) / 1e6
    with uproot.open(out / tag / "singles.root") as f:
        fin = f["Singles"].arrays(library="np")
        pre = f["Singles_spblurring"].arrays(library="np")
    heads = {}
    for h in (0, 1):
        n = int(np.count_nonzero(fin["headID"] == h))
        heads[h] = {
            "counts": n,
            "cps_per_MBq": n / dur / act_mbq,
            "err": np.sqrt(n) / dur / act_mbq,
        }
    n = sum(v["counts"] for v in heads.values())
    summed = {
        "counts": n,
        "cps_per_MBq": n / dur / act_mbq,
        "err": np.sqrt(n) / dur / act_mbq,
    }
    try:
        en = energy_resolution(pre["energy"] * 1000.0, (112.0, 168.0))
    except Exception as exc:  # report, do not hide
        en = {"error": str(exc)}
    geo = [
        {
            "head": ap.head,
            "keel": ap.keel,
            "h_mm": float(np.linalg.norm(ap.centre_mm)),
            "d2_over_16h2_cps_per_MBq": 1e6
            * (2 * ap.radius_mm) ** 2
            / (16 * float(np.linalg.norm(ap.centre_mm)) ** 2),
        }
        for ap in apertures(s.model, s.overrides)
    ]
    return {
        "config": f"configs/spect/paper/paper_sensitivity_{tag}.yaml",
        "seed": res.seed,
        "primaries_expected": act_mbq * 1e6 * dur,
        "events": json.loads((out / tag / "stats.txt").read_text(encoding="utf-8"))[
            "events"
        ]["value"],
        "duration_s": dur,
        "activity_MBq": act_mbq,
        "per_head": heads,
        "both_heads": summed,
        "energy_resolution_pre_window": en,
        "geometric_pinhole_sensitivity": geo,
        "published": PUBLISHED.get(tag, ""),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--configs", nargs="*", default=["1MGP10_ror30", "5MWB10_ror30"])
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    results = {tag: run_one(tag, a.out) for tag in a.configs}
    (a.out / "paper_comparison.json").write_text(
        json.dumps(results, indent=2, default=float), encoding="utf-8"
    )
    for tag, r in results.items():
        ph = r["per_head"]
        print(
            f"{tag}: seed {r['seed']}, {r['primaries_expected']:.4g} primaries expected"
        )
        for h in (0, 1):
            print(
                f"  head {h}: {ph[h]['counts']} counts, "
                f"{ph[h]['cps_per_MBq']:.1f} +- {ph[h]['err']:.1f} cps/MBq"
            )
        b = r["both_heads"]
        print(
            f"  both : {b['counts']} counts, {b['cps_per_MBq']:.1f} +- {b['err']:.1f} cps/MBq"
        )
        print(f"  FWHM (pre-window): {r['energy_resolution_pre_window']}")
        g = sum(
            x["d2_over_16h2_cps_per_MBq"] for x in r["geometric_pinhole_sensitivity"]
        )
        print(f"  geometric d^2/16h^2, all apertures both heads: {g:.1f} cps/MBq")
        print(f"  published: {r['published']}")


if __name__ == "__main__":
    main()
