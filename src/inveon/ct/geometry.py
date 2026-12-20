"""CT geometry (specification CT-1, CT-3; decision D-007).

Legacy detector tree (``125MMCTScanner.mac:9-60``)::

    world (Air, 1500^3)
    └── CTscanner  Air      101.376 x 67.584 x 1   at z = +125
        └── module Silicon  101.376 x 67.584 x 1
            └── cluster Air  10.1376 x 6.7584 x 1   (F-CT1: mm where module is cm)
                └── pixel Silicon 0.033 x 0.033 x 1, cubicArray 3072 x 2048,
                    pitch 0.033 -> the array is 101.376 x 67.584, ten times
                    wider than its mother `cluster`; attachCrystalSD

What Geant4 transports in that tree (navigation rules, ``G4Navigator`` /
``G4NormalNavigation``/``G4VoxelNavigation``: a point is located by
descending only into the daughters of the current volume; a step inside a
volume is limited by that volume's own boundary and its daughters, never by
the boundary of its mother):

1. Outside the cluster footprint (|x| > 5.0688 or |y| > 3.3792 for the
   125 mm detector) a photon entering ``CTscanner`` is located in
   ``module`` (same size as ``CTscanner``), whose only daughter is
   ``cluster``. Pixels outside the cluster are daughters of ``cluster`` and
   are never found by a point located in ``module``: the material is the
   **module Silicon, 1 mm, insensitive** (``module`` has no SD).
2. Inside the cluster footprint, the point is located in ``cluster`` and
   then in the pixel containing it. The 0.033-mm pixels tile the cluster
   completely (gapless, same 1 mm thickness), so no cluster Air is ever
   traversed there: the material is **pixel Silicon, sensitive**.
3. Edge pixels are cut by the cluster boundary (125 mm detector: x edge at
   153.6 pitches from the centre, so pixel columns ix = 1382 and 1689 lie 0.6
   inside / 0.4 outside; y edge at 102.4 pitches, rows iy = 921 and 1126 lie
   0.4 inside / 0.6 outside). A track *inside* such a pixel is limited only by
   the pixel boundary and may continue in the protruding part (outside the
   cluster, overlapping ``module``) while still being in the sensitive pixel;
   a track arriving from outside the cluster footprint never enters it. The
   protruding parts are therefore sensitive only for tracks (secondary
   electrons, scattered photons) that started inside the cluster footprint.
   Same for the 165 mm detector (cluster half-width 204.8 pitches: columns
   and rows 1843 and 2252 are cut 0.8 inside / 0.2 outside).

Port, ``extent: as_written`` (the shipped macro, ``configs/ct/as_shipped.yaml``;
D-007): the same tree, with the pixel
array replaced by **one** sensitive Silicon box named ``pixel`` of exactly the
cluster footprint (cluster x, cluster y, pixel thickness) placed in
``cluster``. Items 1 and 2 are reproduced exactly; item 3 is not: the
protruding parts of the edge pixels do not exist in the port (they are the
module Silicon, insensitive), so energy carried by a secondary out of the
cluster footprint is lost in the port while legacy Geant4 would have scored
it in the edge pixel up to 0.4 (0.6, 0.2) pitch = 13.2 (19.8, 6.6) µm beyond
the footprint. The material seen by every photon at every (x, y) is identical
(Silicon everywhere). Residual ambiguity: Geant4's behaviour for the
protruding daughters is undefined in principle (overlap with the mother);
the description above is what the navigator does for a well-formed history,
and whether GATE 6.1 could build 6.3 M placements at all is not known.

Port, ``extent: full`` (model default by owner decision D-007, 2026-12-20;
a deliberate deviation from the shipped macro): ``CTscanner`` → ``module``
→ ``pixel`` where ``pixel`` is a sensitive Silicon box of the full array
size (nx·px × ny·py × thickness, equal to the module) and ``cluster`` is
not built (with the cluster present the full array could not be reached,
item 1). The whole 101.376 × 67.584 mm area is sensitive.

Phantom tree (``inveonCT.mac:49-68``, ``voxelized_NEMA.mac``)::

    world
    └── Phantom_rotate box 100^3, rotation +90° about Y, material unset → Vacuum
        └── Phantom    box 40 x 40 x 80, rotation +30° about Z, unset → Vacuum
            └── MOUSE  regularMatrix 330 x 330 x 768 @ 0.105771 mm
                       labels NEMA_translate.map: 0 Air, 1 Polyethylene

The image (81.232 mm along its z) protrudes 0.616 mm from ``Phantom`` at
both ends (F-CT3). OpenGATE 10.1.2 accepts an image larger than its mother
(no error; reported by the overlap check), so the tree is built as written;
navigation of the protruding slabs follows the same rule as item 3 above
(entered only from inside the image). In the legacy image the protruding
slices hold 581 Polyethylene voxels (slices 762-764 at the +z end, none at
the -z end), measured by the port when converting.

``phantom.type: test_object`` places an analytic cylinder or box in the
world instead of the legacy phantom. It is a **validation test object, not
part of the legacy model**.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from inveon.core.configuration import ConfigError
from inveon.core.geometry import add_box, add_tube, apply_placement
from inveon.core.legacy import find_legacy_dir
from inveon.phantoms.voxel_io import (
    label_to_material_list,
    read_gate_ascii_image,
    read_label_material_table,
    write_metaimage,
)

from .config import CTConfig, DetectorConfig, PhantomConfig, VoxelPhantomConfig

__all__ = [
    "PIXEL_VOLUME",
    "PreparedImage",
    "VolumeSpec",
    "build_ct_geometry",
    "build_detector",
    "build_phantom",
    "detector_volume_specs",
    "phantom_volume_specs",
    "prepare_voxel_image",
    "resolve_legacy_path",
    "sensitive_half_extent_mm",
]

log = logging.getLogger(__name__)

#: Name of the sensitive volume standing for the pixel array (legacy name).
PIXEL_VOLUME = "pixel"


@dataclass(frozen=True)
class VolumeSpec:
    """A volume of the ported tree (pure data, testable without Geant4)."""

    name: str
    mother: str
    solid: str
    size_mm: tuple[float, ...]
    translation_mm: tuple[float, float, float]
    rotation: tuple[tuple[float, float, float], float] | None
    material: str | None  # None = legacy default Vacuum
    sensitive: bool = False


# --------------------------------------------------------------------- detector
def sensitive_half_extent_mm(det: DetectorConfig) -> tuple[float, float]:
    """Half sizes (x, y) of the sensitive region in the detector frame."""
    if det.extent == "as_written":
        return (0.5 * det.cluster_size_mm[0], 0.5 * det.cluster_size_mm[1])
    nx, ny, _ = det.pixel_repeat
    return (0.5 * nx * det.pixel_pitch_mm[0], 0.5 * ny * det.pixel_pitch_mm[1])


def detector_volume_specs(det: DetectorConfig) -> list[VolumeSpec]:
    """Ported detector tree for ``det.extent`` (see module docstring)."""
    zero = (0.0, 0.0, 0.0)
    specs = [
        VolumeSpec(
            "CTscanner",
            "world",
            "box",
            det.scanner_size_mm,
            det.scanner_translation_mm,
            None,
            det.scanner_material,
        ),
        VolumeSpec(
            "module",
            "CTscanner",
            "box",
            det.module_size_mm,
            zero,
            None,
            det.module_material,
        ),
    ]
    thickness = det.pixel_size_mm[2]
    if det.extent == "as_written":
        if thickness > det.cluster_size_mm[2]:
            raise ValueError("pixel thicker than cluster")
        specs.append(
            VolumeSpec(
                "cluster",
                "module",
                "box",
                det.cluster_size_mm,
                zero,
                None,
                det.cluster_material,
            )
        )
        size = (det.cluster_size_mm[0], det.cluster_size_mm[1], thickness)
        specs.append(
            VolumeSpec(
                PIXEL_VOLUME,
                "cluster",
                "box",
                size,
                zero,
                None,
                det.pixel_material,
                True,
            )
        )
    elif det.extent == "full":
        hx, hy = sensitive_half_extent_mm(det)
        size = (2 * hx, 2 * hy, thickness)
        if (
            size[0] > det.module_size_mm[0] + 1e-9
            or size[1] > det.module_size_mm[1] + 1e-9
        ):
            raise ValueError("full pixel array larger than the module")
        specs.append(
            VolumeSpec(
                PIXEL_VOLUME,
                "module",
                "box",
                size,
                zero,
                None,
                det.pixel_material,
                True,
            )
        )
    else:  # pragma: no cover - validated in config
        raise ValueError(det.extent)
    return specs


def _build_specs(sim: Any, specs: list[VolumeSpec]) -> dict[str, Any]:
    out = {}
    for s in specs:
        if s.solid == "box":
            out[s.name] = add_box(
                sim,
                s.name,
                s.size_mm,
                mother=s.mother,
                translation_mm=s.translation_mm,
                rotation=s.rotation,
                material=s.material,
            )
        elif s.solid == "tube":
            rmax, height = s.size_mm
            out[s.name] = add_tube(
                sim,
                s.name,
                0.0,
                rmax,
                height,
                mother=s.mother,
                translation_mm=s.translation_mm,
                rotation=s.rotation,
                material=s.material,
            )
        else:  # pragma: no cover
            raise ValueError(s.solid)
    return out


def build_detector(sim: Any, det: DetectorConfig) -> dict[str, Any]:
    """Add the detector volumes to ``sim``; returns ``{name: volume}``."""
    return _build_specs(sim, detector_volume_specs(det))


# --------------------------------------------------------------------- phantom
def phantom_volume_specs(ph: PhantomConfig) -> list[VolumeSpec]:
    """Box volumes of the phantom tree (the image itself is added separately)."""
    if ph.type == "none":
        return []
    if ph.type == "test_object":
        t = ph.test_object
        assert t is not None
        rot = t.rotation.as_tuple() if t.rotation else None
        if t.shape == "cylinder":
            return [
                VolumeSpec(
                    "test_object",
                    "world",
                    "tube",
                    (t.radius_mm, t.height_mm),
                    t.translation_mm,
                    rot,
                    t.material,
                )
            ]  # type: ignore[arg-type]
        return [
            VolumeSpec(
                "test_object",
                "world",
                "box",
                t.size_mm,
                t.translation_mm,
                rot,
                t.material,
            )
        ]  # type: ignore[arg-type]
    assert (
        ph.rotate_box_size_mm
        and ph.box_size_mm
        and ph.rotate_rotation
        and ph.box_rotation
    )
    return [
        VolumeSpec(
            "Phantom_rotate",
            "world",
            "box",
            ph.rotate_box_size_mm,
            (0.0, 0.0, 0.0),
            ph.rotate_rotation.as_tuple(),
            ph.rotate_material,
        ),
        VolumeSpec(
            "Phantom",
            "Phantom_rotate",
            "box",
            ph.box_size_mm,
            (0.0, 0.0, 0.0),
            ph.box_rotation.as_tuple(),
            ph.box_material,
        ),
    ]


def resolve_legacy_path(path: str, legacy_dir: str | os.PathLike | None = None) -> Path:
    """Absolute path, or relative to ``legacy_dir`` / ``$INVEON_LEGACY_DIR`` /
    the repository's extracted ``legacy/inveon`` (:func:`find_legacy_dir`)."""
    p = Path(path)
    if p.is_absolute():
        return p
    root, _ = find_legacy_dir(legacy_dir)
    if root is None:
        raise ConfigError(
            f"{path!r} is relative to the legacy archive; set INVEON_LEGACY_DIR to the "
            "extracted inveon/ directory (see tools/fetch_legacy.py)"
        )
    return Path(root) / p


@dataclass(frozen=True)
class PreparedImage:
    """A legacy ASCII phantom converted to MetaImage (cache)."""

    mhd_path: Path
    ascii_path: Path
    label_table_path: Path
    voxel_materials: list[list[Any]]
    summary: dict[str, Any]


def prepare_voxel_image(
    vox: VoxelPhantomConfig,
    *,
    legacy_dir: str | os.PathLike | None = None,
    cache_dir: str | os.PathLike | None = None,
    protrusion_box_mm: tuple[float, float, float] | None = None,
) -> PreparedImage:
    """Convert the legacy ASCII image to MetaImage on demand (cached).

    The cache directory holds ``<stem>.mhd/.raw`` and ``<stem>.json`` (the
    conversion summary, with the input size and mtime used as cache key).
    The image centre is placed at the origin of the mother (GATE v7.0
    ``GateVImageVolume``: no iso-centre set → placement translation 0).
    ``protrusion_box_mm`` (the mother box size) adds to the summary the
    count of non-zero voxels lying outside the mother (F-CT3).
    """
    ascii_path = resolve_legacy_path(vox.image, legacy_dir)
    table_path = resolve_legacy_path(vox.label_table, legacy_dir)
    if not ascii_path.is_file():
        raise ConfigError(f"voxel phantom not found: {ascii_path}")
    table = read_label_material_table(table_path)
    cdir = Path(
        cache_dir if cache_dir is not None else vox.cache_dir or "cache"
    ).resolve()
    cdir.mkdir(parents=True, exist_ok=True)
    stem = ascii_path.name.replace(".raw", "").replace(".", "_")
    mhd = cdir / f"{stem}.mhd"
    meta = cdir / f"{stem}.json"
    st = ascii_path.stat()
    key = {"input": str(ascii_path), "size": st.st_size, "mtime_ns": st.st_mtime_ns}
    if mhd.is_file() and meta.is_file():
        summary = json.loads(meta.read_text(encoding="utf-8"))
        if summary.get("cache_key") == key:
            log.info("using cached phantom image %s", mhd)
            return PreparedImage(
                mhd, ascii_path, table_path, label_to_material_list(table), summary
            )
    img = read_gate_ascii_image(ascii_path)
    unknown = set(img.value_histogram()) - set(table)
    if unknown:
        raise ValueError(
            f"{ascii_path}: labels {sorted(unknown)} missing from {table_path}"
        )
    write_metaimage(mhd, img.data, img.spacing_mm)
    summary: dict[str, Any] = {
        "cache_key": key,
        "shape_xyz": list(img.shape_xyz),
        "spacing_mm": list(img.spacing_mm),
        "extent_mm": list(img.extent_mm),
        "histogram": {str(k): v for k, v in img.value_histogram().items()},
        "labels": {str(k): v for k, v in table.items()},
    }
    if protrusion_box_mm is not None:
        summary["protrusion"] = _protrusion(img.data, img.spacing_mm, protrusion_box_mm)
    meta.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return PreparedImage(
        mhd, ascii_path, table_path, label_to_material_list(table), summary
    )


def _protrusion(
    data: np.ndarray,
    spacing: tuple[float, float, float],
    box: tuple[float, float, float],
) -> dict[str, Any]:
    """Non-zero voxels whose extent reaches outside a centred mother box."""
    out: dict[str, Any] = {}
    nz, ny, nx = data.shape
    masks = []
    for axis, n in zip((2, 1, 0), (nx, ny, nz), strict=True):
        d = spacing[2 - axis]
        lo = (np.arange(n) - n / 2) * d
        hi = lo + d
        half = 0.5 * box[2 - axis]
        masks.append((hi > half) | (lo < -half))
    mx, my, mz = masks
    sel = mz[:, None, None] | my[None, :, None] | mx[None, None, :]
    out["outside_voxels"] = int(sel.sum())
    out["outside_nonzero_voxels"] = int(np.count_nonzero(data[sel]))
    out["outside_slices_z"] = [int(k) for k in np.where(mz)[0]]
    return out


def build_phantom(
    sim: Any, ph: PhantomConfig, image: PreparedImage | None = None
) -> dict[str, Any]:
    """Add the phantom tree (or test object) to ``sim``."""
    vols = _build_specs(sim, phantom_volume_specs(ph))
    if ph.type == "voxel":
        if image is None:
            raise ValueError("voxel phantom needs a prepared image")
        img = sim.add_volume("Image", "MOUSE")
        img.image = str(image.mhd_path)
        img.voxel_materials = image.voxel_materials
        apply_placement(img, mother="Phantom", material=image.voxel_materials[0][2])
        vols["MOUSE"] = img
    return vols


def build_ct_geometry(
    sim: Any, cfg: CTConfig, image: PreparedImage | None = None
) -> dict[str, Any]:
    """Detector + phantom; returns all created volumes by name."""
    vols = build_detector(sim, cfg.detector)
    vols.update(build_phantom(sim, cfg.phantom, image))
    return vols
