"""PET phantoms (specification PET-5, F-PH1, F-PET8, F-PET9; task I-90).

Every phantom is reproduced **as written** in its legacy macro: same volume
names, mothers, insertion order, solids, translations and materials,
including the anomalies

* **F-PH1** (``NEMAIQ_part1.mac``): world-level siblings overlapping each
  other (``upper``/``upper_top``/``water_cylinder``/``air_cylinder``, the five
  ``lower_hole*`` and ``lower_bottom``), the daughter ``lower`` placed in the
  *bore* of the hollow tube ``Body`` (it lies wholly outside its mother's
  solid), and the swapped materials (``water_cylinder`` is Air,
  ``air_cylinder`` is Water). **Not validated** (D-006).
* **F-PET8** (``NEMA_NU_4_RAT_F18_500m.mac``): the hole is at y = +17.5 while
  the source is at y = -17.5 (the source is in solid polyethylene).
* **F-PET9**: the voxelised eppen phantom (43.6 x 43.6 x 49.5 mm) and the
  mouse/rat/IQ phantoms overlap the ``BED`` box.

Numbers are :class:`~inveon.pet.constants.Cited` constants (``file:line``)
registered in :data:`inveon.pet.constants.CITATIONS`, so the ``legacy``
test checks them against the archive.

``cube`` is not a legacy phantom: it is the 10 mm acrylic holder of the
paper sensitivity protocol (configs/pet/paper), built from the legacy
``Plastic`` material (C5H8O2, 1.18 g/cm3 = PMMA).
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from inveon.core.geometry import add_box, add_tube
from inveon.pet.constants import _c

from .voxel_io import (
    ascii_to_metaimage,
    label_to_material_list,
    read_label_material_table,
)

__all__ = [
    "PHANTOM_VOLUMES",
    "TubeSpec",
    "build_pet_phantom",
    "convert_cached",
    "phantom_volume_specs",
    "sha256_file",
]

log = logging.getLogger(__name__)

MOUSE = "PET/mac/NEMA_NU_4_MOUSE.mac"
MOUSE_F18 = "PET/mac/NEMA_NU_4_MOUSE_F18_250m.mac"
RAT = "PET/mac/NEMA_NU_4_RAT.mac"
RAT_F18 = "PET/mac/NEMA_NU_4_RAT_F18_500m.mac"
IQ1 = "PET/mac/NEMAIQ_part1.mac"


@dataclass(frozen=True)
class TubeSpec:
    """One legacy ``cylinder`` volume (full height, mm)."""

    name: str
    mother: str
    rmin_mm: float
    rmax_mm: float
    height_mm: float
    translation_mm: tuple[float, float, float]
    material: str


def _tube(key: str, name: str, mother: str, rmin, rmax, h, t, mat, cites) -> TubeSpec:
    """Register the cited numbers of one tube and return its spec.

    ``cites`` = (rmax_line, rmin_line, height_line, translation_line or None,
    material_line), each ``(file:line, text)``.
    """
    rl, nl, hl, tl, ml = cites
    _c(f"{key}.{name}.rmax_mm", rmax, *rl)
    _c(f"{key}.{name}.rmin_mm", rmin, *nl)
    _c(f"{key}.{name}.height_mm", h, *hl)
    if tl is not None:
        _c(f"{key}.{name}.translation_mm", t, *tl)
    _c(f"{key}.{name}.material", mat, *ml)
    return TubeSpec(name, mother, rmin, rmax, h, t, mat)


def _f(path: str, line: int, text: str) -> tuple[str, str]:
    return (f"{path}:{line}", text)


_O = (0.0, 0.0, 0.0)

# ------------------------------------------------------------- NEMA NU-4 mouse
_MOUSE = (
    _tube(
        "mouse", "Phantom", "world", 0.0, 12.5, 70.0, _O, "Polyethylene",
        (_f(MOUSE, 18, "setRmax 12.5 mm"), _f(MOUSE, 19, "setRmin 0. mm"),
         _f(MOUSE, 20, "setHeight 70 mm"), None, _f(MOUSE, 21, "setMaterial Polyethylene")),
    ),
    _tube(
        "mouse", "Hole", "Phantom", 0.0, 1.6, 70.0, (0.0, -10.0, 0.0), "Air",
        (_f(MOUSE, 28, "setRmax 1.6 mm"), _f(MOUSE, 29, "setRmin 0. mm"),
         _f(MOUSE, 30, "setHeight 70 mm"), _f(MOUSE, 33, "setTranslation 0 -10 0 mm"),
         _f(MOUSE, 31, "setMaterial Air")),
    ),
    _tube(
        "mouse", "Line", "Hole", 0.0, 1.6, 60.0, _O, "Water",
        (_f(MOUSE, 39, "setRmax 1.6 mm"), _f(MOUSE, 40, "setRmin 0. mm"),
         _f(MOUSE, 41, "setHeight 60 mm"), None, _f(MOUSE, 42, "setMaterial Water")),
    ),
)  # fmt: skip

_MOUSE_F18 = (
    _tube(
        "mouse_f18", "Phantom", "world", 0.0, 12.5, 70.0, _O, "Polyethylene",
        (_f(MOUSE_F18, 18, "setRmax 12.5 mm"), _f(MOUSE_F18, 19, "setRmin 0. mm"),
         _f(MOUSE_F18, 20, "setHeight 70 mm"), None,
         _f(MOUSE_F18, 21, "setMaterial Polyethylene")),
    ),
    _tube(
        "mouse_f18", "Hole", "Phantom", 0.0, 1.6, 70.0, (0.0, -10.0, 0.0), "Air",
        (_f(MOUSE_F18, 27, "setRmax 1.6 mm"), _f(MOUSE_F18, 28, "setRmin 0. mm"),
         _f(MOUSE_F18, 29, "setHeight 70 mm"),
         _f(MOUSE_F18, 32, "setTranslation 0 -10 0 mm"),
         _f(MOUSE_F18, 30, "setMaterial Air")),
    ),
    _tube(
        "mouse_f18", "Line", "Hole", 0.0, 1.6, 60.0, _O, "Water",
        (_f(MOUSE_F18, 37, "setRmax 1.6 mm"), _f(MOUSE_F18, 38, "setRmin 0. mm"),
         _f(MOUSE_F18, 39, "setHeight 60 mm"), None,
         _f(MOUSE_F18, 40, "setMaterial Water")),
    ),
)  # fmt: skip

# --------------------------------------------------------------- NEMA NU-4 rat
_RAT = (
    _tube(
        "rat", "Phantom", "world", 0.0, 25.0, 150.0, _O, "Polyethylene",
        (_f(RAT, 18, "setRmax 25 mm"), _f(RAT, 19, "setRmin 0. mm"),
         _f(RAT, 20, "setHeight 150 mm"), None, _f(RAT, 21, "setMaterial Polyethylene")),
    ),
    _tube(
        "rat", "Hole", "Phantom", 0.0, 1.6, 150.0, (17.5, 0.0, 0.0), "Air",
        (_f(RAT, 28, "setRmax 1.6 mm"), _f(RAT, 29, "setRmin 0. mm"),
         _f(RAT, 30, "setHeight 150 mm"), _f(RAT, 34, "setTranslation 17.5 0 0 mm"),
         _f(RAT, 31, "setMaterial Air")),
    ),
)  # fmt: skip

_RAT_F18 = (
    _tube(
        "rat_f18", "Phantom", "world", 0.0, 25.0, 150.0, _O, "Polyethylene",
        (_f(RAT_F18, 18, "setRmax 25 mm"), _f(RAT_F18, 19, "setRmin 0. mm"),
         _f(RAT_F18, 20, "setHeight 150 mm"), None,
         _f(RAT_F18, 21, "setMaterial Polyethylene")),
    ),
    _tube(
        "rat_f18", "Hole", "Phantom", 0.0, 1.6, 150.0, (0.0, 17.5, 0.0), "Air",
        (_f(RAT_F18, 28, "setRmax 1.6 mm"), _f(RAT_F18, 29, "setRmin 0. mm"),
         _f(RAT_F18, 30, "setHeight 150 mm"),
         _f(RAT_F18, 34, "setTranslation -0 17.5 0 mm"),
         _f(RAT_F18, 31, "setMaterial Air")),
    ),
    _tube(
        "rat_f18", "Line", "Hole", 0.0, 1.6, 140.0, _O, "Water",
        (_f(RAT_F18, 39, "setRmax 1.6 mm"), _f(RAT_F18, 40, "setRmin 0. mm"),
         _f(RAT_F18, 41, "setHeight 140 mm"), None,
         _f(RAT_F18, 42, "setMaterial Water")),
    ),
)  # fmt: skip


# ------------------------------------------------------------------ NEMA IQ
def _iq(name, mother, rmin, rmax, h, t, mat, lines, ttext):
    """``lines`` = (rmax, rmin, height, translation or None, material) line numbers."""
    rl, nl, hl, tl, ml = lines
    return _tube(
        "nemaiq", name, mother, rmin, rmax, h, t, mat,
        (_f(IQ1, rl, f"setRmax {_fmt(rmax)}"), _f(IQ1, nl, f"setRmin {_fmt(rmin)}"),
         _f(IQ1, hl, f"setHeight {_fmt(h)}"),
         None if tl is None else _f(IQ1, tl, ttext),
         _f(IQ1, ml, f"setMaterial {mat}")),
    )  # fmt: skip


def _fmt(x: float) -> str:
    return f"{x:g}"


_NEMAIQ = (
    _iq("Body", "world", 15.0, 16.75, 56.0, _O, "Polyethylene", (10, 11, 12, None, 13), None),
    _iq("upper", "world", 0.0, 15.0, 30.0, (0.0, 0.0, 10.0), "Air",
        (21, 22, 23, 27, 24), "setTranslation 0 0 10 mm"),
    _iq("upper_top", "world", 0.0, 15.0, 3.0, (0.0, 0.0, 23.5), "Polyethylene",
        (33, 34, 35, 39, 36), "setTranslation 0 0 23.5 mm"),
    _iq("water_cylinder", "world", 0.0, 4.0, 14.0, (0.0, -7.0, 14.5), "Air",
        (45, 46, 47, 51, 48), "setTranslation 0 -7 14.5 mm"),
    _iq("air_cylinder", "world", 0.0, 4.0, 14.0, (0.0, 7.0, 14.5), "Water",
        (58, 59, 60, 64, 61), "setTranslation 0 7 14.5 mm"),
    _iq("lower", "Body", 0.0, 15.0, 23.0, (0.0, 0.0, -16.5), "Polyethylene",
        (71, 72, 73, 77, 74), "setTranslation 0 0 -16.5 mm"),
    _iq("lower_hole1", "world", 0.0, 1.5, 20.0, (0.0, 7.0, -15.0), "Air",
        (84, 85, 86, 90, 87), "setTranslation 0 7 -15 mm"),
    _iq("lower_hole2", "world", 0.0, 2.0, 20.0, (6.6574, 2.1631, -15.0), "Air",
        (96, 97, 98, 102, 99), "setTranslation 6.6574 2.1631 -15 mm"),
    _iq("lower_hole3", "world", 0.0, 2.5, 20.0, (4.1145, -5.6631, -15.0), "Air",
        (108, 109, 110, 114, 111), "setTranslation 4.1145 -5.6631 -15 mm"),
    _iq("lower_hole4", "world", 0.0, 0.5, 20.0, (-4.1145, -5.6631, -15.0), "Air",
        (121, 122, 123, 127, 124), "setTranslation -4.1145 -5.6631 -15 mm"),
    _iq("lower_hole5", "world", 0.0, 1.0, 20.0, (-6.6574, 2.1631, -15.0), "Air",
        (133, 134, 135, 139, 136), "setTranslation -6.6574 2.1631 -15 mm"),
    _iq("lower_bottom", "world", 0.0, 10.0, 3.0, (0.0, 0.0, -26.5), "Air",
        (146, 147, 148, 152, 149), "setTranslation 0 0 -26.5 mm"),
    _iq("bottom", "world", 0.0, 16.75, 5.0, (0.0, 0.0, -30.5), "Polyethylene",
        (156, 157, 158, 162, 159), "setTranslation 0 0 -30.5 mm"),
)  # fmt: skip

#: phantom type -> tube specs in legacy insertion order.
PHANTOM_VOLUMES: dict[str, tuple[TubeSpec, ...]] = {
    "nema_nu4_mouse": _MOUSE,
    "nema_nu4_mouse_f18_250m": _MOUSE_F18,
    "nema_nu4_rat": _RAT,
    "nema_nu4_rat_f18_500m": _RAT_F18,
    "nemaiq": _NEMAIQ,
}

EPPEN_PHANTOM_MAC = "PET/mac/voxelized_eppen_phantom.mac"
_c("eppen.volume_name", "eppen", f"{EPPEN_PHANTOM_MAC}:4", "daughters/name eppen")
EPPEN_TRANSLATION_MM = _c(
    "eppen.translation_mm", _O, f"{EPPEN_PHANTOM_MAC}:11", "setTranslation 0 0 0 cm"
)


def phantom_volume_specs(phantom_type: str) -> tuple[TubeSpec, ...]:
    """Analytic volume specs of a phantom type (empty for voxel/none/cube)."""
    return PHANTOM_VOLUMES.get(phantom_type, ())


def sha256_file(path: str | Path, chunk: int = 1 << 22) -> str:
    """SHA-256 of a file (streamed)."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def convert_cached(
    ascii_path: str | Path,
    cache_dir: str | Path,
    stem: str,
    centre_mm: tuple[float, float, float] = _O,
) -> tuple[Path, dict[str, Any]]:
    """Convert a GATE ASCII image to MetaImage in ``cache_dir`` (reused if current).

    The conversion is skipped when ``<stem>.json`` exists and records the same
    input SHA-256 and centre. Returns ``(mhd_path, summary)``; the summary is
    that of :func:`inveon.phantoms.voxel_io.ascii_to_metaimage` plus
    ``input_sha256``. Converted data are never committed (D-010).
    """
    src = Path(ascii_path)
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    mhd = cache / f"{stem}.mhd"
    meta = cache / f"{stem}.json"
    digest = sha256_file(src)
    if meta.is_file() and mhd.is_file():
        old = json.loads(meta.read_text(encoding="utf-8"))
        if old.get("input_sha256") == digest and old.get("centre_mm") == list(
            centre_mm
        ):
            log.info("reusing converted image %s", mhd)
            return mhd, old
    summary = ascii_to_metaimage(src, mhd, centre_mm=centre_mm)
    summary["input_sha256"] = digest
    summary["histogram"] = {str(k): v for k, v in summary["histogram"].items()}
    meta.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return mhd, summary


def build_pet_phantom(
    sim: Any,
    phantom: Any,
    *,
    legacy_dir: Path | None = None,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Add the phantom volumes of a :class:`~inveon.pet.config.PhantomConfig`.

    Returns ``{"volumes": [...names...], "input_files": [...], "conversion": ...}``.
    """
    info: dict[str, Any] = {"volumes": [], "input_files": [], "conversion": None}
    typ = phantom.type
    if typ == "none":
        return info
    if typ in PHANTOM_VOLUMES:
        for t in PHANTOM_VOLUMES[typ]:
            add_tube(
                sim,
                t.name,
                t.rmin_mm,
                t.rmax_mm,
                t.height_mm,
                mother=t.mother,
                translation_mm=t.translation_mm,
                material=t.material,
            )
            info["volumes"].append(t.name)
        return info
    if typ == "cube":
        add_box(
            sim,
            "cube",
            phantom.size_mm,
            translation_mm=phantom.translation_mm,
            material=phantom.material,
        )
        info["volumes"].append("cube")
        return info
    if typ == "eppen_voxel":
        if legacy_dir is None or cache_dir is None:
            raise ValueError("eppen_voxel phantom needs legacy_dir and cache_dir")
        img = Path(legacy_dir) / phantom.image
        table = Path(legacy_dir) / phantom.label_table
        mhd, summary = convert_cached(
            img, cache_dir, "eppen_phantom", phantom.translation_mm
        )
        labels = read_label_material_table(table)
        vol = sim.add_volume("Image", "eppen")
        vol.image = str(mhd)
        vol.mother = "world"
        vol.translation = list(phantom.translation_mm)
        vol.material = "Vacuum"
        vol.voxel_materials = label_to_material_list(labels)
        info["volumes"].append("eppen")
        info["input_files"] += [img, table]
        info["conversion"] = summary
        return info
    raise ValueError(f"unknown phantom type {typ!r}")  # pragma: no cover
