#!/usr/bin/env python3
"""Render the Inveon scanner geometries exactly as the port builds them in Geant4.

Usage (repository root, with the ``render`` extra installed:
``pip install -e ".[render]"``; headless machines need an OSMesa or EGL
OpenGL library for VTK, e.g. ``apt-get install libosmesa6``)::

    python tools/render_geometry.py                       # every configuration
    python tools/render_geometry.py --configs pet_v1_1 ct # a subset
    python tools/render_geometry.py --out docs/images/geometry --cache /tmp/g4scene
    python tools/render_geometry.py --reuse-cache         # re-render, no Geant4
    python tools/render_geometry.py --list                # available keys

Nothing is drawn from constants. For each configuration the tool

1. builds the simulation of the shipped configuration file with the
   modality class (:func:`inveon.core.simulation.simulation_class_for`),
2. initialises Geant4 once (``init_only``, in a subprocess, no event) with the
   after-init hook :func:`inveon.core.g4scene.record_scene_hook`, which walks
   the constructed ``G4PVPlacement`` tree (global transforms, materials of the
   ``G4LogicalVolume`` objects), reads the parameters of every ``G4VSolid``
   from Geant4's own ``DumpInfo`` text and samples the cross-section planes
   with a ``G4Navigator`` (``LocateGlobalPointAndSetup``) - so the sections
   show the volume and material Geant4 assigns to each point, including how
   it resolves the documented as-written overlaps and image voxels,
3. draws the 3D views from meshes of those solids
   (:func:`inveon.core.g4scene.tessellate`) placed with the Geant4 global
   transforms, and the sections from the navigator samples.

Planes and cut-away regions are placed from the recorded geometry (e.g. the
centre of a crystal row), never from hard-coded detector dimensions; only the
camera directions and colours are choices of this script. The recorded
scene of each configuration is cached as a pickle (``--cache``) so the
images can be re-rendered without Geant4 (``--reuse-cache``).

Deterministic: no random numbers are used; the same geometry gives the same
images (up to the OpenGL rasteriser).
"""

from __future__ import annotations

import argparse
import io
import json
import os
import pickle
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

REPO = Path(__file__).resolve().parent.parent
if str(REPO / "src") not in sys.path:  # allow running without installation
    sys.path.insert(0, str(REPO / "src"))

from inveon.core.g4scene import (  # noqa: E402
    AIR_LIKE_MATERIALS,
    SCENE_KEY,
    Mesh,
    Scene,
    UnsupportedSolidError,
    record_scene_hook,
    section_spec,
    subtraction_kind,
    tessellate,
)

DEFAULT_OUT = REPO / "docs" / "images" / "geometry"

# ----------------------------------------------------------------- palette
#: One colour per material, used in every figure (restrained, colour-blind
#: friendly where possible). Air-like materials are white in sections and
#: faint wireframes in 3D.
MATERIAL_COLOURS: dict[str, str] = {
    "LSO": "#2c7fb8",
    "NaI": "#e3a21a",
    "Lead": "#8d99a6",
    "Tungsten": "#3d434b",
    "Plastic": "#e9cfa5",
    "Glass": "#9ed4c8",
    "Polyethylene": "#9bc46b",
    "Water": "#a6cee3",
    "Silicon": "#b8524a",
    "Air": "#eef3f8",
    "worldDefaultAir": "#ffffff",
    "G4_AIR": "#ffffff",
    "Vacuum": "#e4dcf1",
}
FALLBACK_COLOURS = ["#c994c7", "#fdae6b", "#bcbddc", "#d9d9d9", "#fc9272"]
ENVELOPE_COLOUR = "#9a9a9a"
BOUNDARY_COLOUR = (0.12, 0.12, 0.14)
AIR_BOUNDARY_COLOUR = (0.62, 0.62, 0.66)
FONT = "DejaVu Sans"


def material_colour(name: str) -> str:
    if name in MATERIAL_COLOURS:
        return MATERIAL_COLOURS[name]
    k = sum(map(ord, name)) % len(FALLBACK_COLOURS)
    return FALLBACK_COLOURS[k]


def material_label(name: str) -> str:
    return {
        "worldDefaultAir": "worldDefaultAir",
        "Vacuum": "Vacuum (SH-4 default)",
    }.get(name, name)


# ----------------------------------------------------------------- configs


@dataclass
class Plane:
    """A navigator section, placed from the recorded scene."""

    name: str
    title: str
    origin: tuple[float, float, float]
    u: tuple[float, float, float]
    v: tuple[float, float, float]
    u_range: tuple[float, float]
    v_range: tuple[float, float]
    pixel: float
    u_label: str
    v_label: str

    def spec(self) -> dict[str, Any]:
        return section_spec(
            self.name,
            self.origin,
            self.u,
            self.v,
            self.u_range,
            self.v_range,
            self.pixel,
        )


@dataclass
class Target:
    """One configuration to render."""

    key: str
    config: str
    title: str
    planes: Callable[[Scene], list[Plane]]
    views: Callable[[Scene, dict[str, Any], Path], list[tuple[str, str]]]
    notes: list[str] = field(default_factory=list)


def _centres(scene: Scene, lv: str) -> np.ndarray:
    return scene.nodes["transform"][scene.indices_of(lv)][:, :3, 3]


def _half(scene: Scene, lv: str) -> dict[str, float]:
    return scene.state["solids"][lv]["params"]


def _pixel_gap_note(scene: Scene) -> str:
    """Say so when the y = 0 / z = 0 planes miss every SPECT crystal pixel."""
    pix = _centres(scene, "pixel")
    h = _half(scene, "pixel")
    hit_y = bool((np.abs(pix[:, 1]) <= h["dy"]).any())
    hit_z = bool((np.abs(pix[:, 2]) <= h["dz"]).any())
    if hit_y and hit_z:
        return ""
    u = np.unique(np.round(pix[:, 2], 6))
    pitch = float(np.median(np.diff(u)))
    gap = pitch - 2.0 * float(h["dz"])
    return (
        f" The z = 0 and y = 0 planes fall in the {gap:.2g} mm Plastic gap between "
        f"pixel rows (pitch {pitch:.3g} mm), so only module Plastic shows there; "
        "the crystal-face panel resolves the pixels."
    )


def _nearest(values: np.ndarray, target: float) -> float:
    u = np.unique(np.round(values, 6))
    return float(u[np.argmin(np.abs(u - target))])


# PET -------------------------------------------------------------------
def pet_planes(scene: Scene) -> list[Plane]:
    lso = _centres(scene, "LSO")
    # a crystal row in the second block (z > 0): the row centre nearest to a
    # quarter of the axial extent
    zmax = float(lso[:, 2].max())
    z_row = _nearest(lso[:, 2], 0.25 * zmax)
    # the head whose centre is on +x (angle 0): its crystal column centres
    heads = _centres(scene, "head")
    h0 = heads[np.argmax(heads[:, 0])]
    on_head = lso[np.abs(lso[:, 0] - h0[0]) < 1e-6]
    y_col = _nearest(on_head[:, 1], 0.0)
    r_out = max(
        float(np.abs(_centres(scene, n)).max()) + 12.0
        for n in ("head", "BACK")
        if n in scene.state["lv_names"]
    )
    if "carter" in scene.state["lv_names"]:
        r_out = max(r_out, _half(scene, "carter")["rmax"] + 5.0)
    zlim = max(float(np.abs(lso[:, 2]).max()) + 12.0, 0.0)
    if "carter" in scene.state["lv_names"]:
        zc = float(np.abs(_centres(scene, "carter")[:, 2]).max())
        zlim = max(zlim, zc + _half(scene, "carter")["dz"] + 6.0)
    r_out = float(np.ceil(r_out / 5.0) * 5.0)
    zlim = float(np.ceil(zlim / 5.0) * 5.0)
    blk = _centres(scene, "block")
    blk0 = blk[(np.abs(blk[:, 0] - h0[0]) < 1e-6)]
    bz = _nearest(blk0[:, 2], 0.25 * zmax)
    bh = _half(scene, "block")
    return [
        Plane(
            "transaxial",
            f"transaxial, z = {z_row:.3f} mm (crystal row centre)",
            (0.0, 0.0, z_row),
            (1, 0, 0),
            (0, 1, 0),
            (-r_out, r_out),
            (-r_out, r_out),
            0.1,
            "x (mm)",
            "y (mm)",
        ),
        Plane(
            "axial",
            f"axial, y = {y_col:.3f} mm (crystal column centre)",
            (0.0, y_col, 0.0),
            (0, 0, 1),
            (1, 0, 0),
            (-zlim, zlim),
            (-r_out, r_out),
            0.1,
            "z (mm)",
            "x (mm)",
        ),
        Plane(
            "block_transaxial",
            f"one block, transaxial z = {z_row:.3f} mm",
            (0.0, 0.0, z_row),
            (1, 0, 0),
            (0, 1, 0),
            (h0[0] - bh["dx"] - 12.0, h0[0] + bh["dx"] + 14.0),
            (-bh["dy"] - 3.0, bh["dy"] + 3.0),
            0.02,
            "x (mm)",
            "y (mm)",
        ),
        Plane(
            "block_face",
            f"crystal face of one block, x = {h0[0]:.3f} mm",
            (h0[0], 0.0, 0.0),
            (0, 1, 0),
            (0, 0, 1),
            (-bh["dy"] - 1.5, bh["dy"] + 1.5),
            (bz - bh["dz"] - 1.5, bz + bh["dz"] + 1.5),
            0.02,
            "y (mm)",
            "z (mm)",
        ),
        *_behind_crystals(scene, h0, bh, bz),
    ]


def _behind_crystals(
    scene: Scene, h0: np.ndarray, bh: dict[str, float], bz: float
) -> list[Plane]:
    """Plane between the crystal back faces and the head's outer face, if any."""
    lso = _centres(scene, "LSO")
    on = lso[np.abs(lso[:, 1]) < bh["dy"]]
    outer_lso = float(on[:, 0].max()) + _half(scene, "LSO")["dx"]
    outer_head = float(h0[0]) + _half(scene, "head")["dx"]
    if outer_head - outer_lso < 0.5:
        return []
    x = 0.5 * (outer_lso + outer_head)
    return [
        Plane(
            "crystal_back",
            f"behind the crystals, x = {x:.3f} mm",
            (x, 0.0, 0.0),
            (0, 1, 0),
            (0, 0, 1),
            (-bh["dy"] - 1.5, bh["dy"] + 1.5),
            (bz - bh["dz"] - 1.5, bz + bh["dz"] + 1.5),
            0.02,
            "y (mm)",
            "z (mm)",
        )
    ]


# SPECT -----------------------------------------------------------------
def _pinholes(scene: Scene) -> np.ndarray:
    keels = [n for n in scene.state["lv_names"] if n.startswith("collimatorkeel")]
    if not keels:
        return np.zeros((0, 3))
    return np.vstack([_centres(scene, n) for n in keels])


def spect_planes(scene: Scene) -> list[Plane]:
    heads = _centres(scene, "SPECThead")
    hh = _half(scene, "SPECThead")
    xmax = float(np.abs(heads[:, 0]).max() + hh["dx"]) + 5.0
    xmin = -xmax if len(heads) > 1 else -60.0
    ylim = hh["dy"] + 5.0
    zlim = hh["dz"] + 5.0
    planes = [
        Plane(
            "transaxial",
            "transaxial, z = 0 mm",
            (0.0, 0.0, 0.0),
            (1, 0, 0),
            (0, 1, 0),
            (xmin, xmax),
            (-ylim, ylim),
            0.1 if len(heads) > 1 else 0.15,
            "x (mm)",
            "y (mm)",
        ),
        Plane(
            "axial",
            "axial, y = 0 mm",
            (0.0, 0.0, 0.0),
            (1, 0, 0),
            (0, 0, 1),
            (xmin, xmax),
            (-zlim, zlim),
            0.1 if len(heads) > 1 else 0.15,
            "x (mm)",
            "z (mm)",
        ),
    ]
    # face-on through the crystal pixels of the +x head, framed on the
    # module nearest the (-y, -z) corner, so that individual pixels are
    # resolved (the z = 0 / y = 0 planes fall in an inter-pixel gap)
    if "pixel" in scene.state["lv_names"] and "module" in scene.state["lv_names"]:
        pix = _centres(scene, "pixel")
        mods = _centres(scene, "module")
        mh = _half(scene, "module")
        xp = float(pix[:, 0].max())
        mods = mods[mods[:, 0] > 0] if (mods[:, 0] > 0).any() else mods
        m0 = mods[np.argmin(mods[:, 1] + mods[:, 2])]
        pad = 3.0
        planes.append(
            Plane(
                "crystal_face",
                f"crystal face (+x head), x = {xp:.3f} mm - one module",
                (xp, 0.0, 0.0),
                (0, 1, 0),
                (0, 0, 1),
                (float(m0[1] - mh["dy"] - pad), float(m0[1] + mh["dy"] + pad)),
                (float(m0[2] - mh["dz"] - pad), float(m0[2] + mh["dz"] + pad)),
                0.02,
                "y (mm)",
                "z (mm)",
            )
        )
    ph = _pinholes(scene)
    if len(ph):
        right = ph[ph[:, 0] > 0]
        x0 = float(right[:, 0].mean())
        # face-on plane through the keels; in-plane extent from the
        # tungsten plate (collimator) of the +x head
        col = _centres(scene, "collimator")
        cr = col[np.argmax(col[:, 0])]
        cp = scene.state["solids"]["collimator"]["constituents"][0]["params"]
        r = max(cp["dx1"], cp["dx2"], cp["dy1"], cp["dy2"])
        ext = float(min(r, 40.0))
        planes.append(
            Plane(
                "pinhole_face",
                f"face-on through the pinhole keel(s), x = {x0:.3f} mm",
                (x0, 0.0, 0.0),
                (0, 1, 0),
                (0, 0, 1),
                (cr[1] - ext, cr[1] + ext),
                (cr[2] - ext, cr[2] + ext),
                0.025,
                "y (mm)",
                "z (mm)",
            )
        )
        c0 = right[np.argmin(np.abs(right[:, 1]) + np.abs(right[:, 2]))]
        planes.append(
            Plane(
                "pinhole_cut",
                f"through the central pinhole axis, z = {c0[2]:.3f} mm",
                (0.0, 0.0, float(c0[2])),
                (1, 0, 0),
                (0, 1, 0),
                (float(c0[0]) - 14.0, float(c0[0]) + 24.0),
                (float(c0[1]) - 22.0, float(c0[1]) + 22.0),
                0.02,
                "x (mm)",
                "y (mm)",
            )
        )
        planes.append(
            Plane(
                "pinhole_detail",
                f"aperture detail, z = {c0[2]:.3f} mm",
                (0.0, 0.0, float(c0[2])),
                (1, 0, 0),
                (0, 1, 0),
                (float(c0[0]) - 3.0, float(c0[0]) + 3.0),
                (float(c0[1]) - 3.0, float(c0[1]) + 3.0),
                0.004,
                "x (mm)",
                "y (mm)",
            )
        )
    return planes


# CT --------------------------------------------------------------------
def ct_planes(scene: Scene) -> list[Plane]:
    det = _centres(scene, "CTscanner")[0]
    dh = _half(scene, "CTscanner")
    src = scene.state.get("extra", {}).get("source", {})
    zs = float(src.get("position_mm", [0, 0, -150])[2])
    zmin = zs - 10.0
    zmax = float(det[2] + dh["dz"]) + 10.0
    xl = float(max(dh["dx"], dh["dy"])) + 10.0
    ph = _half(scene, "Phantom_rotate")
    pl = float(np.sqrt(3) * max(ph["dx"], ph["dy"], ph["dz"])) + 4.0
    return [
        Plane(
            "axial",
            "axial, y = 0 mm (source - phantom - detector)",
            (0.0, 0.0, 0.0),
            (0, 0, 1),
            (1, 0, 0),
            (zmin, zmax),
            (-xl, xl),
            0.1,
            "z (mm)",
            "x (mm)",
        ),
        Plane(
            "phantom_transaxial",
            "phantom, z = 0 mm",
            (0.0, 0.0, 0.0),
            (1, 0, 0),
            (0, 1, 0),
            (-pl, pl),
            (-pl, pl),
            0.05,
            "x (mm)",
            "y (mm)",
        ),
        Plane(
            "phantom_sagittal",
            "phantom, x = 0 mm",
            (0.0, 0.0, 0.0),
            (0, 0, 1),
            (0, 1, 0),
            (-pl, pl),
            (-pl, pl),
            0.05,
            "z (mm)",
            "y (mm)",
        ),
        Plane(
            "detector",
            f"detector, z = {det[2]:.3f} mm",
            (0.0, 0.0, float(det[2])),
            (1, 0, 0),
            (0, 1, 0),
            (-xl, xl),
            (-dh["dy"] - 10.0, dh["dy"] + 10.0),
            0.1,
            "x (mm)",
            "y (mm)",
        ),
    ]


# ----------------------------------------------------------------- extraction


def _python_side_info(sim_obj: Any) -> dict[str, Any]:
    """Information that exists only on the opengate (Python) side."""
    sim = sim_obj.sim
    extra: dict[str, Any] = {"images": {}, "source": {}}
    for v in sim.volume_manager.volumes.values():
        if type(v).__name__ == "ImageVolume":
            extra["images"][v.name] = {
                "image": str(v.image),
                "voxel_materials": [list(x) for x in v.voxel_materials],
            }
    try:
        sources = sim.source_manager.sources
    except AttributeError:  # pragma: no cover - other opengate layouts
        sources = {}
    for name, s in sources.items():
        if sim_obj.config.modality != "ct":
            continue
        from opengate import g4_units

        theta = [float(t) / g4_units.deg for t in s.direction.theta]
        phi = [float(p) / g4_units.deg for p in s.direction.phi]
        extra["source"] = {
            "name": name,
            "position_mm": [float(c) / g4_units.mm for c in s.position.translation],
            "size_mm": [float(c) / g4_units.mm for c in s.position.size],
            "direction_type": str(s.direction.type),
            "theta_deg": theta,
            "phi_deg": phi,
        }
    return extra


def extract(target: Target, cache: Path, *, reuse: bool) -> dict[str, Any]:
    path = cache / f"{target.key}.pkl"
    if reuse and path.is_file():
        with path.open("rb") as f:
            return pickle.load(f)
    from inveon.core.compat import hook_log_get
    from inveon.core.configuration import load_config
    from inveon.core.simulation import simulation_class_for

    cfg = load_config(REPO / target.config)
    sim_cls = simulation_class_for(cfg.modality)
    out = cache / f"{target.key}_run"
    s = sim_cls(cfg, output_dir=out, seed=1, verbose_level="WARNING")
    t0 = time.time()
    s.build()
    extra = _python_side_info(s)
    s.sim.init_only = True
    s.sim.user_hook_after_init = record_scene_hook
    s.sim.user_hook_after_init_arg = {"sections": []}
    s.sim.run(start_new_process=True)
    state = hook_log_get(s.sim, SCENE_KEY)
    state["extra"] = extra
    planes = target.planes(Scene(state))
    s.sim.user_hook_after_init_arg = {"sections": [p.spec() for p in planes]}
    s.sim.run(start_new_process=True)
    state2 = hook_log_get(s.sim, SCENE_KEY)
    state["sections"] = state2["sections"]
    state["planes"] = [p.__dict__ for p in planes]
    state["config"] = target.config
    state["config_name"] = cfg.name
    state["elapsed_s"] = time.time() - t0
    cache.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        pickle.dump(state, f, protocol=pickle.HIGHEST_PROTOCOL)
    return state


def resolve_image_sections(state: dict[str, Any]) -> None:
    """Replace image-container pixels by the material of the voxel they hit.

    The voxel index is computed in the frame of the Geant4 container (global
    transform recorded by the hook, G4Box half lengths from DumpInfo); the
    label image and the label -> material intervals are those of the
    opengate ``ImageVolume`` (``image``, ``voxel_materials``).
    """
    images = state.get("extra", {}).get("images", {})
    if not images:
        return
    scene = Scene(state)
    from inveon.core.g4scene import _section_points

    cache: dict[str, Any] = {}
    for sec in state["sections"]:
        if sec.get("images_resolved"):
            continue
        keys = [list(k) for k in sec["keys"]]
        labels = sec["labels"].copy()
        pts = None
        for k, key in enumerate(list(keys)):
            if key[2] != "image":
                continue
            name = key[0]
            if name not in cache:
                import itk

                img = itk.imread(images[name]["image"])
                arr = np.asarray(itk.array_view_from_image(img)).copy()
                spacing = np.asarray(img.GetSpacing(), dtype=float)
                half = np.array([_half(scene, name)[c] for c in ("dx", "dy", "dz")])
                if not np.allclose(2 * half, spacing * arr.shape[::-1], rtol=1e-6):
                    raise ValueError(f"{name}: image extent differs from its G4Box")
                T = scene.transform(scene.indices_of(name)[0])
                cache[name] = (arr, spacing, half, np.linalg.inv(T))
            arr, spacing, half, Tinv = cache[name]
            if pts is None:
                pts = _section_points(sec["spec"])
            sel = labels == k
            loc = pts[sel] @ Tinv[:3, :3].T + Tinv[:3, 3]
            ijk = np.floor((loc + half) / spacing).astype(int)
            ijk = np.clip(ijk, 0, np.array(arr.shape[::-1]) - 1)
            vals = arr[ijk[:, 2], ijk[:, 1], ijk[:, 0]]
            mats = np.full(len(vals), "", dtype=object)
            for lo, hi, mat in images[name]["voxel_materials"]:
                mats[(vals >= lo) & (vals < hi)] = mat
            new = np.empty(len(vals), dtype=np.int32)
            for mat in sorted(set(mats)):
                keys.append([f"{name} (voxel)", mat, "voxel"])
                new[mats == mat] = len(keys) - 1
            labels[sel] = new
        sec["keys"] = keys
        sec["labels"] = labels
        sec["images_resolved"] = True


# ----------------------------------------------------------------- image IO


def save_png(fig: Any, path: Path, *, max_bytes: int = 1_400_000) -> int:
    """Save a matplotlib figure; palette-quantise if it is too large."""
    from PIL import Image

    buf = io.BytesIO()
    fig.savefig(
        buf, format="png", facecolor="white", bbox_inches="tight", pad_inches=0.18
    )
    buf.seek(0)
    img = Image.open(buf).convert("RGB")
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=True)
    if path.stat().st_size > max_bytes:
        q = img.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=0)
        q.save(path, optimize=True)
    return path.stat().st_size


# ----------------------------------------------------------------- sections


def _section_rgb(sec: dict[str, Any], thicken: int = 0) -> tuple[np.ndarray, list[str]]:
    labels = sec["labels"]
    keys = sec["keys"]
    mats = [k[1] for k in keys]
    lut = np.array(
        [_hex_rgb(material_colour(m)) if m else (1, 1, 1) for m in mats], dtype=float
    )
    rgb = lut[labels]
    air = np.array([m in AIR_LIKE_MATERIALS for m in mats])
    # boundaries between different touchables / materials
    a, b = labels[:, :-1], labels[:, 1:]
    c, d = labels[:-1, :], labels[1:, :]
    edge = np.zeros(labels.shape, dtype=bool)
    edge[:, :-1] |= a != b
    edge[:-1, :] |= c != d
    both_air = np.zeros(labels.shape, dtype=bool)
    both_air[:, :-1] |= (a != b) & air[a] & air[b]
    both_air[:-1, :] |= (c != d) & air[c] & air[d]
    hard = edge & ~both_air
    if thicken > 0:
        # keep one-sample boundaries visible after down-sampling to the figure
        from scipy.ndimage import binary_dilation

        st = np.ones((2 * thicken + 1, 2 * thicken + 1), dtype=bool)
        hard = binary_dilation(hard, structure=st)
        both_air = binary_dilation(both_air, structure=st) & ~hard
    rgb[both_air] = AIR_BOUNDARY_COLOUR
    rgb[hard] = 0.35 * rgb[hard] + 0.65 * np.asarray(BOUNDARY_COLOUR)
    present = sorted({m for m in mats if m}, key=_material_order)
    return rgb, present


def _material_order(m: str) -> tuple[int, str]:
    order = list(MATERIAL_COLOURS)
    return (order.index(m) if m in order else len(order), m)


def _hex_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


def _setup_mpl() -> Any:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "font.family": FONT,
            "font.size": 11,
            "axes.titlesize": 12,
            "axes.labelsize": 11,
            "axes.linewidth": 0.8,
            "xtick.direction": "out",
            "ytick.direction": "out",
            "savefig.dpi": 200,
        }
    )
    return plt


def _emptiest_corner(rgb: np.ndarray) -> str:
    """Corner of the image with the most white pixels (for the scale bar)."""
    h, w = rgb.shape[:2]
    hh, ww = max(1, h // 5), max(1, w // 3)
    white = np.all(rgb > 0.9, axis=-1)
    # origin="lower": row 0 is the bottom
    corners = {
        "lower right": white[:hh, -ww:],
        "lower left": white[:hh, :ww],
        "upper right": white[-hh:, -ww:],
        "upper left": white[-hh:, :ww],
    }
    edges = {
        "center right": white[2 * h // 5 : 3 * h // 5 + 1, -ww:],
        "center left": white[2 * h // 5 : 3 * h // 5 + 1, :ww],
        "lower center": white[:hh, ww:-ww] if w > 2 * ww else white[:hh],
        "upper center": white[-hh:, ww:-ww] if w > 2 * ww else white[-hh:],
    }
    score = {k: float(v.mean()) for k, v in corners.items()}
    # mid-edge positions only when clearly emptier than every corner
    score.update({k: float(v.mean()) - 0.02 for k, v in edges.items()})
    return max(score, key=lambda k: score[k])


def _scale_bar(ax: Any, length_mm: float, loc: str = "lower right") -> None:
    from matplotlib.offsetbox import AnchoredText  # noqa: F401
    from mpl_toolkits.axes_grid1.anchored_artists import AnchoredSizeBar

    label = f"{length_mm:g} mm"
    bar = AnchoredSizeBar(
        ax.transData,
        length_mm,
        label,
        loc,
        pad=0.5,
        sep=4,
        borderpad=0.6,
        frameon=False,
        size_vertical=0,
        fontproperties={"size": 10},
    )
    bar.patch.set_facecolor("white")
    bar.patch.set_alpha(0.85)
    bar.patch.set_edgecolor("none")
    ax.add_artist(bar)
    # draw the bar thicker than size_vertical=0 allows
    for child in bar.size_bar.get_children():
        child.set_linewidth(2.5) if hasattr(child, "set_linewidth") else None


def _nice_length(span: float) -> float:
    target = span / 5.0
    for s in (0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200):
        if s >= target:
            return float(s)
    return 200.0


def draw_section(
    ax: Any, sec: dict[str, Any], plane: dict[str, Any], display_px: float = 1000.0
) -> list[str]:
    sp = sec["spec"]
    factor = sp["shape"][1] / display_px
    rgb, present = _section_rgb(sec, thicken=int(factor * 0.45))
    ext = [sp["u_range"][0], sp["u_range"][1], sp["v_range"][0], sp["v_range"][1]]
    ax.imshow(
        rgb,
        origin="lower",
        extent=ext,
        interpolation="antialiased" if factor > 1.0 else "nearest",
        interpolation_stage="rgba",
    )
    ax.set_xlabel(plane["u_label"])
    ax.set_ylabel(plane["v_label"])
    ax.set_title(plane["title"], loc="left")
    ax.set_aspect("equal")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    _scale_bar(ax, _nice_length(ext[1] - ext[0]), _emptiest_corner(rgb))
    return present


def legend_handles(materials: list[str], *, envelope: bool = False) -> list[Any]:
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    hs = [
        Patch(
            facecolor=material_colour(m),
            edgecolor="#555555",
            linewidth=0.6,
            label=material_label(m),
        )
        for m in sorted(set(materials), key=_material_order)
    ]
    if envelope:
        hs.append(
            Line2D(
                [0],
                [0],
                color=ENVELOPE_COLOUR,
                lw=1.0,
                label="air / vacuum envelope (wireframe)",
            )
        )
    return hs


def sections_figure(
    state: dict[str, Any],
    names: list[str],
    path: Path,
    suptitle: str,
    *,
    ncols: int | None = None,
    width_in: float = 13.0,
    footnote: str | None = None,
    overlay: Callable[[Any, str], None] | None = None,
) -> int:
    import textwrap

    plt = _setup_mpl()
    planes = {p["name"]: p for p in state["planes"]}
    secs = {s["spec"]["name"]: s for s in state["sections"]}
    n = len(names)
    ncols = ncols or n
    nrows = int(np.ceil(n / ncols))
    aspects = []
    for nm in names:
        sp = secs[nm]["spec"]
        aspects.append(
            (sp["v_range"][1] - sp["v_range"][0])
            / (sp["u_range"][1] - sp["u_range"][0])
        )
    legend_w = 2.5
    panel_w = (width_in - legend_w) / ncols - 0.75
    row_h = [
        max(aspects[r * ncols : (r + 1) * ncols]) * panel_w + 1.0 for r in range(nrows)
    ]
    height = sum(row_h) + 0.7
    note = (
        "Every pixel located with G4Navigator::LocateGlobalPointAndSetup. "
        "Dark lines: boundaries between touchables; grey lines: between "
        "air-like volumes."
    )
    vox = sorted(
        {
            str(k[0]).replace(" (voxel)", "")
            for nm in names
            for k in secs[nm]["keys"]
            if len(k) > 2 and k[2] == "voxel" and str(k[0]).endswith(" (voxel)")
        }
    )
    if vox:
        note += (
            f" Exception: inside the image volume {', '.join(vox)} the navigator "
            "is bypassed (it crashes in opengate's nested voxel parameterisation); "
            "those pixels take the material of the voxel they fall in, from the "
            "label image and voxel_materials opengate loaded, indexed in the "
            "Geant4 container's global frame."
        )
    if footnote:
        note += "\n\n" + footnote
    note_text = "\n".join(
        textwrap.fill(par, 34, break_long_words=False) for par in note.split("\n")
    )
    n_mat = len({str(k[1]) for nm in names for k in secs[nm]["keys"]})
    # legend (title + entries) above the note, both in the legend column
    needed = 0.5 + 0.26 * n_mat + 0.4 + 0.15 * (note_text.count("\n") + 1)
    height = max(height, needed + 0.9)
    fig = plt.figure(figsize=(width_in, height), layout="constrained")
    gs = fig.add_gridspec(
        nrows,
        ncols + 1,
        width_ratios=[panel_w] * ncols + [legend_w],
        height_ratios=row_h,
    )
    wrap = max(30, int(panel_w * 8.5))
    present: list[str] = []
    for i, nm in enumerate(names):
        ax = fig.add_subplot(gs[i // ncols, i % ncols])
        plane = dict(planes[nm])
        plane["title"] = textwrap.fill(plane["title"], wrap)
        present += draw_section(ax, secs[nm], plane, display_px=panel_w * 200)
        if overlay is not None:
            overlay(ax, nm)
    lax = fig.add_subplot(gs[:, -1])
    lax.axis("off")
    lax.legend(
        handles=legend_handles(present),
        loc="upper left",
        frameon=False,
        title="material (Geant4)",
        title_fontproperties={"weight": "bold", "size": 11},
        fontsize=10,
        borderaxespad=0.0,
        alignment="left",
    )
    lax.text(
        0.0,
        0.0,
        note_text,
        transform=lax.transAxes,
        fontsize=8.5,
        color="#333333",
        va="bottom",
    )
    fig.suptitle(suptitle, x=0.0, ha="left", fontsize=14, fontweight="bold")
    size = save_png(fig, path)
    plt.close(fig)
    return size


# ----------------------------------------------------------------- 3D


@dataclass
class Group:
    """Meshes of one logical volume, merged over all its touchables."""

    lv: str
    material: str
    points: np.ndarray
    faces: np.ndarray
    centres: np.ndarray
    instance_size: int
    n_points: int
    envelope: bool


def _local_mesh(scene: Scene, lv: str, per_turn: int) -> Mesh:
    return tessellate(scene.state["solids"][lv], per_turn)


def build_groups(
    scene: Scene,
    *,
    keep: Callable[[str, str], bool] | None = None,
    envelopes: tuple[str, ...] = (),
    per_turn: int = 128,
    skipped: list[str] | None = None,
) -> list[Group]:
    """One merged mesh per logical volume (all its touchables)."""
    groups = []
    skipped = skipped if skipped is not None else []
    T = scene.nodes["transform"]
    for lv in scene.state["lv_names"]:
        if lv == scene.state["world"]:
            continue
        ii = scene.indices_of(lv)
        mat = scene.material(ii[0])
        is_env = lv in envelopes
        if mat in AIR_LIKE_MATERIALS and not is_env:
            continue
        if keep is not None and not keep(lv, mat):
            continue
        try:
            m = _local_mesh(scene, lv, per_turn)
        except UnsupportedSolidError as e:
            skipped.append(f"{lv}: {e}")
            continue
        P = np.einsum("nij,kj->nki", T[ii][:, :3, :3], m.points) + T[ii][:, None, :3, 3]
        k = len(m.points)
        flat = m.vtk_faces()
        faces = np.concatenate(
            [_offset_faces(flat, j * k) for j in range(len(ii))]
            if len(ii) < 64
            else [_offset_faces_vec(flat, len(ii), k)]
        )
        groups.append(
            Group(
                lv,
                mat,
                P.reshape(-1, 3),
                faces,
                T[ii][:, :3, 3],
                len(flat),
                k,
                is_env,
            )
        )
    return groups


def _offset_faces(flat: np.ndarray, off: int) -> np.ndarray:
    out = flat.copy()
    i = 0
    while i < len(out):
        n = out[i]
        out[i + 1 : i + 1 + n] += off
        i += n + 1
    return out


def _offset_faces_vec(flat: np.ndarray, n_inst: int, k: int) -> np.ndarray:
    mask = np.zeros(len(flat), dtype=bool)
    i = 0
    while i < len(flat):
        n = flat[i]
        mask[i + 1 : i + 1 + n] = True
        i += n + 1
    tiled = np.tile(flat, (n_inst, 1))
    tiled[:, mask] += (np.arange(n_inst) * k)[:, None]
    return tiled.ravel()


def _polydata(g: Group, keep_instances: np.ndarray | None = None) -> Any:
    import pyvista as pv

    if keep_instances is None or keep_instances.all():
        return pv.PolyData(g.points, g.faces)
    idx = np.flatnonzero(keep_instances)
    if len(idx) == 0:
        return None
    k, f = g.n_points, g.instance_size
    pts = g.points.reshape(-1, k, 3)[idx].reshape(-1, 3)
    flat = g.faces.reshape(-1, f)[0]
    faces = _offset_faces_vec(flat - 0, len(idx), k)
    # the template is the first instance (offset 0): rebuild offsets
    return pv.PolyData(pts, faces)


@dataclass
class View3D:
    """Camera and cut-away of one 3D render."""

    name: str
    title: str
    camera_position: tuple[float, float, float]
    focal_point: tuple[float, float, float]
    view_up: tuple[float, float, float]
    #: axis-aligned region removed from the solids, ((xmin, xmax), ...) or None
    cut: tuple[tuple[float, float], ...] | None = None
    zoom: float = 1.0
    show_edges: tuple[str, ...] = ()
    edge_width: float = 0.6
    parallel: bool = False
    #: instances with their centre inside this region only (close-ups)
    only: tuple[tuple[float, float], ...] | None = None
    extra: Callable[[Any], None] | None = None


def _in_box(
    c: np.ndarray, box: tuple[tuple[float, float], ...], *, strict: bool = False
) -> np.ndarray:
    m = np.ones(len(c), dtype=bool)
    for k, (lo, hi) in enumerate(box):
        if strict:
            m &= (c[:, k] > lo) & (c[:, k] < hi)
        else:
            m &= (c[:, k] >= lo) & (c[:, k] <= hi)
    return m


def render_3d(
    groups: list[Group],
    view: View3D,
    size: tuple[int, int] = (2400, 1600),
) -> np.ndarray:
    os.environ.setdefault("VTK_DEFAULT_OPENGL_WINDOW", "vtkOSOpenGLRenderWindow")
    import pyvista as pv
    import vtk

    vtk.vtkObject.GlobalWarningDisplayOff()
    pv.OFF_SCREEN = True
    p = pv.Plotter(off_screen=True, window_size=size, lighting="three lights")
    p.set_background("white")
    for depth_rank, g in enumerate(groups):
        keep = None
        if view.only is not None:
            keep = _in_box(g.centres, view.only)
        ext = np.ptp(g.points[: g.n_points], axis=0)
        small = float(np.linalg.norm(ext)) < 25.0
        if view.cut is not None and small:
            out = _in_box(g.centres, view.cut, strict=True)
            keep = ~out if keep is None else keep & ~out
        mesh = _polydata(g, keep)
        if mesh is None or mesh.n_points == 0:
            continue
        if view.cut is not None and not small:
            mesh = _clip_box(mesh, view.cut)
            if mesh is None or mesh.n_points == 0:
                continue
        if g.envelope:
            p.add_mesh(
                mesh.extract_feature_edges(
                    boundary_edges=False, feature_edges=True, manifold_edges=False
                ),
                color=ENVELOPE_COLOUR,
                line_width=1.0,
                opacity=0.55,
            )
            continue
        actor = p.add_mesh(
            mesh,
            color=material_colour(g.material),
            show_edges=g.lv in view.show_edges,
            edge_color="#2b2b2b",
            line_width=view.edge_width,
            smooth_shading=False,
            specular=0.15,
            ambient=0.25,
            diffuse=0.8,
        )
        mapper = actor.GetMapper()
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        # deeper (later) volumes win at coincident faces, as the navigator
        # gives the daughter priority over its mother; units only (no slope
        # factor), so that faces a few mm apart are never reordered
        mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(
            0.0, -4.0 * depth_rank
        )
    if view.extra is not None:
        view.extra(p)
    p.camera.position = view.camera_position
    p.camera.focal_point = view.focal_point
    p.camera.up = view.view_up
    if view.parallel:
        p.camera.enable_parallel_projection()
    p.camera.zoom(view.zoom)
    # explicit, tight clipping range: the OSMesa depth buffer has too little
    # precision for VTK's default near plane, which reorders faces a few mm
    # apart (e.g. light guides vs crystals)
    b = np.asarray(p.bounds, dtype=float).reshape(3, 2)
    centre = b.mean(axis=1)
    radius = 0.5 * float(np.linalg.norm(b[:, 1] - b[:, 0]))
    dist = float(np.linalg.norm(np.asarray(view.camera_position) - centre))
    near = max(dist - 1.05 * radius, 0.05 * dist)
    p.camera.clipping_range = (near, dist + 1.05 * radius)
    p.enable_anti_aliasing("ssaa")
    img = p.screenshot(return_img=True)
    p.close()
    return img


def _clip_box(mesh: Any, box: tuple[tuple[float, float], ...]) -> Any:
    """Remove the part of a single mesh inside the axis-aligned box."""
    bounds = [v for lohi in box for v in lohi]
    big = 1e5
    bounds = [max(-big, min(big, b)) for b in bounds]
    clipped = mesh.clip_box(bounds, invert=True)
    return clipped.extract_surface() if clipped.n_points else None


def figure_3d(
    img: np.ndarray,
    materials: list[str],
    path: Path,
    title: str,
    subtitle: str,
    *,
    envelope: bool = True,
    extra_handles: list[Any] | None = None,
    width_in: float = 13.0,
) -> int:
    plt = _setup_mpl()
    h, w = img.shape[:2]
    img_w = width_in - 2.9
    height = img_w * h / w + 1.1
    fig = plt.figure(figsize=(width_in, height))
    ax = fig.add_axes([0.01, 0.02, img_w / width_in, (height - 1.1) / height])
    ax.imshow(img)
    ax.axis("off")
    lax = fig.add_axes([img_w / width_in + 0.02, 0.05, 0.2, (height - 1.3) / height])
    lax.axis("off")
    handles = legend_handles(materials, envelope=envelope) + (extra_handles or [])
    lax.legend(
        handles=handles,
        loc="upper left",
        frameon=False,
        title="material (Geant4)",
        title_fontproperties={"weight": "bold", "size": 11},
        fontsize=10,
        borderaxespad=0.0,
    )
    fig.text(0.012, 1 - 0.42 / height, title, fontsize=14, fontweight="bold")
    import textwrap

    fig.text(
        0.012,
        1 - 0.62 / height,
        textwrap.fill(subtitle, 165),
        fontsize=10,
        color="#333333",
        va="top",
    )
    size = save_png(fig, path)
    plt.close(fig)
    return size


def _axes_triad(p: Any, origin: tuple[float, float, float], length: float) -> None:
    import pyvista as pv

    for vec, col, lab in (
        ((1, 0, 0), "#c0392b", "x"),
        ((0, 1, 0), "#27ae60", "y"),
        ((0, 0, 1), "#2c3e9e", "z"),
    ):
        arrow = pv.Arrow(
            start=origin,
            direction=vec,
            scale=length,
            tip_length=0.18,
            tip_radius=0.06,
            shaft_radius=0.022,
        )
        p.add_mesh(arrow, color=col)
        tip = np.asarray(origin) + 1.12 * length * np.asarray(vec)
        p.add_point_labels(
            [tip],
            [lab],
            font_size=28,
            text_color=col,
            point_size=0,
            shape=None,
            show_points=False,
            always_visible=True,
            bold=True,
        )


# ----------------------------------------------------------------- views per modality


def _scene(state: dict[str, Any]) -> Scene:
    return Scene(state)


def _materials(groups: list[Group]) -> list[str]:
    return [g.material for g in groups if not g.envelope]


def _box_text(scene: Scene, lv: str) -> str:
    p = _half(scene, lv)
    return " x ".join(f"{2 * p[k]:g}" for k in ("dx", "dy", "dz")) + " mm"


def pet_views(state: dict[str, Any], out: Path, key: str) -> list[tuple[str, str]]:
    scene = _scene(state)
    skipped: list[str] = []
    envs = ("cylindricalPET", "eppen")
    groups = build_groups(scene, envelopes=envs, skipped=skipped)
    rmax = float(np.abs(_centres(scene, "head")).max()) + 40
    files = []
    view = View3D(
        "3d",
        "",
        (2.3 * rmax, -1.25 * rmax, 1.9 * rmax),
        (0.0, 0.0, -5.0),
        (0, 0, 1),
        cut=((0.0, 1e4), (-1e4, 0.0), (-1e4, 1e4)),
        zoom=0.86,
        extra=lambda p: _axes_triad(p, (-0.6 * rmax, -1.15 * rmax, -60.0), 30.0),
    )
    img = render_3d(groups, view)
    n_lso = len(scene.indices_of("LSO"))
    sub = (
        f"{state['config']}  -  {len(scene.indices_of('head'))} heads x "
        f"{len(scene.indices_of('block')) // len(scene.indices_of('head'))} blocks x "
        f"{n_lso // len(scene.indices_of('block'))} crystals = {n_lso} LSO touchables; "
        "cut-away: solids with centre at x > 0, y < 0 removed (tubes clipped, not capped)"
    )
    title = state["_title"]
    sz = figure_3d(img, _materials(groups), out / f"{key}_3d.png", title, sub)
    files.append((f"{key}_3d.png", sz))
    # block close-up: one block with crystal edges
    heads = _centres(scene, "head")
    h0 = heads[np.argmax(heads[:, 0])]
    blk = _centres(scene, "block")
    lso = _centres(scene, "LSO")
    zmax = float(lso[:, 2].max())
    b_on = blk[np.abs(blk[:, 0] - h0[0]) < 1e-6]
    bz = _nearest(b_on[:, 2], 0.25 * zmax)
    bh = _half(scene, "block")
    only = (
        (h0[0] - bh["dx"] - 15, h0[0] + bh["dx"] + 15),
        (-bh["dy"] - 0.01, bh["dy"] + 0.01),
        (bz - bh["dz"] - 0.01, bz + bh["dz"] + 0.01),
    )
    close_groups = [g for g in groups if g.lv not in envs and len(g.centres) > 1]
    view_b = View3D(
        "block",
        "",
        (h0[0] - 75.0, -70.0, bz + 55.0),
        (h0[0], 0.0, bz),
        (0, 0, 1),
        only=only,
        zoom=1.15,
        show_edges=(
            "LSO",
            "BACK",
            "lightguide1",
            "lightguide2",
            "lightguide3",
            "lightguide4",
        ),
        edge_width=0.8,
    )
    img = render_3d(close_groups, view_b)
    drawn = ["LSO"] + [
        n
        for n in ("BACK", "light-guide")
        if any(g.lv.startswith(n.replace("-", "")) for g in close_groups)
    ]
    sub = (
        f"one block (head on +x, block centre z = {bz:g} mm): every "
        f"{', '.join(drawn)} touchable of the block drawn with its edges; "
        "viewed from inside the ring"
    )
    sz = figure_3d(
        img,
        _materials(close_groups),
        out / f"{key}_block_3d.png",
        f"{state['_title']} - block close-up",
        sub,
        envelope=False,
    )
    files.append((f"{key}_block_3d.png", sz))
    state["_skipped"] = skipped
    return files


def spect_views(state: dict[str, Any], out: Path, key: str) -> list[tuple[str, str]]:
    scene = _scene(state)
    skipped: list[str] = []
    envs = ("SPECThead",)
    inner_air = tuple(
        n
        for n in scene.state["lv_names"]
        if n.startswith(("collimatorhole", "collimatorkeel"))
        and scene.material(scene.indices_of(n)[0]) in AIR_LIKE_MATERIALS
    )
    groups = build_groups(scene, envelopes=envs, skipped=skipped)
    # pinhole air cones drawn as light solids (they are inside tungsten)
    air_groups = []
    for n in inner_air:
        g = build_groups(scene, keep=None, envelopes=(n,), skipped=skipped)
        air_groups += [x for x in g if x.lv == n]
    for g in air_groups:
        g.envelope = False
        g.material = scene.material(int(scene.indices_of(g.lv)[0]))
    heads = _centres(scene, "SPECThead")
    two = len(heads) > 1
    xr = float(np.abs(heads[:, 0]).max()) + 100
    if two:
        cam = (0.55 * xr, -2.6 * xr, 1.15 * xr)
        focal = (0.0, 0.0, 12.0)
    else:
        hx = float(heads[0, 0])
        cam = (hx / 2.0 - 0.45 * hx, -2.1 * hx, 0.95 * hx)
        focal = (hx / 2.0, 0.0, 0.0)
    labels = []
    if "movsource" in scene.state["lv_names"]:
        i = int(scene.indices_of("movsource")[0])
        sol = scene.solid(i)
        r = sol["params"].get("rmax", 0.0) if sol["type"] == "G4Sphere" else 0.0
        lab = f"movsource ({scene.material(i)}"
        lab += f" sphere, r = {r:g} mm)" if r else ")"
        labels.append((scene.transform(i)[:3, 3], lab))

    def extra(p: Any) -> None:
        _axes_triad(p, (0.0, 0.0, -110.0), 30.0)
        for pos, text in labels:
            p.add_point_labels(
                [pos],
                [text],
                font_size=30,
                point_size=1,
                shape_opacity=0.0,
                show_points=False,
                always_visible=True,
                text_color="#222222",
            )

    view = View3D(
        "3d",
        "",
        cam,
        focal,
        (0, 0, 1),
        cut=((-1e4, 1e4), (-1e4, 0.0), (-1e4, 1e4)),
        zoom=1.18 if two else 1.5,
        extra=extra,
    )
    all_groups = groups + air_groups
    img = render_3d(all_groups, view)
    ror = state["extra"].get("ror_note", "")
    sub = f"{state['config']}{ror}  -  cut-away: half-space y < 0 removed (clipped, not capped)"
    if air_groups:
        sub += (
            "; pinhole air cones (and Vacuum carrier boxes, where built) shown as "
            "pale solids inside the tungsten"
        )
    else:
        sub += "; no collimator volumes are built in this configuration"
    mats = _materials(groups) + sorted({g.material for g in air_groups})
    sz = figure_3d(img, mats, out / f"{key}_3d.png", state["_title"], sub)
    state["_skipped"] = skipped
    return [(f"{key}_3d.png", sz)]


def ct_views(state: dict[str, Any], out: Path, key: str) -> list[tuple[str, str]]:
    import pyvista as pv

    scene = _scene(state)
    skipped: list[str] = []
    envs = ("CTscanner", "Phantom_rotate", "Phantom", "MOUSE")
    groups = build_groups(scene, envelopes=envs, skipped=skipped)
    src = state["extra"]["source"]
    pos = np.asarray(src["position_mm"])
    det = _centres(scene, "CTscanner")[0]
    # GPS / opengate "iso": direction = -(sin t cos p, sin t sin p, cos t)
    th = np.radians(src["theta_deg"])
    half_angle = float(np.degrees(np.pi - th.min()))
    axis_z = -np.cos(th.max())  # +1: cone towards +z
    length = float(det[2] - pos[2])
    radius = length * np.tan(np.radians(half_angle))
    surf = _voxel_surface(state)

    def extra(p: Any) -> None:
        cone = pv.Cone(
            center=(pos[0], pos[1], pos[2] + axis_z * length / 2.0),
            direction=(0, 0, -axis_z),
            height=length,
            radius=radius,
            resolution=120,
            capping=False,
        )
        p.add_mesh(cone, color="#f5b041", opacity=0.12)
        p.add_mesh(cone.extract_feature_edges(), color="#d68910", line_width=1.0)
        p.add_mesh(pv.Sphere(radius=2.0, center=pos), color="#d35400")
        for s in surf:
            p.add_mesh(s, color=material_colour("Polyethylene"), smooth_shading=True)
        _axes_triad(p, (-80.0, 50.0, -150.0), 25.0)

    view = View3D(
        "3d",
        "",
        (420.0, -330.0, 40.0),
        (0.0, 0.0, -12.0),
        (1, 0, 0),
        zoom=1.0,
        extra=extra,
    )
    img = render_3d(groups, view)
    from matplotlib.patches import Patch

    eh = [
        Patch(
            facecolor="#f5b041",
            alpha=0.5,
            edgecolor="#d68910",
            label=f"X-ray cone (source, not a volume): {half_angle:.4f} deg",
        )
    ]
    sub = (
        f"{state['config']}  -  source at z = {pos[2]:g} mm, detector at z = "
        f"{det[2]:g} mm; phantom = Polyethylene label surface of the voxel image"
    )
    mats = _materials(groups) + (["Polyethylene"] if surf else [])
    sz = figure_3d(
        img, mats, out / f"{key}_3d.png", state["_title"], sub, extra_handles=eh
    )
    state["_skipped"] = skipped
    state["_cone"] = {"half_angle_deg": half_angle, "axis_z": axis_z}
    return [(f"{key}_3d.png", sz)]


def _voxel_surface(state: dict[str, Any]) -> list[Any]:
    """Iso-surface of the non-air labels of each image volume (as loaded)."""
    import pyvista as pv

    out = []
    scene = _scene(state)
    for name, info in state["extra"].get("images", {}).items():
        try:
            import itk
        except ImportError:  # pragma: no cover
            continue
        img = itk.imread(info["image"])
        arr = itk.array_view_from_image(img)  # (z, y, x)
        spacing = np.asarray(img.GetSpacing(), dtype=float)
        mats = info["voxel_materials"]
        T = scene.transform(scene.indices_of(name)[0])
        half = np.asarray([_half(scene, name)[k] for k in ("dx", "dy", "dz")])
        for lo, hi, mat in mats:
            if mat in AIR_LIKE_MATERIALS:
                continue
            mask = ((arr >= lo) & (arr < hi)).astype(np.uint8)
            if not mask.any():
                continue
            step = max(1, int(np.ceil(max(mask.shape) / 200)))
            m = mask[::step, ::step, ::step]
            grid = pv.ImageData(dimensions=np.array(m.shape[::-1]) + 2)
            grid.spacing = spacing * step
            grid.origin = -half + spacing * step * 0.5 - spacing * step
            pad = np.pad(m, 1)
            grid.point_data["v"] = pad.ravel(order="C")
            s = grid.contour([0.5], scalars="v").smooth(n_iter=30)
            if s.n_points:
                s = s.transform(T, inplace=False)
                out.append(s)
    return out


# ----------------------------------------------------------------- sections per modality


def pet_sections(state: dict[str, Any], out: Path, key: str) -> list[tuple[str, int]]:
    files = []
    sz = sections_figure(
        state,
        ["transaxial", "axial"],
        out / f"{key}_sections.png",
        f"{state['_title']} - cross-sections",
        footnote=state.get("_footnote"),
    )
    files.append((f"{key}_sections.png", sz))
    names = ["block_transaxial", "block_face"] + (
        ["crystal_back"]
        if any(s["spec"]["name"] == "crystal_back" for s in state["sections"])
        else []
    )
    sz = sections_figure(
        state,
        names,
        out / f"{key}_block_sections.png",
        f"{state['_title']} - one block (20 x 20 crystals)",
        width_in=15.0,
        footnote=state.get("_block_footnote"),
    )
    files.append((f"{key}_block_sections.png", sz))
    return files


def spect_sections(state: dict[str, Any], out: Path, key: str) -> list[tuple[str, int]]:
    files = []
    sz = sections_figure(
        state,
        ["transaxial", "axial"],
        out / f"{key}_sections.png",
        f"{state['_title']} - cross-sections",
        footnote=state.get("_footnote"),
    )
    files.append((f"{key}_sections.png", sz))
    if any(s["spec"]["name"] == "crystal_face" for s in state["sections"]):
        sz = sections_figure(
            state,
            ["crystal_face"],
            out / f"{key}_crystal.png",
            f"{state['_title']} - NaI pixel array",
            footnote=state.get("_crystal_footnote"),
            width_in=10.5,
        )
        files.append((f"{key}_crystal.png", sz))
    if any(s["spec"]["name"] == "pinhole_face" for s in state["sections"]):
        sz = sections_figure(
            state,
            ["pinhole_face", "pinhole_cut", "pinhole_detail"],
            out / f"{key}_pinhole.png",
            f"{state['_title']} - pinhole close-up (+x head)",
            footnote=state.get("_pinhole_footnote"),
            width_in=16.0,
        )
        files.append((f"{key}_pinhole.png", sz))
    return files


def ct_sections(state: dict[str, Any], out: Path, key: str) -> list[tuple[str, int]]:
    src = state["extra"]["source"]
    pos = np.asarray(src["position_mm"])
    cone = state.get("_cone", {})
    ha = cone.get("half_angle_deg")

    def overlay(ax: Any, name: str) -> None:
        if name != "axial" or ha is None:
            return
        sp = next(s["spec"] for s in state["sections"] if s["spec"]["name"] == name)
        z1 = sp["u_range"][1]
        L = z1 - pos[2]
        r = L * np.tan(np.radians(ha))
        for sgn in (-1, 1):
            ax.plot(
                [pos[2], z1],
                [pos[0], pos[0] + sgn * r],
                color="#d68910",
                lw=1.0,
                ls="--",
            )
        ax.plot([pos[2]], [pos[0]], marker="o", color="#d35400", ms=5)
        ax.annotate(
            f"source (z = {pos[2]:g} mm)\ncone half-angle {ha:.4f} deg",
            (pos[2], pos[0]),
            xytext=(8, 22),
            textcoords="offset points",
            fontsize=9,
            color="#a04000",
        )

    sz = sections_figure(
        state,
        ["axial", "detector"],
        out / f"{key}_sections.png",
        f"{state['_title']} - cross-sections",
        overlay=overlay,
        footnote=state.get("_footnote"),
    )
    sz2 = sections_figure(
        state,
        ["phantom_transaxial", "phantom_sagittal"],
        out / f"{key}_phantom_sections.png",
        f"{state['_title']} - voxel phantom as placed in Geant4",
        footnote=state.get("_phantom_footnote"),
    )
    return [(f"{key}_sections.png", sz), (f"{key}_phantom_sections.png", sz2)]


# ----------------------------------------------------------------- targets

TARGETS: dict[str, Target] = {
    "pet_v1_1": Target(
        "pet_v1_1",
        "configs/pet/default.yaml",
        "PET v1.1 (geometry_variant v1_1)",
        pet_planes,
        pet_views,
    ),
    "pet_archive_2012_07": Target(
        "pet_archive_2012_07",
        "configs/pet/paper/archive_na22_sensitivity_350_650.yaml",
        "PET early archived geometry (archive_2012_07)",
        pet_planes,
        pet_views,
    ),
    "spect_1mgp10_ror30": Target(
        "spect_1mgp10_ror30",
        "configs/spect/template_1MGP10.yaml",
        "SPECT 1MGP10 single pinhole, ROR 30 mm",
        spect_planes,
        spect_views,
    ),
    "spect_5mwb10_ror30": Target(
        "spect_5mwb10_ror30",
        "configs/spect/template_5MWB10.yaml",
        "SPECT 5MWB10 five pinholes, ROR 30 mm",
        spect_planes,
        spect_views,
    ),
    "spect_flood_ror360": Target(
        "spect_flood_ror360",
        "configs/spect/paper/paper_flood_uniformity_ror360.yaml",
        "SPECT flood, no collimator, ROR 360 mm",
        spect_planes,
        spect_views,
    ),
    "ct": Target(
        "ct",
        "configs/ct/default.yaml",
        "CT default (125 mm detector, 11.0123 deg cone)",
        ct_planes,
        ct_views,
    ),
}

SECTION_RENDERERS = {
    "pet_v1_1": pet_sections,
    "pet_archive_2012_07": pet_sections,
    "spect_1mgp10_ror30": spect_sections,
    "spect_5mwb10_ror30": spect_sections,
    "spect_flood_ror360": spect_sections,
    "ct": ct_sections,
}


# ----------------------------------------------------------------- comparison + overview


def pet_comparison(states: dict[str, dict[str, Any]], out: Path) -> tuple[str, int]:
    plt = _setup_mpl()
    a, b = states["pet_v1_1"], states["pet_archive_2012_07"]
    fig = plt.figure(figsize=(14.0, 13.6))
    gs = fig.add_gridspec(
        2,
        3,
        width_ratios=[1, 1, 0.42],
        height_ratios=[1, 1],
        left=0.06,
        right=0.99,
        top=0.93,
        bottom=0.05,
        wspace=0.22,
        hspace=0.25,
    )
    present: list[str] = []
    # identical extents: the larger of the two transaxial / axial ranges
    for row, name in enumerate(("transaxial", "axial")):
        sa = next(s for s in a["sections"] if s["spec"]["name"] == name)
        sb = next(s for s in b["sections"] if s["spec"]["name"] == name)
        ext = [
            min(sa["spec"]["u_range"][0], sb["spec"]["u_range"][0]),
            max(sa["spec"]["u_range"][1], sb["spec"]["u_range"][1]),
            min(sa["spec"]["v_range"][0], sb["spec"]["v_range"][0]),
            max(sa["spec"]["v_range"][1], sb["spec"]["v_range"][1]),
        ]
        for col, (st, sec) in enumerate(((a, sa), (b, sb))):
            ax = fig.add_subplot(gs[row, col])
            plane = next(p for p in st["planes"] if p["name"] == name)
            plane = dict(plane)
            plane["title"] = f"{st['_short']}\n{plane['title']}"
            present += draw_section(ax, sec, plane, display_px=1100)
            ax.set_xlim(ext[0], ext[1])
            ax.set_ylim(ext[2], ext[3])
    lax = fig.add_subplot(gs[:, 2])
    lax.axis("off")
    lax.legend(
        handles=legend_handles(present),
        loc="upper left",
        frameon=False,
        title="material (Geant4)",
        title_fontproperties={"weight": "bold", "size": 11},
        fontsize=10,
    )
    lax.text(
        0.0,
        0.02,
        a.get("_comparison_note", ""),
        transform=lax.transAxes,
        fontsize=9,
        va="bottom",
        color="#333333",
        wrap=True,
    )
    fig.suptitle(
        "PET: v1.1 (left) vs early archived geometry archive_2012_07 (right), same scale",
        x=0.06,
        ha="left",
        fontsize=14,
        fontweight="bold",
    )
    size = save_png(fig, out / "pet_v1_1_vs_archive_2012_07.png")
    plt.close(fig)
    return ("pet_v1_1_vs_archive_2012_07.png", size)


def overview(
    files: dict[str, Path], titles: dict[str, str], out: Path
) -> tuple[str, int]:
    plt = _setup_mpl()
    from PIL import Image

    def _legend_bottom(a: np.ndarray, gap: int = 25) -> int:
        """Last row of the first block of ink rows (the legend), plus a margin."""
        rows = np.any(np.any(a < 235, axis=-1), axis=1)
        limit = int(0.35 * a.shape[0])
        last, seen = 0, False
        for y in range(min(limit, len(rows))):
            if rows[y]:
                last, seen = y, True
            elif seen and y - last >= gap:
                break
        return min(last + 10, limit) if seen else 0

    def _legend_left(a: np.ndarray, gap: int = 30) -> int:
        """Left edge of the legend: walk left from the rightmost dark pixel of
        the top band until ``gap`` empty columns (faint wireframes ignored)."""
        w = a.shape[1]
        band = a[: int(0.35 * a.shape[0])]
        cols = np.any(np.any(band < 200, axis=-1), axis=0)
        if not cols.any():
            return w
        x, run = int(np.nonzero(cols)[0].max()), 0
        while x > w // 2:
            x -= 1
            run = 0 if cols[x] else run + 1
            if run >= gap:
                break
        return x + gap

    keys = [k for k in TARGETS if k in files]
    ncols = 3 if len(keys) > 4 else 2
    nrows = int(np.ceil(len(keys) / ncols))
    fig = plt.figure(figsize=(6.0 * ncols, 4.3 * nrows + 0.6))
    for i, k in enumerate(keys):
        ax = fig.add_subplot(nrows, ncols, i + 1)
        img = Image.open(files[k]).convert("RGB")
        w, h = img.size
        # crop to the rendered scene: below the title/subtitle band, with the
        # legend (top right) blanked, then to the bounding box of the
        # non-white pixels
        region = img.crop((0, int(0.112 * h), w, h))
        a = np.array(region)
        legend_x = _legend_left(a)
        legend_y = _legend_bottom(a[:, legend_x:])
        a[:legend_y, legend_x:] = 255
        region = Image.fromarray(a)
        ink = np.argwhere(np.any(a < 235, axis=-1))
        if len(ink):
            (y0, x0), (y1, x1) = ink.min(axis=0), ink.max(axis=0)
            pad = 20
            region = region.crop(
                (
                    max(0, x0 - pad),
                    max(0, y0 - pad),
                    min(a.shape[1], x1 + pad),
                    min(a.shape[0], y1 + pad),
                )
            )
        crop = region
        ax.imshow(np.asarray(crop))
        ax.set_title(titles[k], fontsize=12, loc="left")
        ax.axis("off")
    fig.suptitle(
        "Inveon OpenGATE port - geometry as built in Geant4 (3D views)",
        x=0.02,
        ha="left",
        fontsize=15,
        fontweight="bold",
    )
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    size = save_png(fig, out / "overview.png")
    plt.close(fig)
    return ("overview.png", size)


# ----------------------------------------------------------------- annotations


def annotate(key: str, state: dict[str, Any]) -> None:
    """Titles and footnotes, with every number read from the recorded scene."""
    scene = _scene(state)
    t = TARGETS[key]
    state["_title"] = t.title
    lv = state["lv_names"]
    if key.startswith("pet"):
        state["_short"] = "v1.1" if key == "pet_v1_1" else "archive_2012_07"
        lso = _half(scene, "LSO")
        head = _half(scene, "head")
        r = float(np.linalg.norm(_centres(scene, "head")[0][:2]))
        notes = [
            f"LSO {2 * lso['dx']:g} x {2 * lso['dy']:g} x {2 * lso['dz']:g} mm, head "
            f"{2 * head['dx']:g} x {2 * head['dy']:g} x {2 * head['dz']:g} mm at r = {r:g} mm"
        ]
        if "BACK" in lv:
            back = _centres(scene, "BACK")
            bx = float(back[:, 0].max())
            notes.append(
                f"BACK (Lead, {2 * _half(scene, 'BACK')['dx']:g} mm thick) centred at "
                f"{bx:g} mm from the axis lies "
                "outside their mother crystal (F-PET2): the navigator never locates them"
            )
        if "carter" in lv:
            c = _half(scene, "carter")
            notes.append(
                f"Tungsten end shields r {c['rmin']:g}-{c['rmax']:g} mm overlap "
                "cylindricalPET (F-PET4)"
            )
        imgs = state["extra"].get("images", {})
        if "BED" in lv and imgs:
            b = _half(scene, "BED")
            bc = _centres(scene, "BED")[0]
            names = ", ".join(imgs)
            notes.append(
                f"BED ({scene.material(int(scene.indices_of('BED')[0]))} "
                f"{2 * b['dx']:g} x {2 * b['dy']:g} x {2 * b['dz']:g} mm at "
                f"y = {bc[1]:g} mm) overlaps the {names} image box (F-PET9); "
                "where they overlap the sections show the image (navigator bypass); the 3D "
                "view shows BED"
            )
        state["_footnote"] = "; ".join(notes) + "."
        back_note = ""
        bsec = [x for x in state["sections"] if x["spec"]["name"] == "crystal_back"]
        if bsec and "BACK" in lv:
            seen = sorted(
                {
                    f"{k[0]} ({k[1]})"
                    for k in (bsec[0]["keys"][i] for i in np.unique(bsec[0]["labels"]))
                }
            )
            cyl = _half(scene, "cylindricalPET") if "cylindricalPET" in lv else None
            back_note = (
                " The plane behind the crystals lies inside the head box and BACK, "
                f"yet Geant4 locates only {', '.join(seen)} there"
                + (
                    f": it is outside cylindricalPET (r {cyl['rmin']:g}-{cyl['rmax']:g} mm), "
                    "from which the head protrudes (F-PET1), and BACK is outside its "
                    "mother crystal (F-PET2)."
                    if cyl
                    else "."
                )
            )
        state["_block_footnote"] = (
            "Close-up sections at 0.02 mm sampling; each square is one LSO touchable."
            + back_note
        )
        state["_comparison_note"] = (
            "Both panels: G4Navigator samples at 0.1 mm,\nidentical axis limits."
        )
    elif key.startswith("spect"):
        heads = _centres(scene, "SPECThead")
        ph = _pinholes(scene)
        gap_note = _pixel_gap_note(scene)
        state["_crystal_footnote"] = (
            f"NaI pixel {_box_text(scene, 'pixel')}, "
            f"{len(scene.indices_of('pixel')) // len(scene.indices_of('module'))} per "
            f"module, {len(scene.indices_of('module')) // len(heads)} modules per head; "
            "Plastic between pixels; the panel frames one module with a 3 mm margin."
        )
        if len(ph):
            ror = float(np.abs(ph[:, 0]).min())
            state["extra"]["ror_note"] = (
                f"; pinhole keel centre at |x| = {ror:g} mm (ROR)"
            )
            state["_footnote"] = (
                f"Head centres at x = {', '.join(f'{x:g}' for x in heads[:, 0])} mm; "
                f"{len(ph) // len(heads)} pinhole(s) per head; NaI pixel "
                f"{_box_text(scene, 'pixel')} ({len(scene.indices_of('pixel'))} touchables). "
                "As-written overlaps (F-SP1/2: cones and Vacuum carriers protruding) "
                "appear as the navigator resolves them." + gap_note
            )
            state["_pinhole_footnote"] = (
                "Air (pale blue) inside Tungsten: the pinhole cones and keel; "
                "sampling 0.025 / 0.02 / 0.004 mm."
                + (
                    " The near-white slivers beside the rotated tungsten inserts are "
                    "Vacuum, located in the carrier boxes collimatorhole*r1 (F-SP2)."
                    if any(
                        n.endswith("r1") for n in lv if n.startswith("collimatorhole")
                    )
                    else ""
                )
            )
        else:
            sph = [n for n in lv if scene.opengate_type(n) == "SphereVolume"]
            state["extra"]["ror_note"] = f"; head centre at x = {heads[0, 0]:g} mm"
            state["_footnote"] = (
                f"No collimator volume; NaI pixel {_box_text(scene, 'pixel')} "
                f"({len(scene.indices_of('pixel'))} touchables)"
                + (
                    f"; {sph[0]}: {_half(scene, sph[0])['rmax']:g} mm radius "
                    f"{scene.material(scene.indices_of(sph[0])[0])} sphere"
                    if sph
                    else ""
                )
                + "."
                + gap_note
            )
    elif key == "ct":
        det = _half(scene, "pixel")
        state["_footnote"] = (
            f"Sensitive 'pixel' Silicon {2 * det['dx']:g} x {2 * det['dy']:g} x "
            f"{2 * det['dz']:g} mm (extent: full, one box). Phantom boxes are Vacuum "
            "(setMaterial absent, SH-4); the image protrudes from 'Phantom' (F-CT3)."
        )
        state["_phantom_footnote"] = (
            "Outlines: Phantom_rotate, Phantom and the MOUSE image G4Box as "
            "placed (global rotations recorded by the hook); the image half-length "
            f"exceeds 'Phantom' by {_half(scene, 'MOUSE')['dz'] - _half(scene, 'Phantom')['dz']:.3f} mm "
            "at each end (F-CT3)."
        )


# ----------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--configs", nargs="*", default=list(TARGETS), help="keys to render"
    )
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output directory")
    ap.add_argument(
        "--cache",
        type=Path,
        default=None,
        help="directory for the recorded scenes (default <out>/../.g4scene_cache "
        "is NOT used: default is a temporary directory under the system temp)",
    )
    ap.add_argument("--reuse-cache", action="store_true", help="do not run Geant4")
    ap.add_argument("--no-overview", action="store_true")
    ap.add_argument("--list", action="store_true", help="list the keys and exit")
    args = ap.parse_args(argv)
    if args.list:
        for k, t in TARGETS.items():
            print(f"{k:22s} {t.config}  ({t.title})")
        return 0
    unknown = [k for k in args.configs if k not in TARGETS]
    if unknown:
        ap.error(f"unknown keys {unknown}; use --list")
    if args.cache is None:
        import tempfile

        args.cache = Path(tempfile.gettempdir()) / "inveon_g4scene_cache"
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    states: dict[str, dict[str, Any]] = {}
    report: dict[str, Any] = {}
    main_3d: dict[str, Path] = {}
    for key in args.configs:
        t = TARGETS[key]
        print(f"[{key}] extracting {t.config}", flush=True)
        state = extract(t, args.cache, reuse=args.reuse_cache)
        resolve_image_sections(state)
        annotate(key, state)
        print(f"[{key}] rendering", flush=True)
        files = t.views(state, out, key)
        files += SECTION_RENDERERS[key](state, out, key)
        main_3d[key] = out / f"{key}_3d.png"
        states[key] = state
        report[key] = {
            "config": t.config,
            "touchables": len(state["nodes"]["parent"]),
            "by_logical_volume": Scene(state).count_by_lv(),
            "not_drawn_3d": state.get("_skipped", []),
            "subtractions": {
                lv: subtraction_kind(s)
                for lv, s in state["solids"].items()
                if s.get("type") == "G4SubtractionSolid"
            },
            "files": {f: int(sz) for f, sz in files},
        }
        for f, sz in files:
            print(f"    {f}: {sz / 1e6:.2f} MB")
    if "pet_v1_1" in states and "pet_archive_2012_07" in states:
        f, sz = pet_comparison(states, out)
        report["pet_comparison"] = {f: sz}
        print(f"    {f}: {sz / 1e6:.2f} MB")
    if not args.no_overview and len(main_3d) > 1:
        f, sz = overview(main_3d, {k: TARGETS[k].title for k in main_3d}, out)
        report["overview"] = {f: sz}
        print(f"    {f}: {sz / 1e6:.2f} MB")
    (args.cache / "render_report.json").write_text(
        json.dumps(report, indent=2, default=str), encoding="utf-8"
    )
    print(f"report: {args.cache / 'render_report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
