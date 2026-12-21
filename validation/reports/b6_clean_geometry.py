"""B6: does ``geometry.mode: clean`` differ from ``as_written``? (report only)

Runs the same configuration in both geometry modes with independent seeds
and compares the outputs (nothing is tuned; no thresholds). Report:
``validation/reports/B6_clean_vs_as_written_geometry.md``; decision D-022.

PET cases (Geant4 hits once per chunk, digitizer offline on the same hits):

* ``cube``: ``configs/pet/paper/sensitivity_250_750.yaml`` (back-to-back
  511 keV point source in the 10 mm acrylic cube, 20 kBq), chunks of 50 s
  (1e6 decays). Windows 250-750 and 350-650 keV, policy as configured
  (``takeWinnerOfGoods``).
* ``na22``: the bare Na-22 source in air of B5 case (c)
  (``configs/pet/paper/archive_na22_sensitivity_350_650.yaml`` on the v1.1
  geometry, ``pet_archived_na22_sensitivity.py``): ten 0.5 s splits of the
  740 kBq source, dead time and policy as configured (3 us paralysable,
  ``keepIfAllAreGoods``).

Per chunk: decays (Geant4 events), singles and prompts per window, the
singles spectrum before the window (10 keV bins), and for the cube the
V-PET-GEOM quantities (same-event coincidences with ``nCrystals == 1`` on
both sides, fraction of LORs within 2 mm of the origin; as
``tests/integration/test_pet_smoke_geant4.py``).

SPECT cases (``spect-analyse``): 1MGP10 and 5MWB10 at ROR 30 mm, Tc-99m
sphere (``configs/spect/paper/paper_sensitivity_*_ror30.yaml``); singles per
head before the window (``Singles_spblurring``) and final (``Singles``),
pre-window fraction in 126-154 keV, per-pixel chi2 of the two projections
and the counts and centroids of the pinhole spots.

Seeds: ``SEEDS[(case, mode)] + k`` for chunk ``k``.

Usage::

    python validation/reports/b6_clean_geometry.py pet-run CASE MODE K OUT_ROOT
    python validation/reports/b6_clean_geometry.py pet-analyse OUT_ROOT [--json F]
    python validation/reports/b6_clean_geometry.py spect-analyse TAG LABEL=ROOT... --json F

SPECT chunks are produced by ``spect_sensitivity_diagnostics.py`` (see
:func:`spect_run_doc`); ``ROOT`` holds ``c<K>/<TAG>/``.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

REPO = Path(__file__).resolve().parents[2]
PET_CONFIGS = {
    "cube": REPO / "configs" / "pet" / "paper" / "sensitivity_250_750.yaml",
    "na22": REPO
    / "configs"
    / "pet"
    / "paper"
    / "archive_na22_sensitivity_350_650.yaml",
}
PET_CHUNK_S = {"cube": 50.0, "na22": 0.5}
#: geometry modes; the two toggle diagnostics undo one resolution of the clean
#: geometry: ``clean_carter_as_written`` (carter/carter2 and their overlap with
#: the detector as written, rule P-3 and the LSO & carter part of P-1) and
#: ``clean_lightguides_as_written`` (the four light-guide boxes as written in
#: every block, overlapping the crystals: rules P-4..P-6 and the LSO & light
#: guide part of P-1); ``clean_carter_lightguides_as_written`` undoes both
PET_MODES = (
    "as_written",
    "clean",
    "clean_carter_as_written",
    "clean_lightguides_as_written",
    "clean_carter_lightguides_as_written",
)
SPECT_MODES = ("as_written", "clean", "clean_intended")
SEEDS = {
    ("cube", "as_written"): 2026122200,
    ("cube", "clean"): 2026122300,
    ("cube", "clean_carter_as_written"): 2026122350,
    ("cube", "clean_lightguides_as_written"): 2026122370,
    ("cube", "clean_carter_lightguides_as_written"): 2026122390,
    ("na22", "as_written"): 2026122400,
    ("na22", "clean"): 2026122500,
    ("na22", "clean_carter_as_written"): 2026122550,
    ("1MGP10", "as_written"): 2026122600,
    ("1MGP10", "clean"): 2026122700,
    ("5MWB10", "as_written"): 2026122100,
    ("5MWB10", "clean"): 2026122800,
    ("5MWB10", "clean_intended"): 2026122900,
}
WINDOWS = ((250.0, 750.0), (350.0, 650.0))
SPECTRUM_BINS_KEV = np.arange(0.0, 1500.0 + 10.0, 10.0)


def _geometry_mode(mode: str) -> str:
    return "as_written" if mode == "as_written" else "clean"


# ---------------------------------------------------------------- PET


def _pet_config(case: str, mode: str, k: int):
    from inveon.core.configuration import load_config

    cfg = load_config(PET_CONFIGS[case], strict_modality=True)
    pet = dataclasses.replace(cfg.modality_config, geometry_variant="v1_1")
    t = PET_CHUNK_S[case]
    timing = dataclasses.replace(cfg.timing, intervals_s=((t * k, t * (k + 1)),))
    geom = dataclasses.replace(cfg.geometry, mode=_geometry_mode(mode))
    if (
        mode.endswith("_as_written") and mode != "as_written"
    ):  # overlaps by construction
        geom = dataclasses.replace(geom, opengate_overlap_check=False)
    return dataclasses.replace(
        cfg,
        modality_config=pet,
        timing=timing,
        geometry=geom,
        name=f"b6_{case}_{mode}_chunk{k}",
    )


def _carter_as_written(sim: Any) -> None:
    """Toggle: replace the clean carter/carter2 and the head tungsten end pieces
    by the as-written carter/carter2 tubes (overlapping the detector)."""
    from inveon.core.geometry import add_tube
    from inveon.pet.geometry import DETECTOR_TREE

    vm = sim.volume_manager
    for name in (
        "W_end_pos_air",
        "W_end_neg_air",
        "W_end_pos",
        "W_end_neg",
        "carter",
        "carter2",
    ):
        vm.remove_volume(name)
    for row in DETECTOR_TREE[1:3]:
        rmin, rmax, h = row.dims
        add_tube(
            sim,
            row.name,
            rmin,
            rmax,
            h,
            mother="world",
            translation_mm=row.translation_mm,
            material=row.material,
        )


def _lightguides_as_written(sim: Any) -> None:
    """Toggle: replace the clean light-guide pieces by the four as-written
    light-guide boxes in every block, created before the crystals as in
    ``inveonPET.mac`` (so the crystals win the static locate, as written)."""
    from inveon.core.clean_geometry import build_nodes
    from inveon.core.geometry import add_box
    from inveon.pet import constants as pc
    from inveon.pet.clean import clean_detector_nodes

    vm = sim.volume_manager
    nodes = clean_detector_nodes()
    for n in nodes:
        if n.name.startswith("lightguide_") or n.name in ("crystal", "LSO"):
            vm.remove_volume(n.name)
    for name, t, size, mat in pc.LIGHTGUIDES:
        add_box(sim, name, size, mother="block", translation_mm=t, material=mat)
    build_nodes(sim, [n for n in nodes if n.name in ("crystal", "LSO")])


def pet_run(case: str, mode: str, k: int, out_root: Path) -> dict[str, Any]:
    from inveon.pet.simulation import PETSimulation

    class _Run(PETSimulation):
        def build_geometry(self) -> None:
            super().build_geometry()
            if "carter" in mode:
                _carter_as_written(self.sim)
            if "lightguides" in mode:
                _lightguides_as_written(self.sim)

    out = out_root / case / mode / f"chunk{k}"
    seed = SEEDS[(case, mode)] + k
    sim = _Run(
        _pet_config(case, mode, k), output_dir=out, seed=seed, verbose_level="WARNING"
    )
    res = sim.run()
    info = {
        "case": case,
        "mode": mode,
        "chunk": k,
        "seed": sim.seed,
        "interval_s": [PET_CHUNK_S[case] * k, PET_CHUNK_S[case] * (k + 1)],
        "decays": int(res.manifest["pet"]["events_simulated"]),
        "wall_time_s": res.wall_time_s,
        "opengate_overlap_check": sim.opengate_overlap_check,
    }
    info.update(_pet_chunk_analysis(out / "hits.root", sim.pet, sim.seed, case))
    (out / "b6_chunk.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    # the hits are large; everything the report needs is in b6_chunk.json
    for f in ("hits.root", "pet.root"):
        (out / f).unlink(missing_ok=True)
    print(json.dumps({x: info[x] for x in ("case", "mode", "chunk", "seed", "decays")}))
    return info


def _lor_quantities(tab: dict[str, np.ndarray]) -> dict[str, Any]:
    """V-PET-GEOM quantities of a coincidence table (source at the origin)."""
    if len(tab["eventID1"]) == 0:
        return {"n_coinc": 0, "n_same": 0, "n_true": 0, "n_true_within_2mm": 0}
    same = (tab["eventID1"] == tab["eventID2"]) & (tab["runID1"] == tab["runID2"])
    single = (tab["nCrystals1"] == 1) & (tab["nCrystals2"] == 1)
    p1 = np.column_stack([tab["globalPosX1"], tab["globalPosY1"], tab["globalPosZ1"]])
    p2 = np.column_stack([tab["globalPosX2"], tab["globalPosY2"], tab["globalPosZ2"]])
    d = np.linalg.norm(np.cross(p1, p2), axis=1) / np.linalg.norm(p2 - p1, axis=1)
    true = same & single
    return {
        "n_coinc": len(same),
        "n_same": int(same.sum()),
        "n_true": int(true.sum()),
        "n_true_within_2mm": int((d[true] <= 2.0).sum()),
        "n_same_within_2mm": int((d[same] <= 2.0).sum()),
    }


ZY_BINS_MM = (np.linspace(-64.0, 64.0, 81), np.linspace(-16.0, 16.0, 21))


def _zy_hist(singles: dict[str, np.ndarray]) -> list[list[int]]:
    """Singles per crystal-pitch bin of (z, head-frame y): where they are detected."""
    phi = np.deg2rad(22.5) * np.asarray(singles["headCopyNo"], dtype=float)
    x, y = np.asarray(singles["globalPosX"]), np.asarray(singles["globalPosY"])
    y_local = -x * np.sin(phi) + y * np.cos(phi)
    h, _, _ = np.histogram2d(
        np.asarray(singles["globalPosZ"]), y_local, bins=ZY_BINS_MM
    )
    return h.astype(int).tolist()


def _pet_chunk_analysis(hits: Path, pet: Any, seed: int, case: str) -> dict[str, Any]:
    from inveon.pet.coincidence import coincidence_table
    from inveon.pet.processing import PULSE_COLUMNS, process_hits_file

    rows = []
    for window in WINDOWS:
        cfg = dataclasses.replace(
            pet, digitizer=dataclasses.replace(pet.digitizer, energy_window_keV=window)
        )
        o = process_hits_file(hits, cfg, seed)
        row = {
            "window": f"{window[0]:.0f}-{window[1]:.0f}",
            "singles": int(o.stats["singles"]),
            "prompts": len(o.prompts),
            "delayed": len(o.delays),
        }
        if window == WINDOWS[0]:
            row["zy_hist"] = _zy_hist(o.singles)
        if case == "cube":
            row["lor"] = _lor_quantities(
                coincidence_table(o.prompts, o.singles, PULSE_COLUMNS)
            )
        rows.append(row)
    cfg = dataclasses.replace(
        pet,
        digitizer=dataclasses.replace(pet.digitizer, energy_window_keV=(0.0, 1.0e6)),
    )
    o = process_hits_file(hits, cfg, seed)
    e = np.asarray(o.singles["energy"]) * 1e3
    h, _ = np.histogram(e, bins=SPECTRUM_BINS_KEV)
    return {
        "rows": rows,
        "prewindow_singles": len(e),
        "prewindow_spectrum_10keV": h.tolist(),
        "prewindow_above_1500keV": int((e >= SPECTRUM_BINS_KEV[-1]).sum()),
    }


def _ratio(a: float, sa: float, b: float, sb: float) -> tuple[float, float]:
    r = a / b
    return r, r * math.sqrt((sa / a) ** 2 + (sb / b) ** 2)


def _diff_row(
    name: str, ref: dict[str, float], other: dict[str, float]
) -> dict[str, Any]:
    """Relative difference other/ref - 1 with its 1-sigma error and z score."""
    r, s = _ratio(other["value"], other["err"], ref["value"], ref["err"])
    return {
        "quantity": name,
        "as_written": ref,
        "other": other,
        "rel_diff_percent": 100 * (r - 1),
        "rel_diff_err_percent": 100 * s,
        "z": (r - 1) / s if s > 0 else None,
    }


def pet_analyse(out_root: Path) -> dict[str, Any]:
    chunks = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(out_root.glob("*/*/chunk*/b6_chunk.json"))
    ]
    agg: dict[tuple[str, str], dict[str, Any]] = {}
    for c in chunks:
        a = agg.setdefault(
            (c["case"], c["mode"]),
            {
                "chunks": [],
                "seeds": [],
                "decays": 0,
                "time_s": 0.0,
                "rows": {},
                "spec": None,
            },
        )
        a["chunks"].append(c["chunk"])
        a["seeds"].append(c["seed"])
        a["decays"] += c["decays"]
        a["time_s"] += c["interval_s"][1] - c["interval_s"][0]
        sp = np.asarray(c["prewindow_spectrum_10keV"], dtype=float)
        a["spec"] = sp if a["spec"] is None else a["spec"] + sp
        a.setdefault("prewindow_singles", 0)
        a["prewindow_singles"] += c["prewindow_singles"]
        for r in c["rows"]:
            t = a["rows"].setdefault(
                r["window"], {"singles": 0, "prompts": 0, "delayed": 0}
            )
            for x in ("singles", "prompts", "delayed"):
                t[x] += r[x]
            if "lor" in r:
                lo = t.setdefault("lor", {})
                for x, v in r["lor"].items():
                    lo[x] = lo.get(x, 0) + v
    summary: dict[str, Any] = {}
    for (case, mode), a in sorted(agg.items()):
        n = a["decays"]
        q: dict[str, dict[str, float]] = {}
        for w, t in a["rows"].items():
            p = t["prompts"]
            q[f"prompts_per_decay_{w}"] = {
                "value": p / n,
                "err": math.sqrt(p) / n,
                "n": p,
            }
            s = t["singles"]
            q[f"singles_rate_cps_{w}"] = {
                "value": s / a["time_s"],
                "err": math.sqrt(s) / a["time_s"],
                "n": s,
            }
            if "lor" in t:
                lo = t["lor"]
                m, k = lo["n_true"], lo["n_true_within_2mm"]
                f = k / m
                q[f"lor_true_within_2mm_{w}"] = {
                    "value": f,
                    "err": math.sqrt(f * (1 - f) / m),
                    "n": m,
                }
        sp, tot = a["spec"], a["prewindow_singles"]
        lo_e = SPECTRUM_BINS_KEV[:-1]
        for band, (b0, b1) in {
            "0-250": (0, 250),
            "250-350": (250, 350),
            "350-650": (350, 650),
            "650-750": (650, 750),
            "750-1500": (750, 1500),
        }.items():
            c = float(sp[(lo_e >= b0) & (lo_e < b1)].sum())
            f = c / tot
            q[f"prewindow_fraction_{band}"] = {
                "value": f,
                "err": math.sqrt(f * (1 - f) / tot),
                "n": c,
            }
        summary[f"{case}/{mode}"] = {
            "case": case,
            "mode": mode,
            "chunks": sorted(a["chunks"]),
            "seeds": sorted(a["seeds"]),
            "decays": n,
            "time_s": a["time_s"],
            "quantities": q,
        }
    diffs = []
    for s in summary.values():
        if s["mode"] == "as_written":
            continue
        ref = summary.get(f"{s['case']}/as_written")
        if ref is None:
            continue
        for name, v in s["quantities"].items():
            if name in ref["quantities"]:
                d = _diff_row(name, ref["quantities"][name], v)
                d["case"], d["mode"] = s["case"], s["mode"]
                diffs.append(d)
    return {"summary": summary, "differences": diffs}


# ---------------------------------------------------------------- SPECT


def spect_run_doc() -> None:
    """SPECT chunks are run with ``spect_sensitivity_diagnostics.py``:

    ``spect_sensitivity_diagnostics.py OUT/cK --tag 5MWB10_ror30 --duration-s
    15.5 --seed SEEDS[(coll, mode)] + K --geometry-mode MODE
    [--clean-precedence effective|intended]`` (15.5 s x 7.4 MBq = 1.147e8
    Tc-99m photons per chunk, both heads stationary at ROR 30 mm). Each chunk
    writes ``singles.root`` (every digitizer stage), ``projection_run0.bin``
    (GateMonitor ``convert`` image, 2 x 72 x 72 ``<u2``; analysed here) and
    ``spect_sensitivity_diagnostics.json``.
    """


SPECT_STAGES = {"prewindow": "Singles_spblurring", "final": "Singles"}
SPOT_RADIUS_PX = 8.0


def _spect_chunks(root: Path, tag: str) -> list[Path]:
    return sorted(
        p.parent for p in root.glob(f"c*/{tag}/spect_sensitivity_diagnostics.json")
    )


def _spots(tag_dir: Path) -> list[dict[str, Any]]:
    """Predicted spot centres (row, col) of the source centre through each aperture."""
    from inveon.core.configuration import load_config
    from inveon.spect.collimators import apertures, project_point
    from inveon.spect.simulation import SPECTSimulation

    cfg = load_config(
        REPO / f"configs/spect/paper/paper_sensitivity_{tag_dir.name}.yaml"
    )
    s = SPECTSimulation(cfg, output_dir=tag_dir / "_spots", verbose_level="WARNING")
    out = []
    for ap in apertures(s.model, s.overrides):
        pr = project_point(s.model, np.zeros(3), ap, s.overrides)
        out.append({"head": ap.head, "keel": ap.keel, "row": pr.row, "col": pr.col})
    return out


def spect_analyse(tag: str, modes: list[tuple[str, Path]]) -> dict[str, Any]:
    """Aggregate the chunks of each mode; differences against the first mode."""
    from inveon.spect.projections import read_id_projection

    agg: dict[str, dict[str, Any]] = {}
    spots = None
    for label, root in modes:
        chunks = _spect_chunks(root, tag)
        if not chunks:
            raise SystemExit(f"{label}: no chunks under {root}")
        if spots is None:
            spots = _spots(chunks[0])
        a: dict[str, Any] = {
            "root": str(root),
            "seeds": [],
            "primaries": 0,
            "exposure_MBq_s": 0.0,
            "counts": {},
            "image": None,
            "geometry": set(),
        }
        for c in chunks:
            d = json.loads(
                (c / "spect_sensitivity_diagnostics.json").read_text(encoding="utf-8")
            )
            a["seeds"].append(d["seed"])
            a["primaries"] += int(d["events"])
            a["exposure_MBq_s"] += d["duration_s"] * d["activity_MBq"]
            a["geometry"].add(
                f"{d.get('geometry_mode', 'as_written')}/{d.get('clean_precedence', '-')}"
            )
            for key, stage in SPECT_STAGES.items():
                for h in ("head0", "head1", "both"):
                    k = f"{key}_{h}"
                    a["counts"][k] = (
                        a["counts"].get(k, 0) + d["stages"][stage][h]["counts"]
                    )
            k = "prewindow_in_126_154"
            a["counts"][k] = a["counts"].get(k, 0) + d["pre_window_in_126_154"]
            img = read_id_projection(c / "projection_run0.bin").astype(np.int64)
            a["image"] = img if a["image"] is None else a["image"] + img
        a["geometry"] = sorted(a["geometry"])
        agg[label] = a
    ref_label = modes[0][0]
    rows, cols = np.mgrid[0:72, 0:72] + 0.5
    summary: dict[str, Any] = {}
    for label, a in agg.items():
        e = a["exposure_MBq_s"]
        q: dict[str, dict[str, float]] = {}
        for k, n in a["counts"].items():
            if k == "prewindow_in_126_154":
                tot = a["counts"]["prewindow_both"]
                f = n / tot
                q["prewindow_fraction_in_126_154"] = {
                    "value": f,
                    "err": math.sqrt(f * (1 - f) / tot),
                    "n": n,
                }
                continue
            q[f"{k}_cps_per_MBq"] = {"value": n / e, "err": math.sqrt(n) / e, "n": n}
        sp = []
        for spot in spots or []:
            img = a["image"][spot["head"]].astype(float)
            dist = np.hypot(rows - spot["row"], cols - spot["col"])
            near = dist <= SPOT_RADIUS_PX
            # pixels nearer to another spot of the same head are excluded
            for other in spots:
                if other is not spot and other["head"] == spot["head"]:
                    near &= dist <= np.hypot(rows - other["row"], cols - other["col"])
            w = img[near]
            n = w.sum()
            r0 = float((w * rows[near]).sum() / n)
            c0 = float((w * cols[near]).sum() / n)
            sr = float(np.sqrt((w * (rows[near] - r0) ** 2).sum()) / n)
            sc = float(np.sqrt((w * (cols[near] - c0) ** 2).sum()) / n)
            sp.append(
                {
                    **spot,
                    "counts": int(n),
                    "cps_per_MBq": n / e,
                    "cps_per_MBq_err": math.sqrt(n) / e,
                    "centroid_row": r0,
                    "centroid_row_err": sr,
                    "centroid_col": c0,
                    "centroid_col_err": sc,
                }
            )
        summary[label] = {
            "root": a["root"],
            "geometry": a["geometry"],
            "seeds": sorted(a["seeds"]),
            "primaries": a["primaries"],
            "exposure_MBq_s": e,
            "quantities": q,
            "spots": sp,
            "image_total": [int(a["image"][h].sum()) for h in (0, 1)],
        }
    diffs = []
    chi2 = {}
    from scipy.stats import chi2 as chi2_dist

    for label, s in summary.items():
        if label == ref_label:
            continue
        for name, v in s["quantities"].items():
            d = _diff_row(name, summary[ref_label]["quantities"][name], v)
            d["case"], d["mode"] = tag, label
            diffs.append(d)
        for sp_ref, sp_o in zip(summary[ref_label]["spots"], s["spots"], strict=True):
            base = f"spot_h{sp_ref['head']}_{sp_ref['keel']}"
            d = _diff_row(
                f"{base}_cps_per_MBq",
                {"value": sp_ref["cps_per_MBq"], "err": sp_ref["cps_per_MBq_err"]},
                {"value": sp_o["cps_per_MBq"], "err": sp_o["cps_per_MBq_err"]},
            )
            d["case"], d["mode"] = tag, label
            diffs.append(d)
            for ax in ("row", "col"):
                dv = sp_o[f"centroid_{ax}"] - sp_ref[f"centroid_{ax}"]
                de = math.hypot(
                    sp_o[f"centroid_{ax}_err"], sp_ref[f"centroid_{ax}_err"]
                )
                diffs.append(
                    {
                        "quantity": f"{base}_centroid_{ax}_shift_px",
                        "case": tag,
                        "mode": label,
                        "as_written": {
                            "value": sp_ref[f"centroid_{ax}"],
                            "err": sp_ref[f"centroid_{ax}_err"],
                        },
                        "other": {
                            "value": sp_o[f"centroid_{ax}"],
                            "err": sp_o[f"centroid_{ax}_err"],
                        },
                        "shift": dv,
                        "shift_err": de,
                        "z": dv / de if de > 0 else None,
                    }
                )
        # per-pixel chi2 of the two projections, rates scaled by exposure
        A, B = agg[ref_label]["image"].astype(float), agg[label]["image"].astype(float)
        ea, eb = agg[ref_label]["exposure_MBq_s"], agg[label]["exposure_MBq_s"]
        per_head = {}
        for h in (0, 1):
            # pooled two-sample test: rate r = (A + B) / (ea + eb) estimates the
            # common rate; var(B/eb - A/ea) = r/eb + r/ea (valid for unequal
            # exposures, unlike the observed-count variance)
            r = (A[h] + B[h]) / (ea + eb)
            num = (B[h] / eb - A[h] / ea) ** 2
            den = r / eb + r / ea
            m = (A[h] + B[h]) > 0
            x2, ndf = float((num[m] / den[m]).sum()), int(m.sum())
            m10 = (A[h] + B[h]) >= 20  # pixels with >= 20 counts (Gaussian regime)
            x2b = float((num[m10] / den[m10]).sum())
            per_head[f"head{h}"] = {
                "chi2": x2,
                "ndf": ndf,
                "p_value": float(chi2_dist.sf(x2, ndf)),
                "chi2_pixels_ge20": x2b,
                "ndf_pixels_ge20": int(m10.sum()),
                "p_value_pixels_ge20": float(chi2_dist.sf(x2b, int(m10.sum()))),
            }
        chi2[label] = per_head
    return {
        "tag": tag,
        "reference": ref_label,
        "summary": summary,
        "differences": diffs,
        "projection_chi2": chi2,
    }


# ---------------------------------------------------------------- inventory


def _densities() -> dict[str, float]:
    from inveon.core.materials import materials_db_path, read_material_db

    return {
        k: v.density_g_cm3
        for k, v in read_material_db(materials_db_path()).materials.items()
    }


def _region_table(aw, cl, pts: np.ndarray, vbox: float) -> list[dict[str, Any]]:
    """Overlap regions of ``aw`` (claimant sets) with the as-written located
    material and the clean material at the same points."""
    ca, cc = aw.classify(pts, cell_mm=1.0), cl.classify(pts, cell_mm=1.0)
    keys = ca.overlap_keys()
    ma, mc = ca.located_materials(), cc.located_materials()
    na = ca.located_names()
    inst = aw.instances
    claim: dict[str, set[str]] = {}
    multi = ca.counts[ca.point] >= 2
    for k, i in zip(ca.point[multi], ca.instance[multi], strict=True):
        claim.setdefault(" & ".join(keys[int(k)]), set()).add(inst[int(i)].material)
    rows: dict[str, dict[str, Any]] = {}
    for k, key in keys.items():
        r = rows.setdefault(
            " & ".join(key), {"points": 0, "aw": Counter(), "clean": Counter()}
        )
        r["points"] += 1
        r["aw"][f"{na[k]} ({ma[k]})"] += 1
        r["clean"][str(mc[k])] += 1
    n = len(pts)
    out = []
    for key, r in sorted(rows.items(), key=lambda kv: -kv[1]["points"]):
        f = r["points"] / n
        out.append(
            {
                "region": key,
                "volume_mm3": f * vbox,
                "volume_err_mm3": math.sqrt(f * (1 - f) / n) * vbox,
                "claimant_materials": sorted(claim[key]),
                "as_written_locate": {
                    k2: v / r["points"] for k2, v in r["aw"].most_common()
                },
                "clean_material": {
                    k2: v / r["points"] for k2, v in r["clean"].most_common()
                },
            }
        )
    # outside the as-written overlaps: where does clean differ? (must be air -> air only)
    single = np.ones(n, bool)
    single[list(keys)] = False
    d = single & (ma != mc)
    changed = Counter(zip(ma[d].tolist(), mc[d].tolist(), strict=True))
    out.append(
        {
            "region": "(outside the as-written overlaps)",
            "changes_mm3": {
                f"{a} -> {b}": c / n * vbox for (a, b), c in changed.items()
            },
        }
    )
    return out


def inventory(n_pet: int, n_spect: int, seed: int = 20261221) -> dict[str, Any]:
    from types import SimpleNamespace

    from inveon.core.clean_geometry import material_masses
    from inveon.core.solid_model import sample_box
    from inveon.pet.clean import as_written_tree, clean_tree

    dens = _densities()
    rep: dict[str, Any] = {"seed": seed}
    # PET: annulus 74 <= r <= 103 mm, |z| <= 70 mm (outside it the trees are identical)
    cube = SimpleNamespace(
        type="cube",
        size_mm=(10, 10, 10),
        material="Plastic",
        translation_mm=(0, 0, 0),
        insertion="before_bed",
    )
    aw, cl = as_written_tree(cube), clean_tree(cube)
    rng = np.random.default_rng(seed)
    lo, hi = (-103.0, -103.0, -70.0), (103.0, 103.0, 70.0)
    vbox = float(np.prod(np.subtract(hi, lo)))
    p = sample_box(rng, lo, hi, n_pet)
    r = np.hypot(p[:, 0], p[:, 1])
    p = p[(r >= 74.0) & (r <= 103.0)]
    rep["pet"] = {
        "region": "74 <= r <= 103 mm, |z| <= 70 mm",
        "points": len(p),
        "region_volume_mm3": math.pi * (103.0**2 - 74.0**2) * 140.0,
        "regions": _region_table(aw, cl, p, math.pi * (103.0**2 - 74.0**2) * 140.0),
        "masses": material_masses(
            {"as_written": aw, "clean": cl},
            dens,
            lo,
            hi,
            n_pet,
            seed=seed + 1,
            mask=lambda q: (
                (np.hypot(q[:, 0], q[:, 1]) >= 74.0)
                & (np.hypot(q[:, 0], q[:, 1]) <= 103.0)
            ),
        ),
    }
    # SPECT 5MWB10: collimator region of head 0 (both heads identical)
    try:
        from inveon.core.configuration import load_config
        from inveon.spect.clean import clean_tree as spect_clean
        from inveon.spect.clean import macro_tree
        from inveon.spect.simulation import SPECTSimulation
    except ImportError:  # pragma: no cover
        return rep
    cfg = load_config(REPO / "configs/spect/paper/paper_sensitivity_5MWB10_ror30.yaml")
    s = SPECTSimulation(
        cfg, output_dir=REPO / "output" / "_b6_inventory", verbose_level="WARNING"
    )
    x0 = float(s.overrides.head_translation_mm)
    lo, hi = (x0 - 106.0, -45.0, -45.0), (x0 - 75.0, 45.0, 45.0)
    vbox = float(np.prod(np.subtract(hi, lo)))
    trees = {
        "as_written": macro_tree(s.model, s.overrides),
        "clean": spect_clean(s.model, "effective", s.overrides),
        "clean_intended": spect_clean(s.model, "intended", s.overrides),
    }
    p = sample_box(np.random.default_rng(seed + 2), lo, hi, n_spect)
    rep["spect_5MWB10"] = {
        "region": f"head 0 collimator box x {lo[0]:.1f}..{hi[0]:.1f}, |y|, |z| <= 45 mm",
        "points": n_spect,
        "region_volume_mm3": vbox,
        "regions": _region_table(trees["as_written"], trees["clean"], p, vbox),
        "regions_intended": _region_table(
            trees["as_written"], trees["clean_intended"], p, vbox
        ),
        "masses": material_masses(trees, dens, lo, hi, n_spect, seed=seed + 3),
    }
    return rep


# ---------------------------------------------------------------- printing


def _print_diffs(rep: dict[str, Any]) -> None:
    for key, s in rep["summary"].items():
        n = s.get("decays", s.get("primaries"))
        print(f"{key}: decays/primaries {n}, seeds {s['seeds']}")
    for d in rep["differences"]:
        a, o = d["as_written"], d["other"]
        z = d["z"]
        if "shift" in d:
            print(
                f"{d['case']:>7} {d['mode']:>24} {d['quantity']:>34}: "
                f"{a['value']:.3f} -> {o['value']:.3f} px, shift {d['shift']:+.4f} +- "
                f"{d['shift_err']:.4f} (z {z:+.1f})"
            )
            continue
        print(
            f"{d['case']:>7} {d['mode']:>24} {d['quantity']:>34}: "
            f"{a['value']:.6g} +- {a['err']:.2g} -> {o['value']:.6g} +- {o['err']:.2g}  "
            f"{d['rel_diff_percent']:+.3f} +- {d['rel_diff_err_percent']:.3f} % "
            f"(z {z:+.1f})"
            if z is not None
            else f"{d['case']} {d['mode']} {d['quantity']}: n/a"
        )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("pet-run")
    r.add_argument("case", choices=sorted(PET_CONFIGS))
    r.add_argument("mode", choices=PET_MODES)
    r.add_argument("chunk", type=int)
    r.add_argument("out_root", type=Path)
    a = sub.add_parser("pet-analyse")
    a.add_argument("out_root", type=Path)
    a.add_argument("--json", type=Path, default=None)
    sa = sub.add_parser("spect-analyse")
    sa.add_argument("tag")
    sa.add_argument("modes", nargs="+", help="LABEL=ROOT (first = reference)")
    sa.add_argument("--json", type=Path, required=True)
    iv = sub.add_parser("inventory", help="overlap inventory and masses (no Geant4)")
    iv.add_argument("--n-pet", type=int, default=2_000_000)
    iv.add_argument("--n-spect", type=int, default=2_000_000)
    iv.add_argument("--json", type=Path, required=True)
    args = ap.parse_args()
    if args.cmd == "inventory":
        rep = inventory(args.n_pet, args.n_spect)
        args.json.write_text(json.dumps(rep, indent=1, default=float), encoding="utf-8")
        for case in ("pet", "spect_5MWB10"):
            if case not in rep:
                continue
            print(case, rep[case]["region"])
            for r in rep[case]["regions"]:
                print("  ", json.dumps(r, default=float))
            m = rep[case]["masses"]
            for t, mm in m["mass_g"].items():
                print("  mass", t, {k: round(v, 3) for k, v in mm.items()})
            for t, dd in m["diff_g"].items():
                print(
                    "  diff",
                    t,
                    {k: (round(v[0], 3), round(v[1], 3)) for k, v in dd.items()},
                )
        return 0
    if args.cmd == "spect-analyse":
        modes = [(m.split("=", 1)[0], Path(m.split("=", 1)[1])) for m in args.modes]
        rep = spect_analyse(args.tag, modes)
        args.json.write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
        _print_diffs(rep)
        print(json.dumps(rep["projection_chi2"], indent=1))
        return 0
    if args.cmd == "pet-run":
        pet_run(args.case, args.mode, args.chunk, args.out_root)
        return 0
    if args.cmd == "pet-analyse":
        rep = pet_analyse(args.out_root)
        (args.json or args.out_root / "b6_pet_analysis.json").write_text(
            json.dumps(rep, indent=1), encoding="utf-8"
        )
        _print_diffs(rep)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
