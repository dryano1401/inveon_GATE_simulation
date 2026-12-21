"""Schema of the ``pet:`` configuration section (registered with the core loader).

Example (all keys optional; a simulation needs at least one source)::

    pet:
      geometry_variant: v1_1      # default; or archive_2012_07 (opt-in, see geometry.py)
      legacy_dir: null            # default: $INVEON_LEGACY_DIR
      cache_dir: null             # default: <output_dir>/cache (converted images)
      phantom:
        type: eppen_voxel         # see PHANTOM_TYPES
        insertion: before_bed     # world-daughter order relative to BED
        image: PET/data/eppen_8bit_412_412_468_phantom.raw.gate
        label_table: PET/data/eppen.map
      sources:
        - name: eppenlo
          kind: voxel             # point | cylinder | box | voxel
          particle: back_to_back  # back_to_back (511 keV, collinear) | e+ (F18) | "ion Z A"
          image: PET/data/eppen_8bit_412_412_468_emission.raw.gate
          scale_Bq_per_value: 5.7382
          half_life_s: 6586
      digitizer:
        energy_window_keV: [250, 750]
      coincidence:
        multiples_policy: takeWinnerOfGoods   # default (paper, D-018); or keepIfAllAreGoods (shipped)
        write_final_coinc: false
      output:
        keep_hits: true

Unknown keys anywhere raise :class:`~inveon.core.configuration.ConfigError`.
Defaults of the digitizer/sorter parameters are the legacy values of
:mod:`inveon.pet.constants` (PET-3, PET-4), except the multiples policy, whose default is the
paper's ``takeWinnerOfGoods`` by owner decision D-018 (the shipped macro ran
with GATE's ``keepIfAllAreGoods``: ``configs/pet/as_shipped.yaml``). Other
deliberate deviations (e.g. the 350-650 keV window of the paper protocols)
are written in a YAML file.
"""

# Unit suffixes (Bq, keV, MeV) and legacy GATE branch names (rsectorID, ...)
# keep their conventional case (N803/N815 ignored in pyproject.toml).

from __future__ import annotations

import dataclasses
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from inveon.core.clean_geometry import register_clean_support
from inveon.core.configuration import ConfigError, register_modality_schema

from . import constants as pc

__all__ = [
    "GEOMETRY_VARIANTS",
    "MULTIPLES_POLICIES",
    "PHANTOM_TYPES",
    "SOURCE_KINDS",
    "CoincidenceConfig",
    "DigitizerConfig",
    "OutputConfig",
    "PETConfig",
    "PhantomConfig",
    "SourceConfig",
    "validate_pet_section",
]

#: Phantoms implemented in :mod:`inveon.phantoms.pet_phantoms`.
PHANTOM_TYPES: tuple[str, ...] = (
    "none",
    "eppen_voxel",  # voxelized_eppen_phantom.mac
    "nema_nu4_mouse",  # NEMA_NU_4_MOUSE.mac
    "nema_nu4_mouse_f18_250m",  # phantom part of NEMA_NU_4_MOUSE_F18_250m.mac
    "nema_nu4_rat",  # NEMA_NU_4_RAT.mac
    "nema_nu4_rat_f18_500m",  # phantom part of NEMA_NU_4_RAT_F18_500m.mac
    "nemaiq",  # NEMAIQ_part1.mac
    "cube",  # paper protocol: point source holder (not a legacy macro)
)
PHANTOM_INSERTIONS: tuple[str, ...] = ("before_bed", "after_bed")
SOURCE_KINDS: tuple[str, ...] = ("point", "cylinder", "box", "voxel")
PARTICLES: tuple[str, ...] = ("back_to_back", "e+")
#: ``"ion Z A"`` (opengate syntax): a radioactive ion at rest, decayed by
#: Geant4 radioactive decay (e.g. ``"ion 11 22"`` for Na-22). Opt-in; point,
#: cylinder and box sources only.
ION_PARTICLE_RE = re.compile(r"^ion (?P<Z>[1-9]\d?\d?) (?P<A>[1-9]\d?\d?)$")
#: ``pet.geometry_variant`` values (:data:`inveon.pet.geometry.GEOMETRY_VARIANTS`).
GEOMETRY_VARIANTS: tuple[str, ...] = ("v1_1", "archive_2012_07")
#: PET-4 multiples policies ported from GateCoincidenceSorter.cc (v7.0).
MULTIPLES_POLICIES: tuple[str, ...] = ("keepIfAllAreGoods", "takeWinnerOfGoods")


def _keys(
    d: Any, ctx: str, allowed: Sequence[str], required: Sequence[str] = ()
) -> dict:
    if d is None:
        d = {}
    if not isinstance(d, Mapping):
        raise ConfigError(f"{ctx}: expected a mapping, got {type(d).__name__}")
    unknown = sorted(set(map(str, d)) - set(allowed))
    if unknown:
        raise ConfigError(f"{ctx}: unknown key(s) {unknown}; allowed {sorted(allowed)}")
    missing = [k for k in required if k not in d]
    if missing:
        raise ConfigError(f"{ctx}: missing key(s) {missing}")
    return dict(d)


def _num(v: Any, ctx: str, *, positive: bool = False, nonneg: bool = False) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ConfigError(f"{ctx}: expected a number, got {v!r}")
    x = float(v)
    if not math.isfinite(x):
        raise ConfigError(f"{ctx}: must be finite")
    if positive and not x > 0:
        raise ConfigError(f"{ctx}: must be > 0, got {v!r}")
    if nonneg and x < 0:
        raise ConfigError(f"{ctx}: must be >= 0, got {v!r}")
    return x


def _vec3(v: Any, ctx: str) -> tuple[float, float, float]:
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise ConfigError(f"{ctx}: expected a list of 3 numbers")
    return tuple(_num(x, f"{ctx}[{i}]") for i, x in enumerate(v))  # type: ignore[return-value]


def _str(v: Any, ctx: str, choices: Sequence[str] | None = None) -> str:
    if not isinstance(v, str) or not v:
        raise ConfigError(f"{ctx}: expected a non-empty string, got {v!r}")
    if choices is not None and v not in choices:
        raise ConfigError(f"{ctx}: expected one of {list(choices)}, got {v!r}")
    return v


def _opt_str(v: Any, ctx: str) -> str | None:
    return None if v is None else _str(v, ctx)


def _bool(v: Any, ctx: str) -> bool:
    if not isinstance(v, bool):
        raise ConfigError(f"{ctx}: expected true/false, got {v!r}")
    return v


@dataclass(frozen=True)
class PhantomConfig:
    """Phantom selection (PET-5)."""

    type: str = "none"
    insertion: str = "before_bed"
    image: str | None = None
    label_table: str | None = None
    translation_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    size_mm: tuple[float, float, float] | None = None
    material: str | None = None


@dataclass(frozen=True)
class SourceConfig:
    """One source (PET-5). Lengths mm, activities Bq, times s."""

    name: str
    kind: str
    particle: str
    activity_Bq: float | None = None
    scale_Bq_per_value: float | None = None
    image: str | None = None
    centre_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    corner_mm: tuple[float, float, float] | None = None
    radius_mm: float | None = None
    half_z_mm: float | None = None
    size_mm: tuple[float, float, float] | None = None
    half_life_s: float | None = None
    forbid: tuple[str, ...] = ()


@dataclass(frozen=True)
class DigitizerConfig:
    """PET-3 singles chain parameters (defaults = legacy)."""

    energy_window_keV: tuple[float, float] = (pc.THRESHOLD_KEV, pc.UPHOLD_KEV)
    blur_resolution: float = pc.BLUR_RESOLUTION
    blur_reference_keV: float = pc.BLUR_EREF_KEV
    dead_time_ns: float = pc.DEADTIME_PS * 1e-3
    dead_time_mode: str = pc.DEADTIME_MODE


@dataclass(frozen=True)
class CoincidenceConfig:
    """PET-4 sorter parameters (defaults = legacy)."""

    multiples_policy: str = pc.MULTIPLES_POLICY
    prompt_window_ns: float = pc.PROMPT_WINDOW_NS
    delay_window_ns: float = pc.DELAY_WINDOW_NS
    delay_offset_ns: float = pc.DELAY_OFFSET_NS
    min_sector_difference: int = pc.MIN_SECTOR_DIFFERENCE
    write_final_coinc: bool = False


@dataclass(frozen=True)
class OutputConfig:
    """Output switches (PET-7)."""

    keep_hits: bool = True


@dataclass(frozen=True)
class PETConfig:
    """Validated ``pet:`` section."""

    sources: tuple[SourceConfig, ...]
    phantom: PhantomConfig = field(default_factory=PhantomConfig)
    digitizer: DigitizerConfig = field(default_factory=DigitizerConfig)
    coincidence: CoincidenceConfig = field(default_factory=CoincidenceConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    legacy_dir: str | None = None
    cache_dir: str | None = None
    geometry_variant: str = "v1_1"

    def to_dict(self) -> dict[str, Any]:
        """JSON-compatible representation (manifest)."""
        return dataclasses.asdict(self)


def _parse_phantom(d: Any) -> PhantomConfig:
    p = _keys(
        d,
        "pet.phantom",
        (
            "type",
            "insertion",
            "image",
            "label_table",
            "translation_mm",
            "size_mm",
            "material",
        ),
    )
    typ = _str(p.get("type", "none"), "pet.phantom.type", PHANTOM_TYPES)
    ins = _str(
        p.get("insertion", "before_bed"), "pet.phantom.insertion", PHANTOM_INSERTIONS
    )
    cfg = PhantomConfig(
        type=typ,
        insertion=ins,
        image=_opt_str(p.get("image"), "pet.phantom.image"),
        label_table=_opt_str(p.get("label_table"), "pet.phantom.label_table"),
        translation_mm=_vec3(
            p.get("translation_mm", [0, 0, 0]), "pet.phantom.translation_mm"
        ),
        size_mm=None
        if p.get("size_mm") is None
        else _vec3(p["size_mm"], "pet.phantom.size_mm"),
        material=_opt_str(p.get("material"), "pet.phantom.material"),
    )
    if typ == "eppen_voxel" and (cfg.image is None or cfg.label_table is None):
        raise ConfigError("pet.phantom: eppen_voxel needs 'image' and 'label_table'")
    if typ == "cube" and (cfg.size_mm is None or cfg.material is None):
        raise ConfigError("pet.phantom: cube needs 'size_mm' and 'material'")
    if typ not in ("eppen_voxel",) and (cfg.image or cfg.label_table):
        raise ConfigError(f"pet.phantom: 'image'/'label_table' not allowed for {typ}")
    return cfg


def _parse_source(d: Any, i: int) -> SourceConfig:
    ctx = f"pet.sources[{i}]"
    s = _keys(
        d,
        ctx,
        (
            "name",
            "kind",
            "particle",
            "activity_Bq",
            "scale_Bq_per_value",
            "image",
            "centre_mm",
            "corner_mm",
            "radius_mm",
            "half_z_mm",
            "size_mm",
            "half_life_s",
            "forbid",
        ),
        ("name", "kind", "particle"),
    )
    kind = _str(s["kind"], f"{ctx}.kind", SOURCE_KINDS)
    forbid = s.get("forbid", []) or []
    if not isinstance(forbid, list) or not all(isinstance(x, str) for x in forbid):
        raise ConfigError(f"{ctx}.forbid: expected a list of volume names")
    particle = _str(s["particle"], f"{ctx}.particle")
    is_ion = ION_PARTICLE_RE.match(particle) is not None
    if particle not in PARTICLES and not is_ion:
        raise ConfigError(
            f"{ctx}.particle: expected one of {list(PARTICLES)} or 'ion Z A', "
            f"got {particle!r}"
        )
    src = SourceConfig(
        name=_str(s["name"], f"{ctx}.name"),
        kind=kind,
        particle=particle,
        activity_Bq=None
        if s.get("activity_Bq") is None
        else _num(s["activity_Bq"], f"{ctx}.activity_Bq", positive=True),
        scale_Bq_per_value=None
        if s.get("scale_Bq_per_value") is None
        else _num(s["scale_Bq_per_value"], f"{ctx}.scale_Bq_per_value", positive=True),
        image=_opt_str(s.get("image"), f"{ctx}.image"),
        centre_mm=_vec3(s.get("centre_mm", [0, 0, 0]), f"{ctx}.centre_mm"),
        corner_mm=None
        if s.get("corner_mm") is None
        else _vec3(s["corner_mm"], f"{ctx}.corner_mm"),
        radius_mm=None
        if s.get("radius_mm") is None
        else _num(s["radius_mm"], f"{ctx}.radius_mm", positive=True),
        half_z_mm=None
        if s.get("half_z_mm") is None
        else _num(s["half_z_mm"], f"{ctx}.half_z_mm", positive=True),
        size_mm=None
        if s.get("size_mm") is None
        else _vec3(s["size_mm"], f"{ctx}.size_mm"),
        half_life_s=None
        if s.get("half_life_s") is None
        else _num(s["half_life_s"], f"{ctx}.half_life_s", positive=True),
        forbid=tuple(forbid),
    )
    if src.corner_mm is not None and kind != "voxel":
        raise ConfigError(
            f"{ctx}: 'corner_mm' (legacy setPosition) is for voxel sources"
        )
    if kind == "voxel":
        if src.image is None or src.scale_Bq_per_value is None:
            raise ConfigError(
                f"{ctx}: voxel source needs 'image' and 'scale_Bq_per_value'"
            )
        if src.activity_Bq is not None:
            raise ConfigError(
                f"{ctx}: voxel activity is scale x sum(values); do not give activity_Bq"
            )
    else:
        if src.activity_Bq is None:
            raise ConfigError(f"{ctx}: 'activity_Bq' is required")
        if src.image is not None or src.scale_Bq_per_value is not None:
            raise ConfigError(
                f"{ctx}: 'image'/'scale_Bq_per_value' only for voxel sources"
            )
    if kind == "cylinder" and (src.radius_mm is None or src.half_z_mm is None):
        raise ConfigError(f"{ctx}: cylinder source needs radius_mm and half_z_mm")
    if kind == "box" and src.size_mm is None:
        raise ConfigError(f"{ctx}: box source needs size_mm")
    if is_ion and (kind == "voxel" or src.forbid):
        raise ConfigError(
            f"{ctx}: ion sources are implemented for point/cylinder/box only"
        )
    if src.forbid and kind != "cylinder":
        raise ConfigError(f"{ctx}: 'forbid' is only implemented for cylinder sources")
    return src


def _parse_digitizer(d: Any) -> DigitizerConfig:
    p = _keys(
        d,
        "pet.digitizer",
        (
            "energy_window_keV",
            "blur_resolution",
            "blur_reference_keV",
            "dead_time_ns",
            "dead_time_mode",
        ),
    )
    base = DigitizerConfig()
    win = p.get("energy_window_keV", list(base.energy_window_keV))
    if not isinstance(win, list) or len(win) != 2:
        raise ConfigError("pet.digitizer.energy_window_keV: expected [low, high]")
    lo = _num(win[0], "pet.digitizer.energy_window_keV[0]", nonneg=True)
    hi = _num(win[1], "pet.digitizer.energy_window_keV[1]", positive=True)
    if not hi > lo:
        raise ConfigError("pet.digitizer.energy_window_keV: high must be > low")
    return DigitizerConfig(
        energy_window_keV=(lo, hi),
        blur_resolution=_num(
            p.get("blur_resolution", base.blur_resolution),
            "pet.digitizer.blur_resolution",
            nonneg=True,
        ),
        blur_reference_keV=_num(
            p.get("blur_reference_keV", base.blur_reference_keV),
            "pet.digitizer.blur_reference_keV",
            positive=True,
        ),
        dead_time_ns=_num(
            p.get("dead_time_ns", base.dead_time_ns),
            "pet.digitizer.dead_time_ns",
            nonneg=True,
        ),
        dead_time_mode=_str(
            p.get("dead_time_mode", base.dead_time_mode),
            "pet.digitizer.dead_time_mode",
            ("paralysable", "nonparalysable"),
        ),
    )


def _parse_coincidence(d: Any) -> CoincidenceConfig:
    p = _keys(
        d,
        "pet.coincidence",
        (
            "multiples_policy",
            "prompt_window_ns",
            "delay_window_ns",
            "delay_offset_ns",
            "min_sector_difference",
            "write_final_coinc",
        ),
    )
    base = CoincidenceConfig()
    msd = p.get("min_sector_difference", base.min_sector_difference)
    if isinstance(msd, bool) or not isinstance(msd, int) or msd < 0:
        raise ConfigError(
            "pet.coincidence.min_sector_difference: expected an integer >= 0"
        )
    return CoincidenceConfig(
        multiples_policy=_str(
            p.get("multiples_policy", base.multiples_policy),
            "pet.coincidence.multiples_policy",
            MULTIPLES_POLICIES,
        ),
        prompt_window_ns=_num(
            p.get("prompt_window_ns", base.prompt_window_ns),
            "pet.coincidence.prompt_window_ns",
            positive=True,
        ),
        delay_window_ns=_num(
            p.get("delay_window_ns", base.delay_window_ns),
            "pet.coincidence.delay_window_ns",
            positive=True,
        ),
        delay_offset_ns=_num(
            p.get("delay_offset_ns", base.delay_offset_ns),
            "pet.coincidence.delay_offset_ns",
            nonneg=True,
        ),
        min_sector_difference=msd,
        write_final_coinc=_bool(
            p.get("write_final_coinc", base.write_final_coinc),
            "pet.coincidence.write_final_coinc",
        ),
    )


def _parse_output(d: Any) -> OutputConfig:
    p = _keys(d, "pet.output", ("keep_hits",))
    return OutputConfig(
        keep_hits=_bool(p.get("keep_hits", True), "pet.output.keep_hits")
    )


def validate_pet_section(section: dict[str, Any]) -> PETConfig:
    """Validator registered for the ``pet:`` section."""
    s = _keys(
        section,
        "pet",
        (
            "legacy_dir",
            "cache_dir",
            "phantom",
            "sources",
            "digitizer",
            "coincidence",
            "output",
            "geometry_variant",
        ),
    )
    raw_sources = s.get("sources", [])
    if not isinstance(raw_sources, list):
        raise ConfigError("pet.sources: expected a list")
    sources = tuple(_parse_source(x, i) for i, x in enumerate(raw_sources))
    names = [x.name for x in sources]
    if len(set(names)) != len(names):
        raise ConfigError(f"pet.sources: duplicate source names {names}")
    return PETConfig(
        sources=sources,
        phantom=_parse_phantom(s.get("phantom")),
        digitizer=_parse_digitizer(s.get("digitizer")),
        coincidence=_parse_coincidence(s.get("coincidence")),
        output=_parse_output(s.get("output")),
        legacy_dir=_opt_str(s.get("legacy_dir"), "pet.legacy_dir"),
        cache_dir=_opt_str(s.get("cache_dir"), "pet.cache_dir"),
        geometry_variant=_str(
            s.get("geometry_variant", "v1_1"),
            "pet.geometry_variant",
            GEOMETRY_VARIANTS,
        ),
    )


def _check_clean(pet: Any, precedence: str) -> None:
    """``geometry.mode: clean`` support check (:mod:`inveon.pet.clean`, D-022)."""
    from .clean import check_clean_config

    check_clean_config(pet, precedence)


register_modality_schema("pet", validate_pet_section, replace=True)
register_clean_support("pet", _check_clean)
