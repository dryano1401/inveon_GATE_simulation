"""YAML configuration: schema, loader, validation and provenance.

A configuration file describes one simulation (one legacy protocol). The
common part is validated here; the modality-specific section (key equal to
the modality name, e.g. ``pet:``) is validated by a function registered by
the modality package with :func:`register_modality_schema`, so the PET, SPECT
and CT engineers can add their schemas without editing this module.

Example (all numbers in the unit named by the key suffix)::

    name: pet_eppen_default
    modality: pet
    description: Default PET protocol (inveonPET.mac)
    seed: 12345                 # integer, or "auto" (drawn seed is recorded)
    number_of_threads: 1
    output_dir: output/pet_eppen_default
    world:
      size_mm: [500, 500, 500]
      material: worldDefaultAir
    physics:
      atomic_deexcitation: legacy_off    # or "on" (D-004)
      production_cut_mm: 1.0
      region_cuts_mm: {}                 # {volume: {gamma: 1.0, electron: 10.0}}
      physics_list: null                 # null = D-003 default for the modality
    timing:                              # either start/stop/slice ...
      start_s: 0
      stop_s: 10
      slice_s: 1
      # ... or explicit intervals:  intervals_s: [[0, 1], [1, 2]]
    geometry:
      mode: as_written                   # or "clean" (opt-in, D-022; PET v1_1, SPECT 1MGP10/5MWB10)
      clean_precedence: effective        # clean only: "effective" or "intended" (SPECT 5MWB10)
      opengate_overlap_check: null       # null = modality default (on in clean mode)
    provenance:
      - key: world.size_mm
        source: PET/mac/inveonPET.mac:23
        text: "setXLength 50. cm"        # optional, checked against the legacy line
    pet: {...}                           # validated by the PET schema

Unknown keys anywhere in the common part raise :class:`ConfigError`.

Modality schemas
----------------
A modality package registers a validator ``f(section: dict) -> object`` in
``inveon/<modality>/config.py``::

    from inveon.core.configuration import register_modality_schema
    register_modality_schema("pet", validate_pet_section)

:func:`load_config` imports ``inveon.<modality>.config`` automatically (if it
exists) before validating. The validator must raise :class:`ConfigError` (or
``ValueError``) on bad input and should return a dataclass or an object with
``to_dict()``; the result is stored as :attr:`SimulationConfig.modality_config`.
While no schema is registered the section is kept as a plain dict and a
warning is logged (``strict_modality=True`` turns this into an error).
"""

from __future__ import annotations

import dataclasses
import importlib
import logging
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

__all__ = [
    "BUILTIN_MODALITIES",
    "ConfigError",
    "GeometryConfig",
    "ModalityValidator",
    "PhysicsConfig",
    "ProvenanceEntry",
    "SimulationConfig",
    "TimingConfig",
    "WorldConfig",
    "config_from_dict",
    "get_modality_schema",
    "load_config",
    "register_modality_schema",
    "registered_modalities",
    "verify_provenance",
]

log = logging.getLogger(__name__)

BUILTIN_MODALITIES: tuple[str, ...] = ("pet", "spect", "ct")
GEOMETRY_MODES: tuple[str, ...] = ("as_written", "clean")
PROVENANCE_KINDS: tuple[str, ...] = (
    "legacy",  # a line of a legacy macro / data file (path relative to inveon/)
    "gate_v7_proxy",  # GATE v7.0 source used as proxy for v6 defaults (D-002)
    "specification",  # a requirement of project/SCIENTIFIC_SPECIFICATION.md
    "decision",  # an entry of project/DECISION_LOG.md
)
_LEGACY_SOURCE_RE = re.compile(
    r"^(?P<file>[A-Za-z0-9_./ -]+):(?P<a>\d+)(?:-(?P<b>\d+))?$"
)

ModalityValidator = Callable[[dict[str, Any]], Any]
_MODALITY_SCHEMAS: dict[str, ModalityValidator] = {}


class ConfigError(ValueError):
    """Invalid configuration; the message names the offending key."""


# --------------------------------------------------------------------------
# registration hook
# --------------------------------------------------------------------------


def register_modality_schema(
    modality: str, validator: ModalityValidator, *, replace: bool = False
) -> None:
    """Register the validator of the ``<modality>:`` config section.

    Raises :class:`ConfigError` if a validator is already registered for the
    modality and ``replace`` is false.
    """
    key = modality.lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]*", key):
        raise ConfigError(f"invalid modality name {modality!r}")
    if key in _MODALITY_SCHEMAS and not replace:
        raise ConfigError(f"a schema is already registered for modality {key!r}")
    _MODALITY_SCHEMAS[key] = validator


def get_modality_schema(modality: str) -> ModalityValidator | None:
    """Registered validator for ``modality`` (after trying the auto-import)."""
    key = modality.lower()
    if key not in _MODALITY_SCHEMAS:
        _autoload_schema(key)
    return _MODALITY_SCHEMAS.get(key)


def registered_modalities() -> tuple[str, ...]:
    """Built-in plus registered modality names."""
    return tuple(sorted(set(BUILTIN_MODALITIES) | set(_MODALITY_SCHEMAS)))


def _autoload_schema(modality: str) -> None:
    name = f"inveon.{modality}.config"
    try:
        importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name not in (name, f"inveon.{modality}"):
            raise
        log.debug("no config schema module %s", name)


# --------------------------------------------------------------------------
# dataclasses
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ProvenanceEntry:
    """Where a configuration value comes from.

    ``key`` is a dotted path into the configuration (list indices as
    integers, e.g. ``timing.intervals_s.0``); ``source`` is
    ``<path relative to the legacy inveon/ directory>:<line>[-<line>]`` for
    ``kind="legacy"`` (e.g. ``PET/mac/inveonPET.mac:45``), free text for the
    other kinds. ``text``, if given, must occur in the cited legacy line(s)
    (whitespace-insensitive), checked by :func:`verify_provenance`.
    """

    key: str
    source: str
    kind: str = "legacy"
    text: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class WorldConfig:
    """World box: full side lengths in mm and material name."""

    size_mm: tuple[float, float, float]
    material: str = "worldDefaultAir"


@dataclass(frozen=True)
class PhysicsConfig:
    """Physics options (see :mod:`inveon.core.physics`)."""

    atomic_deexcitation: str = "legacy_off"
    production_cut_mm: float = 1.0
    region_cuts_mm: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    physics_list: str | None = None


@dataclass(frozen=True)
class TimingConfig:
    """Acquisition time slices; one OpenGATE run per interval (SH-6). Seconds."""

    intervals_s: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class GeometryConfig:
    """Geometry variant: ``as_written`` (default, D-005) or ``clean`` (D-022).

    ``clean`` (opt-in) resolves every overlap of the as-written legacy
    geometry to one material by a documented precedence table and leaves the
    geometry unchanged elsewhere (:mod:`inveon.core.clean_geometry`). It is
    implemented for the PET ``v1_1`` scanner (phantom ``none``/``cube``,
    :mod:`inveon.pet.clean`) and the SPECT heads with the ``1MGP10`` and
    ``5MWB10`` collimators (:mod:`inveon.spect.clean`); any other
    configuration with ``mode: clean`` raises :class:`ConfigError` at load
    time. ``clean_precedence`` selects the precedence table: ``effective``
    (default; the material source photons see in the as-written build) or
    ``intended`` (the physically intended material; SPECT 5MWB10 only).

    ``opengate_overlap_check`` switches opengate's own init-time overlap
    check (``Simulation.check_volumes_overlap``). opengate treats any overlap
    as fatal, so for the as-written legacy geometries (which overlap, D-005)
    the modality simulations turn it off by default and assert the overlaps
    with :func:`inveon.core.geometry.run_overlap_check` instead. ``None``
    (default) means "modality default"
    (:attr:`inveon.core.simulation.BaseSimulation.OPENGATE_OVERLAP_CHECK`,
    always on in clean mode); ``true``/``false`` override it.
    """

    mode: str = "as_written"
    opengate_overlap_check: bool | None = None
    clean_precedence: str = "effective"


@dataclass(frozen=True)
class SimulationConfig:
    """Validated configuration of one simulation."""

    name: str
    modality: str
    world: WorldConfig
    timing: TimingConfig
    seed: int | str = "auto"
    number_of_threads: int = 1
    output_dir: str = "output"
    description: str = ""
    physics: PhysicsConfig = field(default_factory=PhysicsConfig)
    geometry: GeometryConfig = field(default_factory=GeometryConfig)
    provenance: tuple[ProvenanceEntry, ...] = ()
    modality_config: Any = None
    modality_validated: bool = False
    source_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Resolved configuration as plain JSON-compatible data."""
        mc = self.modality_config
        if hasattr(mc, "to_dict"):
            mc_dict = mc.to_dict()
        elif dataclasses.is_dataclass(mc) and not isinstance(mc, type):
            mc_dict = dataclasses.asdict(mc)
        else:
            mc_dict = mc
        return {
            "name": self.name,
            "modality": self.modality,
            "description": self.description,
            "seed": self.seed,
            "number_of_threads": self.number_of_threads,
            "output_dir": self.output_dir,
            "world": {
                "size_mm": list(self.world.size_mm),
                "material": self.world.material,
            },
            "physics": {
                "atomic_deexcitation": self.physics.atomic_deexcitation,
                "production_cut_mm": self.physics.production_cut_mm,
                "region_cuts_mm": {
                    k: dict(v) for k, v in self.physics.region_cuts_mm.items()
                },
                "physics_list": self.physics.physics_list,
            },
            "timing": {"intervals_s": [list(iv) for iv in self.timing.intervals_s]},
            "geometry": {
                "mode": self.geometry.mode,
                "opengate_overlap_check": self.geometry.opengate_overlap_check,
            },
            "provenance": [dataclasses.asdict(p) for p in self.provenance],
            self.modality: mc_dict,
            "_modality_section_validated": self.modality_validated,
            "_source_path": self.source_path,
        }

    def with_overrides(
        self, *, seed: int | str | None = None, output_dir: str | Path | None = None
    ) -> SimulationConfig:
        """Copy with command-line overrides applied (validated)."""
        changes: dict[str, Any] = {}
        if seed is not None:
            changes["seed"] = _validate_seed(seed, "seed")
        if output_dir is not None:
            changes["output_dir"] = _validate_str(str(output_dir), "output_dir")
        return dataclasses.replace(self, **changes)


# --------------------------------------------------------------------------
# validation helpers
# --------------------------------------------------------------------------


def _check_keys(
    d: Any, ctx: str, allowed: Sequence[str], required: Sequence[str] = ()
) -> dict[str, Any]:
    if not isinstance(d, Mapping):
        raise ConfigError(f"{ctx}: expected a mapping, got {type(d).__name__}")
    unknown = sorted(set(map(str, d)) - set(allowed))
    if unknown:
        raise ConfigError(
            f"{ctx}: unknown key(s) {unknown}; allowed keys are {sorted(allowed)}"
        )
    missing = [k for k in required if k not in d]
    if missing:
        raise ConfigError(f"{ctx}: missing required key(s) {missing}")
    return dict(d)


def _validate_number(v: Any, ctx: str, *, positive: bool = False) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ConfigError(f"{ctx}: expected a number, got {v!r}")
    x = float(v)
    if not math.isfinite(x):
        raise ConfigError(f"{ctx}: must be finite, got {v!r}")
    if positive and not x > 0:
        raise ConfigError(f"{ctx}: must be > 0, got {v!r}")
    return x


def _validate_int(v: Any, ctx: str, *, minimum: int | None = None) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise ConfigError(f"{ctx}: expected an integer, got {v!r}")
    if minimum is not None and v < minimum:
        raise ConfigError(f"{ctx}: must be >= {minimum}, got {v}")
    return int(v)


def _validate_str(v: Any, ctx: str) -> str:
    if not isinstance(v, str) or not v.strip():
        raise ConfigError(f"{ctx}: expected a non-empty string, got {v!r}")
    return v


def _validate_seed(v: Any, ctx: str) -> int | str:
    if v == "auto":
        return "auto"
    if isinstance(v, str) and v.isdigit():
        v = int(v)
    seed = _validate_int(v, ctx, minimum=0)
    if seed >= 2**63:
        raise ConfigError(f"{ctx}: must be < 2**63")
    return seed


def _resolve_key(data: Any, dotted: str) -> bool:
    cur = data
    for part in dotted.split("."):
        if isinstance(cur, Mapping) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False
    return True


def _parse_world(d: Any) -> WorldConfig:
    w = _check_keys(d, "world", ("size_mm", "material"), ("size_mm",))
    size = w["size_mm"]
    if not isinstance(size, list) or len(size) != 3:
        raise ConfigError("world.size_mm: expected a list of 3 numbers")
    s = tuple(
        _validate_number(x, f"world.size_mm[{i}]", positive=True)
        for i, x in enumerate(size)
    )
    mat = _validate_str(w.get("material", "worldDefaultAir"), "world.material")
    return WorldConfig(size_mm=s, material=mat)  # type: ignore[arg-type]


def _parse_physics(d: Any, modality: str) -> PhysicsConfig:
    from .physics import physics_settings  # local: avoid import cycle at load

    p = _check_keys(
        d or {},
        "physics",
        ("atomic_deexcitation", "production_cut_mm", "region_cuts_mm", "physics_list"),
    )
    cfg = PhysicsConfig(
        atomic_deexcitation=p.get("atomic_deexcitation", "legacy_off"),
        production_cut_mm=_validate_number(
            p.get("production_cut_mm", 1.0), "physics.production_cut_mm", positive=True
        ),
        region_cuts_mm=p.get("region_cuts_mm") or {},
        physics_list=p.get("physics_list"),
    )
    if modality in BUILTIN_MODALITIES:
        try:
            physics_settings(
                modality,
                cfg.atomic_deexcitation,
                cfg.production_cut_mm,
                cfg.region_cuts_mm,
                cfg.physics_list,
            )
        except ValueError as exc:
            hint = ""
            if isinstance(cfg.atomic_deexcitation, bool):
                hint = ' (YAML reads unquoted on/off as a boolean: write "on")'
            raise ConfigError(f"physics: {exc}{hint}") from exc
    return cfg


def _parse_timing(d: Any) -> TimingConfig:
    t = _check_keys(d, "timing", ("intervals_s", "start_s", "stop_s", "slice_s"))
    has_iv = "intervals_s" in t
    has_slices = any(k in t for k in ("start_s", "stop_s", "slice_s"))
    if has_iv == has_slices:
        raise ConfigError(
            "timing: give either intervals_s or all of start_s/stop_s/slice_s"
        )
    if has_iv:
        raw = t["intervals_s"]
        if not isinstance(raw, list) or not raw:
            raise ConfigError("timing.intervals_s: expected a non-empty list")
        ivs = []
        for i, iv in enumerate(raw):
            if not isinstance(iv, list) or len(iv) != 2:
                raise ConfigError(f"timing.intervals_s[{i}]: expected [start, stop]")
            ivs.append(
                (
                    _validate_number(iv[0], f"timing.intervals_s[{i}][0]"),
                    _validate_number(iv[1], f"timing.intervals_s[{i}][1]"),
                )
            )
    else:
        for k in ("start_s", "stop_s", "slice_s"):
            if k not in t:
                raise ConfigError(f"timing: missing {k}")
        start = _validate_number(t["start_s"], "timing.start_s")
        stop = _validate_number(t["stop_s"], "timing.stop_s")
        dt = _validate_number(t["slice_s"], "timing.slice_s", positive=True)
        n_float = (stop - start) / dt
        n = round(n_float)
        if n < 1 or abs(n - n_float) > 1e-9 * max(1.0, abs(n_float)):
            raise ConfigError(
                f"timing: (stop_s - start_s) / slice_s = {n_float} is not a "
                "positive integer"
            )
        ivs = [(start + i * dt, start + (i + 1) * dt) for i in range(n)]
    for i, (a, b) in enumerate(ivs):
        if not b > a:
            raise ConfigError(f"timing interval {i}: stop must be > start")
        if a < 0:
            raise ConfigError(f"timing interval {i}: start must be >= 0")
        if i and a < ivs[i - 1][1]:
            raise ConfigError(
                f"timing interval {i}: overlaps or precedes interval {i - 1}"
            )
    return TimingConfig(intervals_s=tuple(ivs))


def _parse_geometry(d: Any) -> GeometryConfig:
    g = _check_keys(
        d or {}, "geometry", ("mode", "opengate_overlap_check", "clean_precedence")
    )
    check = g.get("opengate_overlap_check")
    if check is not None and not isinstance(check, bool):
        raise ConfigError(
            f"geometry.opengate_overlap_check: expected true, false or null, got {check!r}"
        )
    mode = g.get("mode", "as_written")
    if mode not in GEOMETRY_MODES:
        raise ConfigError(
            f"geometry.mode: expected one of {GEOMETRY_MODES}, got {mode!r}"
        )
    precedence = g.get("clean_precedence")
    if precedence is not None and mode != "clean":
        raise ConfigError("geometry.clean_precedence: only allowed with mode 'clean'")
    if precedence is None:
        precedence = "effective"
    from .clean_geometry import CLEAN_PRECEDENCES

    if precedence not in CLEAN_PRECEDENCES:
        raise ConfigError(
            f"geometry.clean_precedence: expected one of {CLEAN_PRECEDENCES}, "
            f"got {precedence!r}"
        )
    return GeometryConfig(
        mode=mode, opengate_overlap_check=check, clean_precedence=precedence
    )


def _parse_provenance(d: Any, raw: Mapping[str, Any]) -> tuple[ProvenanceEntry, ...]:
    if d is None:
        return ()
    if not isinstance(d, list):
        raise ConfigError("provenance: expected a list")
    out = []
    for i, item in enumerate(d):
        ctx = f"provenance[{i}]"
        e = _check_keys(
            item, ctx, ("key", "source", "kind", "text", "note"), ("key", "source")
        )
        key = _validate_str(e["key"], f"{ctx}.key")
        source = _validate_str(e["source"], f"{ctx}.source")
        kind = e.get("kind", "legacy")
        if kind not in PROVENANCE_KINDS:
            raise ConfigError(f"{ctx}.kind: expected one of {PROVENANCE_KINDS}")
        if kind == "legacy":
            m = _LEGACY_SOURCE_RE.match(source)
            if not m:
                raise ConfigError(
                    f"{ctx}.source: expected '<file>:<line>[-<line>]', got {source!r}"
                )
            if m.group("b") and int(m.group("b")) < int(m.group("a")):
                raise ConfigError(f"{ctx}.source: bad line range {source!r}")
        if not _resolve_key(raw, key):
            raise ConfigError(
                f"{ctx}.key: {key!r} does not exist in this configuration"
            )
        text = e.get("text")
        note = e.get("note")
        if text is not None:
            text = _validate_str(str(text), f"{ctx}.text")
        out.append(ProvenanceEntry(key, source, kind, text, note))
    return tuple(out)


# --------------------------------------------------------------------------
# public API
# --------------------------------------------------------------------------

_TOP_KEYS = (
    "name",
    "modality",
    "description",
    "seed",
    "number_of_threads",
    "output_dir",
    "world",
    "physics",
    "timing",
    "geometry",
    "provenance",
)


def config_from_dict(
    data: Mapping[str, Any],
    *,
    source_path: str | Path | None = None,
    strict_modality: bool = False,
) -> SimulationConfig:
    """Validate a configuration mapping (e.g. parsed YAML).

    Raises :class:`ConfigError` on unknown keys, missing keys, bad values,
    ``geometry.mode: clean`` where it is not implemented (D-022) or an invalid
    modality section.
    """
    if not isinstance(data, Mapping):
        raise ConfigError("configuration root must be a mapping")
    modality = data.get("modality")
    if not isinstance(modality, str):
        raise ConfigError("modality: required string")
    modality = modality.lower()
    validator = get_modality_schema(modality)
    if modality not in BUILTIN_MODALITIES and validator is None:
        raise ConfigError(
            f"modality: unknown modality {modality!r}; known: {registered_modalities()}"
        )
    top = _check_keys(
        data,
        "configuration",
        (*_TOP_KEYS, modality),
        ("name", "modality", "world", "timing"),
    )
    name = _validate_str(top["name"], "name")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise ConfigError("name: only letters, digits, '_', '-', '.' are allowed")
    description = top.get("description", "") or ""
    if not isinstance(description, str):
        raise ConfigError("description: expected a string")
    section = top.get(modality)
    modality_validated = False
    if section is None:
        modality_config: Any = None
        if validator is not None:
            modality_config = _run_validator(validator, {}, modality)
            modality_validated = True
    elif validator is None:
        if strict_modality:
            raise ConfigError(
                f"{modality}: no schema registered for this modality section "
                f"(inveon.{modality}.config not available)"
            )
        log.warning(
            "section %r kept unvalidated: no schema registered for modality %r",
            modality,
            modality,
        )
        if not isinstance(section, Mapping):
            raise ConfigError(f"{modality}: expected a mapping")
        modality_config = dict(section)
    else:
        if not isinstance(section, Mapping):
            raise ConfigError(f"{modality}: expected a mapping")
        modality_config = _run_validator(validator, dict(section), modality)
        modality_validated = True
    geometry = _parse_geometry(top.get("geometry"))
    if geometry.mode == "clean":
        from .clean_geometry import check_clean_supported

        check_clean_supported(modality, modality_config, geometry.clean_precedence)
    return SimulationConfig(
        name=name,
        modality=modality,
        description=description,
        seed=_validate_seed(top.get("seed", "auto"), "seed"),
        number_of_threads=_validate_int(
            top.get("number_of_threads", 1), "number_of_threads", minimum=1
        ),
        output_dir=_validate_str(str(top.get("output_dir", "output")), "output_dir"),
        world=_parse_world(top["world"]),
        physics=_parse_physics(top.get("physics"), modality),
        timing=_parse_timing(top["timing"]),
        geometry=geometry,
        provenance=_parse_provenance(top.get("provenance"), data),
        modality_config=modality_config,
        modality_validated=modality_validated,
        source_path=str(source_path) if source_path is not None else None,
    )


def _run_validator(
    validator: ModalityValidator, section: dict[str, Any], modality: str
) -> Any:
    try:
        return validator(section)
    except (ValueError, TypeError, KeyError) as exc:  # ConfigError is a ValueError
        raise ConfigError(f"{modality}: {exc}") from exc


def load_config(path: str | Path, *, strict_modality: bool = False) -> SimulationConfig:
    """Load and validate a YAML configuration file."""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read configuration {p}: {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{p}: invalid YAML: {exc}") from exc
    if data is None:
        raise ConfigError(f"{p}: empty configuration")
    try:
        return config_from_dict(
            data, source_path=p.resolve(), strict_modality=strict_modality
        )
    except ConfigError as exc:
        raise ConfigError(f"{p}: {exc}") from exc


def verify_provenance(config: SimulationConfig, legacy_dir: str | Path) -> list[str]:
    """Check legacy provenance entries against an extracted legacy archive.

    ``legacy_dir`` is the extracted ``inveon/`` directory (the one containing
    ``PET``, ``SPECT``, ``CT``), i.e. ``$INVEON_LEGACY_DIR``. For every entry of
    kind ``legacy``: the file must exist, the line range must be inside the
    file and, if ``text`` is given, it must occur in the cited line(s) after
    collapsing whitespace. Returns a list of problems (empty if all pass).
    The legacy files are only read, never modified.
    """
    root = Path(legacy_dir)
    problems: list[str] = []
    for e in config.provenance:
        if e.kind != "legacy":
            continue
        m = _LEGACY_SOURCE_RE.match(e.source)
        if m is None:  # pragma: no cover - rejected at parse time
            problems.append(f"{e.key}: bad source {e.source!r}")
            continue
        f = (root / m.group("file")).resolve()
        if root.resolve() not in f.parents:
            problems.append(
                f"{e.key}: source {e.source!r} escapes the legacy directory"
            )
            continue
        if not f.is_file():
            problems.append(f"{e.key}: legacy file not found: {m.group('file')}")
            continue
        lines = f.read_text(encoding="latin-1").splitlines()
        a = int(m.group("a"))
        b = int(m.group("b") or a)
        if a < 1 or b > len(lines):
            problems.append(
                f"{e.key}: line(s) {a}-{b} outside {m.group('file')} ({len(lines)} lines)"
            )
            continue
        if e.text is not None:
            cited = " ".join(" ".join(lines[a - 1 : b]).split())
            wanted = " ".join(e.text.split())
            if wanted not in cited:
                problems.append(
                    f"{e.key}: text {e.text!r} not found in {e.source}: {cited!r}"
                )
    return problems
