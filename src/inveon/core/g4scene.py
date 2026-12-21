"""Read the *built* Geant4 geometry back as a drawable scene (documentation renders).

:func:`record_scene_hook` is an opengate ``user_hook_after_init`` (module
level, so it can be pickled for ``start_new_process=True``). After Geant4 has
constructed the geometry it stores, under :data:`SCENE_KEY` in the hook log
(:func:`inveon.core.compat.hook_log_set`):

``nodes``
    Every *touchable* of the physical-volume tree, walked from the world
    ``G4PVPlacement`` through ``G4LogicalVolume::GetDaughter``: physical and
    logical volume name, copy number, depth, parent, material (name and
    density read from the ``G4LogicalVolume``) and the global 4x4 transform
    composed from ``GetObjectRotationValue`` / ``GetObjectTranslation``
    (``x_mother = R x_local + t``, the convention of
    :mod:`inveon.core.g4inspect`). Replicated or parameterised daughters
    (opengate image volumes) are not expanded: their container is flagged
    ``truncated``.
``solids``
    The parameters of the ``G4VSolid`` of every logical volume, parsed from
    Geant4's own ``G4VSolid::DumpInfo`` text (captured through a temporary
    ``G4UIsession`` cout destination), so dimensions are what Geant4 holds,
    not what the configuration asked for. Raw text is kept in
    ``solid_dump``.
``sections``
    Optional planar samplings requested in the hook argument: each grid point
    is located with a ``G4Navigator`` on the world volume
    (``LocateGlobalPointAndSetup``), i.e. the volume and material Geant4
    itself would assign to that point (including how it resolves the
    documented as-written overlaps and image voxels). Points get an integer
    label into ``keys`` = ``(physical volume, material, touchable id)``.

:func:`tessellate` turns a parsed solid into a polygon mesh (numpy only) for
the solid types the Inveon port builds (box, tubs, cons, trd, sphere and the
GateTrpd subtraction). It raises :class:`UnsupportedSolidError` for anything it
cannot represent exactly, so a renderer can say so instead of approximating.

Nothing here changes the simulation; it only reads Geant4 objects.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

import numpy as np

from .compat import hook_log_set, release_unstarted_image_solids

__all__ = [
    "AIR_LIKE_MATERIALS",
    "SCENE_KEY",
    "Mesh",
    "Scene",
    "UnsupportedSolidError",
    "parse_solid_dump",
    "record_scene_hook",
    "scene_from_state",
    "section_spec",
    "tessellate",
]

SCENE_KEY = "inveon_g4_scene"

#: Materials drawn only as faint envelopes (gas or vacuum).
AIR_LIKE_MATERIALS = frozenset({"Air", "worldDefaultAir", "Vacuum", "G4_AIR"})

_KIND = {"placement": 0, "replica": 1, "parameterised": 2}


# --------------------------------------------------------------------------
# solid dump parser (pure python)
# --------------------------------------------------------------------------

_RE_HEADER = re.compile(
    r"\*\*\* Dump for (?:(?P<kind>Boolean|Displaced) )?solid - (?P<name>\S+) \*\*\*"
)
_RE_TYPE = re.compile(r"Solid type:\s*(?P<type>\w+)")
_RE_PARAM = re.compile(
    r"^\s*(?P<key>[^:]+?)\s*:\s*(?P<val>[-+0-9.eE]+)\s*(?P<unit>mm|degrees|deg|rad)?\s*$"
)
_RE_VEC = re.compile(r"\(\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*\)")
_RE_ROW = re.compile(r"\(\s*([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s*\)")

# DumpInfo keys (Geant4 11) -> parameter names (mm / degrees)
_KEYS = {
    "G4Box": {
        "half length X": "dx",
        "half length Y": "dy",
        "half length Z": "dz",
    },
    "G4Tubs": {
        "inner radius": "rmin",
        "outer radius": "rmax",
        "half length Z": "dz",
        "starting phi": "sphi",
        "delta phi": "dphi",
    },
    "G4Cons": {
        "inside  -fDz radius": "rmin1",
        "outside -fDz radius": "rmax1",
        "inside  +fDz radius": "rmin2",
        "outside +fDz radius": "rmax2",
        "half length in Z": "dz",
        "starting angle of segment": "sphi",
        "delta angle of segment": "dphi",
    },
    "G4Trd": {
        "half length X, surface -dZ": "dx1",
        "half length X, surface +dZ": "dx2",
        "half length Y, surface -dZ": "dy1",
        "half length Y, surface +dZ": "dy2",
        "half length Z": "dz",
    },
    "G4Sphere": {
        "inner radius": "rmin",
        "outer radius": "rmax",
        "starting phi of segment": "sphi",
        "delta phi of segment": "dphi",
        "starting theta of segment": "stheta",
        "delta theta of segment": "dtheta",
    },
}


def _norm_key(k: str) -> str:
    return re.sub(r"\s+", " ", k.strip())


def _parse_block(lines: list[str], i: int) -> tuple[dict[str, Any], int]:
    """Parse one solid starting at the header line ``i``; return (solid, next)."""
    m = _RE_HEADER.search(lines[i])
    assert m is not None
    name = m.group("name")
    solid: dict[str, Any] = {"name": name, "type": None, "params": {}}
    i += 1
    while i < len(lines) and solid["type"] is None:
        mt = _RE_TYPE.search(lines[i])
        if mt:
            solid["type"] = mt.group("type")
        i += 1
    stype = solid["type"]
    if stype in ("G4SubtractionSolid", "G4UnionSolid", "G4IntersectionSolid"):
        parts = []
        while len(parts) < 2 and i < len(lines):
            if _RE_HEADER.search(lines[i]):
                part, i = _parse_block(lines, i)
                parts.append(part)
            else:
                i += 1
        solid["constituents"] = parts
        return solid, i
    if stype == "G4DisplacedSolid":
        inner = None
        while inner is None and i < len(lines):
            if _RE_HEADER.search(lines[i]):
                inner, i = _parse_block(lines, i)
            else:
                i += 1
        solid["constituent"] = inner
        # " Direct transformation - translation : " / "(x,y,z)" /
        # "- rotation :" / three rows "( a b c)" (G4DisplacedSolid::StreamInfo)
        while i < len(lines) and "Direct transformation" not in lines[i]:
            i += 1
        rows: list[list[float]] = []
        while i < len(lines) and len(rows) < 3:
            line = lines[i]
            mv = _RE_VEC.search(line)
            if mv and "translation" not in solid:
                solid["translation"] = [float(g) for g in mv.groups()]
            else:
                mr = _RE_ROW.search(line)
                if mr and "translation" in solid:
                    rows.append([float(g) for g in mr.groups()])
            i += 1
        if len(rows) == 3:
            solid["rotation"] = rows
        return solid, i
    keys = {_norm_key(k): v for k, v in _KEYS.get(stype or "", {}).items()}
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("-----") and solid["params"]:
            i += 1
            break
        if _RE_HEADER.search(line):
            break
        mp = _RE_PARAM.match(line)
        if mp:
            key = _norm_key(mp.group("key"))
            if key in keys:
                solid["params"][keys[key]] = float(mp.group("val"))
        i += 1
    return solid, i


def parse_solid_dump(text: str) -> dict[str, dict[str, Any]]:
    """Parse concatenated ``G4VSolid::DumpInfo`` output into ``{name: solid}``.

    Each solid is ``{"name", "type", "params"}`` (lengths in mm, angles in
    degrees, as printed by Geant4); boolean solids carry ``constituents``
    (two solids, the second usually a ``G4DisplacedSolid`` with
    ``translation`` and ``rotation`` and its own ``constituent``).
    """
    lines = text.splitlines()
    out: dict[str, dict[str, Any]] = {}
    i = 0
    while i < len(lines):
        if _RE_HEADER.search(lines[i]):
            solid, i = _parse_block(lines, i)
            out.setdefault(solid["name"], solid)
        else:
            i += 1
    return out


# --------------------------------------------------------------------------
# tessellation (pure numpy)
# --------------------------------------------------------------------------


class UnsupportedSolidError(ValueError):
    """A solid that :func:`tessellate` cannot represent exactly."""


@dataclass
class Mesh:
    """Polygon mesh: ``points`` (N, 3) mm, ``faces`` list of index tuples."""

    points: np.ndarray
    faces: list[tuple[int, ...]]

    def transformed(self, transform: np.ndarray) -> Mesh:
        """Mesh moved by a 4x4 transform (``x' = R x + t``)."""
        p = self.points @ transform[:3, :3].T + transform[:3, 3]
        return Mesh(p, self.faces)

    def vtk_faces(self) -> np.ndarray:
        """Flat ``[n, i0, ..., n, ...]`` array (VTK / pyvista cell layout)."""
        out: list[int] = []
        for f in self.faces:
            out.append(len(f))
            out.extend(f)
        return np.asarray(out, dtype=np.int64)


def _box_mesh(dx: float, dy: float, dz: float) -> Mesh:
    return _trd_mesh(dx, dx, dy, dy, dz)


def _trd_mesh(dx1: float, dx2: float, dy1: float, dy2: float, dz: float) -> Mesh:
    p = np.array(
        [
            [-dx1, -dy1, -dz],
            [dx1, -dy1, -dz],
            [dx1, dy1, -dz],
            [-dx1, dy1, -dz],
            [-dx2, -dy2, dz],
            [dx2, -dy2, dz],
            [dx2, dy2, dz],
            [-dx2, dy2, dz],
        ],
        dtype=float,
    )
    faces = [
        (0, 3, 2, 1),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (1, 2, 6, 5),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
    ]
    return Mesh(p, faces)


def _segments(dphi_deg: float, per_turn: int) -> int:
    return max(4, math.ceil(per_turn * abs(dphi_deg) / 360.0))


def _cons_mesh(
    rmin1: float,
    rmax1: float,
    rmin2: float,
    rmax2: float,
    dz: float,
    sphi: float,
    dphi: float,
    per_turn: int,
) -> Mesh:
    full = dphi >= 360.0 - 1e-9
    n = _segments(dphi, per_turn)
    phi = np.radians(sphi) + np.radians(dphi) * np.arange(n + (0 if full else 1)) / n
    m = len(phi)
    c, s = np.cos(phi), np.sin(phi)
    hollow = rmin1 > 0 or rmin2 > 0
    pts = [
        np.c_[rmax1 * c, rmax1 * s, np.full(m, -dz)],  # 0: outer bottom
        np.c_[rmax2 * c, rmax2 * s, np.full(m, dz)],  # 1: outer top
    ]
    if hollow:
        pts += [
            np.c_[rmin1 * c, rmin1 * s, np.full(m, -dz)],  # 2: inner bottom
            np.c_[rmin2 * c, rmin2 * s, np.full(m, dz)],  # 3: inner top
        ]
    P = np.vstack(pts)
    ob, ot = 0, m
    ib, it = 2 * m, 3 * m
    faces: list[tuple[int, ...]] = []
    if not hollow:
        P = np.vstack([P, [[0.0, 0.0, -dz], [0.0, 0.0, dz]]])
        cb, ct = len(P) - 2, len(P) - 1
    steps = range(m if full else m - 1)
    for k in steps:
        k2 = (k + 1) % m
        faces.append((ob + k, ob + k2, ot + k2, ot + k))
        if hollow:
            faces.append((ib + k, it + k, it + k2, ib + k2))
            faces.append((ob + k, ib + k, ib + k2, ob + k2))
            faces.append((ot + k, ot + k2, it + k2, it + k))
        else:
            faces.append((cb, ob + k2, ob + k))
            faces.append((ct, ot + k, ot + k2))
    if not full:
        for k in (0, m - 1):
            if hollow:
                faces.append((ob + k, ot + k, it + k, ib + k))
            else:
                faces.append((ob + k, ot + k, ct, cb))
    return Mesh(P, faces)


def _sphere_mesh(p: dict[str, float], per_turn: int) -> Mesh:
    rmin, rmax = p.get("rmin", 0.0), p["rmax"]
    if rmin > 0 or p.get("dphi", 360.0) < 360.0 - 1e-9:
        raise UnsupportedSolidError("only full solid spheres are tessellated")
    if p.get("stheta", 0.0) > 1e-9 or p.get("dtheta", 180.0) < 180.0 - 1e-9:
        raise UnsupportedSolidError("only full solid spheres are tessellated")
    nphi = _segments(360.0, per_turn)
    nth = max(4, nphi // 2)
    th = np.pi * np.arange(1, nth) / nth
    ph = 2 * np.pi * np.arange(nphi) / nphi
    T, Ph = np.meshgrid(th, ph, indexing="ij")
    ring = np.c_[
        (rmax * np.sin(T) * np.cos(Ph)).ravel(),
        (rmax * np.sin(T) * np.sin(Ph)).ravel(),
        (rmax * np.cos(T)).ravel(),
    ]
    P = np.vstack([[[0, 0, rmax]], ring, [[0, 0, -rmax]]])
    top, bot = 0, len(P) - 1
    faces: list[tuple[int, ...]] = []

    def idx(i: int, j: int) -> int:
        return 1 + i * nphi + (j % nphi)

    for j in range(nphi):
        faces.append((top, idx(0, j), idx(0, j + 1)))
        faces.append((bot, idx(nth - 2, j + 1), idx(nth - 2, j)))
    for i in range(nth - 2):
        for j in range(nphi):
            faces.append((idx(i, j), idx(i + 1, j), idx(i + 1, j + 1), idx(i, j + 1)))
    return Mesh(P, faces)


def _convex_contains(solid: dict[str, Any], pts: np.ndarray) -> np.ndarray:
    """Inside test for the convex primitives (box, trd); local frame, mm."""
    t, p = solid["type"], solid["params"]
    if t == "G4Box":
        return np.all(np.abs(pts) <= [p["dx"], p["dy"], p["dz"]], axis=1)
    if t == "G4Trd":
        f = (pts[:, 2] + p["dz"]) / (2 * p["dz"])
        hx = p["dx1"] + f * (p["dx2"] - p["dx1"])
        hy = p["dy1"] + f * (p["dy2"] - p["dy1"])
        return (
            (np.abs(pts[:, 2]) <= p["dz"])
            & (np.abs(pts[:, 0]) <= hx)
            & (np.abs(pts[:, 1]) <= hy)
        )
    raise UnsupportedSolidError(f"no inside test for {t}")


def _subtraction_mesh(solid: dict[str, Any], per_turn: int) -> tuple[Mesh, str]:
    a, b = solid["constituents"]
    if b.get("type") == "G4DisplacedSolid":
        inner = b["constituent"]
        R = np.asarray(b.get("rotation", np.eye(3)), dtype=float)
        t = np.asarray(b.get("translation", [0, 0, 0]), dtype=float)
    else:
        inner, R, t = b, np.eye(3), np.zeros(3)
    if not np.allclose(R, np.eye(3), atol=1e-12):
        # the printed direct-transform convention was only checked for identity
        raise UnsupportedSolidError(f"{solid['name']}: rotated subtracted solid")
    mesh_a = tessellate(a, per_turn)
    mesh_b = tessellate(inner, per_turn)
    pts_b = mesh_b.points @ R.T + t
    inside = _convex_contains(a, pts_b)
    if inside.all():
        # B lies wholly inside the convex A: A - B is A's surface plus B's
        # surface with reversed orientation (a closed internal cavity).
        n = len(mesh_a.points)
        faces = list(mesh_a.faces) + [
            tuple(n + i for i in f[::-1]) for f in mesh_b.faces
        ]
        return Mesh(np.vstack([mesh_a.points, pts_b]), faces), "cavity"
    lo, hi = pts_b.min(axis=0), pts_b.max(axis=0)
    # disjoint if A's bounding box misses B's bounding box
    alo, ahi = mesh_a.points.min(axis=0), mesh_a.points.max(axis=0)
    if np.any(hi < alo) or np.any(lo > ahi):
        return mesh_a, "disjoint"
    if not inside.any():
        # corners outside a convex A can still cut an edge; be conservative
        grid = np.stack(
            np.meshgrid(*[np.linspace(lo[k], hi[k], 9) for k in range(3)]), -1
        ).reshape(-1, 3)
        if not _convex_contains(a, grid).any():
            return mesh_a, "disjoint"
    raise UnsupportedSolidError(
        f"{solid['name']}: subtracted solid partly intersects {a['name']}"
    )


def tessellate(solid: dict[str, Any], per_turn: int = 96) -> Mesh:
    """Mesh of a parsed solid in its local frame (mm). See module docstring."""
    t, p = solid.get("type"), solid.get("params", {})
    if t == "G4Box":
        return _box_mesh(p["dx"], p["dy"], p["dz"])
    if t == "G4Trd":
        return _trd_mesh(p["dx1"], p["dx2"], p["dy1"], p["dy2"], p["dz"])
    if t == "G4Tubs":
        return _cons_mesh(
            p["rmin"],
            p["rmax"],
            p["rmin"],
            p["rmax"],
            p["dz"],
            p.get("sphi", 0.0),
            p.get("dphi", 360.0),
            per_turn,
        )
    if t == "G4Cons":
        return _cons_mesh(
            p["rmin1"],
            p["rmax1"],
            p["rmin2"],
            p["rmax2"],
            p["dz"],
            p.get("sphi", 0.0),
            p.get("dphi", 360.0),
            per_turn,
        )
    if t == "G4Sphere":
        return _sphere_mesh(p, per_turn)
    if t == "G4SubtractionSolid":
        return _subtraction_mesh(solid, per_turn)[0]
    raise UnsupportedSolidError(f"{solid.get('name')}: solid type {t} not tessellated")


def subtraction_kind(solid: dict[str, Any]) -> str:
    """``"cavity"`` or ``"disjoint"`` for a supported subtraction solid."""
    return _subtraction_mesh(solid, 8)[1]


# --------------------------------------------------------------------------
# sections
# --------------------------------------------------------------------------


def section_spec(
    name: str,
    origin_mm: Any,
    u_axis: Any,
    v_axis: Any,
    u_range_mm: tuple[float, float],
    v_range_mm: tuple[float, float],
    pixel_mm: float,
) -> dict[str, Any]:
    """Describe a planar sampling grid for :func:`record_scene_hook`.

    Points are ``origin + u*U + v*V`` at pixel centres (half-pixel offset so
    that grid points avoid exact volume boundaries); ``U``/``V`` are unit
    vectors (normalised here).
    """
    U = np.asarray(u_axis, dtype=float)
    V = np.asarray(v_axis, dtype=float)
    U, V = U / np.linalg.norm(U), V / np.linalg.norm(V)
    nu = round((u_range_mm[1] - u_range_mm[0]) / pixel_mm)
    nv = round((v_range_mm[1] - v_range_mm[0]) / pixel_mm)
    return {
        "name": name,
        "origin": [float(x) for x in np.asarray(origin_mm, dtype=float)],
        "u": [float(x) for x in U],
        "v": [float(x) for x in V],
        "u_range": [float(u_range_mm[0]), float(u_range_mm[1])],
        "v_range": [float(v_range_mm[0]), float(v_range_mm[1])],
        "pixel": float(pixel_mm),
        "shape": [int(nv), int(nu)],
    }


def _section_points(spec: dict[str, Any]) -> np.ndarray:
    nv, nu = spec["shape"]
    px = spec["pixel"]
    u = spec["u_range"][0] + px * (np.arange(nu) + 0.5)
    v = spec["v_range"][0] + px * (np.arange(nv) + 0.5)
    origin, U, V = (np.asarray(spec[k]) for k in ("origin", "u", "v"))
    vv, uu = np.meshgrid(v, u, indexing="ij")
    return origin + uu[..., None] * U + vv[..., None] * V


def _image_guards(
    vm: Any,
    lv_index: dict[str, int],
    parent: list[int],
    lv_col: list[int],
    transforms: list[np.ndarray],
    solids: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Box chains (container + ancestors) of every image-volume touchable."""
    names = {v.name for v in vm.volumes.values() if type(v).__name__ == "ImageVolume"}
    lv_names = sorted(lv_index, key=lv_index.get)
    guards = []
    for i, k in enumerate(lv_col):
        name = lv_names[k]
        if name not in names:
            continue
        chain = []
        j = i
        while parent[j] >= 0:  # the world itself is not tested
            sol = solids[lv_names[lv_col[j]]]
            if sol.get("type") != "G4Box":
                raise UnsupportedSolidError(
                    f"image {name}: ancestor {sol.get('name')} is not a box"
                )
            p = sol["params"]
            chain.append(
                (np.linalg.inv(transforms[j]), np.array([p["dx"], p["dy"], p["dz"]]))
            )
            j = parent[j]
        guards.append({"name": name, "chain": chain})
    return guards


def _guard_mask(pts: np.ndarray, guard: dict[str, Any]) -> np.ndarray:
    flat = pts.reshape(-1, 3)
    m = np.ones(len(flat), dtype=bool)
    for Tinv, half in guard["chain"]:
        loc = flat @ Tinv[:3, :3].T + Tinv[:3, 3]
        m &= np.all(np.abs(loc) <= half, axis=1)
    return m.reshape(pts.shape[:-1])


def _sample_section(
    g4: Any, nav: Any, spec: dict[str, Any], guards: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    pts = _section_points(spec)
    nv, nu = spec["shape"]
    labels = np.empty((nv, nu), dtype=np.int32)
    keys: dict[tuple[Any, ...], int] = {}
    image_of = np.full((nv, nu), -1, dtype=np.int32)
    for gi, g in enumerate(guards or []):
        image_of[_guard_mask(pts, g) & (image_of < 0)] = gi
    # per physical volume: (name, is replicated/parameterised); the material
    # of a parameterised volume is re-read after every location (the
    # navigator updates it through ComputeMaterial)
    pv_info: dict[int, tuple[str, bool, Any]] = {}
    direction = g4.G4ThreeVector(0.0, 0.0, 1.0)
    point = g4.G4ThreeVector(0.0, 0.0, 0.0)
    locate = nav.LocateGlobalPointAndSetup
    # Geant4 internal length unit is mm: coordinates are passed unchanged
    for j in range(nv):
        row = pts[j].tolist()
        lab_row = labels[j]
        img_row = image_of[j]
        for i in range(nu):
            gi = img_row[i]
            if gi >= 0:
                key_i: tuple[Any, ...] = ((guards or [])[gi]["name"], "IMAGE", None)
                lab = keys.get(key_i)
                if lab is None:
                    lab = keys[key_i] = len(keys)
                lab_row[i] = lab
                continue
            x, y, z = row[i]
            point.set(x, y, z)
            pv = locate(point, direction, False, True)
            if pv is None:
                key: tuple[Any, ...] = ("", "", None)
            else:
                pid = pv.GetInstanceID()
                info = pv_info.get(pid)
                if info is None:
                    info = pv_info[pid] = (
                        str(pv.GetName()),
                        bool(pv.IsParameterised() or pv.IsReplicated()),
                        pv.GetLogicalVolume(),
                    )
                name, voxel, lv = info
                if voxel:
                    mat = lv.GetMaterial()
                    key = (name, str(mat.GetName()) if mat is not None else "", None)
                else:
                    tr = nav.GetLocalToGlobalTransform().NetTranslation()
                    key = (
                        name,
                        pid,
                        round(tr.x, 4),
                        round(tr.y, 4),
                        round(tr.z, 4),
                    )
            lab = keys.get(key)
            if lab is None:
                lab = keys[key] = len(keys)
            lab_row[i] = lab
    out_keys: list[list[Any]] = []
    for k in sorted(keys, key=keys.get):
        if len(k) == 3 and k[1] == "IMAGE":
            out_keys.append([k[0], "", "image"])
        elif len(k) == 3:
            out_keys.append([k[0], k[1], "voxel" if k[0] else ""])
        else:
            pv_name, pid = k[0], k[1]
            mat = pv_info[pid][2].GetMaterial()
            out_keys.append(
                [pv_name, str(mat.GetName()), f"{k[2]:.4f},{k[3]:.4f},{k[4]:.4f}"]
            )
    return {"spec": spec, "labels": labels, "keys": out_keys}


# --------------------------------------------------------------------------
# the hook
# --------------------------------------------------------------------------


def _capture_solid_dumps(simulation_engine: Any, solids: list[Any]) -> str:
    import opengate_core as g4

    buf: list[str] = []

    class _Capture(g4.G4UIsession):  # type: ignore[misc]
        def ReceiveG4cout(self, s: Any) -> int:
            buf.append(str(s))
            return 0

        def ReceiveG4cerr(self, s: Any) -> int:
            return 0

    cap = _Capture()
    ui = simulation_engine.g4_ui
    ui.SetCoutDestination(cap)
    try:
        for s in solids:
            s.DumpInfo()
        # a command whose output ends with G4endl flushes the G4cout buffer
        ui.ApplyCommand("/control/echo INVEON_SCENE_DUMP_END")
    finally:
        ui.SetCoutDestination(simulation_engine.g4_ui_session)
    text = "".join(buf)
    return text.split("INVEON_SCENE_DUMP_END")[0]


def record_scene_hook(simulation_engine: Any, arg: Any = None) -> None:
    """opengate ``user_hook_after_init`` storing the built scene (see module doc).

    ``arg`` (optional) is a mapping with ``sections``: a list of
    :func:`section_spec` dictionaries, and ``previous``: an ``(fn, arg)``
    hook to call first.
    """
    import opengate_core as g4
    from opengate import g4_units

    arg = dict(arg or {})
    previous = arg.get("previous")
    if previous is not None:
        fn, fn_arg = previous
        fn(simulation_engine) if fn_arg is None else fn(simulation_engine, fn_arg)

    vm = simulation_engine.simulation.volume_manager
    world_name = simulation_engine.simulation.world.name
    world_pv = vm.volumes[world_name].g4_physical_volume
    og_types = {v.name: type(v).__name__ for v in vm.volumes.values()}

    pv_index: dict[str, int] = {}
    lv_index: dict[str, int] = {}
    mat_index: dict[str, int] = {}
    materials: list[dict[str, Any]] = []
    lv_solids: dict[str, Any] = {}
    g_cm3 = g4_units.g / g4_units.cm3

    parent: list[int] = []
    depth: list[int] = []
    pv_col: list[int] = []
    lv_col: list[int] = []
    copy_col: list[int] = []
    mat_col: list[int] = []
    kind_col: list[int] = []
    trunc_col: list[bool] = []
    ndau_col: list[int] = []
    transforms: list[np.ndarray] = []

    def idx(table: dict[str, int], key: str) -> int:
        v = table.get(key)
        if v is None:
            v = table[key] = len(table)
        return v

    def visit(pv: Any, par: int, parent_t: np.ndarray, d: int) -> None:
        lv = pv.GetLogicalVolume()
        lname = str(lv.GetName())
        if lname not in lv_solids:
            lv_solids[lname] = lv.GetSolid()
        mat = lv.GetMaterial()
        mname = str(mat.GetName())
        if mname not in mat_index:
            mat_index[mname] = len(materials)
            materials.append(
                {"name": mname, "density_g_cm3": float(mat.GetDensity()) / g_cm3}
            )
        if par < 0:
            T = np.eye(4)
        else:
            R = pv.GetObjectRotationValue()
            t = pv.GetObjectTranslation()
            L = np.eye(4)
            L[:3, :3] = [
                [R.xx(), R.xy(), R.xz()],
                [R.yx(), R.yy(), R.yz()],
                [R.zx(), R.zy(), R.zz()],
            ]
            L[:3, 3] = [t.x / g4_units.mm, t.y / g4_units.mm, t.z / g4_units.mm]
            T = parent_t @ L
        me = len(parent)
        parent.append(par)
        depth.append(d)
        pv_col.append(idx(pv_index, str(pv.GetName())))
        lv_col.append(idx(lv_index, lname))
        copy_col.append(int(pv.GetCopyNo()))
        mat_col.append(mat_index[mname])
        kind_col.append(
            _KIND["parameterised"]
            if pv.IsParameterised()
            else _KIND["replica"]
            if pv.IsReplicated()
            else _KIND["placement"]
        )
        transforms.append(T)
        n = lv.GetNoDaughters()
        ndau_col.append(n)
        daughters = [lv.GetDaughter(i) for i in range(n)]
        expand = all(not (c.IsReplicated() or c.IsParameterised()) for c in daughters)
        trunc_col.append(not expand)
        if expand:
            for c in daughters:
                visit(c, me, T, d + 1)

    visit(world_pv, -1, np.eye(4), 0)

    names = sorted(lv_solids)
    dump = _capture_solid_dumps(simulation_engine, [lv_solids[k] for k in names])
    parsed = parse_solid_dump(dump)
    solids = {}
    for lname in names:
        sname = str(lv_solids[lname].GetName())
        solids[lname] = parsed.get(sname, {"name": sname, "type": None})
        solids[lname]["entity_type"] = str(lv_solids[lname].GetEntityType())

    sections = []
    specs = arg.get("sections") or []
    detached: list[str] = []
    if specs:
        # A stand-alone G4Navigator crashes (segfault in G4geometry, opengate
        # 10.1.2 / Geant4 11.4) when it descends into the nested voxel
        # parameterisation of an opengate image volume. Points that the
        # navigator would hand to an image container - inside the container
        # box AND inside every ancestor solid, which is the condition for
        # the navigator to descend there - are therefore not passed to it;
        # they are labelled with the container and the caller fills in the
        # voxel material from the image (see module doc).
        guards = _image_guards(vm, lv_index, parent, lv_col, transforms, solids)
        detached = [g["name"] for g in guards]
        nav = g4.G4Navigator()
        nav.SetWorldVolume(world_pv)
        for spec in specs:
            sections.append(_sample_section(g4, nav, spec, guards))

    state = {
        "world": world_name,
        "opengate_types": og_types,
        "pv_names": sorted(pv_index, key=pv_index.get),
        "lv_names": sorted(lv_index, key=lv_index.get),
        "materials": materials,
        "nodes": {
            "parent": np.asarray(parent, dtype=np.int32),
            "depth": np.asarray(depth, dtype=np.int16),
            "pv": np.asarray(pv_col, dtype=np.int32),
            "lv": np.asarray(lv_col, dtype=np.int32),
            "copy": np.asarray(copy_col, dtype=np.int32),
            "material": np.asarray(mat_col, dtype=np.int32),
            "kind": np.asarray(kind_col, dtype=np.int8),
            "truncated": np.asarray(trunc_col, dtype=bool),
            "n_daughters": np.asarray(ndau_col, dtype=np.int32),
            "transform": np.asarray(transforms, dtype=float),
        },
        "solids": solids,
        "solid_dump": dump,
        "sections": sections,
        "sections_image_volumes": detached,
    }
    release_unstarted_image_solids(simulation_engine)
    hook_log_set(simulation_engine, SCENE_KEY, state)


# --------------------------------------------------------------------------
# convenience view of the recorded state
# --------------------------------------------------------------------------


@dataclass
class Scene:
    """Thin accessor around the dictionary stored by :func:`record_scene_hook`."""

    state: dict[str, Any]

    @property
    def nodes(self) -> dict[str, np.ndarray]:
        return self.state["nodes"]

    def __len__(self) -> int:
        return len(self.nodes["parent"])

    def lv_name(self, i: int) -> str:
        return self.state["lv_names"][int(self.nodes["lv"][i])]

    def pv_name(self, i: int) -> str:
        return self.state["pv_names"][int(self.nodes["pv"][i])]

    def material(self, i: int) -> str:
        return self.state["materials"][int(self.nodes["material"][i])]["name"]

    def solid(self, i: int) -> dict[str, Any]:
        return self.state["solids"][self.lv_name(i)]

    def transform(self, i: int) -> np.ndarray:
        return self.nodes["transform"][i]

    def indices_of(self, lv_name: str) -> np.ndarray:
        k = self.state["lv_names"].index(lv_name)
        return np.flatnonzero(self.nodes["lv"] == k)

    def count_by_lv(self) -> dict[str, int]:
        counts = np.bincount(self.nodes["lv"], minlength=len(self.state["lv_names"]))
        return {n: int(c) for n, c in zip(self.state["lv_names"], counts, strict=True)}

    def opengate_type(self, lv_name: str) -> str | None:
        return self.state["opengate_types"].get(lv_name)


def scene_from_state(state: dict[str, Any]) -> Scene:
    """Wrap the hook-log entry (``hook_log_get(sim, SCENE_KEY)``)."""
    return Scene(state)
