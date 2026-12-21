"""Opt-in ``geometry.mode: clean`` (decision D-022): shared machinery.

The as-written legacy geometries (D-005) contain overlaps in which Geant4's
behaviour depends on the history of the track (findings F-PET1..4, F-SP1..3,
``project/SCIENTIFIC_SPECIFICATION.md`` SH-7). ``geometry.mode: clean``
replaces every overlap by exactly one material chosen by a documented
precedence rule and leaves the geometry unchanged outside the overlap
regions. The clean geometries are described once, as
:class:`inveon.core.solid_model.VolumeTree` objects, and the same description
is

* built into opengate by :func:`build_tree` (booleans through
  ``opengate.geometry.volumes``), and
* used without Geant4 by the overlap inventory, the mass tables and the tests
  (:mod:`inveon.core.solid_model`).

Modalities register what they support with :func:`register_clean_support`;
:func:`check_clean_supported` is called by the configuration loader and
raises :class:`~inveon.core.configuration.ConfigError` for anything else,
so a configuration that asks for ``clean`` where it is not implemented never
falls back silently to ``as_written``.

Implemented (``inveon.pet.clean``, ``inveon.spect.clean``): PET ``v1_1``
scanner with phantom ``none`` or ``cube``; SPECT heads with the ``1MGP10``
and ``5MWB10`` collimators. Not implemented: CT, the PET ``archive_2012_07``
variant, every other phantom and SPECT collimator.

The precedence tables (:data:`PrecedenceRule` rows exported by each modality
module) list, per overlap, the as-written effective material (what source
photons see in transport, measured with geantinos; report B6), the material
chosen in clean mode and, where it differs, the physically intended material.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from . import units
from .solid_model import (
    Box,
    Cone,
    Intersection,
    Node,
    Solid,
    Sphere,
    Subtraction,
    Trd,
    Tube,
    Union,
    VolumeTree,
)

__all__ = [
    "CLEAN_PRECEDENCES",
    "PrecedenceRule",
    "build_nodes",
    "build_tree",
    "check_clean_supported",
    "material_masses",
    "opengate_solid",
    "register_clean_support",
]

#: ``geometry.clean_precedence`` values: ``effective`` (default) resolves
#: each overlap to the material source photons see in the as-written build;
#: ``intended`` uses the physically intended material where it differs and
#: an implementation exists (SPECT 5MWB10 only, see ``inveon.spect.clean``).
CLEAN_PRECEDENCES: tuple[str, ...] = ("effective", "intended")


@dataclass(frozen=True)
class PrecedenceRule:
    """One row of a precedence table (owner confirmed 2026-12-21, D-022)."""

    rule_id: str
    overlap: str  # volumes involved
    region: str  # where
    as_written_effective: str  # what source geantinos see as written (report B6)
    clean: str  # material in clean mode (``effective``)
    intended: str | None = None  # physically intended, if evidently different
    intended_implemented: bool = False


# ---------------------------------------------------------------- support registry

_SUPPORT: dict[str, Callable[[Any, str], None]] = {}


def register_clean_support(modality: str, check: Callable[[Any, str], None]) -> None:
    """Register ``check(modality_config, precedence)`` for ``modality``.

    ``check`` raises ``ConfigError`` (or ``ValueError``) if clean mode is not
    implemented for that configuration.
    """
    _SUPPORT[modality] = check


def check_clean_supported(modality: str, modality_config: Any, precedence: str) -> None:
    """Raise ``ConfigError`` unless clean mode is implemented for the config."""
    from .configuration import ConfigError

    if precedence not in CLEAN_PRECEDENCES:
        raise ConfigError(
            f"geometry.clean_precedence: expected one of {CLEAN_PRECEDENCES}, got {precedence!r}"
        )
    check = _SUPPORT.get(modality)
    if check is None:
        raise ConfigError(
            f"geometry.mode 'clean' is not implemented for modality {modality!r} "
            "(implemented: PET v1_1 scanner, SPECT 1MGP10/5MWB10; decision D-022). "
            "Use geometry.mode: as_written."
        )
    try:
        check(modality_config, precedence)
    except ConfigError:
        raise
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc


# ---------------------------------------------------------------- opengate bridge


class _Names:
    def __init__(self, base: str) -> None:
        self.base, self.n = base, 0

    def __call__(self, tag: str) -> str:
        self.n += 1
        return f"{self.base}__{tag}{self.n}"


def opengate_solid(solid: Solid, name: str, _names: _Names | None = None) -> Any:
    """An (unplaced) opengate volume with the shape of ``solid``.

    Booleans become ``opengate.geometry.volumes`` boolean volumes. opengate
    passes the boolean rotation to the ``G4*Solid(name, a, b, G4RotationMatrix*,
    G4ThreeVector)`` constructor, which Geant4 reads as the rotation of the
    *frame* of ``b``; the active rotation of :mod:`inveon.core.solid_model`
    is therefore passed transposed. The translation is the position of
    ``b``'s origin in ``a``'s frame. Checked against the navigator by
    ``tests/geometry/test_clean_geometry_geant4.py``.
    """
    from opengate.geometry import volumes as ov

    names = _names or _Names(name)
    mm, deg = units.mm, units.deg
    if isinstance(solid, Box):
        v = ov.BoxVolume(name=name)
        v.size = [float(x) * mm for x in solid.size]
        return v
    if isinstance(solid, Tube):
        v = ov.TubsVolume(name=name)
        v.rmin, v.rmax = solid.rmin * mm, solid.rmax * mm
        v.dz = 0.5 * solid.height * mm
        v.sphi, v.dphi = solid.sphi_deg * deg, solid.dphi_deg * deg
        return v
    if isinstance(solid, Cone):
        v = ov.ConsVolume(name=name)
        v.rmin1, v.rmax1 = solid.rmin1 * mm, solid.rmax1 * mm
        v.rmin2, v.rmax2 = solid.rmin2 * mm, solid.rmax2 * mm
        v.dz = 0.5 * solid.height * mm
        v.sphi, v.dphi = 0.0, 360.0 * deg
        return v
    if isinstance(solid, Trd):
        v = ov.TrdVolume(name=name)
        v.dx1, v.dx2 = 0.5 * solid.x1 * mm, 0.5 * solid.x2 * mm
        v.dy1, v.dy2 = 0.5 * solid.y1 * mm, 0.5 * solid.y2 * mm
        v.dz = 0.5 * solid.z * mm
        return v
    if isinstance(solid, Sphere):
        v = ov.SphereVolume(name=name)
        v.rmin, v.rmax = solid.rmin * mm, solid.rmax * mm
        return v
    if isinstance(solid, (Subtraction, Union, Intersection)):
        a = opengate_solid(solid.a, names("a"), names)
        b = opengate_solid(solid.b, names("b"), names)
        fn = {
            Subtraction: ov.subtract_volumes,
            Union: ov.unite_volumes,
            Intersection: ov.intersect_volumes,
        }[type(solid)]
        return fn(
            a,
            b,
            translation=list(np.asarray(solid.transform.translation) * mm),
            rotation=np.asarray(solid.transform.rotation).T,
            new_name=name,
        )
    raise TypeError(f"unsupported solid {type(solid).__name__}")


def build_tree(sim: Any, tree: VolumeTree) -> dict[str, Any]:
    """Add the nodes of ``tree`` (except the world) to ``sim`` in tree order."""
    return build_nodes(sim, list(tree.nodes.values())[1:])


def build_nodes(sim: Any, nodes: Iterable[Node]) -> dict[str, Any]:
    """Add ``nodes`` to ``sim`` in order (each mother must already exist).

    Returns ``{name: opengate volume}``.
    """
    out: dict[str, Any] = {}
    mm = units.mm
    for node in nodes:
        vol = opengate_solid(node.solid, node.name)
        sim.add_volume(vol)
        vol.mother = node.mother
        vol.material = node.material
        if len(node.copies) == 1:
            vol.translation = list(np.asarray(node.copies[0].translation) * mm)
            vol.rotation = np.asarray(node.copies[0].rotation, dtype=float)
        else:
            vol.translation = [
                list(np.asarray(t.translation) * mm) for t in node.copies
            ]
            vol.rotation = [np.asarray(t.rotation, dtype=float) for t in node.copies]
        out[node.name] = vol
    return out


# ---------------------------------------------------------------- masses


def material_masses(
    trees: Mapping[str, VolumeTree],
    densities_g_cm3: Mapping[str, float],
    lo: Any,
    hi: Any,
    n: int,
    seed: int = 0,
    chunk: int = 2_000_000,
    mask: Callable[[np.ndarray], np.ndarray] | None = None,
) -> dict[str, Any]:
    """Mass per material (g) of several trees on the **same** uniform sample.

    Points are drawn uniformly in the box ``[lo, hi]`` (mm), optionally
    restricted by ``mask(points)``; each point gets the material of the
    volume the Geant4 locate semantics returns (unique also in overlap
    regions, :mod:`inveon.core.solid_model`). Using one sample for all trees
    makes the differences precise: only points where the materials differ
    contribute. Returns ``{"mass_g": {tree: {mat: m}}, "err_g": ...,
    "diff_g": {tree: {mat: (m - m_first, err)}}, "points": n}``; the first
    tree is the reference of the differences.
    """
    rng = np.random.default_rng(seed)
    lo_a, hi_a = np.asarray(lo, dtype=float), np.asarray(hi, dtype=float)
    vbox = float(np.prod(hi_a - lo_a))
    names = list(trees)
    counts: dict[str, dict[str, int]] = {k: {} for k in names}
    pair: dict[str, dict[str, list[int]]] = {k: {} for k in names}  # n_plus, n_minus
    done = 0
    while done < n:
        m = min(chunk, n - done)
        p = lo_a + rng.random((m, 3)) * (hi_a - lo_a)
        if mask is not None:
            p = p[mask(p)]
        mats = {k: trees[k].classify(p).located_materials() for k in names}
        ref = mats[names[0]]
        for k in names:
            u, c = np.unique(mats[k], return_counts=True)
            for mat, cnt in zip(u, c, strict=True):
                counts[k][str(mat)] = counts[k].get(str(mat), 0) + int(cnt)
            diff = mats[k] != ref
            for mat in set(np.unique(mats[k][diff])) | set(np.unique(ref[diff])):
                plus = int(np.count_nonzero(diff & (mats[k] == mat)))
                minus = int(np.count_nonzero(diff & (ref == mat)))
                e = pair[k].setdefault(str(mat), [0, 0])
                e[0] += plus
                e[1] += minus
        done += m
    scale = vbox / n * 1e-3  # mm3 per point -> cm3
    mass = {
        k: {m: c * scale * densities_g_cm3[m] for m, c in sorted(counts[k].items())}
        for k in names
    }
    err = {
        k: {
            m: float(np.sqrt(c * (1 - c / n))) * scale * densities_g_cm3[m]
            for m, c in sorted(counts[k].items())
        }
        for k in names
    }
    diff = {
        k: {
            m: (
                (pl - mi) * scale * densities_g_cm3[m],
                float(np.sqrt(pl + mi)) * scale * densities_g_cm3[m],
            )
            for m, (pl, mi) in sorted(pair[k].items())
        }
        for k in names
    }
    return {"mass_g": mass, "err_g": err, "diff_g": diff, "points": n, "box_mm3": vbox}
