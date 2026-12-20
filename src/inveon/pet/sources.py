"""PET-5 sources: back-to-back / e+ (F18), decay, voxel sources, ``Forbid``.

Particles
---------
* ``back_to_back``: opengate ``GenericSource`` ``particle="back_to_back"``
  (energy forced to 511 keV mono by opengate, ``accolinearity_flag`` False
  = collinear). In the legacy macros the ``e+``/``Fluor18`` lines are
  overridden by the later ``gamma``/``Mono 511 keV``/``backtoback`` lines
  (``voxelized_eppen_200micro_F18.mac:33-39``): no positron range, no
  acollinearity, as written.
* ``e+``: opengate ``energy.type = "F18_analytic"``. This is **the same
  parametrisation** as GATE ``Fluor18``: both sample the total energy E by
  rejection in [0.511, 1.144] MeV, ``u`` in [0, 0.5209], accept if
  ``u <= 10.2088 E^3 - 30.4551 E^2 + 28.4376 E - 7.9828`` and return
  ``E - 0.511`` (GATE v7.0 ``physics/src/GateSPSEneDistribution.cc:25-46``;
  opengate 10.1.2 ``core/opengate_core/opengate_lib/GateSPSEneDistribution.cpp:51-67``,
  identical coefficients and bounds). No tabulated substitute is used.

* ``"ion Z A"`` (opt-in, e.g. ``"ion 11 22"`` = Na-22 as in the archived
  2012 sensitivity macros): opengate ion at rest, kinetic energy 0, decayed
  by Geant4 radioactive decay (``physics_manager.enable_decay``; branching
  ratios, beta+ spectrum and de-excitation gammas from the Geant4
  RadioactiveDecay data), with the decay at the event time
  (``user_particle_life_time = 0``, as GATE ``GateVSource.cc:254-255``).
  Positron range and annihilation are transported.

Decay (``setForcedUnstableFlag``/``setForcedHalfLife 6586 s``): opengate
``half_life``; the activity at time t is ``A0 exp(-ln2 t / T)``
(``GateVSource.cpp:49-53``) and the expected number per run is
``A0/λ (exp(-λ a) - exp(-λ b))``, the same integral as legacy.

Voxel sources: GATE ASCII images are converted on demand to MetaImage in
the cache directory (never committed). Total activity = ``scale x sum of
voxel values`` (linear translator); opengate's ``VoxelSource`` samples
voxels proportionally to their value and uniformly inside a voxel. The
legacy ``setPosition`` is the image *corner*; the image centre is
``corner + n * spacing / 2``.

``Forbid`` emulation (I-90, ``NEMAIQ_part2.mac:26-27``)
------------------------------------------------------
GATE v7.0 ``GateSPSPosDistribution.cc:146-268`` re-samples the position
while the physical volume located by the *tracking navigator* (relative
search, ``LocateGlobalPointAndSetup(p, 0, true)``, ``:257``) is one of the
forbidden volumes. OpenGATE only has ``confine`` (Geant4
``G4SPSPosDistribution::IsSourceConfined``, the same relative-search call
accepting a single volume name). With the overlapping world-level siblings
of the IQ phantom (F-PH1) a relative search started from ``upper`` locates a
point inside ``water_cylinder``/``air_cylinder`` as ``upper``, so any
navigator-based emulation (and the legacy itself) is history dependent; a
confine-based partition was tried and measured to emit inside the forbidden
solids (see the handoff). The specification requires zero emission inside
the forbidden *solids* with the legacy activity uniformly distributed over
the rest of the source cylinder; this is implemented exactly here:

* positions are rejection-sampled in numpy (seeded from the simulation seed)
  uniformly in the source cylinder, rejecting points inside the solids of the
  forbidden volumes (world-level z-aligned tubes, analytic test);
* F18 kinetic energies are sampled with the same rejection algorithm as GATE
  ``Fluor18`` / opengate ``F18_analytic`` (see above); directions isotropic;
* they are written to a ROOT phase-space file in the cache directory and
  emitted by an opengate ``PhaseSpaceSource`` with the legacy activity and
  half-life (``GateVSource`` time sampling, identical to ``GenericSource``).

The file holds ``expected + 8 sqrt(expected) + 100`` entries; the run fails
loudly if more events were simulated than entries exist (no recycling).
"""

# Unit suffixes (Bq, keV, MeV) and legacy GATE branch names (rsectorID, ...)
# keep their conventional case (N803/N815 ignored in pyproject.toml).

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from inveon.core import units as u
from inveon.phantoms.pet_phantoms import PHANTOM_VOLUMES, convert_cached

from . import constants as pc

__all__ = [
    "SourcePlan",
    "build_sources",
    "expected_primaries_per_run",
    "fluor18_pdf",
    "forbidden_solids",
    "inside_tubes",
    "plan_sources",
    "sample_cylinder_minus",
    "sample_fluor18_kinetic",
    "write_forbid_phase_space",
]


def fluor18_pdf(kinetic_MeV: np.ndarray) -> np.ndarray:
    """Unnormalised GATE/opengate F18 positron PDF in kinetic energy (MeV).

    ``max(0, poly(E_total))`` clipped at the rejection bound 0.5209, zero
    outside [0, 0.633] MeV (see module doc).
    """
    E = np.asarray(kinetic_MeV, dtype=float) + 0.511
    p = 10.2088 * E**3 - 30.4551 * E**2 + 28.4376 * E - 7.9828
    p = np.clip(p, 0.0, 0.5209)
    return np.where((E >= 0.511) & (E <= 1.144), p, 0.0)


@dataclass(frozen=True)
class SourcePlan:
    """One opengate source to create (after legacy -> opengate mapping)."""

    name: str
    legacy_name: str
    kind: str  # point | cylinder | box | voxel | phsp
    particle: str
    activity_Bq: float
    centre_mm: tuple[float, float, float]
    radius_mm: float | None = None
    half_z_mm: float | None = None
    size_mm: tuple[float, float, float] | None = None
    half_life_s: float | None = None
    image_mhd: str | None = None  # voxel: MetaImage; phsp: phase-space ROOT file


def forbidden_solids(phantom_type: str, names: Sequence[str]) -> list[Any]:
    """Tube specs of the forbidden volumes (world-level, z-aligned)."""
    vols = {t.name: t for t in PHANTOM_VOLUMES.get(phantom_type, ())}
    out = []
    for n in names:
        if n not in vols:
            raise ValueError(
                f"Forbid volume {n!r} is not a volume of phantom {phantom_type!r}"
            )
        if vols[n].mother != "world":
            raise ValueError(
                f"Forbid volume {n!r}: only world-level volumes are supported"
            )
        out.append(vols[n])
    return out


def inside_tubes(xyz: np.ndarray, tubes: Sequence[Any]) -> np.ndarray:
    """Boolean mask: point inside (closed) any of the z-aligned tube solids."""
    xyz = np.asarray(xyz, dtype=float)
    mask = np.zeros(len(xyz), dtype=bool)
    for t in tubes:
        cx, cy, cz = t.translation_mm
        r = np.hypot(xyz[:, 0] - cx, xyz[:, 1] - cy)
        dz = np.abs(xyz[:, 2] - cz)
        mask |= (r <= t.rmax_mm) & (r >= t.rmin_mm) & (dz <= t.height_mm / 2)
    return mask


def sample_cylinder_minus(
    rng: np.random.Generator,
    n: int,
    centre_mm: Sequence[float],
    radius_mm: float,
    half_z_mm: float,
    forbidden: Sequence[Any],
) -> np.ndarray:
    """``n`` points uniform in a z-aligned cylinder outside the forbidden solids."""
    out = np.empty((0, 3))
    c = np.asarray(centre_mm, dtype=float)
    while len(out) < n:
        m = int(1.3 * (n - len(out))) + 64
        r = radius_mm * np.sqrt(rng.random(m))
        phi = 2 * np.pi * rng.random(m)
        z = half_z_mm * (2 * rng.random(m) - 1)
        p = np.column_stack([r * np.cos(phi), r * np.sin(phi), z]) + c
        out = np.concatenate([out, p[~inside_tubes(p, forbidden)]])
    return out[:n]


def sample_fluor18_kinetic(rng: np.random.Generator, n: int) -> np.ndarray:
    """GATE ``Fluor18`` rejection sampling (kinetic energy, MeV)."""
    out = np.empty(0)
    while len(out) < n:
        m = 3 * (n - len(out)) + 64
        E = 0.511 + (1.144 - 0.511) * rng.random(m)
        u = 0.5209 * rng.random(m)
        poly = 10.2088 * E**3 - 30.4551 * E**2 + 28.4376 * E - 7.9828
        out = np.concatenate([out, E[u <= poly] - 0.511])
    return out[:n]


def write_forbid_phase_space(
    path: Path, src: Any, phantom_type: str, n: int, seed: int
) -> dict[str, Any]:
    """Pre-sample a ``Forbid`` source into a ROOT phase-space file (see module doc)."""
    import uproot

    tubes = forbidden_solids(phantom_type, src.forbid)
    rng = np.random.default_rng([int(seed), 0x46424944])  # "FBID"
    xyz = sample_cylinder_minus(
        rng, n, src.centre_mm, src.radius_mm, src.half_z_mm, tubes
    )
    ekin = sample_fluor18_kinetic(rng, n)
    d = rng.normal(size=(n, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with uproot.recreate(path) as f:
        f["PhaseSpace"] = {
            "Position_X": xyz[:, 0].astype(np.float32),
            "Position_Y": xyz[:, 1].astype(np.float32),
            "Position_Z": xyz[:, 2].astype(np.float32),
            "Direction_X": d[:, 0].astype(np.float32),
            "Direction_Y": d[:, 1].astype(np.float32),
            "Direction_Z": d[:, 2].astype(np.float32),
            "KineticEnergy": ekin.astype(np.float32),
            "Weight": np.ones(n, dtype=np.float32),
        }
    return {
        "file": str(path),
        "entries": int(n),
        "seed": [int(seed), 0x46424944],
        "forbidden": [t.name for t in tubes],
        "inside_forbidden_float32": int(
            inside_tubes(xyz.astype(np.float32).astype(float), tubes).sum()
        ),
    }


def plan_sources(
    pet_cfg: Any,
    *,
    legacy_dir: Path | None,
    cache_dir: Path | None,
    intervals_s: Sequence[tuple[float, float]] | None = None,
    seed: int | None = None,
) -> tuple[list[SourcePlan], list[Path], dict[str, Any]]:
    """Map the configured legacy sources to opengate source plans.

    ``intervals_s`` and ``seed`` are needed for ``Forbid`` sources (the
    phase-space file is sized from the expected number of decays). Returns
    ``(plans, input_files, conversions)``.
    """
    plans: list[SourcePlan] = []
    files: list[Path] = []
    conv: dict[str, Any] = {}
    for s in pet_cfg.sources:
        if s.kind == "voxel":
            if legacy_dir is None or cache_dir is None:
                raise ValueError(
                    f"voxel source {s.name}: legacy_dir and cache_dir required"
                )
            img = Path(legacy_dir) / s.image
            # centre: from the legacy corner if given (setPosition), else centre_mm
            mhd, summary = convert_cached(img, cache_dir, f"{s.name}_activity")
            n = np.asarray(summary["shape_xyz"], dtype=float)
            d = np.asarray(summary["spacing_mm"], dtype=float)
            if s.corner_mm is not None:
                centre = tuple(float(v) for v in np.asarray(s.corner_mm) + n * d / 2)
            else:
                centre = s.centre_mm
            positive = sum(
                int(k) * c for k, c in summary["histogram"].items() if int(k) > 0
            )
            plans.append(
                SourcePlan(
                    name=s.name,
                    legacy_name=s.name,
                    kind="voxel",
                    particle=s.particle,
                    activity_Bq=s.scale_Bq_per_value * positive,
                    centre_mm=centre,  # type: ignore[arg-type]
                    half_life_s=s.half_life_s,
                    image_mhd=str(mhd),
                )
            )
            files.append(img)
            conv[s.name] = {k: v for k, v in summary.items() if k != "histogram"}
            conv[s.name]["sum_positive_values"] = positive
        elif s.forbid:
            if cache_dir is None or intervals_s is None or seed is None:
                raise ValueError(
                    f"Forbid source {s.name}: cache_dir, intervals_s and seed required"
                )
            if s.particle != "e+":
                raise ValueError(
                    f"Forbid source {s.name}: only e+ sources are supported"
                )
            plan = SourcePlan(
                name=s.name,
                legacy_name=s.name,
                kind="phsp",
                particle=s.particle,
                activity_Bq=float(s.activity_Bq),
                centre_mm=s.centre_mm,
                radius_mm=s.radius_mm,
                half_z_mm=s.half_z_mm,
                half_life_s=s.half_life_s,
            )
            expected = sum(expected_primaries_per_run([plan], intervals_s))
            n = math.ceil(expected + 8 * math.sqrt(expected) + 100)
            path = Path(cache_dir) / f"{s.name}_forbid_seed{int(seed)}.root"
            conv[s.name] = write_forbid_phase_space(
                path, s, pet_cfg.phantom.type, n, seed
            )
            plans.append(dataclasses.replace(plan, image_mhd=str(path)))
        else:
            plans.append(
                SourcePlan(
                    name=s.name,
                    legacy_name=s.name,
                    kind=s.kind,
                    particle=s.particle,
                    activity_Bq=float(s.activity_Bq),
                    centre_mm=s.centre_mm,
                    radius_mm=s.radius_mm,
                    half_z_mm=s.half_z_mm,
                    size_mm=s.size_mm,
                    half_life_s=s.half_life_s,
                )
            )
    return plans, files, conv


def build_sources(
    sim: Any, plans: Sequence[SourcePlan], *, particle_override: str | None = None
) -> list[Any]:
    """Create the opengate sources. ``particle_override`` (e.g. ``"geantino"``) is for tests."""
    out = []
    for p in plans:
        if p.kind == "phsp":
            src = sim.add_source("PhaseSpaceSource", p.name)
            src.phsp_file = p.image_mhd
            src.particle = particle_override or p.particle
            src.activity = p.activity_Bq * u.Bq
            if p.half_life_s is not None:
                src.half_life = p.half_life_s * u.s
            src.global_flag = True
            src.position_key = "Position"
            src.direction_key = "Direction"
            src.energy_key = "KineticEnergy"
            src.weight_key = "Weight"
            out.append(src)
            continue
        kind = "VoxelSource" if p.kind == "voxel" else "GenericSource"
        src = sim.add_source(kind, p.name)
        particle = particle_override or p.particle
        src.particle = particle
        src.activity = p.activity_Bq * u.Bq
        if p.half_life_s is not None:
            src.half_life = p.half_life_s * u.s
        if particle.startswith("ion "):
            # radioactive ion at rest; decayed by G4RadioactiveDecay. GATE v7.0
            # GateVSource.cc:254-255 sets the PDG lifetime of the source
            # particle to 0 ("time is managed by GATE not G4"): the decay
            # happens at the event time; opengate user_particle_life_time = 0
            # does the same (also implied by half_life, generic.py:477-482).
            src.energy.type = "mono"
            src.energy.mono = 0.0
            src.user_particle_life_time = 0
            sim.physics_manager.enable_decay = True
        elif particle == "e+":
            src.energy.type = "F18_analytic"
        elif particle == "geantino":
            src.energy.type = "mono"
            src.energy.mono = pc.ANNIHILATION_ENERGY_KEV * u.keV
        src.direction.type = "iso"
        if p.kind == "voxel":
            src.image = p.image_mhd
            src.position.translation = [c * u.mm for c in p.centre_mm]
        else:
            src.position.translation = [c * u.mm for c in p.centre_mm]
            if p.kind == "point":
                src.position.type = "point"
            elif p.kind == "cylinder":
                src.position.type = "cylinder"
                src.position.radius = p.radius_mm * u.mm
                src.position.dz = p.half_z_mm * u.mm
            elif p.kind == "box":
                src.position.type = "box"
                src.position.size = [c * u.mm for c in p.size_mm]  # type: ignore[union-attr]
        out.append(src)
    return out


def expected_primaries_per_run(
    plans: Sequence[SourcePlan], intervals_s: Sequence[tuple[float, float]]
) -> list[float]:
    """Expected decays per run: ``A0/λ (e^{-λa} - e^{-λb})`` (or ``A0 (b-a)``)."""
    res = []
    for a, b in intervals_s:
        n = 0.0
        for p in plans:
            if p.half_life_s:
                lam = math.log(2.0) / p.half_life_s
                n += p.activity_Bq / lam * (math.exp(-lam * a) - math.exp(-lam * b))
            else:
                n += p.activity_Bq * (b - a)
        res.append(n)
    return res
