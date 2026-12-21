"""Pure-numpy model of a placed volume tree: point classification without Geant4.

Used to inventory the overlaps of the as-written legacy geometry and to
check the ``geometry.mode: clean`` builds (decision D-022). It answers, for
any set of world points:

* **claimants** — every placed volume whose *own* region (its solid minus
  the solids of its daughters) contains the point. Outside overlaps there
  is exactly one claimant; in a mother protrusion the protruding daughter
  and the volume outside the mother both claim the point; in a sibling
  overlap both siblings claim it. The set of claimant volume names is the
  key of an overlap region.
* **locate** — the volume Geant4's ``G4Navigator::LocateGlobalPointAndSetup``
  returns for a point at rest: starting at the world, descend into the
  daughter that contains the point; among several, the one placed **last**
  (``G4NormalNavigation``/``G4VoxelNavigation::LevelLocate`` loop over the
  daughters from the highest index down and return the first that contains
  the point); a daughter outside its mother is never found. The emulation
  is checked against the real navigator by
  ``tests/geometry/test_clean_geometry_geant4.py``.

Only the static (locate) semantics can be computed this way. A *moving*
track inside a daughter stays in it through the part that protrudes from
the mother, so transport is history dependent in overlap regions; that is
measured with geantinos (``validation/reports/b6_clean_geometry.py``).

Solids follow the Geant4 definitions with GATE's full-length parameters
(lengths in mm). Points on a surface count as inside (measure zero for the
Monte-Carlo estimates that use this module).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import ArrayLike, NDArray

from .transforms import Transform

__all__ = [
    "Box",
    "Classification",
    "Cone",
    "Instance",
    "Intersection",
    "Node",
    "Solid",
    "Sphere",
    "Subtraction",
    "Trd",
    "Tube",
    "Union",
    "VolumeTree",
    "sample_box",
]

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]


# ---------------------------------------------------------------- solids


class Solid:
    """Base class: ``contains(points)`` in the local frame, local AABB, volume."""

    def contains(self, p: FloatArray) -> BoolArray:  # pragma: no cover - abstract
        raise NotImplementedError

    def bbox(self) -> tuple[FloatArray, FloatArray]:  # pragma: no cover - abstract
        raise NotImplementedError

    def volume(self) -> float | None:
        """Analytic volume (mm3), ``None`` for booleans."""
        return None


@dataclass(frozen=True)
class Box(Solid):
    """``G4Box`` with full lengths ``size = (x, y, z)``."""

    size: tuple[float, float, float]

    def contains(self, p: FloatArray) -> BoolArray:
        h = 0.5 * np.asarray(self.size)
        return np.all(np.abs(p) <= h, axis=1)

    def bbox(self) -> tuple[FloatArray, FloatArray]:
        h = 0.5 * np.asarray(self.size, dtype=float)
        return -h, h

    def volume(self) -> float:
        return float(np.prod(self.size))


@dataclass(frozen=True)
class Tube(Solid):
    """``G4Tubs``: radii, **full** height, optional phi segment (degrees)."""

    rmin: float
    rmax: float
    height: float
    sphi_deg: float = 0.0
    dphi_deg: float = 360.0

    def contains(self, p: FloatArray) -> BoolArray:
        r2 = p[:, 0] ** 2 + p[:, 1] ** 2
        ok = (
            (np.abs(p[:, 2]) <= 0.5 * self.height)
            & (r2 <= self.rmax**2)
            & (r2 >= self.rmin**2)
        )
        if self.dphi_deg < 360.0:
            phi = np.degrees(np.arctan2(p[:, 1], p[:, 0]))
            ok &= np.mod(phi - self.sphi_deg, 360.0) <= self.dphi_deg
        return ok

    def bbox(self) -> tuple[FloatArray, FloatArray]:
        h = np.array([self.rmax, self.rmax, 0.5 * self.height])
        return -h, h

    def volume(self) -> float:
        return float(
            np.pi
            * (self.rmax**2 - self.rmin**2)
            * self.height
            * min(self.dphi_deg, 360.0)
            / 360.0
        )


@dataclass(frozen=True)
class Cone(Solid):
    """Full-phi ``G4Cons``: radii at ``-h/2`` (``1``) and ``+h/2`` (``2``), full height."""

    rmin1: float
    rmax1: float
    rmin2: float
    rmax2: float
    height: float

    def contains(self, p: FloatArray) -> BoolArray:
        hz = 0.5 * self.height
        f = (p[:, 2] + hz) / self.height
        rmin = self.rmin1 + f * (self.rmin2 - self.rmin1)
        rmax = self.rmax1 + f * (self.rmax2 - self.rmax1)
        r = np.sqrt(p[:, 0] ** 2 + p[:, 1] ** 2)
        return (np.abs(p[:, 2]) <= hz) & (r <= rmax) & (r >= rmin)

    def bbox(self) -> tuple[FloatArray, FloatArray]:
        r = max(self.rmax1, self.rmax2)
        h = np.array([r, r, 0.5 * self.height])
        return -h, h

    def volume(self) -> float:
        def frustum(r1: float, r2: float) -> float:
            return np.pi * self.height / 3.0 * (r1 * r1 + r1 * r2 + r2 * r2)

        return float(frustum(self.rmax1, self.rmax2) - frustum(self.rmin1, self.rmin2))


@dataclass(frozen=True)
class Trd(Solid):
    """``G4Trd`` with GATE full lengths: ``x1, y1`` at ``-z/2``, ``x2, y2`` at ``+z/2``."""

    x1: float
    y1: float
    x2: float
    y2: float
    z: float

    def contains(self, p: FloatArray) -> BoolArray:
        hz = 0.5 * self.z
        f = (p[:, 2] + hz) / self.z
        hx = 0.5 * (self.x1 + f * (self.x2 - self.x1))
        hy = 0.5 * (self.y1 + f * (self.y2 - self.y1))
        return (
            (np.abs(p[:, 2]) <= hz) & (np.abs(p[:, 0]) <= hx) & (np.abs(p[:, 1]) <= hy)
        )

    def bbox(self) -> tuple[FloatArray, FloatArray]:
        h = np.array(
            [0.5 * max(self.x1, self.x2), 0.5 * max(self.y1, self.y2), 0.5 * self.z]
        )
        return -h, h

    def volume(self) -> float:
        # integral of (x(f) * y(f)) dz over a linear taper
        a1, b1, a2, b2 = self.x1, self.y1, self.x2, self.y2
        return float(
            self.z
            * (
                a1 * b1
                + 0.5 * (a1 * (b2 - b1) + b1 * (a2 - a1))
                + (a2 - a1) * (b2 - b1) / 3.0
            )
        )


@dataclass(frozen=True)
class Sphere(Solid):
    """Full ``G4Sphere``."""

    rmin: float
    rmax: float

    def contains(self, p: FloatArray) -> BoolArray:
        r2 = np.sum(p * p, axis=1)
        return (r2 <= self.rmax**2) & (r2 >= self.rmin**2)

    def bbox(self) -> tuple[FloatArray, FloatArray]:
        h = np.full(3, float(self.rmax))
        return -h, h

    def volume(self) -> float:
        return float(4.0 / 3.0 * np.pi * (self.rmax**3 - self.rmin**3))


def _bbox_of(solid: Solid, t: Transform) -> tuple[FloatArray, FloatArray]:
    lo, hi = solid.bbox()
    corners = np.array(
        [
            [x, y, z]
            for x in (lo[0], hi[0])
            for y in (lo[1], hi[1])
            for z in (lo[2], hi[2])
        ]
    )
    c = t.apply(corners)
    return c.min(axis=0), c.max(axis=0)


@dataclass(frozen=True)
class _Boolean(Solid):
    """``a`` combined with ``b`` placed in ``a``'s frame by the active ``transform``."""

    a: Solid
    b: Solid
    transform: Transform = field(default_factory=Transform.identity)

    def _b_contains(self, p: FloatArray) -> BoolArray:
        return self.b.contains(self.transform.inverse().apply(p))


class Subtraction(_Boolean):
    """``G4SubtractionSolid``: ``a`` minus ``b``."""

    def contains(self, p: FloatArray) -> BoolArray:
        return self.a.contains(p) & ~self._b_contains(p)

    def bbox(self) -> tuple[FloatArray, FloatArray]:
        return self.a.bbox()


class Union(_Boolean):
    """``G4UnionSolid``: ``a`` or ``b``."""

    def contains(self, p: FloatArray) -> BoolArray:
        return self.a.contains(p) | self._b_contains(p)

    def bbox(self) -> tuple[FloatArray, FloatArray]:
        la, ha = self.a.bbox()
        lb, hb = _bbox_of(self.b, self.transform)
        return np.minimum(la, lb), np.maximum(ha, hb)


class Intersection(_Boolean):
    """``G4IntersectionSolid``: ``a`` and ``b``."""

    def contains(self, p: FloatArray) -> BoolArray:
        return self.a.contains(p) & self._b_contains(p)

    def bbox(self) -> tuple[FloatArray, FloatArray]:
        la, ha = self.a.bbox()
        lb, hb = _bbox_of(self.b, self.transform)
        return np.maximum(la, lb), np.minimum(ha, hb)


# ---------------------------------------------------------------- tree


@dataclass(frozen=True)
class Node:
    """One (possibly repeated) volume: solid, material, copies in the mother frame."""

    name: str
    mother: str | None
    solid: Solid | None  # None only for the world (infinite)
    material: str
    copies: tuple[Transform, ...] = (Transform(),)


@dataclass(frozen=True)
class Instance:
    """One placement of a node in world coordinates."""

    index: int
    name: str
    copy_path: tuple[int, ...]  # copy numbers from the world daughter down
    parent: int  # instance index of the mother placement (-1 for the world)
    depth: int
    order: int  # Geant4 daughter index in the mother (insertion order)
    to_world: Transform
    material: str
    bbox: tuple[FloatArray, FloatArray] | None


class VolumeTree:
    """An ordered volume tree (insertion order = Geant4 daughter order).

    ``nodes`` are given in insertion order; the first must be the world
    (``mother=None``). Each node's copies are placed in copy order, so the
    daughter index in a mother is (insertion rank of the node among the
    mother's daughters, copy number) in lexicographic order, as opengate
    creates the ``G4PVPlacement`` objects.
    """

    def __init__(self, nodes: Iterable[Node]) -> None:
        self.nodes: dict[str, Node] = {}
        for n in nodes:
            if n.name in self.nodes:
                raise ValueError(f"duplicate volume {n.name}")
            if n.mother is None and self.nodes:
                raise ValueError("only the first node may be the world")
            if n.mother is not None and n.mother not in self.nodes:
                raise ValueError(f"{n.name}: unknown mother {n.mother}")
            self.nodes[n.name] = n
        if not self.nodes:
            raise ValueError("empty tree")
        self.world = next(iter(self.nodes))
        self._instances: list[Instance] | None = None

    def daughters(self, name: str) -> list[str]:
        return [n.name for n in self.nodes.values() if n.mother == name]

    @property
    def instances(self) -> list[Instance]:
        """All placements, parents before children."""
        if self._instances is None:
            out: list[Instance] = [
                Instance(
                    0,
                    self.world,
                    (),
                    -1,
                    0,
                    0,
                    Transform(),
                    self.nodes[self.world].material,
                    None,
                )
            ]

            def expand(parent: Instance) -> None:
                order = 0
                for dname in self.daughters(parent.name):
                    node = self.nodes[dname]
                    for c, t in enumerate(node.copies):
                        tw = parent.to_world @ t
                        inst = Instance(
                            len(out),
                            dname,
                            (*parent.copy_path, c),
                            parent.index,
                            parent.depth + 1,
                            order,
                            tw,
                            node.material,
                            _bbox_of(node.solid, tw),
                        )
                        out.append(inst)
                        order += 1
                        expand(inst)

            expand(out[0])
            self._instances = out
        return self._instances

    # ------------------------------------------------------------ classify
    def inside(
        self, points: ArrayLike, cell_mm: float = 2.0
    ) -> list[NDArray[np.int64]]:
        """For every instance, the indices of the points inside its solid.

        The world contains every point. A uniform grid of ``cell_mm`` cells
        restricts each solid test to the points of its world AABB.
        """
        p = np.asarray(points, dtype=float).reshape(-1, 3)
        inst = self.instances
        n = len(p)
        res: list[NDArray[np.int64]] = [np.arange(n)]
        if n == 0:
            return res + [np.empty(0, dtype=np.int64)] * (len(inst) - 1)
        lo = p.min(axis=0)
        ijk = np.floor((p - lo) / cell_mm).astype(np.int64)
        dims = ijk.max(axis=0) + 1
        cell = (ijk[:, 0] * dims[1] + ijk[:, 1]) * dims[2] + ijk[:, 2]
        order = np.argsort(cell, kind="stable")
        sorted_cells = cell[order]
        for it in inst[1:]:
            blo, bhi = it.bbox
            a = np.floor((blo - lo) / cell_mm).astype(np.int64)
            b = np.floor((bhi - lo) / cell_mm).astype(np.int64)
            a = np.maximum(a, 0)
            b = np.minimum(b, dims - 1)
            if np.any(b < a):
                res.append(np.empty(0, dtype=np.int64))
                continue
            ii, jj = np.meshgrid(
                np.arange(a[0], b[0] + 1), np.arange(a[1], b[1] + 1), indexing="ij"
            )
            base = (ii.ravel() * dims[1] + jj.ravel()) * dims[2]
            starts = np.searchsorted(sorted_cells, base + a[2], side="left")
            stops = np.searchsorted(sorted_cells, base + b[2], side="right")
            sel = [order[s:e] for s, e in zip(starts, stops, strict=True) if e > s]
            if not sel:
                res.append(np.empty(0, dtype=np.int64))
                continue
            cand = np.concatenate(sel)
            local = it.to_world.inverse().apply(p[cand])
            res.append(cand[self.nodes[it.name].solid.contains(local)])
        return res

    def classify(self, points: ArrayLike, cell_mm: float = 2.0) -> Classification:
        """Claimants and locate result of every point (module docstring)."""
        p = np.asarray(points, dtype=float).reshape(-1, 3)
        n = len(p)
        inst = self.instances
        ins = self.inside(p, cell_mm)
        children: dict[int, list[int]] = {}
        for it in inst[1:]:
            children.setdefault(it.parent, []).append(it.index)
        pt_parts: list[NDArray[np.int64]] = []
        id_parts: list[NDArray[np.int64]] = []
        for it in inst:
            kids = children.get(it.index, [])
            mine = ins[it.index]
            if kids and len(mine):
                cover = np.concatenate([ins[k] for k in kids])
                mine = np.setdiff1d(mine, cover)
            if len(mine):
                pt_parts.append(mine)
                id_parts.append(np.full(len(mine), it.index, dtype=np.int64))
        pts = np.concatenate(pt_parts) if pt_parts else np.empty(0, dtype=np.int64)
        ids = np.concatenate(id_parts) if id_parts else np.empty(0, dtype=np.int64)
        o = np.lexsort((ids, pts))
        pts, ids = pts[o], ids[o]
        counts = np.bincount(pts, minlength=n)
        # locate: level by level, last-placed daughter containing the point wins
        located = np.zeros(n, dtype=np.int64)
        by_depth: dict[int, list[Instance]] = {}
        for it in inst[1:]:
            by_depth.setdefault(it.depth, []).append(it)
        for d in sorted(by_depth):
            new = located.copy()
            for it in sorted(by_depth[d], key=lambda x: (x.parent, x.order)):
                idx = ins[it.index]
                if len(idx) == 0:
                    continue
                ok = idx[located[idx] == it.parent]
                new[ok] = it.index
            located = new
        return Classification(self, n, pts, ids, counts, located)

    # ------------------------------------------------------------ helpers
    def material_of(self, index: int) -> str:
        return self.instances[index].material

    def name_of(self, index: int) -> str:
        return self.instances[index].name


def sample_box(
    rng: np.random.Generator, lo: Sequence[float], hi: Sequence[float], n: int
) -> FloatArray:
    """``n`` uniform points in the axis-aligned box ``[lo, hi]`` (mm)."""
    lo_a, hi_a = np.asarray(lo, dtype=float), np.asarray(hi, dtype=float)
    return lo_a + rng.random((int(n), 3)) * (hi_a - lo_a)


@dataclass
class Classification:
    """Result of :meth:`VolumeTree.classify` for ``n`` points.

    ``point`` / ``instance`` list every (point, claimant) pair sorted by
    point; ``counts[k]`` is the number of claimants of point ``k`` (1 outside
    overlaps); ``located[k]`` the instance returned by the locate emulation.
    """

    tree: VolumeTree
    n: int
    point: NDArray[np.int64]
    instance: NDArray[np.int64]
    counts: NDArray[np.int64]
    located: NDArray[np.int64]

    def overlap_keys(self) -> dict[int, tuple[str, ...]]:
        """``{point: sorted claimant volume names}`` for points in overlaps."""
        multi = self.counts[self.point] >= 2
        out: dict[int, set[str]] = {}
        names = self.tree.instances
        for k, i in zip(self.point[multi], self.instance[multi], strict=True):
            out.setdefault(int(k), set()).add(names[int(i)].name)
        return {k: tuple(sorted(v)) for k, v in out.items()}

    def located_materials(self) -> NDArray[np.str_]:
        mats = np.array([it.material for it in self.tree.instances])
        return mats[self.located]

    def located_names(self) -> NDArray[np.str_]:
        names = np.array([it.name for it in self.tree.instances])
        return names[self.located]

    def summary(
        self, box_volume_mm3: float, densities: Mapping[str, float] | None = None
    ) -> dict[str, dict]:
        """Aggregate a uniform sample of a box of ``box_volume_mm3``.

        ``regions``: ``{"A & B": {points, volume_mm3, volume_err_mm3,
        claimant_materials, locate: {"vol (material)": points}}}``;
        ``locate_volume_mm3`` / ``locate_mass_g``: per material, locate
        semantics (unique everywhere, so it is a well-defined mass).
        """
        keys = self.overlap_keys()
        mats = self.located_materials()
        names = self.located_names()
        inst = self.tree.instances
        regions: dict[str, dict] = {}
        claim_mats: dict[str, set[str]] = {}
        multi = self.counts[self.point] >= 2
        for k, i in zip(self.point[multi], self.instance[multi], strict=True):
            claim_mats.setdefault(" & ".join(keys[int(k)]), set()).add(
                inst[int(i)].material
            )
        for k, key in keys.items():
            kk = " & ".join(key)
            r = regions.setdefault(kk, {"points": 0, "locate": {}})
            r["points"] += 1
            lab = f"{names[k]} ({mats[k]})"
            r["locate"][lab] = r["locate"].get(lab, 0) + 1
        for kk, r in regions.items():
            f = r["points"] / self.n
            r["volume_mm3"] = f * box_volume_mm3
            r["volume_err_mm3"] = float(np.sqrt(f * (1 - f) / self.n) * box_volume_mm3)
            r["claimant_materials"] = sorted(claim_mats[kk])
        u, c = np.unique(mats, return_counts=True)
        out: dict[str, dict] = {
            "regions": dict(sorted(regions.items())),
            "locate_volume_mm3": {
                str(m): float(v) / self.n * box_volume_mm3
                for m, v in zip(u, c, strict=True)
            },
        }
        if densities is not None:
            out["locate_mass_g"] = {
                m: v * densities[m] * 1e-3 for m, v in out["locate_volume_mm3"].items()
            }
        return out
