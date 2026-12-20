"""B1 diagnostics of the PET paper-sensitivity discrepancy (reported, nothing tuned).

The port gives a higher absolute sensitivity than the published GATE 6.1
simulation (Lee, Gregor, Osborne, Mol Imaging 2013;12(7):434-445: 9.1 +/- 0.2 %
at 250-750 keV, 6.6 +/- 0.3 % at 350-650 keV). This script runs Geant4
variants of ``configs/pet/paper/sensitivity_250_750.yaml`` and then
re-processes the same hits offline with diagnostic digitizer variants.

Geant4 variants (``run``):

* ``baseline``: the paper-reconstructed config as committed (back-to-back
  511 keV point source in the 10 mm ``Plastic`` cube, ``legacy_off``);
* ``na22``: the same geometry with an opengate ``ion 11 22`` source
  (``G4RadioactiveDecayPhysics`` via ``physics_manager.enable_decay``,
  ``user_particle_life_time = 0`` so each nucleus decays at its event time;
  kinetic energy 0, point source). Branching ratios, positron spectrum and
  the 1274.5 keV gamma come from the Geant4 RadioactiveDecay data
  (``RadioactiveDecay6.1.2/z11.a22``), not from this script. The positron
  range in PMMA is simulated. Track counts per particle type
  (``SimulationStatisticsActor.track_types_flag``) give the number of
  positrons, so the sensitivity can be expressed per decay and per positron;
* ``dex_on``: baseline with ``physics.atomic_deexcitation: on``.

Offline variants (``analyse``), all on the same hits file and blurring seed:

* readout summing level: ``head`` (as written, GATE depth 1), ``block``,
  ``crystal`` (no readout: one pulse per crystal; running-sum winner rule
  applied within the chosen group);
* windows 250-750 and 350-650 keV, policy ``takeWinnerOfGoods`` (paper) and
  ``keepIfAllAreGoods`` (archive default);
* coincidence classification: same-event prompts vs. prompts formed by
  singles from different events;
* singles energy spectrum after blurring (before the window) and of the
  250-750 keV singles: fractions in 250-350, 350-650, 650-750 keV.

Usage::

    python validation/reports/pet_sensitivity_diagnostics.py run VARIANT OUT [--seed N]
    python validation/reports/pet_sensitivity_diagnostics.py analyse OUT [--json F]
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import yaml

REPO = Path(__file__).resolve().parents[2]
CONFIG = REPO / "configs" / "pet" / "paper" / "sensitivity_250_750.yaml"
WINDOWS = ((250.0, 750.0), (350.0, 650.0))
POLICIES = ("takeWinnerOfGoods", "keepIfAllAreGoods")
LEVELS = ("head", "block", "crystal")
PUBLISHED = {
    (250.0, 750.0): {"simulated": (9.1, 0.2), "measured": 9.32},
    (350.0, 650.0): {"simulated": (6.6, 0.3), "measured": 6.72},
}


# ----------------------------------------------------------------- Geant4 run
def _config(variant: str, duration_s: float | None = None):
    from inveon.core.configuration import config_from_dict

    raw = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    raw = copy.deepcopy(raw)
    raw["name"] = f"pet_sens_diag_{variant}"
    if duration_s is not None:
        raw["timing"] = {"intervals_s": [[0.0, float(duration_s)]]}
    if variant == "dex_on":
        raw["physics"]["atomic_deexcitation"] = "on"
    return config_from_dict(raw, source_path=CONFIG)


def run(
    variant: str, out: Path, seed: int | None, duration_s: float | None = None
) -> dict[str, Any]:
    from inveon.pet.simulation import PETSimulation

    class _Diag(PETSimulation):
        def build_sources(self) -> None:
            super().build_sources()
            if variant == "na22":
                for src in self.sim.source_manager.sources.values():
                    src.particle = "ion 11 22"
                    src.energy.type = "mono"
                    src.energy.mono = 0
                    src.user_particle_life_time = 0
                self.sim.physics_manager.enable_decay = True

        def build_digitizer(self) -> None:
            super().build_digitizer()
            self.sim.actor_manager.get_actor("Stats").track_types_flag = True

    assert variant in ("baseline", "na22", "dex_on"), variant
    sim = _Diag(
        _config(variant, duration_s), output_dir=out, seed=seed, verbose_level="WARNING"
    )
    res = sim.run()
    stats = json.loads((out / "stats.txt").read_text(encoding="utf-8"))
    info = {
        "variant": variant,
        "seed": sim.seed,
        "events": res.manifest["pet"]["events_simulated"],
        "track_types": stats.get("track_types", {}).get("value"),
        "wall_time_s": res.wall_time_s,
    }
    (out / "diagnostic_run.json").write_text(
        json.dumps(info, indent=2, default=str), encoding="utf-8"
    )
    print(json.dumps(info, indent=2, default=str))
    return info


# ------------------------------------------------------------ offline analysis
def _readout_at(level: str):
    """Running-sum readout grouping pulses by head, head+block or crystal."""
    from inveon.pet import constants as pc
    from inveon.pet import digitizer as dg

    def readout(pulses):
        n = dg._len(pulses)
        if n == 0:
            return {k: np.asarray(v)[:0] for k, v in pulses.items()}
        g = dg.event_groups(pulses)
        head = np.asarray(pulses["head"], dtype=np.int64)
        block = np.asarray(pulses["block"], dtype=np.int64)
        crystal = np.asarray(pulses["crystal"], dtype=np.int64)
        if level == "head":
            key = g * pc.N_HEADS + head
        elif level == "block":
            key = g * (pc.N_HEADS * pc.N_BLOCKS) + head * pc.N_BLOCKS + block
        else:
            key = g * pc.N_CRYSTALS_TOTAL + (
                crystal + pc.N_CRYSTALS_PER_BLOCK * (block + pc.N_BLOCKS * head)
            )
        _, first, inv = np.unique(key, return_index=True, return_inverse=True)
        inv = inv.reshape(-1)
        order = np.argsort(first, kind="stable")
        rank = np.empty_like(order)
        rank[order] = np.arange(len(order))
        gid = rank[inv]
        m = len(order)
        counts = np.bincount(gid, minlength=m)
        energy = np.asarray(pulses["energy"])
        winner = first[order].copy()
        total = np.bincount(gid, weights=energy, minlength=m)
        members: dict[int, list[int]] = {}
        for i in np.nonzero(counts[gid] > 1)[0]:
            members.setdefault(int(gid[i]), []).append(int(i))
        for grp, rows in members.items():
            w, s = rows[0], energy[rows[0]]
            for i in rows[1:]:
                if energy[i] > s:
                    w = i
                s = s + energy[i]
            winner[grp], total[grp] = w, s
        out = dg.table_take(pulses, winner)
        out["energy"] = total
        out["nCrystals"] = counts.astype(np.int64)
        return out

    return readout


def _pre_window_energies(hits_path: Path, pet, seed: int, level: str) -> np.ndarray:
    """Singles energies after readout+blurring, before the window (keV)."""
    from inveon.pet import digitizer as dg
    from inveon.pet.processing import iterate_hits

    rng = np.random.default_rng([int(seed), 0x50455433])
    ro = _readout_at(level)
    es = []
    for chunk in iterate_hits(hits_path):
        p = dg.adder(dg.hits_from_opengate(chunk))
        p = ro(p)
        p = dg.blurring(
            p,
            rng,
            pet.digitizer.blur_resolution,
            pet.digitizer.blur_reference_keV * 1e-3,
        )
        es.append(np.asarray(p["energy"]) * 1e3)
    return np.concatenate(es) if es else np.zeros(0)


def _fractions(e: np.ndarray) -> dict[str, Any]:
    n = int(((e >= 250) & (e <= 750)).sum())
    bands = {"250-350": (250, 350), "350-650": (350, 650), "650-750": (650, 750)}
    res: dict[str, Any] = {"n_250_750": n, "n_all": len(e)}
    for k, (a, b) in bands.items():
        if k == "350-650":
            m = (e >= a) & (e <= b)
        elif k == "250-350":
            m = (e >= a) & (e < b)
        else:
            m = (e > a) & (e <= b)
        c = int(m.sum())
        res[k] = {"count": c, "fraction_of_250_750": c / n if n else None}
    res["below_250_fraction_of_all"] = float((e < 250).mean()) if len(e) else None
    res["above_750_fraction_of_all"] = float((e > 750).mean()) if len(e) else None
    return res


def analyse(out: Path) -> dict[str, Any]:
    from inveon.core.configuration import load_config
    from inveon.pet import digitizer as dg
    from inveon.pet.config import validate_pet_section  # noqa: F401  (registers)
    from inveon.pet.processing import process_hits_file

    run_info = json.loads((out / "diagnostic_run.json").read_text(encoding="utf-8"))
    manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
    seed = int(manifest["seed"]["used"])
    decays = int(run_info["events"])
    tracks = run_info.get("track_types") or {}
    positrons = int(tracks.get("e+", 0)) if isinstance(tracks, dict) else 0
    pet = load_config(CONFIG).modality_config
    hits = out / "hits.root"
    rows = []
    original = dg.readout
    try:
        for level in LEVELS:
            dg.readout = _readout_at(level)
            for window in WINDOWS:
                for policy in POLICIES:
                    cfg = dataclasses.replace(
                        pet,
                        digitizer=dataclasses.replace(
                            pet.digitizer, energy_window_keV=window
                        ),
                        coincidence=dataclasses.replace(
                            pet.coincidence, multiples_policy=policy
                        ),
                    )
                    o = process_hits_file(hits, cfg, seed)
                    n = len(o.prompts)
                    ev = o.singles["eventID"]
                    rid = o.singles["runID"]
                    same = sum(
                        1
                        for c in o.prompts
                        if len({(int(rid[i]), int(ev[i])) for i in c.pulses}) == 1
                    )
                    p = n / decays
                    row = {
                        "readout_level": level,
                        "window_keV": list(window),
                        "policy": policy,
                        "prompts": n,
                        "same_event_prompts": same,
                        "delayed": len(o.delays),
                        "singles": int(o.stats["singles"]),
                        "sens_per_decay_percent": 100 * p,
                        "err_per_decay_percent": 100 * math.sqrt(p * (1 - p) / decays),
                    }
                    if positrons:
                        q = n / positrons
                        row["sens_per_positron_percent"] = 100 * q
                        row["err_per_positron_percent"] = 100 * math.sqrt(
                            q * (1 - q) / positrons
                        )
                    rows.append(row)
    finally:
        dg.readout = original
    spectra = {}
    for level in LEVELS:
        e = _pre_window_energies(hits, pet, seed, level)
        spectra[level] = _fractions(e)
    report = {
        "run": run_info,
        "seed": seed,
        "decays": decays,
        "positrons_tracked": positrons or None,
        "rows": rows,
        "pre_window_singles_spectrum": spectra,
        "published": {f"{a:.0f}-{b:.0f}": v for (a, b), v in PUBLISHED.items()},
    }
    return report


def _hasattr_indices() -> None:
    """Fail early if the coincidence objects lack ``pulses``."""
    from inveon.pet.coincidence import Coincidence

    assert "pulses" in {f.name for f in dataclasses.fields(Coincidence)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("variant", choices=("baseline", "na22", "dex_on"))
    r.add_argument("output_dir", type=Path)
    r.add_argument("--seed", type=int, default=None)
    r.add_argument(
        "--duration-s", type=float, default=None, help="default: config (10 s)"
    )
    a = sub.add_parser("analyse")
    a.add_argument("output_dir", type=Path)
    a.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()
    if args.cmd == "run":
        run(args.variant, args.output_dir, args.seed, args.duration_s)
        return 0
    _hasattr_indices()
    rep = analyse(args.output_dir)
    text = json.dumps(rep, indent=2, default=str)
    (args.json or args.output_dir / "diagnostics.json").write_text(
        text, encoding="utf-8"
    )
    for row in rep["rows"]:
        extra = (
            f"  per e+ {row['sens_per_positron_percent']:.3f} +/- {row['err_per_positron_percent']:.3f}"
            if "sens_per_positron_percent" in row
            else ""
        )
        print(
            f"{row['readout_level']:>7} {row['window_keV'][0]:.0f}-{row['window_keV'][1]:.0f}"
            f" {row['policy']:>18}: {row['sens_per_decay_percent']:.3f} +/- "
            f"{row['err_per_decay_percent']:.3f} % per decay ({row['prompts']}, same-event "
            f"{row['same_event_prompts']}, delayed {row['delayed']}){extra}"
        )
    print(json.dumps(rep["pre_window_singles_spectrum"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
