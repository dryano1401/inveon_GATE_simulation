"""Protocol discovery, parameter forms and configuration composition for the GUI.

Everything here is pure Python (no opengate import): it reads YAML files,
derives a small parameter form from the *real* schema of each modality
(only keys that exist in :mod:`inveon.pet.config`, :mod:`inveon.spect.config`
and :mod:`inveon.ct.config` are exposed), applies the user's edits to a copy
of the protocol mapping, and validates the result with the project's own
:func:`inveon.core.configuration.load_config`.

Protocol identifiers are opaque keys of an in-memory catalogue built by
scanning the configuration roots; a client never sends a file path for a
catalogue entry. An explicit, user-typed path is accepted separately
(:func:`inveon.gui.security.validate_user_config_path`).
"""

from __future__ import annotations

import copy
import datetime as _dt
import hashlib
import json
import logging
import math
import os
import re
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from inveon.core.clean_geometry import CLEAN_PRECEDENCES
from inveon.core.configuration import (
    GEOMETRY_MODES,
    ConfigError,
    SimulationConfig,
    config_from_dict,
    load_config,
)
from inveon.core.physics import ATOMIC_DEEXCITATION_MODES, DEFAULT_PHYSICS_LISTS

__all__ = [
    "LARGE_PRIMARIES",
    "MODALITIES",
    "ComposeResult",
    "ProtocolCatalogue",
    "ProtocolInfo",
    "apply_overrides",
    "compose",
    "default_config_roots",
    "diff_configs",
    "estimate_primaries",
    "form_schema",
    "header_comment",
    "legacy_status",
    "protocol_detail",
]

log = logging.getLogger(__name__)

MODALITIES: tuple[str, ...] = ("pet", "spect", "ct")
#: Above this number of primaries the GUI shows a prominent warning.
LARGE_PRIMARIES = 1e7
#: Keys whose value the GUI manages itself (not reported as a modification).
_GUI_MANAGED = ("output_dir",)
_RANGE_RE = re.compile(r":\d+(?:-\d+)?$")


# --------------------------------------------------------------------------
# discovery
# --------------------------------------------------------------------------


def package_checkout_configs() -> Path:
    """``<checkout>/configs`` for the ``src`` layout this module lives in."""
    return Path(__file__).resolve().parents[3] / "configs"


def default_config_roots(
    explicit: Sequence[str | Path] = (),
    env_value: str | None = None,
    cwd: str | Path | None = None,
) -> list[Path]:
    """Configuration roots in priority order (existing directories only).

    1. ``explicit`` (``inveon gui --config-dir``),
    2. ``env_value`` (``$INVEON_CONFIG_DIR``, ``os.pathsep``-separated),
    3. a ``configs/`` directory in the working directory or one of its
       parents,
    4. the ``configs/`` directory of the source checkout this package was
       imported from (``src`` layout; also the ``run_gui.py`` mode).
    """
    cands: list[Path] = [Path(p).expanduser() for p in explicit]
    if env_value:
        cands += [Path(p).expanduser() for p in env_value.split(os.pathsep) if p]
    here = Path(cwd) if cwd is not None else Path.cwd()
    for d in (here, *here.parents):
        if (d / "configs").is_dir() and any(
            (d / "configs" / m).is_dir() for m in MODALITIES
        ):
            cands.append(d / "configs")
            break
    cands.append(package_checkout_configs())
    out: list[Path] = []
    for c in cands:
        try:
            r = c.resolve()
        except OSError:
            continue
        if r.is_dir() and r not in out:
            out.append(r)
    return out


def header_comment(text: str) -> str:
    """Leading ``#`` comment block of a YAML file, without the ``#`` markers."""
    lines: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#"):
            lines.append(s[1:].removeprefix(" "))
        elif not s and not lines:
            continue
        else:
            break
    return "\n".join(lines).strip()


@dataclass
class ProtocolInfo:
    """One discovered protocol configuration."""

    id: str
    path: Path
    root: Path
    relpath: str
    modality: str
    name: str
    description: str
    header: str
    tags: list[str]
    needs_legacy: str  # "yes" | "no" | "user_files"

    def summary(self) -> dict[str, Any]:
        """JSON summary for the protocol list."""
        return {
            "id": self.id,
            "relpath": self.relpath,
            "root": str(self.root),
            "path": str(self.path),
            "modality": self.modality,
            "name": self.name,
            "description": self.description,
            "header": self.header,
            "tags": self.tags,
            "needs_legacy": self.needs_legacy,
        }


def classify(relpath: str, name: str, header: str, description: str) -> list[str]:
    """Variant labels discernible from the file (path, header, description)."""
    parts = relpath.lower().replace("\\", "/").split("/")
    text = f"{header}\n{description}".lower()
    tags: list[str] = []
    if "archive-reconstructed" in text:
        # reconstructed from the development archive (under paper/, not the paper)
        tags.append("archive-reconstructed")
    elif "paper" in parts or parts[-1].startswith("paper") or "paper" in text[:200]:
        tags.append("paper-reconstructed")
    if "smoke" in parts[-1] or "smoke test" in text:
        tags.append("smoke")
    if "combos" in parts:
        tags.append("combination")
    derived = {
        "paper-reconstructed",
        "archive-reconstructed",
        "smoke",
        "combination",
    } & set(tags)
    if parts[-1].startswith("as_shipped") or (
        not derived
        and "not a legacy protocol" not in text
        and ("as written" in text or "as-written" in text or "legacy protocol" in text)
    ):
        tags.append("as-shipped")
    if "blocked" in text or "fails at run" in text:
        tags.append("blocked")
    return tags


def needs_legacy(data: Mapping[str, Any], header: str) -> str:
    """Whether a configuration needs the legacy archive at run time."""
    mod = str(data.get("modality", "")).lower()
    sec = data.get(mod) or {}
    if not isinstance(sec, Mapping):
        sec = {}
    if mod == "pet":
        ph = sec.get("phantom") or {}
        if isinstance(ph, Mapping) and (ph.get("image") or ph.get("label_table")):
            return "yes"
        for s in sec.get("sources") or []:
            if isinstance(s, Mapping) and s.get("image"):
                return "yes"
    elif mod == "ct":
        ph = sec.get("phantom") or {}
        if isinstance(ph, Mapping) and ph.get("type") == "voxel":
            return "yes"
    elif mod == "spect" and sec.get("user_files"):
        return "user_files"
    if "needs inveon_legacy_dir" in header.lower():
        return "yes"
    return "no"


class ProtocolCatalogue:
    """Protocol configurations found under the configuration roots."""

    def __init__(self, roots: Iterable[Path]) -> None:
        self.roots: list[Path] = list(roots)
        self._items: dict[str, ProtocolInfo] = {}
        self._extra: dict[str, ProtocolInfo] = {}
        self.refresh()

    def refresh(self) -> None:
        """Rescan all roots."""
        items: dict[str, ProtocolInfo] = {}
        for ri, root in enumerate(self.roots):
            for p in sorted(root.rglob("*")):
                if p.suffix.lower() not in (".yaml", ".yml") or not p.is_file():
                    continue
                info = self._read(p, root, f"r{ri}")
                if info is not None:
                    items[info.id] = info
        self._items = items

    @staticmethod
    def _read(path: Path, root: Path, prefix: str) -> ProtocolInfo | None:
        try:
            text = path.read_text(encoding="utf-8")
            data = yaml.safe_load(text)
        except (OSError, yaml.YAMLError, UnicodeDecodeError) as exc:
            log.debug("skipping %s: %s", path, exc)
            return None
        if not isinstance(data, Mapping) or not isinstance(data.get("modality"), str):
            return None
        mod = data["modality"].lower()
        if mod not in MODALITIES:
            return None
        rel = path.relative_to(root).as_posix()
        header = header_comment(text)
        desc = data.get("description") or ""
        name = str(data.get("name") or path.stem)
        digest = hashlib.sha1(f"{prefix}:{path.resolve()}".encode()).hexdigest()[:12]
        return ProtocolInfo(
            id=f"{prefix}-{digest}",
            path=path.resolve(),
            root=root,
            relpath=rel,
            modality=mod,
            name=name,
            description=str(desc),
            header=header,
            tags=classify(rel, name, header, str(desc)),
            needs_legacy=needs_legacy(data, header),
        )

    def add_explicit(self, path: Path) -> ProtocolInfo:
        """Register a user-typed configuration path (already validated)."""
        info = self._read(path, path.parent, "x")
        if info is None:
            raise ConfigError(
                f"{path}: not a PET/SPECT/CT configuration (no valid 'modality' key)"
            )
        self._extra[info.id] = info
        return info

    def list(self, modality: str) -> list[ProtocolInfo]:
        """Protocols of one modality: smoke tests first, then by path."""
        items = [i for i in self._items.values() if i.modality == modality]

        def key(i: ProtocolInfo) -> tuple[int, int, str]:
            return (0 if "smoke" in i.tags else 1, i.relpath.count("/"), i.relpath)

        return sorted(items, key=key)

    def get(self, pid: str) -> ProtocolInfo:
        """Catalogue entry by id (``KeyError`` if unknown)."""
        if pid in self._items:
            return self._items[pid]
        return self._extra[pid]


# --------------------------------------------------------------------------
# path helpers on nested mappings / lists
# --------------------------------------------------------------------------

_MISSING = object()


def get_path(data: Any, path: str, default: Any = _MISSING) -> Any:
    """Value at a dotted path (list indices as integers)."""
    cur = data
    for part in path.split("."):
        if isinstance(cur, Mapping) and part in cur:
            cur = cur[part]
        elif isinstance(cur, (list, tuple)) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            if default is _MISSING:
                raise KeyError(path)
            return default
    return cur


def set_path(data: dict[str, Any], path: str, value: Any, resolved: Any) -> None:
    """Set a dotted path, creating missing containers from ``resolved``.

    A missing list (e.g. ``pet.digitizer.energy_window_keV`` not written in
    the protocol) is initialised from the resolved default, so changing one
    element keeps the other at its default.
    """
    parts = path.split(".")
    cur: Any = data
    for i, part in enumerate(parts[:-1]):
        nxt_is_index = parts[i + 1].isdigit()
        prefix = ".".join(parts[: i + 1])
        if isinstance(cur, list):
            cur = cur[int(part)]
            continue
        if part not in cur or cur[part] is None:
            init = get_path(resolved, prefix, None)
            if isinstance(init, (list, tuple)) and nxt_is_index:
                cur[part] = [list(x) if isinstance(x, tuple) else x for x in init]
            else:
                cur[part] = {}
        elif isinstance(cur[part], tuple):
            cur[part] = list(cur[part])
        cur = cur[part]
    last = parts[-1]
    if isinstance(cur, list):
        cur[int(last)] = value
    else:
        cur[last] = value


def _flatten(d: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(d, Mapping):
        for k, v in d.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, Mapping) and v:
                out.update(_flatten(v, key))
            else:
                out[key] = v
    return out


def _norm(v: Any) -> Any:
    if isinstance(v, (list, tuple)):
        return [_norm(x) for x in v]
    if isinstance(v, Mapping):
        return {str(k): _norm(x) for k, x in v.items()}
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    if isinstance(v, (int, float)):
        return float(v)
    return v


def diff_configs(
    protocol: Mapping[str, Any], new: Mapping[str, Any], resolved: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Leaf-wise differences ``protocol`` → ``new`` (lists compared whole).

    For a key absent from the protocol file the "protocol" value is the
    resolved default. GUI-managed keys (``output_dir``) are ignored.
    """
    a, b = _flatten(protocol), _flatten(new)
    out = []
    for key in sorted(set(a) | set(b)):
        if key.split(".")[0] in _GUI_MANAGED:
            continue
        old = a.get(key, get_path(resolved, key, None))
        nv = b.get(key, _MISSING)
        if nv is _MISSING:
            out.append({"path": key, "protocol": old, "new": None, "removed": True})
            continue
        if _norm(old) != _norm(nv):
            out.append({"path": key, "protocol": old, "new": nv})
    return out


# --------------------------------------------------------------------------
# form schema
# --------------------------------------------------------------------------


def _jsonable(v: Any) -> Any:
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    return v


def _field(
    fid: str,
    label: str,
    group: str,
    ftype: str,
    value: Any,
    *,
    path: str | None = None,
    unit: str | None = None,
    help: str | None = None,
    options: Sequence[Any] | None = None,
    minimum: float | None = None,
    nullable: bool = False,
    readonly: bool = False,
) -> dict[str, Any]:
    return {
        "id": fid,
        "path": path or fid,
        "label": label,
        "group": group,
        "type": ftype,
        "default": _jsonable(value),
        "unit": unit,
        "help": help,
        "options": list(options) if options is not None else None,
        "min": minimum,
        "nullable": nullable,
        "readonly": readonly,
    }


def _macro_key(m: str) -> str:
    return _RANGE_RE.sub("", m)


def _spect_macro_choice(macros: Sequence[str], table: Mapping[str, str]) -> str | None:
    """Name of the entry of ``table`` whose macro is in ``macros`` (if unique)."""
    keys = {_macro_key(m) for m in macros}
    hits = sorted(name for name, mac in table.items() if mac in keys)
    if not hits or len({table[h] for h in hits}) != 1:
        return None
    return hits[0]


def _spect_tables() -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    from inveon.spect.constants import (
        COLLIMATOR_MACROS,
        DIGITIZER_MACROS,
        HOUSING_MACROS,
    )

    digit = {m.rsplit("/", 1)[-1].removesuffix(".mac"): m for m in DIGITIZER_MACROS}
    return dict(COLLIMATOR_MACROS), dict(HOUSING_MACROS), digit


def form_schema(
    raw: Mapping[str, Any], resolved: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Parameter fields for one protocol (``default`` = protocol value).

    ``raw`` is the protocol mapping as written; ``resolved`` is
    ``SimulationConfig.to_dict()`` (defaults filled in). Only keys that the
    modality schema defines are exposed.
    """
    mod = str(resolved["modality"])
    f: list[dict[str, Any]] = []
    f.append(
        _field(
            "seed",
            "Random seed",
            "Run",
            "seed",
            raw.get("seed", resolved.get("seed", "auto")),
            help="Integer >= 0, or 'auto' (a seed is drawn and recorded in the manifest).",
        )
    )
    f.append(
        _field(
            "number_of_threads",
            "Threads",
            "Run",
            "integer",
            resolved["number_of_threads"],
            minimum=1,
            help="Geant4 worker threads.",
        )
    )
    t = raw.get("timing") or {}
    if isinstance(t, Mapping) and "intervals_s" in t:
        f.append(
            _field(
                "timing.intervals_s",
                "Run intervals",
                "Acquisition",
                "intervals",
                t["intervals_s"],
                unit="s",
                help="List of [start, stop] pairs, one opengate run (view) per pair, "
                "e.g. [[0, 1], [1, 2]].",
            )
        )
    else:
        for k, lab in (("start_s", "Start"), ("stop_s", "Stop"), ("slice_s", "Slice")):
            f.append(
                _field(
                    f"timing.{k}",
                    f"{lab} time",
                    "Acquisition",
                    "number",
                    t.get(k) if isinstance(t, Mapping) else None,
                    unit="s",
                    minimum=0,
                    help="One run (view) per slice: (stop - start) / slice runs."
                    if k == "slice_s"
                    else None,
                )
            )
    phys = resolved["physics"]
    f.append(
        _field(
            "physics.physics_list",
            "Physics list",
            "Physics",
            "text",
            phys.get("physics_list")
            or f"{DEFAULT_PHYSICS_LISTS.get(mod, '?')} (modality default, D-003)",
            readonly=True,
            help="Fixed per modality (decision D-003); editable only in the YAML editor.",
        )
    )
    f.append(
        _field(
            "physics.atomic_deexcitation",
            "Atomic de-excitation",
            "Physics",
            "select",
            phys["atomic_deexcitation"],
            options=list(ATOMIC_DEEXCITATION_MODES),
            help="legacy_off: fluorescence, Auger and PIXE off, as GATE 6.1 (D-004, general "
            "default); on: all on. The shipped I-125 and I-123 25-45 keV window SPECT "
            "configs use on (D-020); set legacy_off to reproduce the legacy physics.",
        )
    )
    graw = raw.get("geometry") if isinstance(raw.get("geometry"), Mapping) else {}
    f.append(
        _field(
            "geometry.mode",
            "Geometry mode",
            "Geometry",
            "select",
            graw.get("mode", resolved["geometry"]["mode"]),
            options=list(GEOMETRY_MODES),
            help="as_written: the legacy geometry with its overlaps (default, D-005); "
            "clean: overlaps resolved by a precedence table (opt-in, D-022; PET v1_1 "
            "with phantom none/cube, SPECT 1MGP10/5MWB10 only - other configurations "
            "are refused by the validator).",
        )
    )
    f.append(
        _field(
            "geometry.clean_precedence",
            "Clean-geometry precedence",
            "Geometry",
            "select",
            graw.get("clean_precedence", "effective"),
            options=list(CLEAN_PRECEDENCES),
            help="Only with geometry mode clean. effective: the material source photons "
            "see in the as-written build (default); intended: the physically intended "
            "material (D-022).",
        )
    )
    if mod == "pet":
        f += _pet_fields(resolved)
    elif mod == "spect":
        f += _spect_fields(resolved)
    elif mod == "ct":
        f += _ct_fields(resolved)
    return f


def _pet_fields(res: Mapping[str, Any]) -> list[dict[str, Any]]:
    pet = res["pet"]
    g = "PET"
    win = pet["digitizer"]["energy_window_keV"]
    out = [
        _field(
            "pet.phantom.type",
            "Phantom",
            g,
            "text",
            pet["phantom"]["type"],
            readonly=True,
        ),
        _field(
            "pet.geometry_variant",
            "Scanner geometry variant",
            g,
            "text",
            pet.get("geometry_variant", "v1_1"),
            readonly=True,
            help="v1_1 (model default) or archive_2012_07 (separate protocols).",
        ),
        _field(
            "pet.digitizer.energy_window_keV.0",
            "Energy window, low",
            g,
            "number",
            win[0],
            unit="keV",
            minimum=0,
        ),
        _field(
            "pet.digitizer.energy_window_keV.1",
            "Energy window, high",
            g,
            "number",
            win[1],
            unit="keV",
            minimum=0,
        ),
        _field(
            "pet.coincidence.prompt_window_ns",
            "Coincidence (prompt) window",
            g,
            "number",
            pet["coincidence"]["prompt_window_ns"],
            unit="ns",
            minimum=0,
        ),
        _field(
            "pet.coincidence.multiples_policy",
            "Multiples policy",
            g,
            "select",
            pet["coincidence"]["multiples_policy"],
            options=["keepIfAllAreGoods", "takeWinnerOfGoods"],
            help="Default takeWinnerOfGoods (paper, D-018); the shipped macro used keepIfAllAreGoods.",
        ),
    ]
    for i, s in enumerate(pet["sources"]):
        name = s.get("name", f"#{i}")
        if s.get("activity_Bq") is not None:
            out.append(
                _field(
                    f"pet.sources.{i}.activity_Bq",
                    f"Source '{name}' activity",
                    g,
                    "number",
                    s["activity_Bq"],
                    unit="Bq",
                    minimum=0,
                )
            )
        elif s.get("scale_Bq_per_value") is not None:
            out.append(
                _field(
                    f"pet.sources.{i}.scale_Bq_per_value",
                    f"Source '{name}' activity scale",
                    g,
                    "number",
                    s["scale_Bq_per_value"],
                    unit="Bq per image value",
                    minimum=0,
                    help="Voxel source: activity = scale x sum of the emission image.",
                )
            )
    return out


def _spect_fields(res: Mapping[str, Any]) -> list[dict[str, Any]]:
    sp = res["spect"]
    g = "SPECT"
    colls, _, digits = _spect_tables()
    macros = list(sp.get("macros") or [])
    out: list[dict[str, Any]] = []
    coll = _spect_macro_choice(macros, colls)
    if coll is not None:
        out.append(
            _field(
                "spect.collimator",
                "Collimator",
                g,
                "select",
                coll,
                path="spect.macros",
                options=sorted(colls),
                help="Swaps the housing and collimator macros in spect.macros "
                "(the pattern of configs/spect/combos/).",
            )
        )
    else:
        out.append(
            _field(
                "spect.collimator",
                "Collimator",
                g,
                "text",
                "not determinable from the macro list",
                path="spect.macros",
                readonly=True,
            )
        )
    dig = _spect_macro_choice(macros, digits)
    if dig is not None:
        out.append(
            _field(
                "spect.digitizer",
                "Digitizer (energy window macro)",
                g,
                "select",
                dig,
                path="spect.macros",
                options=sorted(digits),
                help="Replaces the digitizer macro; the energy window is defined in it.",
            )
        )
    out += [
        _field(
            "spect.ror_mm",
            "Radius of rotation (ROR)",
            g,
            "number",
            sp.get("ror_mm"),
            unit="mm",
            minimum=0,
            nullable=True,
            help="Empty = as written in the macros.",
        ),
        _field(
            "spect.heads",
            "Heads (ring repeat number)",
            g,
            "integer",
            sp.get("heads"),
            minimum=1,
            nullable=True,
            help="Empty = as in the macro.",
        ),
        _field(
            "spect.head_orbit_speed_deg_per_s",
            "Head orbit speed",
            g,
            "number",
            sp.get("head_orbit_speed_deg_per_s"),
            unit="deg/s",
            nullable=True,
            help="Empty = macro value (0 if unset). Views = number of run intervals.",
        ),
    ]
    ts = sp.get("test_source")
    if ts:
        out.append(
            _field(
                "spect.test_source.activity_bq",
                "Test source activity",
                g,
                "number",
                ts["activity_bq"],
                unit="Bq",
                minimum=0,
            )
        )
    out.append(
        _field(
            "spect.macros_view",
            "Replayed macros",
            g,
            "text",
            ", ".join(m.rsplit("/", 1)[-1] for m in macros),
            path="spect.macros",
            readonly=True,
            help="Source activity and energy window come from these macros; "
            "a dry run reports the resulting source activity.",
        )
    )
    return out


def _ct_fields(res: Mapping[str, Any]) -> list[dict[str, Any]]:
    ct = res["ct"]
    g = "CT"
    return [
        _field(
            "ct.detector.variant",
            "Detector variant",
            g,
            "text",
            ct["detector"]["variant"],
            readonly=True,
            help="The 125 mm and 165 mm geometries are separate protocols.",
        ),
        _field(
            "ct.detector.extent",
            "Detector extent",
            g,
            "select",
            ct["detector"]["extent"],
            options=["as_written", "full"],
            help="as_written reproduces the cluster mm/cm typo (D-007); full = paper FOV.",
        ),
        _field(
            "ct.source.theta_deg.1",
            "Cone angle (theta max)",
            g,
            "number",
            ct["source"]["theta_deg"][1],
            unit="deg",
            minimum=0,
            help="Default 11.0123 deg (paper, D-017); the shipped macro used 6.8 deg.",
        ),
        _field(
            "ct.source.axis_sign",
            "Source axis sign",
            g,
            "select",
            ct["source"]["axis_sign"],
            options=[1, -1],
            help="+1 towards the detector (D-008); -1 = literal macro direction.",
        ),
        _field(
            "ct.source.activity_Bq",
            "Source activity",
            g,
            "number",
            ct["source"]["activity_Bq"],
            unit="Bq",
            minimum=0,
            help="Photons per second; the legacy 9.25e8 is not feasible for quick runs.",
        ),
        _field(
            "ct.output.rebin",
            "Projection rebin factor",
            g,
            "integer",
            ct["output"]["rebin"],
            minimum=1,
        ),
    ]


# --------------------------------------------------------------------------
# overrides, composition, validation
# --------------------------------------------------------------------------


class FieldError(ValueError):
    """A form value could not be converted."""


def coerce_value(fdef: Mapping[str, Any], value: Any) -> Any:
    """Convert a form value to the type of its field (``FieldError`` if not)."""
    t = fdef["type"]
    if value is None or (isinstance(value, str) and not value.strip()):
        if fdef.get("nullable"):
            return None
        raise FieldError("a value is required")
    if t == "seed":
        s = str(value).strip()
        if s == "auto":
            return "auto"
        if not s.isdigit():
            raise FieldError("integer >= 0 or 'auto'")
        return int(s)
    if t in ("integer", "number"):
        if isinstance(value, bool):
            raise FieldError("expected a number")
        try:
            x = float(value)
        except (TypeError, ValueError) as exc:
            raise FieldError(
                f"expected {'an integer' if t == 'integer' else 'a number'}"
            ) from exc
        if not math.isfinite(x):
            raise FieldError("must be finite")
        if t == "integer":
            if not x.is_integer():
                raise FieldError("expected an integer")
            return int(x)
        return int(x) if x.is_integer() and abs(x) < 2**53 else x
    if t == "select":
        for o in fdef.get("options") or []:
            if str(o) == str(value):
                return o
        raise FieldError(f"expected one of {fdef.get('options')}")
    if t == "intervals":
        v = value
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except json.JSONDecodeError as exc:
                raise FieldError("expected a list such as [[0, 1], [1, 2]]") from exc
        if (
            not isinstance(v, list)
            or not v
            or not all(isinstance(p, list) and len(p) == 2 for p in v)
        ):
            raise FieldError("expected a list of [start, stop] pairs")
        return v
    if t == "text":
        return str(value)
    raise FieldError(f"unsupported field type {t}")


def apply_overrides(
    raw: Mapping[str, Any],
    resolved: Mapping[str, Any],
    schema: Sequence[Mapping[str, Any]],
    overrides: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    """Copy of ``raw`` with form values applied; returns (data, field errors).

    Only fields of ``schema`` that are not read-only can be overridden; a
    value equal to the protocol default leaves the mapping untouched.
    """
    data: dict[str, Any] = copy.deepcopy(dict(raw))
    errors: dict[str, str] = {}
    by_id = {f["id"]: f for f in schema}
    for fid, value in overrides.items():
        fdef = by_id.get(fid)
        if fdef is None or fdef.get("readonly"):
            errors[fid] = "this field cannot be changed here"
            continue
        try:
            v = coerce_value(fdef, value)
        except FieldError as exc:
            errors[fid] = str(exc)
            continue
        if _norm(v) == _norm(fdef["default"]):
            continue
        if fid in ("spect.collimator", "spect.digitizer"):
            _swap_spect_macro(data, fid, str(fdef["default"]), str(v))
        else:
            set_path(data, fdef["path"], v, resolved)
    return data, errors


def _swap_spect_macro(data: dict[str, Any], fid: str, old: str, new: str) -> None:
    colls, housings, digits = _spect_tables()
    sp = data.setdefault("spect", {})
    if fid == "spect.collimator":
        table = [(colls[old], colls[new]), (housings[old], housings[new])]
    else:
        table = [(digits[old], digits[new])]
    out = []
    for m in list(sp.get("macros") or []):
        key = _macro_key(m)
        for a, b in table:
            if key == a:
                m = b + m[len(key) :]
                break
        out.append(m)
    sp["macros"] = out


def estimate_primaries(cfg: SimulationConfig) -> dict[str, Any]:
    """Expected number of primaries from activity x time, where cheap.

    PET point/cylinder/box sources (with decay when ``half_life_s`` is set,
    as :func:`inveon.pet.sources.expected_primaries_per_run`) and CT
    (:func:`inveon.ct.acquisition.expected_primaries`). PET voxel sources and
    SPECT macro sources need the simulation build: a dry run records
    ``expected_primaries_total`` in its manifest.
    """
    ivs = cfg.timing.intervals_s
    total_t = sum(b - a for a, b in ivs)
    mc = cfg.modality_config
    value: float | None = None
    note = ""
    method = "activity x time"
    if cfg.modality == "pet":
        if not mc.sources:
            value = 0.0
        elif any(s.kind == "voxel" for s in mc.sources):
            note = "Voxel source: activity = scale x image sum; use Dry run."
        else:
            n = 0.0
            for a, b in ivs:
                for s in mc.sources:
                    if s.half_life_s:
                        lam = math.log(2.0) / s.half_life_s
                        n += (
                            s.activity_Bq
                            / lam
                            * (math.exp(-lam * a) - math.exp(-lam * b))
                        )
                    else:
                        n += s.activity_Bq * (b - a)
            value = n
            method = "source activity x time (with decay)"
    elif cfg.modality == "ct":
        value = mc.source.activity_Bq * total_t
    elif cfg.modality == "spect":
        ts = mc.test_source
        if ts is not None and ts.replace_legacy_sources:
            value = ts.activity_bq * total_t
        else:
            note = "The source activity is defined in the replayed macros; use Dry run."
    return {
        "value": value,
        "method": method if value is not None else None,
        "note": note,
        "runs": len(ivs),
        "acquisition_time_s": total_t,
        "large": bool(value is not None and value > LARGE_PRIMARIES),
        "threshold": LARGE_PRIMARIES,
    }


def _clean_error(msg: str, path: Path | None) -> str:
    if path is not None:
        for p in {str(path), str(path.resolve())}:
            msg = msg.replace(f"{p}: ", "")
    return msg


def field_errors_from_message(
    msg: str,
    schema: Sequence[Mapping[str, Any]],
    prefer: Iterable[str] = (),
) -> dict[str, str]:
    """Attach a validator message to the form field it names.

    The longest matching key wins; among equally good matches a field the
    user changed (``prefer``) wins.
    """
    norm = re.sub(r"\[(\d+)\]", r".\1", msg)
    preferred = set(prefer)
    best: tuple[int, int, str] | None = None
    for f in schema:
        if f.get("readonly"):
            continue
        p = str(f["path"])
        cands = {p}
        if p.rsplit(".", 1)[-1].isdigit():
            cands.add(p.rsplit(".", 1)[0])
        for c in list(cands):
            if c.count(".") >= 1:
                cands.add(c.split(".", 1)[1])  # section-relative ("detector.extent")
        for c in cands:
            score = (len(c), int(f["id"] in preferred))
            if re.search(rf"(^|[\s:(]){re.escape(c)}($|[\s:\[.,)])", norm) and (
                best is None or score > best[:2]
            ):
                best = (*score, f["id"])
    return {best[2]: msg} if best else {}


@dataclass
class ComposeResult:
    """Outcome of composing (and validating) a run configuration."""

    ok: bool
    data: dict[str, Any] | None
    yaml_text: str
    modified: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    field_errors: dict[str, str] = field(default_factory=dict)
    estimate: dict[str, Any] | None = None
    config: SimulationConfig | None = None

    def to_json(self) -> dict[str, Any]:
        """JSON-compatible view for the API."""
        return {
            "ok": self.ok,
            "yaml": self.yaml_text,
            "modified": self.modified,
            "errors": self.errors,
            "field_errors": self.field_errors,
            "estimate": self.estimate,
        }


def load_protocol(path: Path) -> tuple[dict[str, Any], str]:
    """Raw mapping and text of a protocol file."""
    text = path.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: configuration root must be a mapping")
    return data, text


def protocol_detail(info: ProtocolInfo) -> dict[str, Any]:
    """Form schema, YAML and resolved configuration of one protocol."""
    out: dict[str, Any] = info.summary()
    try:
        raw, _ = load_protocol(info.path)
        cfg = config_from_dict(raw, source_path=info.path)
    except (ConfigError, OSError, yaml.YAMLError) as exc:
        out.update(
            ok=False,
            errors=[_clean_error(str(exc), info.path)],
            fields=[],
            yaml="",
            resolved=None,
            estimate=None,
        )
        return out
    resolved = cfg.to_dict()
    out.update(
        ok=True,
        errors=[],
        fields=form_schema(raw, resolved),
        yaml=yaml.safe_dump(raw, sort_keys=False, width=100),
        resolved=resolved,
        estimate=estimate_primaries(cfg),
    )
    return out


def render_run_yaml(
    data: Mapping[str, Any],
    *,
    protocol_path: Path,
    protocol_header: str,
    modified: Sequence[Mapping[str, Any]],
    yaml_edited: bool,
) -> str:
    """YAML text of a run configuration with a header recording the edits."""
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        f"# Written by the inveon GUI at {now}.",
        f"# Protocol: {protocol_path}",
    ]
    if yaml_edited:
        lines.append("# The full YAML was edited in the GUI's advanced editor.")
    if modified:
        lines.append("# Modified from protocol default:")
        for m in modified:
            old = json.dumps(m["protocol"], default=str)
            if m.get("removed"):
                lines.append(f"#   {m['path']}: removed (protocol: {old})")
            else:
                new = json.dumps(m["new"], default=str)
                lines.append(f"#   {m['path']}: {old} -> {new}")
    else:
        lines.append("# Modified from protocol default: nothing.")
    if protocol_header:
        lines.append("# --- protocol header ---")
        lines += [f"# {h}".rstrip() for h in protocol_header.splitlines()]
    body = yaml.safe_dump(dict(data), sort_keys=False, width=100)
    return "\n".join(lines) + "\n" + body


def compose(
    info: ProtocolInfo,
    *,
    overrides: Mapping[str, Any] | None = None,
    yaml_text: str | None = None,
    output_dir: str | None = None,
    write_to: Path | None = None,
) -> ComposeResult:
    """Apply form overrides (or a full edited YAML), write and validate.

    The composed YAML (with a header listing every change from the protocol)
    is written to ``write_to`` (a temporary file if ``None``, removed
    afterwards) and validated by :func:`load_config` on that file, i.e. by
    exactly the loader ``inveon simulate`` uses. ``output_dir`` replaces the
    configuration's ``output_dir``.
    """
    raw, _ = load_protocol(info.path)
    base_cfg = config_from_dict(raw, source_path=info.path)
    resolved = base_cfg.to_dict()
    schema = form_schema(raw, resolved)
    ferrs: dict[str, str] = {}
    errors: list[str] = []
    edited = yaml_text is not None
    if edited:
        try:
            data = yaml.safe_load(yaml_text or "")
        except yaml.YAMLError as exc:
            return ComposeResult(
                False, None, yaml_text or "", errors=[f"invalid YAML: {exc}"]
            )
        if not isinstance(data, dict):
            return ComposeResult(
                False, None, yaml_text or "", errors=["the YAML root must be a mapping"]
            )
    else:
        data, ferrs = apply_overrides(raw, resolved, schema, overrides or {})
    if str(data.get("modality", "")).lower() != info.modality:
        errors.append(
            f"modality must stay {info.modality!r} (got {data.get('modality')!r})"
        )
    if output_dir is not None:
        data["output_dir"] = output_dir
    modified = diff_configs(raw, data, resolved)
    text = render_run_yaml(
        data,
        protocol_path=info.path,
        protocol_header=info.header,
        modified=modified,
        yaml_edited=edited,
    )
    if ferrs or errors:
        return ComposeResult(False, data, text, modified, errors, ferrs)
    tmp: str | None = None
    if write_to is None:
        fd, tmp = tempfile.mkstemp(suffix=".yaml", prefix="inveon_gui_")
        os.close(fd)
        target = Path(tmp)
    else:
        target = write_to
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        cfg = load_config(target)
    except ConfigError as exc:
        msg = _clean_error(str(exc), target)
        return ComposeResult(
            False,
            data,
            text,
            modified,
            [msg],
            field_errors_from_message(msg, schema, (overrides or {}).keys()),
        )
    finally:
        if tmp is not None:
            Path(tmp).unlink(missing_ok=True)
    return ComposeResult(
        True, data, text, modified, [], {}, estimate_primaries(cfg), cfg
    )


# --------------------------------------------------------------------------
# legacy archive
# --------------------------------------------------------------------------


def legacy_status(path: str | None, source: str | None) -> dict[str, Any]:
    """State of the legacy archive directory (``INVEON_LEGACY_DIR``)."""
    out: dict[str, Any] = {
        "set": bool(path),
        "path": path,
        "source": source,
        "valid": False,
        "problems": [],
        "found": [],
    }
    if not path:
        out["problems"].append(
            "INVEON_LEGACY_DIR is not set and legacy/inveon has not been extracted "
            "in this checkout (run: python -I tools/fetch_legacy.py): protocols that "
            "need the legacy archive (voxel phantoms, emission images) will fail."
        )
        return out
    p = Path(path).expanduser()
    if not p.is_dir():
        out["problems"].append(f"{p} is not a directory")
        return out
    out["found"] = [s for s in ("PET", "SPECT", "CT") if (p / s).is_dir()]
    if not out["found"]:
        out["problems"].append(
            "no PET/, SPECT/ or CT/ subdirectory: point this at the extracted "
            "legacy inveon/ directory"
        )
    elif not (p / "PET" / "data" / "GateMaterials.db").is_file():
        out["problems"].append(
            "PET/data/GateMaterials.db not found (incomplete archive?)"
        )
    out["valid"] = not out["problems"]
    return out
