"""Per-head singles counts of a SPECT configuration, per digitizer stage (reported, nothing tuned).

Runs any SPECT configuration with optional overrides of the run time, the
seed and ``physics.atomic_deexcitation`` and reports, for every digitizer
stage tree written by the port (``Singles_adder`` ... ``Singles_spblurring``
= before the energy window, ``Singles`` = final, windowed), the counts per
head and for both heads with Poisson errors, and the rate in cps/MBq
(counts / (total time x activity)).

Used for

* the D-020 effect measurement (atomic de-excitation ``on`` vs
  ``legacy_off``, one I-125 configuration; ``--duration-s``), and
* the uniform-cylinder comparison with the development archive
  (60 views, shortened time per view; ``--slice-s``).

Usage::

    python validation/reports/spect_count_summary.py OUT --config CFG.yaml \
        [--duration-s T | --slice-s T] [--seed N] [--deexcitation on|legacy_off]

``--duration-s`` replaces the timing by one interval [0, T].
``--slice-s`` keeps the number of views of a ``start_s/stop_s/slice_s``
timing and shortens each view to T seconds; the motion (deg/s) is rescaled
so that every view keeps its angle.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import yaml

REPO = Path(__file__).resolve().parents[2]


def _counts(n: int, scale: float) -> dict[str, float]:
    return {
        "counts": n,
        "err": math.sqrt(n),
        "cps_per_MBq": n * scale,
        "cps_per_MBq_err": math.sqrt(n) * scale,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("output_dir", type=Path)
    ap.add_argument("--config", type=Path, required=True)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--duration-s", type=float, default=None)
    g.add_argument("--slice-s", type=float, default=None)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--deexcitation", choices=("legacy_off", "on"), default=None)
    a = ap.parse_args()

    import uproot

    from inveon.core.configuration import config_from_dict
    from inveon.spect.simulation import SPECTSimulation

    path = a.config.resolve()
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if a.duration_s is not None:
        raw["timing"] = {"intervals_s": [[0.0, float(a.duration_s)]]}
    if a.slice_s is not None:
        t = raw["timing"]
        n_views = round((t["stop_s"] - t["start_s"]) / t["slice_s"])
        factor = t["slice_s"] / float(a.slice_s)
        raw["timing"] = {
            "start_s": 0.0,
            "stop_s": n_views * float(a.slice_s),
            "slice_s": float(a.slice_s),
        }
        sp = raw["spect"]
        if sp.get("head_orbit_speed_deg_per_s") is None:
            raise SystemExit("--slice-s needs spect.head_orbit_speed_deg_per_s")
        sp["head_orbit_speed_deg_per_s"] *= factor
    if a.deexcitation is not None:
        raw.setdefault("physics", {})["atomic_deexcitation"] = a.deexcitation
    cfg = config_from_dict(raw, source_path=path)
    out = a.output_dir
    s = SPECTSimulation(cfg, output_dir=out, seed=a.seed, verbose_level="WARNING")
    res = s.run(start_new_process=True)
    total_s = sum(t1 - t0 for t0, t1 in cfg.timing.intervals_s)
    act_mbq = sum(r.activity_bq for r in s.source_records) / 1e6
    scale = 1.0 / total_s / act_mbq
    events = json.loads((out / "stats.txt").read_text(encoding="utf-8"))["events"][
        "value"
    ]
    stages: dict[str, dict] = {}
    spectra: dict[str, dict] = {}
    with uproot.open(out / "singles.root") as f:
        names = [k.split(";")[0] for k in f.keys()]  # noqa: SIM118 (uproot)
        for name in names:
            arr = f[name].arrays(["headID", "energy"], library="np")
            row = {
                f"head{h}": _counts(int(np.count_nonzero(arr["headID"] == h)), scale)
                for h in (0, 1)
            }
            row["both"] = _counts(len(arr["headID"]), scale)
            stages[name] = row
            if name in ("Singles_spblurring", "Singles"):
                e = arr["energy"] * 1e3
                hist, edges = np.histogram(e, bins=np.arange(0.0, 205.0, 5.0))
                spectra[name] = {"edges_keV": edges.tolist(), "counts": hist.tolist()}
    report = {
        "config": str(path.relative_to(REPO)) if REPO in path.parents else str(path),
        "seed": res.seed,
        "atomic_deexcitation": cfg.physics.atomic_deexcitation,
        "number_of_threads": cfg.number_of_threads,
        "n_runs": len(cfg.timing.intervals_s),
        "total_time_s": total_s,
        "activity_MBq": act_mbq,
        "expected_primaries": total_s * act_mbq * 1e6,
        "events": events,
        "stages": stages,
        "spectra_5keV": spectra,
    }
    (out / "spect_count_summary.json").write_text(
        json.dumps(report, indent=2, default=float), encoding="utf-8"
    )
    print(
        f"{report['config']}: seed {res.seed}, dex {report['atomic_deexcitation']}, "
        f"{events} events, {len(cfg.timing.intervals_s)} runs, {total_s} s x {act_mbq} MBq"
    )
    for name, row in stages.items():
        print(
            f"  {name:>20}: head0 {row['head0']['counts']:9d} | head1 "
            f"{row['head1']['counts']:9d} | both {row['both']['counts']:9d} "
            f"({row['both']['cps_per_MBq']:.3f} +- {row['both']['cps_per_MBq_err']:.3f} cps/MBq)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
