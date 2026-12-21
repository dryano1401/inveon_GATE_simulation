"""PET simulation (specification section 2): :class:`PETSimulation`.

Native (Geant4/opengate) part:

* geometry PET-1 (:mod:`inveon.pet.geometry`, as written, F-PET1..5; or the
  opt-in ``pet.geometry_variant: archive_2012_07``, without ``BED``) plus the
  configured phantom, inserted before or after ``BED`` (world daughter
  order matters for overlapping volumes, see ``docs/pet.md``);
* sources PET-5 (:mod:`inveon.pet.sources`);
* SH-5 physics, SH-6 random engine/seed and timing (core);
* a ``DigitizerHitsCollectionActor`` on ``LSO`` (``hits.root``, tree
  ``Hits``), a ``SimulationStatisticsActor`` (``stats.txt``) and the
  per-run event counter of :mod:`inveon.core.run_events`
  (``events_per_run.json``, manifest ``pet.events_per_run``).

Offline part (after the Geant4 run, same process, deterministic given the
seed): the PET-3 singles chain and the PET-4 sorters
(:mod:`inveon.pet.processing`), written to ``pet.root`` with the trees
``Singles``, ``Coincidences``, ``delay`` (and ``finalCoinc`` if
``coincidence.write_final_coinc``). The blurring generator is seeded with
``[seed, 0x50455433]`` (numpy ``default_rng``), recorded in the manifest.

The manifest (OUT-2) gets a ``pet`` block: output files, counts per stage,
sorter counts, decays simulated, source plans and conversion summaries.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from inveon.core.compat import remove_file
from inveon.core.configuration import ConfigError
from inveon.core.legacy import find_legacy_dir
from inveon.core.run_events import add_run_event_counter, read_run_events
from inveon.core.simulation import BaseSimulation

from . import constants as pc
from .config import PETConfig, validate_pet_section
from .geometry import build_bed, build_pet_detector, get_variant
from .processing import HITS_ATTRIBUTES, process_hits_file, write_pet_root
from .sources import SourcePlan, build_sources, expected_primaries_per_run, plan_sources

__all__ = [
    "HITS_FILE",
    "OUTPUT_FILE",
    "SIMULATION_CLASS",
    "STATS_FILE",
    "PETSimulation",
]

log = logging.getLogger(__name__)

HITS_FILE = "hits.root"
OUTPUT_FILE = "pet.root"
STATS_FILE = "stats.txt"


def read_stats_events(path: str | Path) -> int | None:
    """Number of events from an opengate ``SimulationStatisticsActor`` text file."""
    p = Path(path)
    if not p.is_file():
        return None
    text = p.read_text(encoding="utf-8")
    try:  # opengate 10.1 writes JSON: {"events": {"value": N, ...}, ...}
        return int(json.loads(text)["events"]["value"])
    except (ValueError, KeyError, TypeError):
        m = re.search(r"^\s*Events\s+(\d+)", text, re.MULTILINE)
        return int(m.group(1)) if m else None


class PETSimulation(BaseSimulation):
    """Inveon PET simulation (PET-1..PET-7).

    ``particle_override`` replaces the configured particle of every source
    (tests use ``"geantino"`` to probe source positions); it is recorded in
    the manifest.
    """

    modality = "pet"
    #: Overlaps are expected as written (F-PET*) and asserted by
    #: run_overlap_check; opengate's init-time check would be fatal.
    OPENGATE_OVERLAP_CHECK = False

    def __init__(
        self, config, *, particle_override: str | None = None, **kw: Any
    ) -> None:
        super().__init__(config, **kw)
        mc = self.config.modality_config
        if mc is None or isinstance(mc, dict):
            mc = validate_pet_section(dict(mc or {}))
        if not isinstance(mc, PETConfig):  # pragma: no cover - defensive
            raise ConfigError(
                "pet: modality section was not validated by inveon.pet.config"
            )
        self.pet: PETConfig = mc
        if not self.pet.sources:
            raise ConfigError(
                "pet.sources: at least one source is required to simulate"
            )
        self.particle_override = particle_override
        self.legacy_dir: Path | None = find_legacy_dir(self.pet.legacy_dir)[0]
        needs_legacy = self.pet.phantom.type == "eppen_voxel" or any(
            src.kind == "voxel" for src in self.pet.sources
        )
        if needs_legacy and self.legacy_dir is None:
            raise ConfigError(
                "pet: voxel images are read from the legacy archive; set "
                "pet.legacy_dir or the INVEON_LEGACY_DIR environment variable, or run "
                "tools/fetch_legacy.py to extract legacy/inveon in the repository"
            )
        self.cache_dir: Path = (
            Path(self.pet.cache_dir)
            if self.pet.cache_dir
            else self.output_dir / "cache"
        )
        self.plans: list[SourcePlan] = []
        self._inputs: list[Path] = []
        self._conversions: dict[str, Any] = {}
        self._phantom_info: dict[str, Any] = {}
        self.pet_results: dict[str, Any] | None = None

    # ------------------------------------------------------------ hooks
    def build_geometry(self) -> None:
        """PET-1 detector, then phantom and ``BED`` in the configured order."""
        from inveon.phantoms.pet_phantoms import build_pet_phantom

        variant = self.pet.geometry_variant
        if self.config.geometry.mode == "clean":  # D-022, checked at load time
            from .clean import build_clean_pet_detector, check_clean_config

            check_clean_config(self.pet, self.config.geometry.clean_precedence)
            build_clean_pet_detector(self.sim)
        else:
            build_pet_detector(self.sim, variant)
        has_bed = get_variant(variant).has_bed  # archive_2012_07: no BED
        ph = self.pet.phantom
        kw = {"legacy_dir": self.legacy_dir, "cache_dir": self.cache_dir}
        if ph.insertion == "after_bed":
            if has_bed:
                build_bed(self.sim)
            self._phantom_info = build_pet_phantom(self.sim, ph, **kw)
        else:
            self._phantom_info = build_pet_phantom(self.sim, ph, **kw)
            if has_bed:
                build_bed(self.sim)
        self._inputs += self._phantom_info.get("input_files", [])

    def build_sources(self) -> None:
        """PET-5 sources (voxel images converted into the cache directory)."""
        self.plans, files, self._conversions = plan_sources(
            self.pet,
            legacy_dir=self.legacy_dir,
            cache_dir=self.cache_dir,
            intervals_s=self.config.timing.intervals_s,
            seed=self.seed,
        )
        self._inputs += files
        build_sources(self.sim, self.plans, particle_override=self.particle_override)

    def build_digitizer(self) -> None:
        """Raw LSO hits (the digitizer itself runs offline) and statistics."""
        hc = self.sim.add_actor("DigitizerHitsCollectionActor", "Hits")
        hc.attached_to = pc.SENSITIVE_VOLUME
        hc.authorize_repeated_volumes = True
        hc.attributes = list(HITS_ATTRIBUTES)
        hc.output_filename = HITS_FILE
        st = self.sim.add_actor("SimulationStatisticsActor", "Stats")
        st.output_filename = STATS_FILE
        # per-run event counts on every opengate release (events_per_run.json)
        add_run_event_counter(self.sim)

    def expected_primaries(self) -> list[float] | None:
        if not self.plans:
            return None
        return expected_primaries_per_run(self.plans, self.config.timing.intervals_s)

    def input_files(self) -> list[Path]:
        return super().input_files() + list(dict.fromkeys(self._inputs))

    def manifest_content(self, **kw: Any) -> dict[str, Any]:
        """Base manifest plus the PET source plans (also in dry runs)."""
        content = super().manifest_content(**kw)
        content["pet_source_plans"] = [asdict(p) for p in self.plans]
        content["pet_particle_override"] = self.particle_override
        return content

    # ------------------------------------------------------------ run
    def postprocess(self) -> dict[str, Any]:
        """Offline PET-3/PET-4 chain on ``hits.root``; writes ``pet.root``."""
        hits = self.output_dir / HITS_FILE
        out = process_hits_file(hits, self.pet, self.seed, tree="Hits")
        meta = {
            "seed": self.seed,
            "multiples_policy": self.pet.coincidence.multiples_policy,
            "energy_window_keV": list(self.pet.digitizer.energy_window_keV),
        }
        path = write_pet_root(
            self.output_dir / OUTPUT_FILE,
            out,
            final_coinc=self.pet.coincidence.write_final_coinc,
            metadata=meta,
        )
        events = read_stats_events(self.output_dir / STATS_FILE)
        for name, conv in self._conversions.items():
            if "entries" in conv and events is not None and events > conv["entries"]:
                raise RuntimeError(
                    f"phase-space source {name}: {events} events > {conv['entries']} entries"
                )
        res: dict[str, Any] = {
            "output_file": str(path),
            "trees": ["Singles", "Coincidences", "delay"]
            + (["finalCoinc"] if self.pet.coincidence.write_final_coinc else []),
            "hits_file": str(hits) if self.pet.output.keep_hits else None,
            "events_simulated": events,
            "events_per_run": read_run_events(self.output_dir),
            "counts": out.stats,
            "conversions": self._conversions,
            "phantom": {
                "type": self.pet.phantom.type,
                "insertion": self.pet.phantom.insertion,
                "volumes": self._phantom_info.get("volumes", []),
                "conversion": self._phantom_info.get("conversion"),
            },
            "units": {"time": "ns", "energy": "MeV", "position": "mm"},
        }
        if not self.pet.output.keep_hits and hits.is_file():
            remove_file(hits)
        return res

    def post_run(self) -> dict[str, Any]:
        """Offline chain after the Geant4 run; adds the ``pet`` manifest block."""
        self.pet_results = self.postprocess()
        return {"pet": self.pet_results}


SIMULATION_CLASS = PETSimulation
