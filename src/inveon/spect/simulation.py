"""SPECT simulation (M4-M5): geometry, sources, hits, offline digitizer, projections.

:class:`SPECTSimulation` replays the configured legacy macros
(:mod:`inveon.spect.legacy`), builds the as-written geometry
(:mod:`inveon.spect.geometry`), the sources (:mod:`inveon.spect.sources`) and
one native actor: a ``DigitizerHitsCollectionActor`` on the NaI ``pixel``
volume (the legacy ``attachCrystalSD``). After the Geant4 run the offline
chain (:mod:`inveon.spect.digitizer`) produces the singles stages and the
projections (:mod:`inveon.spect.projections`).

Outputs in the output directory:

* ``hits.root`` (tree ``hits``) — native opengate pixel hits;
* ``singles.root`` — trees ``Singles_adder``, ``Singles_readout``,
  ``Singles_blurring``, ``Singles_spblurring``, ``Singles_thresholder``,
  ``Singles_upholder`` (whichever the macro inserts) and ``Singles`` (final),
  columns of OUT-1 (MeV, mm, ns) incl. legacy ``headID/crystalID/pixelID``
  and opengate copy numbers;
* ``projection_run<k>.bin`` (SP-7a, 2 × 72 × 72 ``<u2``) per run, plus
  ``projection_merged.bin`` and ``projection_merged.bin.stat`` (SP-7 merge);
* ``projection_interfile.hdr/.sin`` (SP-7b) when the macro enables it;
* ``spect_outputs.json`` and the ``spect`` block of ``run_manifest.json``.

Missing legacy inputs (``inveonSPECT.mac``: ``T99M_sphere.mac``,
``T99M_digitizer.mac``; calibration: ``voxelized_calibration*.mac``) make
:meth:`build` raise :class:`MissingLegacyInputError` ("missing legacy input
(Q-FILES)") unless the file is supplied in ``spect.user_files``.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np

from inveon.core import units
from inveon.core.configuration import ConfigError
from inveon.core.manifest import write_manifest
from inveon.core.simulation import BaseSimulation, RunResult

from .config import SPECTConfig
from .digitizer import ChainSettings, chain_from_spec, run_chain
from .geometry import (
    HEAD,
    GeometryOverrides,
    build_volumes,
    head_translation_from_ror,
    world_transforms,
)
from .ids import copies_from_unique_volume_id
from .legacy import MacroModel, MissingInputError, interpret
from .motion import orbit_angles
from .projections import (
    id_projection,
    interfile_projection,
    merge_projections,
    write_id_projection,
    write_interfile,
)
from .sources import SourceRecord, add_sources

__all__ = [
    "HITS_ATTRIBUTES",
    "SIMULATION_CLASS",
    "MissingLegacyInputError",
    "SPECTSimulation",
    "load_hits",
    "postprocess",
]

log = logging.getLogger(__name__)

HITS_ATTRIBUTES = [
    "RunID",
    "EventID",
    "TotalEnergyDeposit",
    "PostPosition",
    "GlobalTime",
    "PreStepUniqueVolumeID",
]


class MissingLegacyInputError(MissingInputError):
    """Raised when a protocol needs a file absent from the archive (Q-FILES)."""


def required_missing(
    model: MacroModel, user_files: dict[str, str]
) -> list[tuple[str, str, str]]:
    """Missing macros that carry model content (visualisation ones excluded)."""
    return [
        m
        for m in model.missing
        if "visualisation only" not in m[2] and m[0] not in user_files
    ]


class SPECTSimulation(BaseSimulation):
    """Inveon SPECT simulation (as-written legacy model; opt-in clean, D-022)."""

    modality = "spect"
    #: SH-7: the as-written geometry overlaps (F-SP1..3, 5MWB10); opengate's
    #: init-time overlap check is fatal on overlaps, so it is off for runs.
    #: The overlaps are asserted by run_overlap_check (T-OVERLAP).
    OPENGATE_OVERLAP_CHECK = False

    def __init__(self, config: Any, **kw: Any) -> None:
        super().__init__(config, **kw)
        sc = self.config.modality_config
        if not isinstance(sc, SPECTConfig):
            raise TypeError("spect section was not validated (inveon.spect.config)")
        self.spect: SPECTConfig = sc
        if not sc.macros:
            raise ConfigError(
                "spect.macros: required non-empty list of macro references"
            )
        self.model: MacroModel = interpret(*sc.macros, user_files=sc.user_files)
        t = None if sc.ror_mm is None else head_translation_from_ror(sc.ror_mm)
        self.overrides = GeometryOverrides(head_translation_mm=t, heads=sc.heads)
        self.run_angles = orbit_angles(
            self.model, self.config.timing.intervals_s, sc.head_orbit_speed_deg_per_s
        )
        self.source_records: list[SourceRecord] = []
        self.chain: ChainSettings | None = (
            chain_from_spec(self.model.digitizer)
            if self.model.digitizer.modules
            else None
        )
        self.sd_attached = False
        self.notes: list[str] = []

    # ------------------------------------------------------------------ hooks
    def build_geometry(self) -> None:
        missing = required_missing(self.model, self.spect.user_files)
        if missing:
            lines = "; ".join(
                f"{k} (executed at {src}: {why})" for k, src, why in missing
            )
            raise MissingLegacyInputError(
                f"missing legacy input (Q-FILES): {lines}. Supply the file(s) with "
                "spect.user_files: {<macro key>: <path>} to run this protocol."
            )
        if HEAD in self.model.volumes:
            mt = self.model.volumes[HEAD].translation
            if (
                mt is not None
                and self.overrides.head_translation_mm is not None
                and abs(mt.value[0] - self.overrides.head_translation_mm) > 1e-9
            ):
                self.notes.append(
                    f"SPECThead translation {mt.value[0]} mm ({mt.source}) replaced by "
                    f"ROR rule T = {self.overrides.head_translation_mm} mm "
                    f"(ror_mm = {self.spect.ror_mm})"
                )
        skip: list[str] = []
        clean_nodes = None
        if self.config.geometry.mode == "clean":  # D-022, checked at load time
            from inveon.core.clean_geometry import build_nodes

            from .clean import (
                PLATE,
                check_clean_config,
                clean_collimator_nodes,
                collimator_volume_names,
            )
            from .collimators import collimator_of

            check_clean_config(self.spect, self.config.geometry.clean_precedence)
            col = collimator_of(self.model)
            if col == "5MWB10":
                skip = collimator_volume_names(self.model, PLATE)
                clean_nodes = clean_collimator_nodes(
                    self.model, self.config.geometry.clean_precedence, self.overrides
                )
            elif col != "1MGP10":  # pragma: no cover - rejected by the config check
                raise ConfigError(
                    f"geometry.mode 'clean': collimator {col} not implemented"
                )
            self.notes.append(
                f"geometry.mode clean ({self.config.geometry.clean_precedence}), "
                f"collimator {col}"
                + (
                    ""
                    if clean_nodes
                    else ": no overlaps, as-written geometry unchanged"
                )
            )
        self.volumes = build_volumes(
            self.sim, self.model, self.overrides, self.run_angles, skip=skip
        )
        if clean_nodes:
            self.volumes.update(build_nodes(self.sim, clean_nodes))
        for name in self.spect.paper_phantoms:
            from inveon.core.geometry import add_sphere
            from inveon.phantoms.spect_phantoms import PAPER_PHANTOMS

            d = PAPER_PHANTOMS[name]
            self.volumes[str(d["volume"])] = add_sphere(
                self.sim,
                str(d["volume"]),
                0.0,
                float(d["radius_mm"]),  # type: ignore[arg-type]
                material=str(d["material"]),
            )
            self.notes.append(f"paper phantom {name}: {d['label']}")

    def build_sources(self) -> None:
        self.source_records = add_sources(
            self.sim,
            self.model,
            histogram_semantics=self.spect.histogram_semantics,
            paper_sources=self.spect.paper_sources,
            test_source=self.spect.test_source,
        )
        if not self.source_records:
            self.notes.append("no source defined by the replayed macros")

    def build_digitizer(self) -> None:
        sd = [c.value for c in self.model.crystal_sd]
        if "pixel" in sd or self.spect.force_crystal_sd:
            hc = self.sim.add_actor("DigitizerHitsCollectionActor", "hits")
            hc.attached_to = "pixel"
            hc.authorize_repeated_volumes = True
            hc.attributes = list(HITS_ATTRIBUTES)
            hc.output_filename = "hits.root"
            self.sd_attached = True
            if "pixel" not in sd:
                self.notes.append(
                    "pixel SD attached by force_crystal_sd (not in macro)"
                )
        else:
            self.notes.append(
                "no attachCrystalSD in the replayed macros: no detector output "
                "(as written; e.g. inveonSPECT.mac:155 is commented)"
            )
        stats = self.sim.add_actor("SimulationStatisticsActor", "stats")
        stats.output_filename = "stats.txt"

    def expected_primaries(self) -> list[float] | None:
        act = sum(r.activity_bq for r in self.source_records)
        return [act * (b - a) for a, b in self.config.timing.intervals_s]

    # ------------------------------------------------------------------ run
    def run(
        self, *, start_new_process: bool = False, dry_run: bool = False
    ) -> RunResult:
        result = super().run(start_new_process=start_new_process, dry_run=dry_run)
        info: dict[str, Any] = {
            "macros": list(self.spect.macros),
            "executed": self.model.executed,
            "skipped": self.model.skipped,
            "missing": self.model.missing,
            "head_translation_mm": self.overrides.head_translation_mm,
            "run_orbit_angles_deg": self.run_angles,
            "sources": [r.__dict__ for r in self.source_records],
            "digitizer": None if self.chain is None else self.chain.__dict__,
            "notes": self.notes,
            "native_stages": ["pixel hits (DigitizerHitsCollectionActor)"],
            "offline_stages": [] if self.chain is None else list(self.chain.stages),
        }
        if not dry_run and self.sd_attached and self.spect.outputs.singles:
            info["outputs"] = postprocess(self)
        content = dict(result.manifest)
        content["spect"] = info
        write_manifest(result.manifest_path, content)
        (self.output_dir / "spect_outputs.json").write_text(
            json.dumps(info, indent=2, default=_json_default), encoding="utf-8"
        )
        return RunResult(
            result.output_dir,
            result.manifest_path,
            content,
            result.seed,
            result.wall_time_s,
        )

    # ------------------------------------------------------------------ helpers
    def head_rotations(self) -> np.ndarray:
        """World rotation of every head copy per run, shape (runs, heads, 3, 3)."""
        out = []
        for ang in self.run_angles:
            wt = world_transforms(self.model, HEAD, self.overrides, ang)
            out.append(np.array([t.rotation for _, t in wt]))
        return np.array(out)

    def head_transforms(self, run: int) -> list[Any]:
        return [
            t
            for _, t in world_transforms(
                self.model, HEAD, self.overrides, self.run_angles[run]
            )
        ]


def _json_default(o: Any) -> Any:
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.integer, np.floating)):
        return o.item()
    if hasattr(o, "__dict__"):
        return o.__dict__
    return str(o)


def load_hits(path: str | Path) -> dict[str, np.ndarray]:
    """Read ``hits.root`` into digitizer pulse arrays (keV, mm, ns)."""
    import uproot

    if not Path(path).exists():
        # opengate 10.0.3 writes no file when a run records no hit
        return {}
    with uproot.open(Path(path)) as f:
        if "hits" not in f:
            return {}
        t = f["hits"]
        a = t.arrays(library="np")
    if len(a["EventID"]) == 0:
        h = m = p = np.zeros(0, dtype=np.int64)
    else:
        h, m, p = copies_from_unique_volume_id(a["PreStepUniqueVolumeID"])
    return {
        "run": a["RunID"].astype(np.int64),
        "event": a["EventID"].astype(np.int64),
        "head": h,
        "crystal": m,
        "pixel": p,
        "energy_kev": a["TotalEnergyDeposit"].astype(float) / units.keV,
        "x": a["PostPosition_X"].astype(float),
        "y": a["PostPosition_Y"].astype(float),
        "z": a["PostPosition_Z"].astype(float),
        "time_ns": a["GlobalTime"].astype(float) / units.ns,
    }


def _write_singles(path: Path, stages: dict[str, dict[str, np.ndarray]]) -> None:
    import uproot

    with uproot.recreate(path) as f:
        for name, p in stages.items():
            if name == "hits":
                continue
            tree = "Singles" if name == "Singles" else f"Singles_{name}"
            f[tree] = {
                "runID": p["run"].astype(np.int32),
                "eventID": p["event"].astype(np.int32),
                "headID": p["head"].astype(np.int32),
                "crystalID": p["crystal"].astype(np.int32),
                "pixelID": p["pixel"].astype(np.int32),
                "head_copy": p["head"].astype(np.int32),
                "module_copy": p["crystal"].astype(np.int32),
                "pixel_copy": p["pixel"].astype(np.int32),
                "energy": p["energy_kev"] / 1000.0,
                "globalPosX": p["x"],
                "globalPosY": p["y"],
                "globalPosZ": p["z"],
                "time": p["time_ns"],
            }


def postprocess(s: SPECTSimulation) -> dict[str, Any]:
    """Offline digitizer, singles ROOT file and projections of a finished run."""
    out_dir = s.output_dir
    hits = load_hits(out_dir / "hits.root")
    res: dict[str, Any] = {"hits": len(hits.get("event", []))}
    if s.chain is None:
        res["note"] = "no digitizer macro replayed: hits only"
        return res
    rng = np.random.Generator(np.random.PCG64(s.seed))
    res["digitizer_rng"] = f"numpy PCG64(seed={s.seed})"
    rot = s.head_rotations()

    def pixel_rotations(p: dict[str, np.ndarray]) -> np.ndarray:
        return rot[p["run"], p["head"]]

    if not hits:
        from .digitizer import empty_pulses

        hits = empty_pulses()
    stages = run_chain(hits, s.chain, rng, pixel_rotations)
    _write_singles(out_dir / "singles.root", stages)
    res["singles_file"] = "singles.root"
    res["counts"] = {k: len(v["event"]) for k, v in stages.items()}
    final = stages["Singles"]
    n_runs = len(s.config.timing.intervals_s)
    n_heads = rot.shape[1]
    if s.spect.outputs.id_projection:
        files = []
        imgs = []
        for r in range(n_runs):
            sel = final["run"] == r
            img, wrapped = id_projection(
                final["head"][sel],
                final["crystal"][sel],
                final["pixel"][sel],
                max(2, n_heads),
            )
            f = write_id_projection(out_dir / f"projection_run{r}.bin", img)
            files.append(f.name)
            imgs.append(img)
            if wrapped:
                res.setdefault("warnings", []).append(
                    f"run {r}: uint16 wrap (legacy quint16)"
                )
        merged, stat = merge_projections(imgs, out_dir / "projection_merged.bin")
        res["id_projections"] = files
        res["merged"] = [merged.name, stat.name]
    inter = s.spect.outputs.interfile
    if inter == "from_macro":
        o = s.model.output
        if "projection/enable" in o:
            from .config import InterfileOptions

            inter = InterfileOptions(
                (
                    int(o["projection/pixelNumberX"].value),
                    int(o["projection/pixelNumberY"].value),
                ),
                (
                    float(o["projection/pixelSizeX"].value),
                    float(o["projection/pixelSizeY"].value),
                ),
                str(o["projection/projectionPlane"].value),
                "head",
            )
        else:
            inter = None
    if inter is not None:
        images = []
        for r in range(n_runs):
            sel = final["run"] == r
            pos = np.stack([final["x"][sel], final["y"][sel], final["z"][sel]], axis=1)
            heads = final["head"][sel]
            tr = s.head_transforms(r)
            local = np.zeros_like(pos)
            for h in range(n_heads):
                m = heads == h
                local[m] = tr[h].inverse().apply(pos[m]) if m.any() else local[m]
            if inter.frame == "pixel_local":
                from .ids import pixel_centre_table

                cen = pixel_centre_table(
                    s.model, s.overrides, s.run_angles[r].get(HEAD, 0.0)
                )
                c_head = np.zeros_like(pos)
                for h in range(n_heads):
                    m = heads == h
                    if m.any():
                        c = cen[h, final["crystal"][sel][m], final["pixel"][sel][m]]
                        c_head[m] = tr[h].inverse().apply(c)
                local = local - c_head
            images.append(
                interfile_projection(
                    heads,
                    local[:, 1],
                    local[:, 2],
                    inter.pixel_number,
                    inter.pixel_size_mm,
                    n_heads,
                )
            )
        allimg = np.concatenate(images, axis=0)
        win = None
        if s.chain.threshold_kev is not None and s.chain.uphold_kev is not None:
            win = (s.chain.threshold_kev, s.chain.uphold_kev)
        dur = s.config.timing.intervals_s[0][1] - s.config.timing.intervals_s[0][0]
        speed = 0.0
        if s.run_angles and len(s.run_angles) > 1:
            speed = s.run_angles[1].get(HEAD, 0.0)
        hdr, sin = write_interfile(
            out_dir / "projection_interfile.hdr",
            allimg,
            pixel_size_mm=inter.pixel_size_mm,
            n_heads=n_heads,
            n_projections=n_runs,
            time_per_projection_s=dur,
            extent_of_rotation_deg=speed * n_runs if speed else 360.0,
            window_kev=win,
            rotation_direction="CCW (positive angle about +Z, SH-3)",
        )
        res["interfile"] = [hdr.name, sin.name, f"frame={inter.frame}"]
    return res


SIMULATION_CLASS = SPECTSimulation
