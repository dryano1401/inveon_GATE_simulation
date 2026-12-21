"""inveon.core.g4scene: solid-dump parser and tessellation (no Geant4, no vtk)."""

from __future__ import annotations

import math
from collections import Counter

import numpy as np
import pytest

from inveon.core.g4scene import (
    Mesh,
    Scene,
    UnsupportedSolidError,
    parse_solid_dump,
    section_spec,
    subtraction_kind,
    tessellate,
)

# Verbatim G4VSolid::DumpInfo output of Geant4 11.4 (opengate 10.1.2), from
# the SPECT 5MWB10 geometry and the PET ring.
DUMP = """\
-----------------------------------------------------------
    *** Dump for solid - SPECThead ***
    ===================================================
Solid type: G4Box
Parameters:
   half length X: 100 mm
   half length Y: 101.5 mm
   half length Z: 118.5 mm
-----------------------------------------------------------
-----------------------------------------------------------
    *** Dump for Boolean solid - Housing ***
    ===================================================
 Solid type: G4SubtractionSolid
 Parameters of constituent solids:
===========================================================
-----------------------------------------------------------
    *** Dump for solid - Housing_trd ***
    ===================================================
 Solid type: G4Trd
 Parameters:
    half length X, surface -dZ: 57 mm
    half length X, surface +dZ: 118.5 mm
    half length Y, surface -dZ: 37.5 mm
    half length Y, surface +dZ: 101.5 mm
    half length Z             : 33 mm
-----------------------------------------------------------
-----------------------------------------------------------
    *** Dump for Displaced solid - placedB ***
    ===================================================
 Solid type: G4DisplacedSolid
 Parameters of constituent solid:
===========================================================
-----------------------------------------------------------
    *** Dump for solid - Housing_box ***
    ===================================================
Solid type: G4Box
Parameters:
   half length X: 0.05 mm
   half length Y: 0.05 mm
   half length Z: 0.05 mm
-----------------------------------------------------------
===========================================================
 Transformations:
    Direct transformation - translation :
           (10,10,10)
                          - rotation    :

   [ (           1             0             0)
     (           0             1             0)
     (           0             0             1) ]

===========================================================
===========================================================
-----------------------------------------------------------
    *** Dump for solid - collimatorhole0a ***
    ===================================================
 Solid type: G4Cons
 Parameters:
   inside  -fDz radius: 0 mm
   outside -fDz radius: 4.0297 mm
   inside  +fDz radius: 0 mm
   outside +fDz radius: 0.5 mm
   half length in Z   : 2.3 mm
   starting angle of segment: 0 degrees
   delta angle of segment   : 360 degrees
-----------------------------------------------------------
-----------------------------------------------------------
    *** Dump for solid - cylindricalPET ***
    ===================================================
 Solid type: G4Tubs
 Parameters:
    inner radius : 80.5 mm
    outer radius : 90.5 mm
    half length Z: 63.6 mm
    starting phi : 0 degrees
    delta phi    : 360 degrees
-----------------------------------------------------------
"""


def _volume(m: Mesh) -> float:
    """Signed volume by the divergence theorem (fan triangulation)."""
    v = 0.0
    for f in m.faces:
        a = m.points[f[0]]
        for i in range(1, len(f) - 1):
            v += np.dot(a, np.cross(m.points[f[i]], m.points[f[i + 1]])) / 6.0
    return v


def _closed(m: Mesh) -> bool:
    edges: Counter[tuple[int, int]] = Counter()
    for f in m.faces:
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            edges[(a, b)] += 1
    # every directed edge used once and matched by its reverse
    return all(c == 1 and edges.get((b, a)) == 1 for (a, b), c in edges.items())


def test_parse_dump() -> None:
    d = parse_solid_dump(DUMP)
    assert d["SPECThead"] == {
        "name": "SPECThead",
        "type": "G4Box",
        "params": {"dx": 100.0, "dy": 101.5, "dz": 118.5},
    }
    assert d["cylindricalPET"]["params"] == {
        "rmin": 80.5,
        "rmax": 90.5,
        "dz": 63.6,
        "sphi": 0.0,
        "dphi": 360.0,
    }
    assert d["collimatorhole0a"]["params"]["rmax1"] == pytest.approx(4.0297)
    h = d["Housing"]
    assert h["type"] == "G4SubtractionSolid"
    a, b = h["constituents"]
    assert a["params"]["dx2"] == 118.5
    assert b["type"] == "G4DisplacedSolid"
    assert b["translation"] == [10.0, 10.0, 10.0]
    assert b["rotation"] == [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    assert b["constituent"]["params"]["dx"] == 0.05


def test_tessellation_volumes() -> None:
    d = parse_solid_dump(DUMP)
    box = tessellate(d["SPECThead"])
    assert _closed(box)
    assert _volume(box) == pytest.approx(200 * 203 * 237)
    tube = tessellate(d["cylindricalPET"], per_turn=720)
    assert _closed(tube)
    exact = math.pi * (90.5**2 - 80.5**2) * 127.2
    assert _volume(tube) == pytest.approx(exact, rel=2e-4)
    cone = tessellate(d["collimatorhole0a"], per_turn=720)
    assert _closed(cone)
    r1, r2, h = 4.0297, 0.5, 4.6
    assert _volume(cone) == pytest.approx(
        math.pi * h * (r1 * r1 + r1 * r2 + r2 * r2) / 3, rel=2e-4
    )


def test_subtraction_cavity_and_disjoint() -> None:
    d = parse_solid_dump(DUMP)
    housing = d["Housing"]
    assert subtraction_kind(housing) == "cavity"
    m = tessellate(housing)
    assert _closed(m)
    trd = tessellate(housing["constituents"][0])
    assert _volume(m) == pytest.approx(_volume(trd) - 0.1**3)
    far = {
        **housing,
        "constituents": [
            housing["constituents"][0],
            {**housing["constituents"][1], "translation": [500.0, 0.0, 0.0]},
        ],
    }
    assert subtraction_kind(far) == "disjoint"
    cut = {
        **housing,
        "constituents": [
            housing["constituents"][0],
            {**housing["constituents"][1], "translation": [0.0, 0.0, 33.0]},
        ],
    }
    with pytest.raises(UnsupportedSolidError):
        tessellate(cut)


def test_sphere_and_unsupported() -> None:
    s = {"name": "s", "type": "G4Sphere", "params": {"rmin": 0.0, "rmax": 3.91}}
    m = tessellate(s, per_turn=360)
    assert _closed(m)
    assert _volume(m) == pytest.approx(4 / 3 * math.pi * 3.91**3, rel=1e-3)
    with pytest.raises(UnsupportedSolidError):
        tessellate({"name": "p", "type": "G4Polycone", "params": {}})


def test_mesh_transform_and_section_spec() -> None:
    box = tessellate({"name": "b", "type": "G4Box", "params": dict(dx=1, dy=2, dz=3)})
    T = np.eye(4)
    T[:3, 3] = [10, 0, 0]
    assert box.transformed(T).points[:, 0].mean() == pytest.approx(10)
    assert box.vtk_faces()[0] == 4
    spec = section_spec("p", (0, 0, 1), (2, 0, 0), (0, 1, 0), (-5, 5), (0, 2), 0.5)
    assert spec["shape"] == [4, 20]
    assert spec["u"] == [1.0, 0.0, 0.0]


def test_scene_accessors() -> None:
    state = {
        "world": "world",
        "opengate_types": {"world": "BoxVolume", "a": "BoxVolume"},
        "lv_names": ["world", "a"],
        "pv_names": ["world", "a_rep_0"],
        "materials": [{"name": "Air", "density_g_cm3": 0.0012}],
        "nodes": {
            "parent": np.array([-1, 0, 0]),
            "lv": np.array([0, 1, 1]),
            "pv": np.array([0, 1, 1]),
            "material": np.array([0, 0, 0]),
            "transform": np.stack([np.eye(4)] * 3),
        },
        "solids": {"a": {"type": "G4Box", "params": {}}},
    }
    sc = Scene(state)
    assert len(sc) == 3
    assert sc.count_by_lv() == {"world": 1, "a": 2}
    assert list(sc.indices_of("a")) == [1, 2]
    assert sc.material(1) == "Air"
    assert sc.opengate_type("a") == "BoxVolume"
