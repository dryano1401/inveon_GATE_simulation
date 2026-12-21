"""Schema of the ``spect:`` configuration section (registered on import).

Example::

    spect:
      macros:                       # legacy macros replayed in order
        - SPECT/mac/template_1MGP10.mac
      ror_mm: 30                    # T = ROR - 2.5 + 100 (SP-1); null = as written
      heads: null                   # ring repeat number override; null = macro
      head_orbit_speed_deg_per_s: null   # override; null = macro (0 if unset)
      user_files: {}                # replacement files for missing macros (Q-FILES)
      paper_sources: []             # ["tc99m_sphere"] (paper) or ["tc99m_uniform_cylinder"] (archive)
      paper_phantoms: []            # ["water_sphere_r10mm"]: reconstructed from the paper
      histogram_semantics: discrete # GPS User histograms (F-SP7): discrete | geant4_9.4
      force_crystal_sd: false       # attach the pixel SD even if the macro does not
      outputs:
        hits: true                  # raw pixel hits ROOT file
        singles: true               # offline digitizer stages (ROOT)
        id_projection: true         # SP-7a 2x72x72 uint16 per run + merge
        interfile: from_macro       # SP-7b: from_macro | none | {mapping}
      test_source: null             # explicitly labelled test-only source

``macros`` entries are ``MACRO_COMMANDS`` keys (``SPECT/mac/x.mac``), optionally
with a line range (``SPECT/mac/template_1MGP10.mac:44-62``). Everything not in
the section comes from the macros (SP-1...SP-7).

``test_source`` (tests and validation only, never in a ported protocol): an
isotropic point source ``{position_mm: [x, y, z], energy_kev: E,
activity_bq: A, replace_legacy_sources: true}``. No angular restriction is
implemented (none is used by any test or reported number).
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any

from inveon.core.clean_geometry import register_clean_support
from inveon.core.configuration import ConfigError, register_modality_schema

from .constants import MACRO_COMMANDS
from .legacy import MacroError, resolve_root

__all__ = [
    "HISTOGRAM_SEMANTICS",
    "PAPER_PHANTOMS",
    "PAPER_SOURCES",
    "InterfileOptions",
    "SPECTConfig",
    "SPECTOutputs",
    "TestSource",
    "validate_spect_section",
]

HISTOGRAM_SEMANTICS = ("discrete", "geant4_9.4")
#: Reconstructed (non-legacy) sources: ``tc99m_sphere`` from the paper,
#: ``tc99m_uniform_cylinder`` from the development archive.
PAPER_SOURCES = ("tc99m_sphere", "tc99m_uniform_cylinder")
PAPER_PHANTOMS = ("water_sphere_r10mm",)
_PLANES = ("YZ",)
_FRAMES = ("head", "pixel_local")


@dataclass(frozen=True)
class InterfileOptions:
    """SP-7b position-binned projection (``/gate/output/projection``)."""

    pixel_number: tuple[int, int]
    pixel_size_mm: tuple[float, float]
    plane: str = "YZ"
    frame: str = "head"


@dataclass(frozen=True)
class SPECTOutputs:
    hits: bool = True
    singles: bool = True
    id_projection: bool = True
    interfile: str | InterfileOptions | None = "from_macro"


@dataclass(frozen=True)
class TestSource:
    """Test-only point source (never used by ported protocol configs)."""

    position_mm: tuple[float, float, float]
    energy_kev: float
    activity_bq: float
    replace_legacy_sources: bool = True


@dataclass(frozen=True)
class SPECTConfig:
    macros: tuple[str, ...]
    ror_mm: float | None = None
    heads: int | None = None
    head_orbit_speed_deg_per_s: float | None = None
    user_files: dict[str, str] = field(default_factory=dict)
    paper_sources: tuple[str, ...] = ()
    paper_phantoms: tuple[str, ...] = ()
    histogram_semantics: str = "discrete"
    force_crystal_sd: bool = False
    outputs: SPECTOutputs = field(default_factory=SPECTOutputs)
    test_source: TestSource | None = None

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def _num(v: Any, ctx: str, positive: bool = False) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ConfigError(f"{ctx}: expected a number, got {v!r}")
    if positive and not v > 0:
        raise ConfigError(f"{ctx}: must be > 0")
    return float(v)


def _vec(v: Any, ctx: str, n: int = 3) -> tuple[float, ...]:
    if not isinstance(v, list) or len(v) != n:
        raise ConfigError(f"{ctx}: expected a list of {n} numbers")
    return tuple(_num(x, f"{ctx}[{i}]") for i, x in enumerate(v))


def _keys(d: Any, ctx: str, allowed: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(d, dict):
        raise ConfigError(f"{ctx}: expected a mapping")
    unknown = sorted(set(d) - set(allowed))
    if unknown:
        raise ConfigError(f"{ctx}: unknown key(s) {unknown}; allowed {list(allowed)}")
    return d


def _outputs(d: Any) -> SPECTOutputs:
    d = _keys(
        d or {}, "spect.outputs", ("hits", "singles", "id_projection", "interfile")
    )
    inter = d.get("interfile", "from_macro")
    if isinstance(inter, dict):
        i = _keys(
            inter,
            "spect.outputs.interfile",
            ("pixel_number", "pixel_size_mm", "plane", "frame"),
        )
        pn = i.get("pixel_number")
        if (
            not isinstance(pn, list)
            or len(pn) != 2
            or not all(isinstance(x, int) and x > 0 for x in pn)
        ):
            raise ConfigError("spect.outputs.interfile.pixel_number: two integers > 0")
        ps = _vec(i.get("pixel_size_mm"), "spect.outputs.interfile.pixel_size_mm", 2)
        plane = i.get("plane", "YZ")
        frame = i.get("frame", "head")
        if plane not in _PLANES:
            raise ConfigError(f"spect.outputs.interfile.plane: one of {_PLANES}")
        if frame not in _FRAMES:
            raise ConfigError(f"spect.outputs.interfile.frame: one of {_FRAMES}")
        inter = InterfileOptions(tuple(pn), ps, plane, frame)  # type: ignore[arg-type]
    elif inter not in ("from_macro", None, "none"):
        raise ConfigError("spect.outputs.interfile: from_macro, none or a mapping")
    if inter == "none":
        inter = None
    flags = {}
    for k in ("hits", "singles", "id_projection"):
        v = d.get(k, True)
        if not isinstance(v, bool):
            raise ConfigError(f"spect.outputs.{k}: expected true/false")
        flags[k] = v
    return SPECTOutputs(interfile=inter, **flags)


def _test_source(d: Any) -> TestSource | None:
    if d is None:
        return None
    d = _keys(
        d,
        "spect.test_source",
        (
            "position_mm",
            "energy_kev",
            "activity_bq",
            "replace_legacy_sources",
        ),
    )
    rep = d.get("replace_legacy_sources", True)
    if not isinstance(rep, bool):
        raise ConfigError("spect.test_source.replace_legacy_sources: true/false")
    return TestSource(
        position_mm=_vec(d.get("position_mm"), "spect.test_source.position_mm"),  # type: ignore[arg-type]
        energy_kev=_num(d.get("energy_kev"), "spect.test_source.energy_kev", True),
        activity_bq=_num(d.get("activity_bq"), "spect.test_source.activity_bq", True),
        replace_legacy_sources=rep,
    )


def validate_spect_section(section: dict[str, Any]) -> SPECTConfig:
    """Validate the ``spect:`` section; raises :class:`ConfigError`."""
    d = _keys(
        section,
        "spect",
        (
            "macros",
            "ror_mm",
            "heads",
            "head_orbit_speed_deg_per_s",
            "user_files",
            "paper_sources",
            "paper_phantoms",
            "histogram_semantics",
            "force_crystal_sd",
            "outputs",
            "test_source",
        ),
    )
    # An absent section (core: ``validator({})``) gives the defaults with no
    # macros; SPECTSimulation refuses to build without macros.
    macros = d.get("macros", [] if not section else None)
    if section and (not isinstance(macros, list) or not macros):
        raise ConfigError("spect.macros: required non-empty list of macro references")
    for i, m in enumerate(macros):
        if not isinstance(m, str):
            raise ConfigError(f"spect.macros[{i}]: expected a string")
        try:
            key, _, _ = resolve_root(m)
        except MacroError as exc:
            raise ConfigError(f"spect.macros[{i}]: {exc}") from exc
        if key not in MACRO_COMMANDS and key not in (d.get("user_files") or {}):
            raise ConfigError(f"spect.macros[{i}]: {key} is not a transcribed macro")
    ror = d.get("ror_mm")
    if ror is not None:
        ror = _num(ror, "spect.ror_mm", positive=True)
    heads = d.get("heads")
    if heads is not None and (
        isinstance(heads, bool) or not isinstance(heads, int) or heads < 1
    ):
        raise ConfigError("spect.heads: integer >= 1 or null")
    speed = d.get("head_orbit_speed_deg_per_s")
    if speed is not None:
        speed = _num(speed, "spect.head_orbit_speed_deg_per_s")
    uf = d.get("user_files") or {}
    if not isinstance(uf, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in uf.items()
    ):
        raise ConfigError("spect.user_files: mapping macro key -> file path")
    ps = d.get("paper_sources") or []
    if not isinstance(ps, list) or any(p not in PAPER_SOURCES for p in ps):
        raise ConfigError(f"spect.paper_sources: list of {PAPER_SOURCES}")
    pp = d.get("paper_phantoms") or []
    if not isinstance(pp, list) or any(p not in PAPER_PHANTOMS for p in pp):
        raise ConfigError(f"spect.paper_phantoms: list of {PAPER_PHANTOMS}")
    hs = d.get("histogram_semantics", "discrete")
    if hs not in HISTOGRAM_SEMANTICS:
        raise ConfigError(f"spect.histogram_semantics: one of {HISTOGRAM_SEMANTICS}")
    fsd = d.get("force_crystal_sd", False)
    if not isinstance(fsd, bool):
        raise ConfigError("spect.force_crystal_sd: true/false")
    return SPECTConfig(
        macros=tuple(macros),
        ror_mm=ror,
        heads=heads,
        head_orbit_speed_deg_per_s=speed,
        user_files=dict(uf),
        paper_sources=tuple(ps),
        paper_phantoms=tuple(pp),
        histogram_semantics=hs,
        force_crystal_sd=fsd,
        outputs=_outputs(d.get("outputs")),
        test_source=_test_source(d.get("test_source")),
    )


def _check_clean(spect: Any, precedence: str) -> None:
    """``geometry.mode: clean`` support check (:mod:`inveon.spect.clean`, D-022)."""
    from .clean import check_clean_config

    check_clean_config(spect, precedence)


register_modality_schema("spect", validate_spect_section, replace=True)
register_clean_support("spect", _check_clean)
