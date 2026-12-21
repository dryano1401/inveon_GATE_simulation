"""Simulation base class shared by the PET, SPECT and CT models.

:class:`BaseSimulation` owns one ``opengate.Simulation`` and applies the
common part of a :class:`~inveon.core.configuration.SimulationConfig`:

* world box (full side lengths) and material,
* the Inveon material database (:mod:`inveon.core.materials`),
* physics (:mod:`inveon.core.physics`, SH-5),
* random engine ``MersenneTwister`` with an explicit integer seed (SH-6): a
  configured ``seed: auto`` is drawn here (``secrets``) *before* the run, so
  the seed actually used is always known and written to the manifest,
* run timing intervals (one opengate run per legacy time slice),
* number of threads and output directory.

Subclasses implement the modality hooks :meth:`build_geometry`,
:meth:`build_sources` and :meth:`build_digitizer`; they may override
:meth:`expected_primaries` and :meth:`input_files` to complete the manifest.
:meth:`run` is a template method (build → Geant4 run → :meth:`post_run` →
manifest). Offline post-processing goes into :meth:`post_run`, whose
returned mapping is merged into the manifest, so the manifest is written
once; a failing post-processing step writes ``status:
"failed_postprocessing"`` and re-raises.

opengate's init-time overlap check (``Simulation.check_volumes_overlap``)
is fatal on any overlap. The as-written legacy geometries overlap (D-005),
so a subclass sets :attr:`BaseSimulation.OPENGATE_OVERLAP_CHECK` to
``False`` and asserts its overlaps with
:func:`inveon.core.geometry.run_overlap_check`; the configuration key
``geometry.opengate_overlap_check`` overrides the class default.

Geant4 can be initialised only once per process. Pass
``start_new_process=True`` to :meth:`run` (opengate runs the engine in a
spawned subprocess and returns the actor outputs) whenever more than one
simulation must run in the same Python process, e.g. in tests.
Scripts using ``start_new_process=True`` must protect their entry point
with ``if __name__ == "__main__":``.
"""

from __future__ import annotations

import abc
import logging
import secrets
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

from . import units
from .compat import check_opengate_version, normalise_source_intensity_per_thread
from .configuration import SimulationConfig
from .manifest import (
    MANIFEST_FILENAME,
    environment_info,
    input_file_records,
    utc_now_iso,
    write_manifest,
)
from .materials import register_materials
from .physics import PhysicsSettings, configure_physics

__all__ = [
    "RANDOM_ENGINE",
    "BaseSimulation",
    "RunResult",
    "draw_seed",
    "simulation_class_for",
]

log = logging.getLogger(__name__)

#: SH-6: MersenneTwister for every modality.
RANDOM_ENGINE = "MersenneTwister"
#: Seeds are drawn in [1, 2**31 - 1] so they are valid on every platform
#: (opengate reduces seeds modulo 2**31 - 1 on Windows).
_SEED_MAX = 2**31 - 1


def draw_seed() -> int:
    """Draw a random integer seed in ``[1, 2**31 - 1]``."""
    return secrets.randbelow(_SEED_MAX) + 1


@dataclass
class RunResult:
    """What :meth:`BaseSimulation.run` returns."""

    output_dir: Path
    manifest_path: Path
    manifest: dict[str, Any]
    seed: int
    wall_time_s: float


class BaseSimulation(abc.ABC):
    """Common skeleton of an Inveon simulation.

    Parameters
    ----------
    config:
        Validated configuration.
    output_dir, seed:
        Optional overrides of the configuration values (e.g. from the CLI).
    verbose_level:
        opengate verbosity (``"INFO"``, ``"WARNING"`` ...).
    """

    #: Modality handled by the subclass (``"pet"``, ``"spect"``, ``"ct"``).
    modality: ClassVar[str] = ""
    #: Default of opengate's fatal init-time overlap check; overridden by
    #: ``geometry.opengate_overlap_check`` in the configuration.
    OPENGATE_OVERLAP_CHECK: ClassVar[bool] = True

    def __init__(
        self,
        config: SimulationConfig,
        *,
        output_dir: str | Path | None = None,
        seed: int | str | None = None,
        verbose_level: str = "INFO",
    ) -> None:
        if self.modality and config.modality != self.modality:
            raise ValueError(
                f"{type(self).__name__} handles modality {self.modality!r}, "
                f"configuration is {config.modality!r}"
            )
        self.config: SimulationConfig = config.with_overrides(
            seed=seed, output_dir=output_dir
        )
        import opengate

        check_opengate_version()
        self.sim = opengate.Simulation(name=self.config.name)
        self.sim.verbose_level = verbose_level
        self.output_dir: Path = Path(self.config.output_dir).resolve()
        self.requested_seed: int | str = self.config.seed
        self.seed: int = (
            draw_seed() if self.config.seed == "auto" else int(self.config.seed)
        )
        self.materials_db: Path | None = None
        self.physics: PhysicsSettings | None = None
        self._built = False
        self._intensity_normalised = False

    # ------------------------------------------------------------- hooks
    @abc.abstractmethod
    def build_geometry(self) -> None:
        """Create all volumes of the modality (called after the world exists)."""

    @abc.abstractmethod
    def build_sources(self) -> None:
        """Create all sources."""

    @abc.abstractmethod
    def build_digitizer(self) -> None:
        """Create actors / digitizer chain and outputs."""

    def expected_primaries(self) -> list[float] | None:
        """Expected number of primaries per run (manifest); ``None`` if unknown.

        Override in subclasses, e.g. ``activity_Bq * duration_s`` per run with
        decay. opengate's own ``expected_number_of_events`` is recorded too.
        """
        return None

    def post_run(self) -> dict[str, Any] | None:
        """Offline post-processing after a successful Geant4 run.

        Called by :meth:`run` (not in dry runs). The returned mapping is merged
        into the manifest (top-level keys). The base implementation does
        nothing.
        """
        return None

    @property
    def opengate_overlap_check(self) -> bool:
        """Effective value of opengate's init-time overlap check."""
        value = self.config.geometry.opengate_overlap_check
        if value is None:
            # clean geometries (D-022) have no overlaps: the fatal check is on
            return (
                True
                if self.config.geometry.mode == "clean"
                else self.OPENGATE_OVERLAP_CHECK
            )
        return bool(value)

    def input_files(self) -> list[Path]:
        """Input data files whose SHA-256 goes into the manifest.

        The base implementation lists the configuration file and the
        materials database; subclasses must extend it (voxel images, spectra).
        """
        files: list[Path] = []
        if self.config.source_path:
            files.append(Path(self.config.source_path))
        if self.materials_db is not None:
            files.append(self.materials_db)
        return files

    # ------------------------------------------------------------- common
    def apply_common(self) -> None:
        """Apply world, materials, RNG, timing, threads and output directory."""
        sim, cfg = self.sim, self.config
        self.materials_db = register_materials(sim)
        sim.world.size = [x * units.mm for x in cfg.world.size_mm]
        sim.world.material = cfg.world.material
        sim.random_engine = RANDOM_ENGINE
        sim.random_seed = self.seed
        sim.number_of_threads = cfg.number_of_threads
        sim.run_timing_intervals = [
            [a * units.s, b * units.s] for a, b in cfg.timing.intervals_s
        ]
        sim.output_dir = self.output_dir
        sim.check_volumes_overlap = self.opengate_overlap_check
        log.info(
            "%s: world %s mm (%s), seed %d (%s), %d run(s), output %s",
            cfg.name,
            cfg.world.size_mm,
            cfg.world.material,
            self.seed,
            "auto" if self.requested_seed == "auto" else "explicit",
            len(cfg.timing.intervals_s),
            self.output_dir,
        )

    def apply_physics(self) -> PhysicsSettings:
        """Apply SH-5 physics from the configuration (after the geometry)."""
        p = self.config.physics
        self.physics = configure_physics(
            self.sim,
            self.config.modality,
            atomic_deexcitation=p.atomic_deexcitation,
            production_cut_mm=p.production_cut_mm,
            region_cuts=p.region_cuts_mm,
            physics_list=p.physics_list,
        )
        return self.physics

    def build(self) -> Any:
        """Build the complete simulation once; returns the ``opengate.Simulation``."""
        if not self._built:
            self.apply_common()
            self.build_geometry()
            self.apply_physics()
            self.build_sources()
            self.build_digitizer()
            self._built = True
        return self.sim

    # ------------------------------------------------------------- run
    def manifest_content(
        self, *, wall_time_s: float | None, started: str | None, status: str
    ) -> dict[str, Any]:
        """Assemble the OUT-2 manifest dictionary."""
        expected = self.expected_primaries()
        og_expected = getattr(self.sim, "expected_number_of_events", None)
        return {
            "status": status,
            "name": self.config.name,
            "modality": self.config.modality,
            "environment": environment_info(),
            "command_line": list(sys.argv),
            "started_utc": started,
            "finished_utc": utc_now_iso() if status != "built" else None,
            "wall_time_s": wall_time_s,
            "seed": {
                "requested": self.requested_seed,
                "used": self.seed,
                "random_engine": RANDOM_ENGINE,
                "opengate_current_random_seed": getattr(
                    self.sim, "current_random_seed", None
                ),
            },
            "run_timing_intervals_s": [
                list(iv) for iv in self.config.timing.intervals_s
            ],
            "number_of_threads": self.config.number_of_threads,
            "expected_primaries_per_run": expected,
            "expected_primaries_total": sum(expected) if expected else None,
            "opengate_expected_number_of_events": og_expected,
            "physics": self.physics.to_dict() if self.physics else None,
            "config": self.config.to_dict(),
            "input_files": input_file_records(self.input_files()),
            "output_dir": str(self.output_dir),
        }

    def run(
        self, *, start_new_process: bool = False, dry_run: bool = False
    ) -> RunResult:
        """Build, run Geant4 and write ``run_manifest.json``.

        ``dry_run=True`` builds the simulation and writes the manifest with
        ``status: "built"`` without starting Geant4. ``start_new_process``
        is passed to ``opengate.Simulation.run`` (see module docstring).
        """
        self.build()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = self.output_dir / MANIFEST_FILENAME
        started = utc_now_iso()
        if dry_run:
            content = self.manifest_content(
                wall_time_s=None, started=started, status="built"
            )
            write_manifest(manifest_path, content)
            return RunResult(self.output_dir, manifest_path, content, self.seed, 0.0)
        if not self._intensity_normalised:
            # opengate 10.0.x gives each thread the full activity
            normalise_source_intensity_per_thread(self.sim)
            self._intensity_normalised = True
        t0 = time.perf_counter()
        try:
            self.sim.run(start_new_process=start_new_process)
        except BaseException:
            wall = time.perf_counter() - t0
            write_manifest(
                manifest_path,
                self.manifest_content(
                    wall_time_s=wall, started=started, status="failed"
                ),
            )
            raise
        wall = time.perf_counter() - t0
        content = self.manifest_content(
            wall_time_s=wall, started=started, status="completed"
        )
        used = content["seed"]["opengate_current_random_seed"]
        if used is not None and int(used) != self.seed:  # pragma: no cover - defensive
            raise RuntimeError(f"opengate used seed {used}, expected {self.seed}")
        try:
            extra = self.post_run()
        except BaseException:
            content["status"] = "failed_postprocessing"
            write_manifest(manifest_path, content)
            raise
        if extra:
            content.update(extra)
        write_manifest(manifest_path, content)
        return RunResult(self.output_dir, manifest_path, content, self.seed, wall)


def simulation_class_for(modality: str) -> type[BaseSimulation]:
    """Return ``inveon.<modality>.simulation.SIMULATION_CLASS``.

    Raises ``NotImplementedError`` if the modality package does not provide
    it yet (the CLI turns this into a clear error and a non-zero exit code).
    """
    import importlib

    name = f"inveon.{modality}.simulation"
    try:
        mod = importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name in (name, f"inveon.{modality}"):
            raise NotImplementedError(
                f"the {modality.upper()} simulation is not implemented yet "
                f"(module {name} does not exist)"
            ) from exc
        raise
    cls = getattr(mod, "SIMULATION_CLASS", None)
    if cls is None or not (isinstance(cls, type) and issubclass(cls, BaseSimulation)):
        raise NotImplementedError(
            f"{name} does not define SIMULATION_CLASS (a BaseSimulation subclass)"
        )
    return cls
