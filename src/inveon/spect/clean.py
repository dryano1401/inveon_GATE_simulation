"""``geometry.mode: clean`` for the SPECT heads (decision D-022).

Implemented for the two collimators of the paper protocols:

* ``1MGP10`` (single pinhole): the as-written geometry has **no** overlaps
  (T-OVERLAP), so the clean geometry is the as-written geometry, unchanged
  (nothing to resolve; both precedences give the same build).
* ``5MWB10`` (five pinholes): the as-written plate has the overlaps F-SP1,
  F-SP2 (tilted aperture carriers ``collimatorhole{1-4}r1`` and their W
  boxes ``collimatorhole{1-4}`` protrude from the plate; the back cones
  ``collimatorhole{0-4}b`` protrude from their boxes into the plate, the
  carriers, ``Housing`` and ``HousingHole``; ``collimatorhole0`` overlaps
  the carriers 1 and 3). Two precedence tables:

  - ``effective`` (default, :data:`PRECEDENCE_5MWB10`): each overlap region
    gets the material source photons see as written (geantinos, report B6):
    carriers and boxes are clipped to the plate, the cones to their boxes,
    the parts of the back cones in the plate and in the carriers become Air
    pieces of those volumes, the parts of the W boxes behind the plate stay
    W as ``HousingHole`` daughters, and ``collimatorhole0`` loses the
    carrier regions (vacuum).
  - ``intended``: the physically intended plate, ``collimator`` (W) minus
    the union of the 15 aperture solids (cones and keels of the five
    pinholes at their as-written positions), without carriers and boxes
    (owner-approved rule, D-022).

All other SPECT volumes (head, housing, crystal, pixels, shielding,
phantoms) are built from the macros as written, so the pixel placements and
IDs are unchanged. Any other collimator raises ``ConfigError``.
"""

from __future__ import annotations

from typing import Any

from inveon.core import geometry as cg
from inveon.core.clean_geometry import PrecedenceRule
from inveon.core.solid_model import (
    Box,
    Cone,
    Intersection,
    Node,
    Solid,
    Sphere,
    Subtraction,
    Trd,
    Tube,
    VolumeTree,
)
from inveon.core.transforms import Transform

from .constants import COLLIMATOR_MACROS
from .geometry import HEAD, GeometryOverrides, copies_of, path_to_world
from .legacy import MacroModel, VolumeSpec

__all__ = [
    "CLEAN_COLLIMATORS",
    "PRECEDENCE_5MWB10",
    "check_clean_config",
    "clean_collimator_nodes",
    "collimator_volume_names",
    "macro_tree",
    "solid_of",
]

CLEAN_COLLIMATORS: tuple[str, ...] = ("1MGP10", "5MWB10")
PLATE = "collimator"

PRECEDENCE_5MWB10: tuple[PrecedenceRule, ...] = (
    PrecedenceRule(
        "S-1",
        "collimatorhole{1-4}r1 (vacuum carriers) / world and SPECThead (outside the plate)",
        "in front of the plate",
        "world air (100 %)",
        "carrier clipped to the plate: worldDefaultAir",
        "worldDefaultAir",
        True,
    ),
    PrecedenceRule(
        "S-2",
        "collimatorhole{1-4} (W boxes) / world (front) and HousingHole (behind the plate)",
        "outside the plate",
        "front: world air (100 %); behind: W (box 99-100 %)",
        "front: worldDefaultAir (clipped); behind: W piece in HousingHole",
        "front: air; behind: HousingHole air (no W outside the plate)",
        True,
    ),
    PrecedenceRule(
        "S-3",
        "collimatorhole{0-4}a (front cones) / their carrier and the world",
        "below the box / plate",
        "carrier vacuum (100 %), world air (100 %)",
        "cone clipped to its box",
        "Air (aperture)",
        True,
    ),
    PrecedenceRule(
        "S-4",
        "collimatorhole{1-4}b (back cones) / their carrier (inside the plate)",
        "around the box",
        "cone Air (~98 %)",
        "Air piece in the carrier",
        "Air",
        True,
    ),
    PrecedenceRule(
        "S-5",
        "collimatorhole{1-4}b / collimator plate (outside the carrier)",
        "plate",
        "cone Air (65-68 %), W otherwise",
        "Air piece in the plate",
        "Air",
        True,
    ),
    PrecedenceRule(
        "S-6",
        "collimatorhole0b / collimator plate (outside the hole0 box)",
        "plate",
        "W (82 %)",
        "W (cone clipped to its box)",
        "Air (aperture)",
        True,
    ),
    PrecedenceRule(
        "S-7",
        "collimatorhole{0-4}b / Housing (lead) and HousingHole",
        "behind the plate",
        "Housing: lead (82-100 %); HousingHole: Air",
        "lead / Air (cone clipped)",
        "lead / Air",
        True,
    ),
    PrecedenceRule(
        "S-8",
        "collimatorhole0 (W box) / collimatorhole1r1, collimatorhole3r1 (carriers)",
        "plate",
        "carrier vacuum (97-100 %)",
        "vacuum (hole0 box minus the carriers)",
        "W (plate)",
        True,
    ),
)


# ---------------------------------------------------------------- config


def _collimator_from_macros(macros: Any) -> str | None:
    names = [str(m).split(":")[0] for m in macros or ()]
    found = [k for k, v in COLLIMATOR_MACROS.items() if any(n == v for n in names)]
    return found[0] if len(found) == 1 else None


def check_clean_config(spect: Any, precedence: str) -> None:
    """Raise ``ValueError`` unless clean mode is implemented for ``spect``."""
    col = _collimator_from_macros(getattr(spect, "macros", ()))
    if col not in CLEAN_COLLIMATORS:
        raise ValueError(
            "geometry.mode 'clean' is implemented for the SPECT collimators "
            f"{list(CLEAN_COLLIMATORS)} only (collimator macros {sorted(COLLIMATOR_MACROS.values())}); "
            f"this configuration has {col or 'none or several'} (decision D-022)"
        )


# ---------------------------------------------------------------- solids


def solid_of(vol: VolumeSpec) -> Solid:
    """:mod:`inveon.core.solid_model` solid of a macro volume (as written)."""
    s = vol.shape
    if s == "box":
        return Box((vol.p("XLength"), vol.p("YLength"), vol.p("ZLength")))
    if s == "trpd":
        box = (vol.p("XBoxLength"), vol.p("YBoxLength"), vol.p("ZBoxLength"))
        pos = tuple(
            vol.p(k, d)
            for k, d in zip(
                ("XBoxPos", "YBoxPos", "ZBoxPos"),
                cg.GATE_TRPD_DEFAULT_BOX_POSITION_MM,
                strict=True,
            )
        )
        trd = Trd(
            vol.p("X1Length"),
            vol.p("Y1Length"),
            vol.p("X2Length"),
            vol.p("Y2Length"),
            vol.p("ZLength"),
        )
        return Subtraction(trd, Box(box), Transform(translation=pos))
    if s == "cylinder":
        return Tube(
            vol.p("Rmin", 0.0),
            vol.p("Rmax"),
            vol.p("Height"),
            vol.p("PhiStart", 0.0),
            vol.p("DeltaPhi", 360.0),
        )
    if s == "cone":
        if vol.p("PhiStart", 0.0) != 0.0 or vol.p("DeltaPhi", 360.0) < 360.0:
            raise ValueError(f"{vol.name}: partial cones are not modelled")
        return Cone(
            vol.p("Rmin1", 0.0),
            vol.p("Rmax1"),
            vol.p("Rmin2", 0.0),
            vol.p("Rmax2"),
            vol.p("Height"),
        )
    if s == "sphere":
        return Sphere(vol.p("Rmin", 0.0), vol.p("Rmax"))
    raise ValueError(f"{vol.name}: unsupported shape {s}")


def _material(vol: VolumeSpec) -> str:
    return "Vacuum" if vol.material is None else str(vol.material.value)


def macro_tree(
    model: MacroModel,
    overrides: GeometryOverrides | None = None,
    world_material: str = "worldDefaultAir",
    replace: dict[str, list[Node]] | None = None,
) -> VolumeTree:
    """The as-written volume tree of ``model`` (static, run 0).

    ``replace`` maps a macro volume to the nodes inserted instead of it and
    of its macro daughters (the clean collimator: ``{PLATE: nodes}``).
    """
    nodes = [Node("world", None, None, world_material)]
    skip: set[str] = set()
    for name, vol in model.volumes.items():
        if replace and name in replace:
            nodes += replace[name]
            skip |= set(collimator_volume_names(model, name))
            continue
        if name in skip:
            continue
        nodes.append(
            Node(
                name,
                vol.mother,
                solid_of(vol),
                _material(vol),
                tuple(copies_of(vol, overrides)),
            )
        )
    return VolumeTree(nodes)


def collimator_volume_names(model: MacroModel, root: str = PLATE) -> list[str]:
    """``root`` and all its macro descendants, in insertion order."""
    out = []
    for name in model.volumes:
        if name == root or root in path_to_world(model, name)[:-1]:
            out.append(name)
    return out


# ---------------------------------------------------------------- 5MWB10


def _frame(
    model: MacroModel, name: str, overrides: GeometryOverrides | None
) -> Transform:
    """Transform of ``name`` (copy 0 of every level) in the ``SPECThead`` frame."""
    path = path_to_world(model, name)
    t = Transform()
    for v in path[path.index(HEAD) + 1 :]:
        (c,) = copies_of(model.volumes[v], overrides)
        t = t @ c
    return t


def clean_collimator_nodes(
    model: MacroModel,
    precedence: str = "effective",
    overrides: GeometryOverrides | None = None,
) -> list[Node]:
    """Nodes replacing the 5MWB10 ``collimator`` subtree (module docstring)."""
    vols = model.volumes
    F = {
        n: _frame(model, n, overrides)
        for n in [*collimator_volume_names(model), "HousingHole"]
    }
    S = {n: solid_of(vols[n]) for n in F}

    def rel(a: str, b: str) -> Transform:
        """Transform of frame ``b`` expressed in frame ``a``."""
        return F[a].inverse() @ F[b]

    def local(a: str) -> Transform:
        """Placement of ``a`` in the plate frame."""
        return rel(PLATE, a)

    plate = S[PLATE]
    wmat, air, vac = _material(vols[PLATE]), "Air", "Vacuum"
    holes = [str(i) for i in range(5)]
    if precedence == "intended":
        solid: Solid = plate
        for i in holes:
            for part in (
                f"collimatorhole{i}a",
                f"collimatorkeel{i}k",
                f"collimatorhole{i}b",
            ):
                solid = Subtraction(solid, S[part], local(part))
        (c,) = copies_of(vols[PLATE], overrides)
        return [Node(PLATE, vols[PLATE].mother, solid, wmat, (c,))]
    if precedence != "effective":
        raise ValueError(f"unknown clean precedence {precedence!r}")

    nodes: list[Node] = []
    (c_plate,) = copies_of(vols[PLATE], overrides)
    nodes.append(Node(PLATE, vols[PLATE].mother, plate, wmat, (c_plate,)))
    # carriers clipped to the plate (S-1), in carrier frame
    carrier = {
        i: Intersection(
            S[f"collimatorhole{i}r1"], plate, rel(f"collimatorhole{i}r1", PLATE)
        )
        for i in holes[1:]
    }
    # hole0: W box minus the carriers 1 and 3 (S-8)
    h0 = "collimatorhole0"
    box0: Solid = S[h0]
    for i in ("1", "3"):
        box0 = Subtraction(box0, carrier[i], rel(h0, f"collimatorhole{i}r1"))
    nodes.append(Node(h0, PLATE, box0, wmat, (local(h0),)))
    nodes += _cone_nodes(vols, S, F, "0", h0, box0, overrides)
    for i in holes[1:]:
        r, h = f"collimatorhole{i}r1", f"collimatorhole{i}"
        (cr,) = copies_of(vols[r], overrides)
        (ch,) = copies_of(vols[h], overrides)
        nodes.append(Node(r, PLATE, carrier[i], vac, (cr,)))
        box = Intersection(S[h], carrier[i], ch.inverse())
        nodes.append(Node(h, r, box, wmat, (ch,)))
        nodes += _cone_nodes(vols, S, F, i, h, box, overrides)
        b = f"collimatorhole{i}b"
        tb = rel(r, b)
        # back cone in the carrier outside the box (S-4)
        in_carrier = Subtraction(
            Intersection(S[b], carrier[i], tb.inverse()), S[h], rel(b, h)
        )
        nodes.append(Node(f"{b}_in_carrier", r, in_carrier, air, (tb,)))
        # back cone in the plate outside the carrier and hole0 (S-5)
        in_plate: Solid = Subtraction(
            Intersection(S[b], plate, rel(b, PLATE)), S[r], rel(b, r)
        )
        in_plate = Subtraction(in_plate, S[h0], rel(b, h0))
        for j in holes[1:]:
            if j != i:
                in_plate = Subtraction(
                    in_plate, S[f"collimatorhole{j}r1"], rel(b, f"collimatorhole{j}r1")
                )
        nodes.append(Node(f"{b}_in_plate", PLATE, in_plate, air, (local(b),)))
        # W box behind the plate, inside HousingHole (S-2)
        w_back: Solid = Subtraction(
            Intersection(S[h], S["HousingHole"], rel(h, "HousingHole")),
            plate,
            rel(h, PLATE),
        )
        for j in holes:
            w_back = Subtraction(
                w_back, S[f"collimatorhole{j}b"], rel(h, f"collimatorhole{j}b")
            )
        nodes.append(
            Node(
                f"{h}_behind_plate",
                "HousingHole",
                w_back,
                wmat,
                (rel("HousingHole", h),),
            )
        )
    return nodes


def _cone_nodes(
    vols: dict[str, VolumeSpec],
    S: dict[str, Solid],
    F: dict[str, Transform],
    i: str,
    box_name: str,
    box_solid: Solid,
    overrides: GeometryOverrides | None,
) -> list[Node]:
    """Front cone, keel and back cone of aperture ``i`` clipped to ``box_solid``."""
    out = []
    for part in (f"collimatorhole{i}a", f"collimatorkeel{i}k", f"collimatorhole{i}b"):
        (c,) = copies_of(vols[part], overrides)
        solid = (
            S[part] if "keel" in part else Intersection(S[part], box_solid, c.inverse())
        )
        out.append(Node(part, box_name, solid, _material(vols[part]), (c,)))
    return out


def clean_tree(
    model: MacroModel,
    precedence: str = "effective",
    overrides: GeometryOverrides | None = None,
    world_material: str = "worldDefaultAir",
) -> VolumeTree:
    """The clean volume tree of a 1MGP10 or 5MWB10 model."""
    from .collimators import collimator_of

    col = collimator_of(model)
    if col == "1MGP10":
        return macro_tree(model, overrides, world_material)
    if col != "5MWB10":
        raise ValueError(f"clean geometry not implemented for collimator {col}")
    return macro_tree(
        model,
        overrides,
        world_material,
        replace={PLATE: clean_collimator_nodes(model, precedence, overrides)},
    )
