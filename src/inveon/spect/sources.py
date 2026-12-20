"""SPECT sources (SP-6) from the interpreted legacy GPS macros.

Every ``/gate/source/<name>`` of the replayed macros becomes one (or, for
``Forbid``, several) opengate ``GenericSource``: gamma, isotropic, activity
in Bq (``setActivity``; no decay, no half-life), position ``Point`` or
``Volume`` (``Sphere``/``Cylinder``) at ``gps/centre`` (default origin).

Energy
------
* ``Mono`` (also the GPS default when no ``energytype`` is given, e.g. the IQ
  sources) → ``energy.type = "mono"``.
* ``User`` histogram (``histpoint`` triplets, F-SP7) → resolved by
  :func:`gps_user_histogram_components`. Default ``histogram_semantics:
  discrete`` emits every line as a discrete line with its listed weight
  (the intended spectrum, per SP-6); ``geant4_9.4`` reproduces what Geant4
  9.4 GPS actually sampled (one 51 eV-wide uniform component for the
  irregular 30.995 keV pair of ``I123_hist.mac:63-64``). Weights are
  normalised to sum 1 so that the emitted photon rate equals ``setActivity``
  (opengate ``spectrum_discrete`` multiplies the activity by the sum of the
  weights, ``GateGenericSource.cpp:568-571``; GPS does not).
* ``setIntensity`` is ignored outside ``setTotalNumberOfPrimaries`` mode
  (F-SP10): the eight ``I123_sphere.mac`` sources each emit at their full
  30 µCi (reproduced as written, recorded in the source table).

``Forbid`` is emulated exactly (:func:`inveon.phantoms.spect_phantoms.
forbid_partition`).

Paper-reconstructed source (``paper_sources: [tc99m_sphere]``): the
``T99M_sphere`` of ``inveonSPECT.mac:222`` is missing from the archive; the
published description (Lee et al. 2013) is available as
:data:`~inveon.phantoms.spect_phantoms.PAPER_TC99M_SPHERE`. It is clearly
labelled and never substituted silently.

Archive-reconstructed source (``paper_sources: [tc99m_uniform_cylinder]``):
the GPS block quoted in the development archive
(:data:`~inveon.phantoms.spect_phantoms.ARCHIVE_TC99M_UNIFORM_CYLINDER`),
built with the same GPS ``Volume``/``Cylinder`` semantics as the legacy
sources (:func:`_set_position`).
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from inveon.core import units
from inveon.phantoms.spect_phantoms import (
    ARCHIVE_TC99M_UNIFORM_CYLINDER,
    PAPER_TC99M_SPHERE,
    forbid_partition,
)

from .legacy import MacroError, MacroModel, SourceSpec

__all__ = [
    "EnergyComponent",
    "SourceRecord",
    "add_sources",
    "gps_user_histogram_components",
    "sample_gps_user_histogram",
]


@dataclass(frozen=True)
class EnergyComponent:
    """Part of an emission spectrum: discrete line (lo == hi) or uniform band."""

    lo_kev: float
    hi_kev: float
    weight: float

    @property
    def discrete(self) -> bool:
        return self.lo_kev == self.hi_kev


def _g4_storage_order(
    points: Sequence[tuple[float, float]], semantics: str
) -> list[tuple[float, float]]:
    pts = [(float(e), float(w)) for e, w in points]
    if semantics == "geant4_9.4":
        # G4PhysicsOrderedFreeVector::InsertValues (9.4) = push_back: insertion order
        return pts
    if semantics == "geant4_11":
        # G4PhysicsFreeVector::InsertValues (11.x): std::lower_bound insertion,
        # equal energies end up in reverse insertion order
        out: list[tuple[float, float]] = []
        for e, w in pts:
            k = 0
            while k < len(out) and out[k][0] < e:
                k += 1
            out.insert(k, (e, w))
        return out
    raise ValueError(f"unknown GPS semantics {semantics!r}")


def gps_user_histogram_components(
    points: Sequence[tuple[float, float]], semantics: str = "geant4_9.4"
) -> list[EnergyComponent]:
    """Spectrum that GPS ``energytype User`` samples from ``histpoint``s.

    GPS (``G4SPSEneDistribution::GenUserHistEnergies``) builds the cumulative
    sum of the node weights in storage order and inverts it with linear
    interpolation, so node ``i``'s weight is spread uniformly over
    ``[E_{i-1}, E_i]`` and node 0's weight sits at ``E_0``. A zero-width
    interval gives a discrete line. ``semantics`` selects the storage order
    (Geant4 9.4 insertion order vs. 11.x sorted order).
    """
    nodes = _g4_storage_order(points, semantics)
    comps: list[EnergyComponent] = []
    if nodes and nodes[0][1] > 0:
        comps.append(EnergyComponent(nodes[0][0], nodes[0][0], nodes[0][1]))
    for (e0, _), (e1, w) in itertools.pairwise(nodes):
        if w > 0:
            lo, hi = min(e0, e1), max(e0, e1)
            comps.append(EnergyComponent(lo, hi, w))
    return comps


def sample_gps_user_histogram(
    points: Sequence[tuple[float, float]],
    n: int,
    rng: np.random.Generator,
    semantics: str = "geant4_9.4",
) -> np.ndarray:
    """Direct numpy port of the GPS inverse-CDF sampling (for tests)."""
    nodes = _g4_storage_order(points, semantics)
    e = np.array([x for x, _ in nodes])
    c = np.cumsum([w for _, w in nodes])
    r = rng.random(n) * c[-1]
    i = np.searchsorted(c, r, side="right")
    i = np.clip(i, 1, len(e) - 1)
    c0, c1 = c[i - 1], c[i]
    f = np.where(c1 > c0, (r - c0) / np.where(c1 > c0, c1 - c0, 1), 0.0)
    out = e[i - 1] + f * (e[i] - e[i - 1])
    return np.where(r < c[0], e[0], out)


@dataclass
class SourceRecord:
    """What was created for one legacy (or paper/test) source."""

    name: str
    origin: str  # "legacy <file:line>", "paper", "test"
    activity_bq: float
    sub_sources: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _set_position(src: Any, spec: SourceSpec) -> None:
    typ = spec.get("type", "Point")
    centre = spec.get("centre_mm", (0.0, 0.0, 0.0))
    src.position.translation = [c * units.mm for c in centre]
    if typ == "Point":
        src.position.type = "point"
    elif typ == "Volume":
        shape = spec.get("shape")
        if shape == "Sphere":
            src.position.type = "sphere"
            src.position.radius = float(spec.get("radius_mm")) * units.mm
        elif shape == "Cylinder":
            src.position.type = "cylinder"
            src.position.radius = float(spec.get("radius_mm")) * units.mm
            src.position.dz = float(spec.get("halfz_mm")) * units.mm
        else:
            raise MacroError(f"{spec.name}: GPS shape {shape!r} not supported")
    else:
        raise MacroError(f"{spec.name}: GPS type {typ!r} not supported")


def _energy_components(spec: SourceSpec, semantics: str) -> list[EnergyComponent]:
    et = spec.get("energytype", "Mono")
    if et == "Mono":
        e = spec.get("monoenergy_kev")
        if e is None:
            raise MacroError(f"{spec.name}: Mono source without monoenergy")
        return [EnergyComponent(e, e, 1.0)]
    if et == "User":
        pts = [c.value for c in spec.histpoints]
        if semantics == "discrete":
            # intended spectrum: every weight as a discrete line at its own energy
            lines: dict[float, float] = {}
            for e, w in pts:
                if w > 0:
                    lines[e] = lines.get(e, 0.0) + w
            return [EnergyComponent(e, e, w) for e, w in lines.items()]
        return gps_user_histogram_components(pts, semantics)
    raise MacroError(f"{spec.name}: energytype {et!r} not supported")


def _new_source(sim: Any, name: str, activity_bq: float) -> Any:
    src = sim.add_source("GenericSource", name)
    src.particle = "gamma"
    src.activity = activity_bq * units.Bq
    src.direction.type = "iso"
    return src


def _add_one(
    sim: Any,
    name: str,
    spec: SourceSpec,
    activity: float,
    comps: list[EnergyComponent],
    confine: str | None,
) -> list[dict[str, Any]]:
    out = []
    disc = [c for c in comps if c.discrete]
    bands = [c for c in comps if not c.discrete]
    wsum = sum(c.weight for c in comps)
    parts: list[tuple[str, float, list[EnergyComponent]]] = []
    if disc:
        parts.append(("", sum(c.weight for c in disc) / wsum, disc))
    for k, b in enumerate(bands):
        parts.append((f"_band{k}", b.weight / wsum, [b]))
    for suffix, frac, cs in parts:
        sname = f"{name}{suffix}"
        src = _new_source(sim, sname, activity * frac)
        _set_position(src, spec)
        if confine is not None:
            src.position.confine = confine
        if len(cs) == 1 and cs[0].discrete:
            src.energy.type = "mono"
            src.energy.mono = cs[0].lo_kev * units.keV
        elif all(c.discrete for c in cs):
            w = np.array([c.weight for c in cs], dtype=float)
            src.energy.type = "spectrum_discrete"
            src.energy.spectrum_energies = [c.lo_kev * units.keV for c in cs]
            src.energy.spectrum_weights = list(w / w.sum())  # keep rate = activity
        else:
            src.energy.type = "range"
            src.energy.min_energy = cs[0].lo_kev * units.keV
            src.energy.max_energy = cs[0].hi_kev * units.keV
        out.append(
            {
                "name": sname,
                "activity_bq": activity * frac,
                "confine": confine,
                "energy_kev": [(c.lo_kev, c.hi_kev, c.weight) for c in cs],
            }
        )
    return out


def add_sources(
    sim: Any,
    model: MacroModel,
    *,
    histogram_semantics: str = "discrete",
    paper_sources: Sequence[str] = (),
    test_source: Any = None,
) -> list[SourceRecord]:
    """Create all sources; returns a record per source for the manifest."""
    records: list[SourceRecord] = []
    use_legacy = test_source is None or not test_source.replace_legacy_sources
    if use_legacy:
        for name, spec in model.sources.items():
            act = spec.get("activity_bq")
            if act is None:
                raise MacroError(f"{name}: no setActivity")
            if spec.get("particle", "gamma") != "gamma":
                raise MacroError(f"{name}: only gamma sources are ported")
            if spec.get("angtype", "iso") != "iso":
                raise MacroError(f"{name}: only isotropic sources are ported")
            rec = SourceRecord(name, f"legacy {spec.added_at}", float(act))
            if "intensity" in spec.params:
                rec.notes.append(
                    f"setIntensity {spec.params['intensity'].value} "
                    f"({spec.params['intensity'].source}) ignored: GATE uses it only "
                    "with setTotalNumberOfPrimaries (F-SP10)"
                )
            comps = _energy_components(spec, histogram_semantics)
            if spec.forbid:
                regions = forbid_partition(model, spec)
                for r in regions:
                    if r.forbidden or r.fraction <= 0:
                        continue
                    rec.sub_sources += _add_one(
                        sim,
                        f"{name}__in_{r.volume}",
                        spec,
                        float(act) * r.fraction,
                        comps,
                        r.volume,
                    )
                rec.notes.append(
                    "Forbid emulated by confined sub-sources: "
                    + ", ".join(
                        f"{r.volume} {r.volume_mm3:.3f} mm3"
                        + (" (forbidden)" if r.forbidden else f" {r.fraction:.6f}")
                        for r in regions
                    )
                )
            else:
                rec.sub_sources += _add_one(sim, name, spec, float(act), comps, None)
            records.append(rec)
    for p in paper_sources:
        from .legacy import Cited

        if p == "tc99m_sphere":
            d = PAPER_TC99M_SPHERE
            spec = SourceSpec("paper_tc99m_sphere", "paper")
            spec.params = {
                "type": Cited("Volume", "paper"),
                "shape": Cited("Sphere", "paper"),
                "radius_mm": Cited(d["radius_mm"], "paper"),
                "centre_mm": Cited(d["centre_mm"], "paper"),
            }
            origin = "paper (Lee et al. 2013), not a legacy macro"
        elif p == "tc99m_uniform_cylinder":
            d = ARCHIVE_TC99M_UNIFORM_CYLINDER
            where = "archive T99M_UNIFORM_CYLINDER_SPECIFICATION.DOC"
            spec = SourceSpec("archive_tc99m_uniform_cylinder", where)
            spec.params = {
                "type": Cited("Volume", where),
                "shape": Cited("Cylinder", where),
                "radius_mm": Cited(d["radius_mm"], where),
                "halfz_mm": Cited(d["halfz_mm"], where),
                "centre_mm": Cited(d["centre_mm"], where),
            }
            origin = str(d["label"])
        else:
            raise ValueError(f"unknown paper source {p}")
        e = float(d["energy_kev"])  # type: ignore[arg-type]
        rec = SourceRecord(spec.name, origin, float(d["activity_bq"]))  # type: ignore[arg-type]
        rec.sub_sources = _add_one(
            sim, spec.name, spec, rec.activity_bq, [EnergyComponent(e, e, 1.0)], None
        )
        records.append(rec)
    if test_source is not None:
        src = _new_source(sim, "test_point_source", test_source.activity_bq)
        src.position.type = "point"
        src.position.translation = [c * units.mm for c in test_source.position_mm]
        src.energy.type = "mono"
        src.energy.mono = test_source.energy_kev * units.keV
        rec = SourceRecord(
            "test_point_source", "test (not a legacy source)", test_source.activity_bq
        )
        rec.sub_sources.append(
            {"name": "test_point_source", "activity_bq": test_source.activity_bq}
        )
        records.append(rec)
    return records
