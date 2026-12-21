"""``geometry.mode: clean`` for the PET ``v1_1`` scanner (decision D-022).

The as-written ``inveonPET.mac`` geometry (PET-1, D-005) has overlaps
F-PET1..F-PET4 (``inveon.pet.geometry``). This module builds an overlap-free
version that is identical to the as-written geometry **outside** the overlap
regions and resolves every overlap region to one material by the precedence
table :data:`PRECEDENCE` (owner confirmed 2026-12-21, D-022). The crystal
placements (``head`` x16 > ``block`` x4 > ``crystal`` x400 > ``LSO``) keep
their names, transforms and copy numbers, so crystal IDs, centres and counts
are identical to ``as_written`` (:mod:`inveon.pet.ids` applies unchanged).

Construction (lengths mm; "head frame" = local frame of one ``head`` copy,
x radial, origin at r = 85.5 mm):

* ``cylindricalPET`` (Air) is enlarged to ``Tube(80.5, 97.0, 128)`` so that
  everything of the detector at r >= 80.5 mm fits (the as-written heads,
  blocks and crystals protrude from the 80.5-90.5 x 127.2 tube, F-PET1).
* ``head`` (Air, 16 ring copies, same transforms) is the 22.5 deg sector of
  that tube owned by the head (the 16 sectors tile the tube exactly), so
  neighbouring heads no longer overlap and nothing protrudes.
* ``block`` (Air, 4 copies, same transforms) is shrunk to the crystal extent
  ``10 x 32 x 32`` (x in [-5, 5]); it contains the 400 ``crystal``/``LSO``
  placements and the light-guide plastic that lies between and around the
  crystals at x in [-5, 0] (``lightguide_in_*``, plain boxes: the light-guide
  boxes clipped to the block minus the crystals, P-4/P-5).
* The light-guide plastic in front of the crystals (x in [-10, -5]) and the
  ``lightguide2`` overhang (y in [-16.4, -16]) are ``head`` daughters
  (``lightguide_front_*``), clipped to the head sector (r >= 80.5 mm,
  P-5/P-6) and to |z| <= 58.6 mm (beyond: P-3).
* ``carter``/``carter2`` (tungsten end rings) lose the part inside the
  enlarged ``cylindricalPET`` (``carter - Tube(80.5, 97, 128)``); inside it,
  each head holds a tungsten end piece ``W_end_pos``/``W_end_neg`` (head
  sector at 58.6 <= |z| <= 64 minus the block span), with an Air daughter
  ``W_end_*_air`` where the as-written point was in ``cylindricalPET`` but
  in no head/block/light guide (P-3).
* ``BACK`` (lead), which lies wholly outside its mother and is never entered
  (F-PET2), is not built (P-7).
* ``BED`` and the ``cube`` holder are unchanged.

What this means per overlap is the table :data:`PRECEDENCE`; volumes and
masses are in ``validation/reports/B6_clean_vs_as_written_geometry.md``.
Only the ``v1_1`` variant with phantom ``none`` or ``cube`` is implemented;
anything else raises ``ConfigError`` (:func:`check_clean_config`).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from inveon.core.clean_geometry import PrecedenceRule, build_tree
from inveon.core.solid_model import (
    Box,
    Intersection,
    Node,
    Subtraction,
    Tube,
    VolumeTree,
)
from inveon.core.transforms import Transform

from . import constants as pc
from .geometry import (
    BED_ROW,
    DETECTOR_TREE,
    VolumeRow,
    block_transforms,
    crystal_transforms,
    head_transforms,
)

__all__ = [
    "CLEAN_PHANTOMS",
    "ENVELOPE_RMAX_MM",
    "PRECEDENCE",
    "as_written_tree",
    "build_clean_pet_detector",
    "check_clean_config",
    "clean_tree",
]

#: Phantom types for which clean mode is implemented (no phantom overlaps).
CLEAN_PHANTOMS: tuple[str, ...] = ("none", "cube")

#: Enlarged detector envelope: outer radius covering the head corners
#: (x = 95.5, |y| = 16.4 -> r = 96.9 mm) and half length = block span.
ENVELOPE_RMIN_MM = pc.CYL_RMIN_MM  # 80.5
ENVELOPE_RMAX_MM = 97.0
ENVELOPE_HALF_Z_MM = 0.5 * pc.BLOCK_REPEAT_N[2] * pc.BLOCK_PITCH_MM[2]  # 64.0
SECTOR_HALF_DEG = 180.0 / pc.HEAD_RING_N  # 11.25
#: inner edge of the tungsten end rings (carter at -63.6 +- 5 mm)
CARTER_INNER_Z_MM = abs(pc.CARTER_Z_MM) - 0.5 * pc.CARTER_HEIGHT_MM  # 58.6
CYL_HALF_Z_MM = 0.5 * pc.CYL_HEIGHT_MM  # 63.6
HEAD_X_MM = pc.HEAD_TRANSLATION_MM[0]  # 85.5
BLOCK_HALF = (5.0, 0.5 * pc.BLOCK_SIZE_MM[1], 0.5 * pc.BLOCK_SIZE_MM[2])  # 5, 16, 16
LG_OVERHANG_Y_MM = (-16.4, -16.0)  # lightguide2 beyond the block side

PRECEDENCE: tuple[PrecedenceRule, ...] = (
    PrecedenceRule(
        "P-1",
        "LSO with carter/carter2, lightguide1-4, world, cylindricalPET (protrusions)",
        "outer crystal rows and columns, end rings of crystals at |z| > 58.6 mm, "
        "crystal corners at r > 90.5 mm",
        "mixed, history dependent: LSO 70 % / W 30 % (LSO & carter), LSO 25-100 % "
        "(LSO & light guides), LSO 100 % (LSO & world)",
        "LSO (crystal placements unchanged)",
        "LSO",
        True,
    ),
    PrecedenceRule(
        "P-2",
        "head/head (neighbours), head/cylindricalPET, block/head, block/world",
        "inner head corners, |z| 63.6-64, r 90.5-97",
        "Air or worldDefaultAir",
        "Air (sector of the enlarged cylindricalPET owned by each head)",
    ),
    PrecedenceRule(
        "P-3",
        "carter/carter2 with head, block, light guides, cylindricalPET",
        "58.6 <= |z| <= 64, 80.5 <= r <= 97 (outside the crystals)",
        "W (block & carter 97 %, light guides & carter 100 %); Air where only "
        "cylindricalPET & carter (cylindricalPET 94 %)",
        "W, except Air where the as-written point was in cylindricalPET and in no "
        "head/block/light guide; inter-crystal gaps and the light-guide plastic "
        "between crystals stay Air/Plastic (deviation, sub-0.1 mm slivers)",
    ),
    PrecedenceRule(
        "P-4",
        "lightguide/lightguide (1-3, 1-4, 2-3, 2-4) and light guides of adjacent blocks",
        "block edges",
        "Plastic",
        "Plastic (lightguide3/4 own the corners; each light guide clipped to its block)",
    ),
    PrecedenceRule(
        "P-5",
        "light guides in front of the crystals outside cylindricalPET (r < 80.5)",
        "x in [-10, -5] of each block",
        "worldDefaultAir (world 100 %)",
        "worldDefaultAir (removed)",
    ),
    PrecedenceRule(
        "P-6",
        "lightguide2 overhang (y in [-16.4, -16]) with cylindricalPET / neighbour head",
        "block side",
        "Plastic (lightguide2 96 %)",
        "Plastic inside the owning head sector, the neighbour's material beyond it",
    ),
    PrecedenceRule(
        "P-7",
        "BACK (lead, wholly outside its mother crystal) with block/world/carter",
        "x in [5, 15] of each crystal",
        "never entered (block/world/carter 100 %)",
        "not built (the points keep the material they have without BACK)",
        "lead backing behind the crystals (not implemented)",
        False,
    ),
    PrecedenceRule(
        "P-8",
        "enlarged envelope (no overlap)",
        "r 90.5-97 and |z| 63.6-64 outside the old envelope",
        "worldDefaultAir",
        "Air (same density 1.29 mg/cm3; only change outside overlap regions)",
    ),
)


# ---------------------------------------------------------------- config check


def check_clean_config(pet: Any, precedence: str) -> None:
    """Raise ``ValueError`` unless clean mode is implemented for ``pet``."""
    variant = getattr(pet, "geometry_variant", "v1_1")
    if variant != "v1_1":
        raise ValueError(
            f"geometry.mode 'clean' is implemented for pet.geometry_variant v1_1 only, "
            f"not {variant!r} (decision D-022)"
        )
    ph = getattr(getattr(pet, "phantom", None), "type", "none")
    if ph not in CLEAN_PHANTOMS:
        raise ValueError(
            f"geometry.mode 'clean' is not implemented for pet.phantom.type {ph!r} "
            f"(implemented: {list(CLEAN_PHANTOMS)}; decision D-022)"
        )
    if precedence != "effective":
        raise ValueError(
            "geometry.clean_precedence 'intended' is not implemented for PET (the "
            "intended lead backing, rule P-7, is documented only; decision D-022)"
        )


# ---------------------------------------------------------------- solids


def _sector(rmin: float, rmax: float, height: float) -> Tube:
    return Tube(rmin, rmax, height, -SECTOR_HALF_DEG, 2.0 * SECTOR_HALF_DEG)


#: head frame -> sector tube frame offset (tube axis at x = -85.5)
_AXIS = Transform(translation=(-HEAD_X_MM, 0.0, 0.0))


def _in_sector(
    box: Box,
    centre: tuple[float, float, float],
    rmin: float = ENVELOPE_RMIN_MM,
    rmax: float = ENVELOPE_RMAX_MM,
) -> Intersection:
    """``box`` (centred at ``centre`` of the head frame) intersected with the head sector.

    The solid's origin is the box centre; the sector tube is long enough for
    every z copy.
    """
    c = np.asarray(centre, dtype=float)
    return Intersection(
        box,
        _sector(rmin, rmax, 400.0),
        Transform(translation=(-HEAD_X_MM - c[0], -c[1], 0.0)),
    )


def _head_solid() -> Intersection:
    return Intersection(
        Box((24.0, 38.0, 2.0 * ENVELOPE_HALF_Z_MM)),
        _sector(ENVELOPE_RMIN_MM, ENVELOPE_RMAX_MM, 2.0 * ENVELOPE_HALF_Z_MM),
        _AXIS,
    )


def _lightguide_footprints() -> list[
    tuple[str, tuple[float, float], tuple[float, float]]
]:
    """(owner, (y0, y1), (z0, z1)) of the light guides clipped to the block, in
    priority order (lightguide3/4 own the corners, P-4)."""
    out = []
    for name, t, size, _mat in pc.LIGHTGUIDES:
        y = (t[1] - 0.5 * size[1], t[1] + 0.5 * size[1])
        z = (t[2] - 0.5 * size[2], t[2] + 0.5 * size[2])
        y = (max(y[0], -BLOCK_HALF[1]), min(y[1], BLOCK_HALF[1]))
        z = (max(z[0], -BLOCK_HALF[2]), min(z[1], BLOCK_HALF[2]))
        out.append((name, y, z))
    prio = {"lightguide3": 0, "lightguide4": 1, "lightguide1": 2, "lightguide2": 3}
    return sorted(out, key=lambda r: prio[r[0]])


def _crystal_footprints() -> list[tuple[tuple[float, float], tuple[float, float]]]:
    hy, hz = 0.5 * pc.CRYSTAL_SIZE_MM[1], 0.5 * pc.CRYSTAL_SIZE_MM[2]
    out = []
    for t in crystal_transforms():
        y, z = t.translation[1], t.translation[2]
        out.append(((y - hy, y + hy), (z - hz, z + hz)))
    return out


def _rectangles(
    with_crystals: bool,
) -> list[tuple[str, tuple[float, float], tuple[float, float]]]:
    """Decompose the light-guide footprints (minus crystals) into rectangles.

    Grid of all edges; a cell is plastic if its centre is in a light guide
    (owner = first in priority order) and in no crystal. Cells are merged
    along z, then identical z-runs along y. Returns (owner, y-range, z-range).
    """
    lgs = _lightguide_footprints()
    crys = _crystal_footprints() if with_crystals else []
    ys = {-BLOCK_HALF[1], BLOCK_HALF[1]}
    zs = {-BLOCK_HALF[2], BLOCK_HALF[2]}
    for _n, y, z in lgs:
        ys.update(y)
        zs.update(z)
    for y, z in crys:
        ys.update(y)
        zs.update(z)
    yv = np.array(sorted(round(v, 9) for v in ys))
    zv = np.array(sorted(round(v, 9) for v in zs))
    yc, zc = 0.5 * (yv[1:] + yv[:-1]), 0.5 * (zv[1:] + zv[:-1])
    owner = np.full((len(yc), len(zc)), -1, dtype=int)
    for k, (_n, y, z) in reversed(list(enumerate(lgs))):
        m = np.outer((yc > y[0]) & (yc < y[1]), (zc > z[0]) & (zc < z[1]))
        owner[m] = k
    if crys:
        cy = np.array([c[0] for c in crys])
        cz = np.array([c[1] for c in crys])
        iny = (yc[:, None] > cy[None, :, 0]) & (
            yc[:, None] < cy[None, :, 1]
        )  # (ny, nc)
        inz = (zc[:, None] > cz[None, :, 0]) & (
            zc[:, None] < cz[None, :, 1]
        )  # (nz, nc)
        in_crys = (iny.astype(np.int32) @ inz.T.astype(np.int32)) > 0
        owner[in_crys] = -1
    # runs along z for each y strip
    runs: list[tuple[int, int, int, int]] = []  # (owner, iy, z0, z1)
    for iy in range(len(yc)):
        iz = 0
        while iz < len(zc):
            o = owner[iy, iz]
            if o < 0:
                iz += 1
                continue
            j = iz
            while j + 1 < len(zc) and owner[iy, j + 1] == o:
                j += 1
            runs.append((o, iy, iz, j))
            iz = j + 1
    # merge identical runs over consecutive y strips
    rects: list[list[int]] = []  # owner, y0, y1, z0, z1 (indices)
    open_: dict[tuple[int, int, int], list[int]] = {}
    for o, iy, z0, z1 in runs:
        key = (o, z0, z1)
        r = open_.get(key)
        if r is not None and r[2] == iy - 1:
            r[2] = iy
        else:
            r = [o, iy, iy, z0, z1]
            rects.append(r)
            open_[key] = r
    return [
        (lgs[o][0], (float(yv[a]), float(yv[b + 1])), (float(zv[c]), float(zv[d + 1])))
        for o, a, b, c, d in rects
    ]


def _grouped_boxes(
    rects: list[tuple[str, tuple[float, float], tuple[float, float]]],
    x: tuple[float, float],
) -> dict[tuple[float, float, float], list[tuple[float, float, float]]]:
    """{box size: [centres]} for rectangles extruded over ``x``."""
    groups: dict[tuple[float, float, float], list[tuple[float, float, float]]] = {}
    for _o, y, z in rects:
        size = (round(x[1] - x[0], 9), round(y[1] - y[0], 9), round(z[1] - z[0], 9))
        c = (0.5 * (x[0] + x[1]), 0.5 * (y[0] + y[1]), 0.5 * (z[0] + z[1]))
        groups.setdefault(size, []).append(c)
    return groups


def _t(c: tuple[float, float, float]) -> Transform:
    return Transform(translation=c)


# ---------------------------------------------------------------- trees


def _row_solid(row: VolumeRow) -> Box | Tube:
    return Tube(*row.dims) if row.solid == "tube" else Box(tuple(row.dims))


def _phantom_nodes(phantom: Any) -> list[Node]:
    typ = getattr(phantom, "type", "none") if phantom is not None else "none"
    if typ == "none":
        return []
    if typ == "cube":
        return [
            Node(
                "cube",
                "world",
                Box(tuple(float(v) for v in phantom.size_mm)),
                str(phantom.material),
                (_t(tuple(phantom.translation_mm)),),
            )
        ]
    raise ValueError(
        f"phantom {typ!r} is not modelled (clean phantoms: {CLEAN_PHANTOMS})"
    )


def _world_tail(phantom: Any) -> list[Node]:
    bed = Node(
        "BED",
        "world",
        _row_solid(BED_ROW),
        BED_ROW.material,
        (_t(BED_ROW.translation_mm),),
    )
    ph = _phantom_nodes(phantom)
    if (
        phantom is not None
        and getattr(phantom, "insertion", "before_bed") == "after_bed"
    ):
        return [bed, *ph]
    return [*ph, bed]


def as_written_tree(
    phantom: Any = None, world_material: str = "worldDefaultAir"
) -> VolumeTree:
    """The as-written ``v1_1`` volume tree (PET-1) for :mod:`inveon.core.solid_model`."""
    copies = {
        "head": tuple(head_transforms()),
        "block": tuple(block_transforms()),
        "crystal": tuple(crystal_transforms()),
    }
    nodes = [Node("world", None, None, world_material)]
    for row in DETECTOR_TREE:
        nodes.append(
            Node(
                row.name,
                row.mother,
                _row_solid(row),
                row.material,
                copies.get(row.name, (_t(row.translation_mm),)),
            )
        )
    nodes += _world_tail(phantom)
    return VolumeTree(nodes)


def clean_detector_nodes() -> list[Node]:
    """Nodes of the clean detector (module docstring), world excluded."""
    air, w, plastic = pc.CYL_MATERIAL, pc.CARTER_MATERIAL, pc.LIGHTGUIDES[0][3]
    H = 2.0 * ENVELOPE_HALF_Z_MM
    envelope = Tube(ENVELOPE_RMIN_MM, ENVELOPE_RMAX_MM, H)
    nodes: list[Node] = [
        Node("cylindricalPET", "world", envelope, air),
    ]
    for row, name in ((DETECTOR_TREE[1], "carter"), (DETECTOR_TREE[2], "carter2")):
        zc = row.translation_mm[2]
        nodes.append(
            Node(
                name,
                "world",
                Subtraction(_row_solid(row), envelope, _t((0.0, 0.0, -zc))),
                row.material,
                (_t(row.translation_mm),),
            )
        )
    nodes.append(
        Node(
            "head",
            "cylindricalPET",
            _head_solid(),
            pc.HEAD_MATERIAL,
            tuple(head_transforms()),
        )
    )

    # tungsten end pieces (P-3) with their Air part, before the blocks
    zlo, zhi = CARTER_INNER_Z_MM, ENVELOPE_HALF_Z_MM
    slab_h, slab_c = zhi - zlo, 0.5 * (zlo + zhi)
    span = Box((2.0 * BLOCK_HALF[0], 2.0 * BLOCK_HALF[1], 2.0 * slab_h))
    w_slab = Subtraction(_in_sector(Box((24.0, 38.0, slab_h)), (0.0, 0.0, 0.0)), span)
    a_lo, a_hi = zlo, CYL_HALF_Z_MM
    air_h = a_hi - a_lo
    ov_y = LG_OVERHANG_Y_MM
    overhang = Box((10.0, ov_y[1] - ov_y[0], 2.0 * air_h))
    for sign, tag in ((1.0, "pos"), (-1.0, "neg")):
        name = f"W_end_{tag}"
        nodes.append(Node(name, "head", w_slab, w, (_t((0.0, 0.0, sign * slab_c)),)))
        # Air where the as-written point is in cylindricalPET only (P-3):
        # sector at r 80.5-90.5, 58.6 <= |z| <= 63.6, outside |y| <= 16 and the overhang
        zc_air = sign * 0.5 * (a_lo + a_hi) - sign * slab_c  # in slab frame
        air_solid = Subtraction(
            Subtraction(
                _in_sector(
                    Box((24.0, 38.0, air_h)), (0.0, 0.0, 0.0), rmax=pc.CYL_RMAX_MM
                ),
                Box((24.0, 2.0 * BLOCK_HALF[1], 2.0 * air_h)),
            ),
            overhang,
            _t((-5.0, 0.5 * (ov_y[0] + ov_y[1]), 0.0)),
        )
        nodes.append(
            Node(f"{name}_air", name, air_solid, air, (_t((0.0, 0.0, zc_air)),))
        )

    # light-guide plastic in front of the crystals and the lightguide2 overhang
    zb = [float(t.translation[2]) for t in block_transforms()]
    front = _rectangles(with_crystals=False)
    pieces: list[
        tuple[str, tuple[float, float], tuple[float, float], tuple[float, float]]
    ] = []
    for z0 in zb:
        for owner, y, z in front:
            pieces.append((owner, (-10.0, -5.0), y, (z0 + z[0], z0 + z[1])))
        pieces.append(
            (
                "lightguide2",
                (-10.0, 0.0),
                ov_y,
                (z0 - BLOCK_HALF[2], z0 + BLOCK_HALF[2]),
            )
        )
    groups: dict[tuple, list[tuple[float, float, float]]] = {}
    for _owner, x, y, z in pieces:
        z = (max(z[0], -zlo), min(z[1], zlo))  # beyond |z| = 58.6: tungsten (P-3)
        if z[1] - z[0] <= 1e-9:
            continue
        size = (round(x[1] - x[0], 9), round(y[1] - y[0], 9), round(z[1] - z[0], 9))
        c = (0.5 * (x[0] + x[1]), 0.5 * (y[0] + y[1]), 0.5 * (z[0] + z[1]))
        groups.setdefault((size, c[0], c[1]), []).append(c)
    for k, ((size, _cx, _cy), cs) in enumerate(sorted(groups.items())):
        solid = _in_sector(Box(size), cs[0])
        nodes.append(
            Node(
                f"lightguide_front_{k}",
                "head",
                solid,
                plastic,
                tuple(_t(c) for c in cs),
            )
        )

    nodes.append(
        Node(
            "block",
            "head",
            Box((2.0 * BLOCK_HALF[0], 2.0 * BLOCK_HALF[1], 2.0 * BLOCK_HALF[2])),
            pc.BLOCK_MATERIAL,
            tuple(block_transforms()),
        )
    )
    inner = _grouped_boxes(_rectangles(with_crystals=True), (-5.0, 0.0))
    for k, (size, cs) in enumerate(sorted(inner.items())):
        nodes.append(
            Node(
                f"lightguide_in_{k}",
                "block",
                Box(size),
                plastic,
                tuple(_t(c) for c in cs),
            )
        )
    nodes.append(
        Node(
            "crystal",
            "block",
            Box(pc.CRYSTAL_SIZE_MM),
            pc.CRYSTAL_MATERIAL,
            tuple(crystal_transforms()),
        )
    )
    nodes.append(
        Node(
            "LSO",
            "crystal",
            Box(pc.LSO_SIZE_MM),
            pc.LSO_MATERIAL,
            (_t(pc.LSO_TRANSLATION_MM),),
        )
    )
    return nodes


def clean_tree(
    phantom: Any = None, world_material: str = "worldDefaultAir"
) -> VolumeTree:
    """The clean ``v1_1`` volume tree (detector, phantom, BED)."""
    return VolumeTree(
        [
            Node("world", None, None, world_material),
            *clean_detector_nodes(),
            *_world_tail(phantom),
        ]
    )


def build_clean_pet_detector(sim: Any) -> dict[str, Any]:
    """Add the clean detector volumes (no phantom, no ``BED``) to ``sim``."""
    tree = VolumeTree(
        [Node("world", None, None, "worldDefaultAir"), *clean_detector_nodes()]
    )
    return build_tree(sim, tree)
