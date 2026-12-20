"""B5: the archived July 2012 Na-22 PET sensitivity run, reproduced with the port.

Runs ``configs/pet/paper/archive_na22_sensitivity_350_650.yaml`` (ARCHIVE-
RECONSTRUCTED from ``run_NA22_sensitivity1.mac`` of the older model package)
as ten independent 0.5 s splits with ten seeds, like the archived GATE
cluster jobs (``startDAQCluster 0 0.5 0 s`` ... ``4.5 5 0 s``), for two
detector geometries:

* ``archive_2012_07``: the archived early geometry (as the config);
* ``v1_1``: the shipped v1.1 geometry (with shields, light guides, BED), same
  source, digitizer and sorters.

Nothing is tuned. The Geant4 part does not depend on the energy window, the
dead time or the multiples policy (the singles chain and the sorters run
offline, :mod:`inveon.pet.processing`), so ``analyse`` re-processes the same
hits of every split with: window 350-650 / 250-750 keV x dead time 3 us
paralysable on ``block`` / none x policy ``keepIfAllAreGoods`` (GATE default,
what the archived macro ran with) / ``takeWinnerOfGoods`` (paper, D-018). The
blurring generator is seeded from the split seed, so every variant of one
split sees the same blurred energies.

Counts per split: singles, prompts (``Coincidences``), ``delay``,
``finalCoinc`` (chain of delay + Coincidences with priority, as the macro).
Sensitivities: prompts / decays (Poisson error ``sqrt(n)/N``) and per
positron = per decay / 0.9 (the branching the reader of the paper would
assume; the Geant4 RadioactiveDecay6.1.2 data of opengate 10.1.2 give
0.89959). Decays = Geant4 events (one Na-22 decay each).

Diagnostic (``run --bed on|off``): the same split with the v1.1 ``BED``
added to / removed from the geometry, to test whether the bed changes where
the positrons of the bare source annihilate (outputs in
``OUT_ROOT/<GEOMETRY>_bed<on|off>/split<K>``; ``analyse-dir`` reports one).

Usage::

    python validation/reports/pet_archived_na22_sensitivity.py run GEOMETRY K OUT_ROOT [--bed on|off]
    python validation/reports/pet_archived_na22_sensitivity.py analyse-dir SPLIT_DIR
    python validation/reports/pet_archived_na22_sensitivity.py analyse OUT_ROOT [--json F]

``K`` = 0..9 (split index); outputs go to ``OUT_ROOT/<GEOMETRY>/split<K>``.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

REPO = Path(__file__).resolve().parents[2]
CONFIG = REPO / "configs" / "pet" / "paper" / "archive_na22_sensitivity_350_650.yaml"
GEOMETRIES = ("archive_2012_07", "v1_1")
N_SPLITS = 10
SPLIT_S = 0.5
#: split seeds: 2012071700 + k (archive geometry), 2012071710 + k (v1.1)
SEED_BASE = {"archive_2012_07": 2012071700, "v1_1": 2012071710}
WINDOWS = ((350.0, 650.0), (250.0, 750.0))
DEAD_TIMES_NS = (3000.0, 0.0)
POLICIES = ("keepIfAllAreGoods", "takeWinnerOfGoods")
BRANCHING_ASSUMED = 0.9
BRANCHING_G4 = 0.89959  # RadioactiveDecay6.1.2/z11.a22: BetaPlus 89.904 + 0.055002 %
PUBLISHED = {"350-650": (6.6, 0.3), "250-750": (9.1, 0.2)}
SPREADSHEET = {
    "window": "350-650",
    "activity_Bq": 740e3,
    "time_s": 5.0,
    "counts": 20799,
}


def split_seed(geometry: str, k: int) -> int:
    return SEED_BASE[geometry] + int(k)


def _config(geometry: str, k: int):
    from inveon.core.configuration import load_config

    cfg = load_config(CONFIG, strict_modality=True)
    pet = dataclasses.replace(cfg.modality_config, geometry_variant=geometry)
    timing = dataclasses.replace(
        cfg.timing, intervals_s=((SPLIT_S * k, SPLIT_S * (k + 1)),)
    )
    return dataclasses.replace(
        cfg,
        modality_config=pet,
        timing=timing,
        name=f"{cfg.name}_{geometry}_split{k}",
    )


def run(geometry: str, k: int, out_root: Path, bed: str = "default") -> dict[str, Any]:
    """One split. ``bed`` (diagnostic only): ``on``/``off`` forces ``BED``
    (v1.1 polyethylene bed, ``inveonPET.mac:215-221``) in or out of the
    geometry; ``default`` = as the variant (v1_1 with, archive_2012_07 without).
    """
    from inveon.pet.geometry import build_bed, get_variant
    from inveon.pet.simulation import PETSimulation

    class _Run(PETSimulation):
        def build_geometry(self) -> None:
            super().build_geometry()
            has = get_variant(geometry).has_bed
            if bed == "on" and not has:
                build_bed(self.sim)
            elif bed == "off" and has:
                self.sim.volume_manager.remove_volume("BED")

        def build_digitizer(self) -> None:
            super().build_digitizer()
            self.sim.actor_manager.get_actor("Stats").track_types_flag = True

    tag = geometry if bed == "default" else f"{geometry}_bed{bed}"
    out = out_root / tag / f"split{k}"
    sim = _Run(
        _config(geometry, k),
        output_dir=out,
        seed=split_seed(geometry, k),
        verbose_level="WARNING",
    )
    res = sim.run()
    stats = json.loads((out / "stats.txt").read_text(encoding="utf-8"))
    info = {
        "geometry": geometry,
        "bed": bed,
        "split": k,
        "interval_s": [SPLIT_S * k, SPLIT_S * (k + 1)],
        "seed": sim.seed,
        "events": res.manifest["pet"]["events_simulated"],
        "track_types": stats.get("track_types", {}).get("value"),
        "wall_time_s": res.wall_time_s,
        "counts_as_configured": res.manifest["pet"]["counts"],
    }
    (out / "b5_run.json").write_text(
        json.dumps(info, indent=2, default=str), encoding="utf-8"
    )
    print(json.dumps({k2: v for k2, v in info.items() if k2 != "track_types"}))
    return info


def analyse_split(out: Path) -> dict[str, Any]:
    from inveon.core.configuration import load_config
    from inveon.pet import constants as pc
    from inveon.pet.coincidence import chain_merge
    from inveon.pet.processing import process_hits_file

    info = json.loads((out / "b5_run.json").read_text(encoding="utf-8"))
    pet = load_config(CONFIG, strict_modality=True).modality_config
    rows = []
    for window in WINDOWS:
        for dt in DEAD_TIMES_NS:
            for policy in POLICIES:
                cfg = dataclasses.replace(
                    pet,
                    geometry_variant=info["geometry"],
                    digitizer=dataclasses.replace(
                        pet.digitizer, energy_window_keV=window, dead_time_ns=dt
                    ),
                    coincidence=dataclasses.replace(
                        pet.coincidence, multiples_policy=policy
                    ),
                )
                o = process_hits_file(out / "hits.root", cfg, int(info["seed"]))
                final = chain_merge(
                    o.delays, o.prompts, use_priority=pc.CHAIN_USE_PRIORITY
                )
                rows.append(
                    {
                        "window": f"{window[0]:.0f}-{window[1]:.0f}",
                        "dead_time_ns": dt,
                        "policy": policy,
                        "singles": int(o.stats["singles"]),
                        "singles_before_dead_time": int(o.stats["window"]),
                        "prompts": len(o.prompts),
                        "delayed": len(o.delays),
                        "final_coinc": len(final),
                    }
                )
    tt = info.get("track_types") or {}
    return {
        "geometry": info["geometry"],
        "split": info["split"],
        "seed": info["seed"],
        "events": int(info["events"]),
        "positrons_tracked": int(tt.get("e+", 0)) if isinstance(tt, dict) else None,
        "wall_time_s": info["wall_time_s"],
        "rows": rows,
    }


def summarise(splits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per geometry/window/dead time/policy: totals and the spread of the ten."""
    out = []
    keys = sorted(
        {
            (s["geometry"], r["window"], r["dead_time_ns"], r["policy"])
            for s in splits
            for r in s["rows"]
        }
    )
    for g, w, dt, pol in keys:
        ss = [s for s in splits if s["geometry"] == g]
        sel = []
        for s in ss:
            (r,) = [
                r
                for r in s["rows"]
                if (r["window"], r["dead_time_ns"], r["policy"]) == (w, dt, pol)
            ]
            sel.append((s, r))
        n_dec = sum(s["events"] for s, _ in sel)
        row: dict[str, Any] = {
            "geometry": g,
            "window": w,
            "dead_time_ns": dt,
            "policy": pol,
            "n_splits": len(sel),
            "decays": n_dec,
            "positrons_tracked": sum(s["positrons_tracked"] or 0 for s, _ in sel),
        }
        for name in ("prompts", "delayed", "final_coinc", "singles"):
            n = sum(r[name] for _, r in sel)
            per = [r[name] / s["events"] for s, r in sel]
            row[name] = n
            row[f"{name}_per_decay_percent"] = 100 * n / n_dec
            row[f"{name}_per_decay_err_percent"] = 100 * math.sqrt(n) / n_dec
            row[f"{name}_split_mean_percent"] = 100 * float(np.mean(per))
            row[f"{name}_split_sd_percent"] = 100 * float(np.std(per, ddof=1))
            row[f"{name}_per_split"] = [r[name] for _, r in sel]
        p = row["prompts_per_decay_percent"]
        row["prompts_per_positron_percent"] = p / BRANCHING_ASSUMED
        row["prompts_per_positron_err_percent"] = (
            row["prompts_per_decay_err_percent"] / BRANCHING_ASSUMED
        )
        out.append(row)
    return out


def analyse(out_root: Path, jobs: int = 1) -> dict[str, Any]:
    dirs = sorted(
        d
        for g in GEOMETRIES
        for d in (out_root / g).glob("split*")
        if (d / "b5_run.json").is_file()
    )
    if jobs > 1:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(jobs) as ex:
            splits = list(ex.map(analyse_split, dirs))
    else:
        splits = [analyse_split(d) for d in dirs]
    return {
        "config": str(CONFIG.relative_to(REPO)),
        "split_s": SPLIT_S,
        "branching_assumed": BRANCHING_ASSUMED,
        "branching_geant4": BRANCHING_G4,
        "published": PUBLISHED,
        "spreadsheet": SPREADSHEET,
        "splits": splits,
        "summary": summarise(splits),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("geometry", choices=GEOMETRIES)
    r.add_argument("split", type=int, choices=range(N_SPLITS))
    r.add_argument("out_root", type=Path)
    r.add_argument(
        "--bed",
        choices=("default", "on", "off"),
        default="default",
        help="diagnostic: force the v1.1 BED in/out",
    )
    d = sub.add_parser("analyse-dir", help="offline variants of one split directory")
    d.add_argument("split_dir", type=Path)
    a = sub.add_parser("analyse")
    a.add_argument("out_root", type=Path)
    a.add_argument("--json", type=Path, default=None)
    a.add_argument("--jobs", type=int, default=1)
    args = ap.parse_args()
    if args.cmd == "run":
        run(args.geometry, args.split, args.out_root, args.bed)
        return 0
    if args.cmd == "analyse-dir":
        res = analyse_split(args.split_dir)
        (args.split_dir / "b5_split_analysis.json").write_text(
            json.dumps(res, indent=2), encoding="utf-8"
        )
        for row in res["rows"]:
            print(
                json.dumps(row),
                f"per decay {100 * row['prompts'] / res['events']:.3f} %",
            )
        return 0
    rep = analyse(args.out_root, args.jobs)
    (args.json or args.out_root / "b5_analysis.json").write_text(
        json.dumps(rep, indent=2, default=str), encoding="utf-8"
    )
    for row in rep["summary"]:
        print(
            f"{row['geometry']:>15} {row['window']} DT {row['dead_time_ns']:>6.0f} ns "
            f"{row['policy']:>18}: prompts {row['prompts']:>7} = "
            f"{row['prompts_per_decay_percent']:.3f} +/- "
            f"{row['prompts_per_decay_err_percent']:.3f} % per decay "
            f"(splits {row['prompts_split_mean_percent']:.3f} +/- "
            f"{row['prompts_split_sd_percent']:.3f}); per e+ "
            f"{row['prompts_per_positron_percent']:.3f}; delayed {row['delayed']}, "
            f"finalCoinc {row['final_coinc']}, decays {row['decays']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
