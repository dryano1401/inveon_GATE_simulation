"""Server side of the acquisition-console view of the GUI.

Nothing here changes a simulation input. The module provides:

* :func:`study_from_body`: the study registration (study name, subject,
  operator, notes). It is bookkeeping only: it names the run directory and
  is stored in the job record and in ``study.json`` next to the run
  configuration, never in the configuration itself;
* :func:`geometry_images` / :func:`geometry_image_path`: the pre-rendered
  as-built geometry images of ``docs/images/geometry`` (present in a source
  checkout, usually absent from an installed package), served from a fixed
  whitelist;
* :func:`scanner_constants`: numbers for the front end's schematic, read
  from the package constants and the resolved configuration (no number is
  typed in here);
* :func:`manifest_console`: quantities a run manifest really contains
  (energy window and source activity reported by a SPECT build, event and
  coincidence counters of a finished run), for the console display.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import configs as gcfg
from . import security as sec

__all__ = [
    "GEOMETRY_RENDERS",
    "STUDY_FIELDS",
    "StudyError",
    "geometry_dir",
    "geometry_image_path",
    "geometry_images",
    "manifest_console",
    "scanner_constants",
    "study_from_body",
    "study_slug",
]

#: Study registration fields -> maximum length (characters).
STUDY_FIELDS: dict[str, int] = {
    "name": 80,
    "subject": 80,
    "operator": 80,
    "notes": 2000,
}


class StudyError(ValueError):
    """Invalid study registration (wrong type or unknown field)."""


def study_from_body(value: Any) -> dict[str, str] | None:
    """Validated, cleaned study registration (``None`` if nothing was given).

    Unknown keys and non-string values are refused; text is cleaned with
    :func:`inveon.gui.security.clean_text` (notes keep their line breaks).
    """
    if value in (None, {}):
        return None
    if not isinstance(value, Mapping):
        raise StudyError("study must be an object")
    unknown = sorted(set(map(str, value)) - set(STUDY_FIELDS))
    if unknown:
        raise StudyError(f"unknown study field(s): {', '.join(unknown)}")
    out: dict[str, str] = {}
    for key, limit in STUDY_FIELDS.items():
        try:
            out[key] = sec.clean_text(value.get(key), limit, multiline=(key == "notes"))
        except ValueError as exc:
            raise StudyError(f"study.{key}: {exc}") from exc
    return out if any(out.values()) else None


def study_slug(study: Mapping[str, str] | None) -> str:
    """File-name component of a study (from its name, else its subject)."""
    if not study:
        return ""
    return sec.safe_path_component(study.get("name") or study.get("subject") or "")


# --------------------------------------------------------------------------
# as-built geometry images
# --------------------------------------------------------------------------

#: Configuration (relative to the checkout's ``configs/``) -> the images
#: ``tools/render_geometry.py`` rendered from exactly that configuration
#: (file name, caption). See docs/geometry_gallery.md.
GEOMETRY_RENDERS: dict[str, tuple[tuple[str, str], ...]] = {
    "pet/default.yaml": (
        ("pet_v1_1_3d.png", "PET v1.1 ring, cut-away (3D)"),
        ("pet_v1_1_sections.png", "PET v1.1 transaxial and axial sections"),
        ("pet_v1_1_block_3d.png", "One detector block (3D)"),
        ("pet_v1_1_block_sections.png", "Detector block sections"),
        ("pet_v1_1_vs_archive_2012_07.png", "v1.1 and archive_2012_07 sections"),
    ),
    "pet/paper/archive_na22_sensitivity_350_650.yaml": (
        ("pet_archive_2012_07_3d.png", "PET archive_2012_07 ring, cut-away (3D)"),
        ("pet_archive_2012_07_sections.png", "Transaxial and axial sections"),
        ("pet_archive_2012_07_block_3d.png", "One detector block (3D)"),
        ("pet_archive_2012_07_block_sections.png", "Detector block sections"),
    ),
    "spect/template_1MGP10.yaml": (
        ("spect_1mgp10_ror30_3d.png", "SPECT 1MGP10, ROR 30 mm, both heads (3D)"),
        ("spect_1mgp10_ror30_sections.png", "Transaxial and sagittal sections"),
        ("spect_1mgp10_ror30_pinhole.png", "Pinhole close-up sections"),
        ("spect_1mgp10_ror30_crystal.png", "NaI pixel plane of one module"),
    ),
    "spect/template_5MWB10.yaml": (
        ("spect_5mwb10_ror30_3d.png", "SPECT 5MWB10, ROR 30 mm, both heads (3D)"),
        ("spect_5mwb10_ror30_sections.png", "Transaxial and sagittal sections"),
        ("spect_5mwb10_ror30_pinhole.png", "Pinhole close-up sections"),
        ("spect_5mwb10_ror30_crystal.png", "NaI pixel plane of one module"),
    ),
    "spect/paper/paper_flood_uniformity_ror360.yaml": (
        ("spect_flood_ror360_3d.png", "SPECT flood, ROR 360 mm (3D)"),
        ("spect_flood_ror360_sections.png", "Sections through the head"),
        ("spect_flood_ror360_crystal.png", "NaI pixel plane of one module"),
    ),
    "ct/default.yaml": (
        ("ct_3d.png", "CT source, cone, phantom and detector (3D)"),
        ("ct_sections.png", "Sections through source, phantom and detector"),
        ("ct_phantom_sections.png", "Voxel phantom as placed in Geant4"),
    ),
}

_WHITELIST: frozenset[str] = frozenset(
    name for items in GEOMETRY_RENDERS.values() for name, _ in items
)


def geometry_dir() -> Path:
    """``docs/images/geometry`` of the source checkout (may not exist)."""
    return gcfg.package_checkout_configs().parent / "docs" / "images" / "geometry"


def _render_key(path: Path) -> str | None:
    """Key of :data:`GEOMETRY_RENDERS` if ``path`` is that checkout file."""
    configs = gcfg.package_checkout_configs()
    try:
        rel = path.resolve().relative_to(configs.resolve()).as_posix()
    except (ValueError, OSError):
        return None
    return rel if rel in GEOMETRY_RENDERS else None


def geometry_images(path: Path, modality: str) -> dict[str, Any]:
    """As-built images for a protocol file.

    ``exact``: rendered from this very file (only for the checkout's own
    configuration files). ``reference``: renders of other configurations of
    the same modality, each named with its source configuration. Images
    whose file is missing are left out; ``available`` is false when the
    image directory does not exist (installed package).
    """
    d = geometry_dir()
    out: dict[str, Any] = {
        "available": d.is_dir(),
        "exact": [],
        "exact_config": None,
        "reference": [],
    }
    if not out["available"]:
        return out
    key = _render_key(path)

    def items(k: str) -> list[dict[str, str]]:
        return [
            {"name": name, "caption": cap, "config": f"configs/{k}"}
            for name, cap in GEOMETRY_RENDERS[k]
            if (d / name).is_file()
        ]

    for k in GEOMETRY_RENDERS:
        if k == key:
            out["exact"] = items(k)
            out["exact_config"] = f"configs/{k}"
        elif k.split("/", 1)[0] == modality:
            out["reference"] += items(k)
    return out


def geometry_image_path(name: str) -> Path:
    """Path of a whitelisted geometry image (``KeyError`` otherwise).

    Only the exact file names of :data:`GEOMETRY_RENDERS` are accepted; the
    file must exist and, after resolving symlinks, lie in
    :func:`geometry_dir`.
    """
    if name not in _WHITELIST:
        raise KeyError(name)
    try:
        return sec.resolve_within(geometry_dir(), name)
    except sec.PathRejectedError as exc:
        raise KeyError(name) from exc


# --------------------------------------------------------------------------
# schematic numbers
# --------------------------------------------------------------------------


def scanner_constants(modality: str, resolved: Mapping[str, Any]) -> dict[str, Any]:
    """Numbers the front end needs to draw the scanner schematic.

    PET: ring of the selected ``pet.geometry_variant`` from
    :mod:`inveon.pet.constants`. SPECT: the constants of
    :mod:`inveon.spect.constants` plus what the macros set (heads, head
    translation, orbit); no ROR is inferred from the head translation.
    CT: source and detector placement from the resolved configuration.
    """
    if modality == "pet":
        from inveon.pet import constants as pc

        variant = (resolved.get("pet") or {}).get("geometry_variant", "v1_1")
        if variant == "archive_2012_07":
            return {
                "variant": variant,
                "heads": pc.A12_HEAD_RING_N,
                "head_centre_r_mm": pc.A12_HEAD_TRANSLATION_MM[0],
                "head_size_mm": list(pc.A12_HEAD_SIZE_MM),
                "blocks_per_head_axial": pc.A12_BLOCK_REPEAT_N[2],
                "crystal_array": list(pc.A12_CRYSTAL_REPEAT_N[1:]),
                "ring_rmin_mm": pc.A12_CYL_RMIN_MM,
                "ring_rmax_mm": pc.A12_CYL_RMAX_MM,
                "shield_rmin_mm": None,
                "shield_rmax_mm": None,
                "bed": False,
            }
        return {
            "variant": variant,
            "heads": pc.HEAD_RING_N,
            "head_centre_r_mm": pc.HEAD_TRANSLATION_MM[0],
            "head_size_mm": list(pc.HEAD_SIZE_MM),
            "blocks_per_head_axial": pc.BLOCK_REPEAT_N[2],
            "crystal_array": list(pc.CRYSTAL_REPEAT_N[1:]),
            "ring_rmin_mm": pc.CYL_RMIN_MM,
            "ring_rmax_mm": pc.CYL_RMAX_MM,
            "shield_rmin_mm": pc.CARTER_RMIN_MM,
            "shield_rmax_mm": pc.CARTER_RMAX_MM,
            "bed": True,
            "bed_size_mm": list(pc.BED_SIZE_MM),
            "bed_translation_mm": list(pc.BED_TRANSLATION_MM),
        }
    if modality == "spect":
        from inveon.spect import constants as sc

        return {
            "pinhole_depth_d_mm": sc.PINHOLE_DEPTH_D_MM,
            "head_translation_offset_mm": sc.HEAD_TRANSLATION_OFFSET_MM,
            "macros": spect_macro_info(resolved.get("spect") or {}),
        }
    if modality == "ct":
        ct = resolved.get("ct") or {}
        det = ct.get("detector") or {}
        src = ct.get("source") or {}
        ph = ct.get("phantom") or {}
        return {
            "source_centre_mm": src.get("centre_mm"),
            "detector_translation_mm": det.get("scanner_translation_mm"),
            "detector_size_mm": det.get("scanner_size_mm"),
            "theta_deg": src.get("theta_deg"),
            "phantom_box_mm": ph.get("box_size_mm"),
            "spectrum": src.get("spectrum"),
        }
    return {}


def spect_macro_info(sp: Mapping[str, Any]) -> dict[str, Any]:
    """What the replayed SPECT macros define, read by the package's own macro
    interpreter (:func:`inveon.spect.legacy.interpret`, pure Python, no
    Geant4): number of heads, head position, orbit
    speeds, energy window and sources. Values the configuration overrides
    (``ror_mm``, ``heads``, ``head_orbit_speed_deg_per_s``, test or paper
    sources) are *not* applied here; the front end shows those separately.
    ``error`` is set when the macros cannot be interpreted.
    """
    macros = list(sp.get("macros") or [])
    out: dict[str, Any] = {"error": None}
    if not macros:
        out["error"] = "no macros"
        return out
    try:
        from inveon.spect.geometry import HEAD
        from inveon.spect.legacy import interpret

        model = interpret(*macros, user_files=sp.get("user_files") or {})
    except Exception as exc:  # any interpretation problem: report, never fail
        out["error"] = f"{type(exc).__name__}: {exc}"
        return out
    head = model.volumes.get(HEAD)
    if head is not None:
        ring = next((r for r in head.repeaters if r.kind == "ring"), None)
        if ring is not None and "setRepeatNumber" in ring.params:
            out["heads"] = int(ring.params["setRepeatNumber"].value)
            out["heads_source"] = ring.params["setRepeatNumber"].source
        if head.translation is not None:
            # the macro's head position; the ROR the legacy comment states is
            # not always what the SP-1 rule gives (see inveon.spect.constants)
            out["head_translation_mm"] = float(head.translation.value[0])
            out["head_translation_source"] = head.translation.source
    orbits = {}
    for name, vol in model.volumes.items():
        for mv in vol.moves:
            if mv.kind == "orbiting":
                sp_c = mv.params.get("speed")
                orbits[name] = float(sp_c.value) if sp_c is not None else 0.0
    out["orbit_speeds_deg_per_s"] = orbits
    dig = model.digitizer.params
    lo, hi = dig.get("thresholder.setThreshold"), dig.get("upholder.setUphold")
    if lo is not None and hi is not None:
        out["energy_window_keV"] = [float(lo.value), float(hi.value)]
        out["energy_window_source"] = [lo.source, hi.source]
    srcs = []
    for name, s in model.sources.items():
        e = s.get("monoenergy_kev")
        srcs.append(
            {
                "name": name,
                "particle": s.get("particle"),
                "activity_bq": _num(s.get("activity_bq")),
                "monoenergy_keV": _num(e),
                "spectrum_points": len(s.histpoints),
                "ion": s.get("ion"),
                "source": s.added_at,
            }
        )
    out["sources"] = srcs
    out["missing"] = [m[0] for m in model.missing]
    return out


# --------------------------------------------------------------------------
# manifest quantities for the console
# --------------------------------------------------------------------------


def _num(x: Any) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x)


def manifest_console(m: Mapping[str, Any]) -> dict[str, Any]:
    """Quantities of a run manifest shown by the console.

    Only values present in the manifest are returned. ``counters`` is a list
    of ``[label, value]``; ``spect`` holds what a SPECT build reports about
    the replayed macros (energy window, sources, per-run head angles).
    """
    out: dict[str, Any] = {"counters": []}
    counters: list[list[Any]] = out["counters"]

    def add(label: str, value: Any) -> None:
        v = _num(value)
        if v is not None:
            counters.append([label, v])

    mod = m.get("modality")
    if mod == "pet":
        pet = m.get("pet") or {}
        counts = pet.get("counts") or {}
        add("Events simulated", pet.get("events_simulated"))
        add("Hits", counts.get("hits"))
        add("Singles", counts.get("singles"))
        add("Prompt coincidences written", counts.get("prompt_written"))
        add("Delayed coincidences written", counts.get("delay_written"))
        plans = m.get("pet_source_plans") or []
        out["pet_sources"] = [
            {
                k: p.get(k)
                for k in ("name", "kind", "particle", "activity_Bq", "half_life_s")
            }
            for p in plans
            if isinstance(p, Mapping)
        ]
    elif mod == "spect":
        sp = m.get("spect") or {}
        dig = sp.get("digitizer") or {}
        oc = (sp.get("outputs") or {}).get("counts") or {}
        add("Hits", oc.get("hits"))
        add("Singles", oc.get("Singles"))
        srcs = []
        for s in sp.get("sources") or []:
            if not isinstance(s, Mapping):
                continue
            energies = []
            for sub in s.get("sub_sources") or []:
                for e in (sub or {}).get("energy_kev") or []:
                    if isinstance(e, (list, tuple)) and e:
                        energies.append(e[0])
            srcs.append(
                {
                    "name": s.get("name"),
                    "activity_bq": _num(s.get("activity_bq")),
                    "origin": s.get("origin"),
                    "energies_keV": sorted(
                        {x for x in energies if _num(x) is not None}
                    ),
                }
            )
        angles = []
        for a in sp.get("run_orbit_angles_deg") or []:
            if isinstance(a, Mapping):
                angles.append({str(k): _num(v) for k, v in a.items()})
        lo, hi = _num(dig.get("threshold_kev")), _num(dig.get("uphold_kev"))
        out["spect"] = {
            "energy_window_keV": [lo, hi]
            if lo is not None and hi is not None
            else None,
            "energy_resolution": _num(dig.get("resolution")),
            "energy_reference_keV": _num(dig.get("e_ref_kev")),
            "sources": srcs,
            "total_activity_bq": sum(s["activity_bq"] or 0.0 for s in srcs)
            if srcs
            else None,
            "run_orbit_angles_deg": angles,
            "head_translation_mm": _num(sp.get("head_translation_mm")),
        }
    elif mod == "ct":
        dig = m.get("digitizer") or {}
        add("Photons generated", dig.get("generated_events"))
        add("Hits", dig.get("hits"))
        add("Singles", dig.get("singles"))
    return out
