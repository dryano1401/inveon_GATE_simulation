"""CT simulation class (specification §4, CT-1 ... CT-8).

:class:`CTSimulation` builds the as-written Inveon CT model (or the
configured deviation variants), runs one static acquisition (CT-6), and
post-processes the recorded hits offline (CT-5) into:

* ``singles.root`` -- tree ``Singles`` (OUT-1): ``runID, eventID, time``
  (ns), ``energy`` (MeV), ``globalPosX/Y/Z`` (mm), ``gantryID, moduleID,
  clusterID`` (all 0: single CTscanner/module/cluster), ``pixelID``
  (legacy ``ix + nx*iy``), ``pixelX``/``pixelY`` (ix, iy). Units are also
  written to ``singles_units.json``. The sensitive volume is a single
  placement (copy number 0), so no opengate copy-number column is written.
* ``ct_counts.mha`` (reference, legacy semantics: counts per pixel) and
  ``ct_energy_keV.mha`` (new, summed energy per pixel) -- never mixed;
  optional rebinned copies ``*_rebin<f>.mha``; ``projections.json``.
* optional ``position.txt`` and ``output.raw`` (``toRaw`` adapter).
* ``hits.root`` (opengate hits collection, kept if ``output.write_hits``).
* ``run_manifest.json`` (OUT-2), updated with the outputs and digitizer
  statistics after post-processing.

Not ported: the DoseActor block of ``inveonCT.mac:75-85`` as a validated
feature (CT-7, D-013). ``ct.dose.enabled: true`` adds an opengate
``DoseActor`` with the macro's settings as far as meaningful; its output is
**not validated** and not part of the legacy model. The legacy
``imageCT`` output (``output.mac:15-17``) is disabled in legacy and not
ported.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np

from inveon.core import units
from inveon.core.manifest import MANIFEST_FILENAME, write_manifest
from inveon.core.simulation import BaseSimulation, RunResult
from inveon.phantoms.voxel_io import write_metaimage

from .acquisition import expected_primaries, validate_acquisition
from .config import CTConfig
from .detector import PixelGrid, pixel_grid_from_config
from .digitizer import digitize
from .geometry import (
    PIXEL_VOLUME,
    PreparedImage,
    build_ct_geometry,
    prepare_voxel_image,
)
from .projections import (
    COUNTS_NAME,
    ENERGY_NAME,
    counts_image,
    energy_image,
    rebin,
    toraw_histogram,
    write_position_txt,
    write_toraw,
)
from .sources import add_xray_source, load_source_spectrum

__all__ = ["HITS_ATTRIBUTES", "SIMULATION_CLASS", "CTSimulation", "digitize_hits_file"]

log = logging.getLogger(__name__)

#: Hits attributes recorded in the sensitive volume (GateCrystalSD analogue).
HITS_ATTRIBUTES = [
    "RunID",
    "EventID",
    "TrackID",
    "TotalEnergyDeposit",
    "PostPosition",
    "GlobalTime",
]
HITS_ACTOR = "Hits"
HITS_FILE = "hits.root"


def _read_hits(path: Path) -> dict[str, np.ndarray]:
    import uproot

    empty = {
        k: np.zeros(0) for k in ("RunID", "EventID", "TotalEnergyDeposit", "GlobalTime")
    }
    empty["PostPosition"] = np.zeros((0, 3))
    if not path.is_file():
        return empty
    with uproot.open(path) as f:
        if HITS_ACTOR not in f:
            return empty
        t = f[HITS_ACTOR]
        a = t.arrays(library="np")
    return {
        "RunID": a["RunID"],
        "EventID": a["EventID"],
        "TotalEnergyDeposit": a["TotalEnergyDeposit"],
        "GlobalTime": a["GlobalTime"],
        "PostPosition": np.stack(
            [a["PostPosition_X"], a["PostPosition_Y"], a["PostPosition_Z"]], axis=1
        ),
    }


def digitize_hits_file(
    path: str | Path, cfg: CTConfig, grid: PixelGrid | None = None
) -> dict[str, Any]:
    """Run the offline CT-5 chain on an opengate hits ROOT file."""
    grid = grid or pixel_grid_from_config(cfg.detector)
    h = _read_hits(Path(path))
    edep_keV = np.asarray(h["TotalEnergyDeposit"], dtype=float) / units.keV
    time_ns = np.asarray(h["GlobalTime"], dtype=float) / units.ns
    pos_mm = np.asarray(h["PostPosition"], dtype=float) / units.mm
    return digitize(
        h["EventID"],
        edep_keV,
        pos_mm,
        time_ns,
        grid,
        cfg.detector.scanner_translation_mm,
        cfg.digitizer.threshold_keV,
        run_id=h["RunID"],
    )


class CTSimulation(BaseSimulation):
    """Inveon CT (``CT/mac/inveonCT.mac``)."""

    modality = "ct"

    def __init__(self, config, **kwargs: Any) -> None:  # type: ignore[no-untyped-def]
        if not isinstance(config.modality_config, CTConfig):
            raise ValueError("CT configuration section missing or not validated")
        validate_acquisition(config)
        super().__init__(config, **kwargs)
        self.ct: CTConfig = config.modality_config
        self.grid: PixelGrid = pixel_grid_from_config(self.ct.detector)
        self.image: PreparedImage | None = None
        self.volumes: dict[str, Any] = {}
        self.outputs: dict[str, Any] = {}
        self.digitizer_stats: dict[str, Any] = {}

    # ------------------------------------------------------------ hooks
    def build_geometry(self) -> None:
        ph = self.ct.phantom
        if ph.type == "voxel":
            assert ph.voxel is not None
            cache = ph.voxel.cache_dir or (self.output_dir / "cache")
            self.image = prepare_voxel_image(
                ph.voxel, cache_dir=cache, protrusion_box_mm=ph.box_size_mm
            )
        self.volumes = build_ct_geometry(self.sim, self.ct, self.image)
        # The as-written tree contains the expected overlap F-CT3 (the image
        # protrudes from `Phantom`), which opengate's built-in check treats as
        # fatal. The overlap check is run explicitly instead
        # (inveon.core.geometry.run_overlap_check, T-OVERLAP).
        self.sim.check_volumes_overlap = False

    def build_sources(self) -> None:
        self.source = add_xray_source(self.sim, self.ct.source)

    def build_digitizer(self) -> None:
        sim = self.sim
        hits = sim.add_actor("DigitizerHitsCollectionActor", HITS_ACTOR)
        hits.attached_to = PIXEL_VOLUME
        hits.attributes = list(HITS_ATTRIBUTES)
        hits.output_filename = HITS_FILE
        self.hits_actor = hits
        self.stats = sim.add_actor("SimulationStatisticsActor", "stats")
        if self.ct.dose.enabled:
            d = self.ct.dose
            dose = sim.add_actor("DoseActor", "dose")
            dose.attached_to = d.attached_to
            dose.size = list(d.resolution)
            dose.spacing = [
                s / n * units.mm for s, n in zip(d.size_mm, d.resolution, strict=True)
            ]
            dose.hit_type = d.hit_type
            dose.dose.active = True
            dose.output_filename = "dose.mhd"
            self.dose_actor = dose

    def expected_primaries(self) -> list[float]:
        return expected_primaries(self.config)

    def input_files(self) -> list[Path]:
        files = super().input_files()
        spec = load_source_spectrum(self.ct.source)
        if spec.path:
            files.append(Path(spec.path))
        if self.image is not None:
            files += [
                self.image.ascii_path,
                self.image.label_table_path,
                self.image.mhd_path,
            ]
        return files

    # ------------------------------------------------------------ run
    def run(
        self, *, start_new_process: bool = False, dry_run: bool = False
    ) -> RunResult:
        result = super().run(start_new_process=start_new_process, dry_run=dry_run)
        if dry_run:
            return result
        self.postprocess()
        content = dict(result.manifest)
        content["outputs"] = self.outputs
        content["digitizer"] = self.digitizer_stats
        content["image_conversion"] = self.image.summary if self.image else None
        content["model_notes"] = {
            "detector_extent": self.ct.detector.extent,
            "source_axis_sign": self.ct.source.axis_sign,
            "dose_actor": "enabled, NOT validated (CT-7)"
            if self.ct.dose.enabled
            else "not ported (CT-7)",
            "tomography": "not modelled (CT-6)",
        }
        write_manifest(self.output_dir / MANIFEST_FILENAME, content)
        result.manifest = content
        return result

    def postprocess(self) -> dict[str, Any]:
        """Offline digitizer, singles ROOT, projections, toRaw adapter."""
        out = self.output_dir
        hits_path = out / HITS_FILE
        chain = digitize_hits_file(hits_path, self.ct, self.grid)
        s = chain["singles"]
        n_events = int(np.unique(chain["hits"].event_id).size)
        self.digitizer_stats = {
            "hits": len(chain["hits"]),
            "events_with_hits": n_events,
            "adder_pulses": len(chain["adder"]),
            "readout_pulses": len(chain["readout"]),
            "singles": len(s),
            "threshold_keV": self.ct.digitizer.threshold_keV,
            "generated_events": self._generated_events(),
        }
        self.outputs["singles"] = str(self._write_singles(out / "singles.root", s))
        self.outputs.update(self._write_projections(s))
        tr = self.ct.output.toraw
        if tr is not None:
            x, y = s.position[:, 0], s.position[:, 1]
            write_position_txt(out / "position.txt", x, y)
            res = toraw_histogram(x, y, tr.binsize, tr.maxsize)
            write_toraw(out / "output.raw", res)
            self.outputs["toraw"] = {
                "position_txt": str(out / "position.txt"),
                "output_raw": str(out / "output.raw"),
                "size": res.size,
                "binsize": tr.binsize,
                "maxsize": tr.maxsize,
                "dropped_out_of_range": res.dropped,
                "format": "big-endian int32, x-major (toRaw.cpp:69-72)",
            }
        if self.ct.output.write_hits:
            self.outputs["hits"] = str(hits_path) if hits_path.is_file() else None
        elif hits_path.is_file():
            hits_path.unlink()
        if self.ct.dose.enabled:
            self.outputs["dose"] = {
                "files": sorted(str(p) for p in out.glob("dose*")),
                "status": "NOT validated; not part of the legacy model (CT-7)",
            }
        return self.outputs

    def _generated_events(self) -> int | None:
        try:
            return int(self.stats.counts.events)
        except Exception:  # pragma: no cover - depends on opengate output object
            return None

    def _write_singles(self, path: Path, s: Any) -> Path:
        import uproot

        ix, iy = self.grid.ix_iy(s.pixel_id)
        n = len(s)
        run_id = s.run_id if s.run_id is not None else np.zeros(n, dtype=np.int64)
        branches = {
            "runID": run_id.astype(np.int32),
            "eventID": s.event_id.astype(np.int32),
            "time": s.time_ns.astype(np.float64),
            "energy": (s.energy_keV / 1000.0).astype(np.float64),
            "globalPosX": s.position[:, 0].astype(np.float64),
            "globalPosY": s.position[:, 1].astype(np.float64),
            "globalPosZ": s.position[:, 2].astype(np.float64),
            "gantryID": np.zeros(n, dtype=np.int32),
            "moduleID": np.zeros(n, dtype=np.int32),
            "clusterID": np.zeros(n, dtype=np.int32),
            "pixelID": s.pixel_id.astype(np.int32),
            "pixelX": ix.astype(np.int32),
            "pixelY": iy.astype(np.int32),
        }
        with uproot.recreate(path) as f:
            f["Singles"] = branches
        units_doc = {
            "time": "ns",
            "energy": "MeV",
            "globalPosX/Y/Z": "mm (world frame)",
            "pixelID": "legacy cubicArray copy number ix + nx*iy",
            "pixelX/pixelY": "ix, iy",
            "nx": self.grid.nx,
            "ny": self.grid.ny,
        }
        (path.parent / "singles_units.json").write_text(json.dumps(units_doc, indent=2))
        return path

    def _write_projections(self, s: Any) -> dict[str, Any]:
        out = self.output_dir
        g = self.grid
        counts = counts_image(s.pixel_id, g)
        energy = energy_image(s.pixel_id, s.energy_keV, g)
        spacing = (g.pitch_x_mm, g.pitch_y_mm, self.ct.detector.pixel_size_mm[2])
        centre = self.ct.detector.scanner_translation_mm
        files = {
            COUNTS_NAME: str(
                write_metaimage(
                    out / f"{COUNTS_NAME}.mha",
                    counts[None],
                    spacing,
                    centre,
                    compression=True,
                )
            ),
            ENERGY_NAME: str(
                write_metaimage(
                    out / f"{ENERGY_NAME}.mha",
                    energy[None],
                    spacing,
                    centre,
                    compression=True,
                )
            ),
        }
        f = self.ct.output.rebin
        if f > 1:
            sp = (spacing[0] * f, spacing[1] * f, spacing[2])
            files[f"{COUNTS_NAME}_rebin{f}"] = str(
                write_metaimage(
                    out / f"{COUNTS_NAME}_rebin{f}.mha",
                    rebin(counts, f)[None].astype(np.uint32),
                    sp,
                    centre,
                )
            )
            files[f"{ENERGY_NAME}_rebin{f}"] = str(
                write_metaimage(
                    out / f"{ENERGY_NAME}_rebin{f}.mha",
                    rebin(energy, f)[None],
                    sp,
                    centre,
                )
            )
        meta = {
            "images": files,
            "semantics": {
                COUNTS_NAME: "singles per pixel (photon counting above threshold; legacy reference)",
                ENERGY_NAME: "sum of single energies per pixel in keV (NEW quantity, not legacy)",
            },
            "layout": "array [iz=0][iy][ix]; image x = world X, image y = world Y; pixelID = ix + nx*iy",
            "nx": g.nx,
            "ny": g.ny,
            "pitch_mm": [g.pitch_x_mm, g.pitch_y_mm],
            "detector_centre_mm": list(centre),
            "detector_extent": self.ct.detector.extent,
            "rebin": f,
            "total_counts": int(counts.sum(dtype=np.int64)),
            "total_energy_keV": float(energy.sum()),
        }
        (out / "projections.json").write_text(json.dumps(meta, indent=2))
        return {"projections": files, "projections_meta": str(out / "projections.json")}


SIMULATION_CLASS = CTSimulation
