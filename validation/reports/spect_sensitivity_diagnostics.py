"""B2 diagnostics of the SPECT paper-sensitivity discrepancy (reported, nothing tuned).

Runs a paper-reconstructed sensitivity configuration
(``configs/spect/paper/paper_sensitivity_<tag>.yaml``; Tc-99m sphere, both
heads stationary, ``T99M_digitizersp20.mac``) with an optional longer
duration and reports, for **every digitizer stage tree** written by the port
(``Singles_adder``, ``Singles_readout``, ``Singles_blurring``,
``Singles_spblurring``, ``Singles_thresholder``, ``Singles_upholder``,
``Singles``), the sensitivity in cps/MBq per head and for both heads
(counts / (duration x activity), Poisson error), plus the energy spectrum
of the pre-window singles (``Singles_spblurring``): fraction inside the
126-154 keV window and fractions in coarse bands.

The hypothesis under test (from the project architect) is that the paper's
projections counted singles written *before* the energy window. The script
only measures what each stage gives; it does not choose a stage.

Usage::

    python validation/reports/spect_sensitivity_diagnostics.py OUT \
        --tag 1MGP10_ror30 [--duration-s 6.75] [--seed N] [--deexcitation on] \
        [--geometry-mode clean [--clean-precedence effective|intended]]
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import yaml

REPO = Path(__file__).resolve().parents[2]
PUBLISHED = {
    "1MGP10_ror30": "214 cps/MBq simulated, 219 measured (single pinhole, ROR 30)",
    "5MWB10_ror30": "approx. 540 cps/MBq (Fig. 8, read off a plot)",
}
BANDS_KEV = ((0, 50), (50, 100), (100, 126), (126, 154), (154, 200), (200, 1e9))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("output_dir", type=Path)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--duration-s", type=float, default=None)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument(
        "--deexcitation",
        choices=("legacy_off", "on"),
        default=None,
        help="override physics.atomic_deexcitation (diagnostic only)",
    )
    ap.add_argument(
        "--geometry-mode",
        choices=("as_written", "clean"),
        default=None,
        help="override geometry.mode (report B6; default: as configured)",
    )
    ap.add_argument(
        "--clean-precedence",
        choices=("effective", "intended"),
        default=None,
        help="geometry.clean_precedence with --geometry-mode clean (report B6)",
    )
    a = ap.parse_args()

    import uproot

    from inveon.core.configuration import config_from_dict
    from inveon.spect.simulation import SPECTSimulation

    path = REPO / f"configs/spect/paper/paper_sensitivity_{a.tag}.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if a.duration_s is not None:
        raw["timing"] = {"intervals_s": [[0.0, float(a.duration_s)]]}
    if a.deexcitation is not None:
        raw["physics"]["atomic_deexcitation"] = a.deexcitation
    if a.geometry_mode is not None:
        raw["geometry"] = {"mode": a.geometry_mode}
        if a.clean_precedence is not None and a.geometry_mode == "clean":
            raw["geometry"]["clean_precedence"] = a.clean_precedence
    cfg = config_from_dict(raw, source_path=path)
    out = a.output_dir / a.tag
    s = SPECTSimulation(cfg, output_dir=out, seed=a.seed, verbose_level="WARNING")
    res = s.run(start_new_process=True)
    t0, t1 = cfg.timing.intervals_s[0]
    dur = t1 - t0
    act_mbq = sum(r.activity_bq for r in s.source_records) / 1e6
    events = json.loads((out / "stats.txt").read_text(encoding="utf-8"))["events"][
        "value"
    ]
    stages = {}
    with uproot.open(out / "singles.root") as f:
        names = [k.split(";")[0] for k in f.keys()]  # noqa: SIM118 (uproot)
        for name in names:
            arr = f[name].arrays(["headID", "energy"], library="np")
            row = {}
            for h in (0, 1):
                n = int(np.count_nonzero(arr["headID"] == h))
                row[f"head{h}"] = {
                    "counts": n,
                    "cps_per_MBq": n / dur / act_mbq,
                    "err": math.sqrt(n) / dur / act_mbq,
                }
            n = len(arr["headID"])
            row["both"] = {
                "counts": n,
                "cps_per_MBq": n / dur / act_mbq,
                "err": math.sqrt(n) / dur / act_mbq,
            }
            stages[name] = row
        pre = f["Singles_spblurring"].arrays(["energy"], library="np")["energy"] * 1e3
    n = len(pre)
    spectrum = {
        f"{lo:g}-{hi:g}": int(((pre >= lo) & (pre < hi)).sum()) for lo, hi in BANDS_KEV
    }
    in_window = int(((pre >= 126.0) & (pre <= 154.0)).sum())
    report = {
        "config": str(path.relative_to(REPO)),
        "seed": res.seed,
        "atomic_deexcitation": cfg.physics.atomic_deexcitation,
        "geometry_mode": cfg.geometry.mode,
        "clean_precedence": cfg.geometry.clean_precedence,
        "duration_s": dur,
        "activity_MBq": act_mbq,
        "events": events,
        "stages": stages,
        "pre_window_spectrum_counts": spectrum,
        "pre_window_total": n,
        "pre_window_in_126_154": in_window,
        "pre_window_fraction_in_window": in_window / n if n else None,
        "published": PUBLISHED.get(a.tag, ""),
    }
    (out / "spect_sensitivity_diagnostics.json").write_text(
        json.dumps(report, indent=2, default=float), encoding="utf-8"
    )
    print(f"{a.tag}: seed {res.seed}, {events} events, {dur} s x {act_mbq} MBq")
    for name, row in stages.items():
        print(
            f"  {name:>20}: head0 {row['head0']['cps_per_MBq']:7.1f} +- {row['head0']['err']:.1f}"
            f" | head1 {row['head1']['cps_per_MBq']:7.1f} +- {row['head1']['err']:.1f}"
            f" | both {row['both']['cps_per_MBq']:7.1f} +- {row['both']['err']:.1f}"
            f" ({row['both']['counts']} counts)"
        )
    print(f"  pre-window spectrum (keV band: counts): {spectrum}")
    print(f"  fraction of pre-window singles in 126-154 keV: {in_window}/{n}")
    print(f"  published: {report['published']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
