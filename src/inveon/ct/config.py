"""Schema of the ``ct:`` configuration section (specification §4).

Registered with :func:`inveon.core.configuration.register_modality_schema`
on import (the core loader imports this module automatically).

Every geometric / source number of the legacy model must be given in the
YAML file (no hidden numeric defaults for legacy values); each YAML value
carries its ``file:line`` in the ``provenance`` list of the file. Defaults
exist only for switches whose default is fixed by the specification or a
decision (``extent: full`` D-007, ``axis_sign: +1`` D-008, dose off CT-7)
and for implementation parameters. The cone half-angle ``theta_deg`` has no
schema default: like every legacy number it is written in the YAML file
(model default ``[0, 11.0123]``, D-017, the commented line
``CT/mac/source_80v.mac:111``; the shipped macro's active value 6.8 deg is in
``configs/ct/as_shipped.yaml``).

Section layout (lengths mm, energies keV, angles deg, activity Bq)::

    ct:
      detector:
        variant: 125mm | 165mm            # label only
        scanner_size_mm: [x, y, z]        # CTscanner box (Air)
        scanner_translation_mm: [0, 0, z]
        scanner_material: Air
        module_size_mm: [x, y, z]         # module box (Silicon)
        module_material: Silicon
        cluster_size_mm: [x, y, z]        # cluster box (Air), F-CT1
        cluster_material: Air
        pixel_size_mm: [0.033, 0.033, 1]
        pixel_material: Silicon
        pixel_repeat: [nx, ny, 1]         # cubicArray
        pixel_pitch_mm: [0.033, 0.033, 0]
        auto_center: true
        extent: full | as_written         # D-007 (default full)
      source:
        particle: gamma
        activity_Bq: 9.25e8
        spectrum: inveon_ct_80kVp.csv     # package data file or a path
        emin_keV: 9
        emax_keV: 82
        interpolation: Lin
        cdf_knots_per_keV: 64             # implementation parameter
        focal_spot_half_mm: [0.025, 0.025]
        centre_mm: [0, 0, -150]
        theta_deg: [0, 11.0123]           # D-017 (as shipped: [0, 6.8])
        phi_deg: [0, 360]
        axis_sign: 1                      # +1 towards detector (D-008), -1 literal
      phantom:
        type: voxel | none | test_object
        rotate_box_size_mm / rotate_rotation / rotate_material
        box_size_mm / box_rotation / box_material
        voxel: {image, label_table, cache_dir}
        test_object: {shape, material, ...}      # NOT part of the legacy model
      digitizer: {threshold_keV: 10, readout_depth: 2}
      output: {rebin: 1, write_hits: true, toraw: null | {binsize, maxsize}}
      dose: {enabled: false, ...}                # CT-7, not validated
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any

from inveon.core.configuration import ConfigError, register_modality_schema

__all__ = [
    "CTConfig",
    "DetectorConfig",
    "DigitizerConfig",
    "DoseConfig",
    "OutputConfig",
    "PhantomConfig",
    "RotationSpec",
    "SourceConfig",
    "TestObjectConfig",
    "ToRawConfig",
    "VoxelPhantomConfig",
    "validate_ct_section",
]

EXTENTS = ("as_written", "full")
PHANTOM_TYPES = ("voxel", "none", "test_object")
TEST_SHAPES = ("cylinder", "box")


# --------------------------------------------------------------------- helpers
def _keys(d: Any, ctx: str, allowed: tuple[str, ...], required: tuple[str, ...] = ()):
    if not isinstance(d, dict):
        raise ConfigError(f"{ctx}: expected a mapping, got {type(d).__name__}")
    unknown = sorted(set(d) - set(allowed))
    if unknown:
        raise ConfigError(f"{ctx}: unknown key(s) {unknown}; allowed {sorted(allowed)}")
    missing = [k for k in required if k not in d]
    if missing:
        raise ConfigError(f"{ctx}: missing required key(s) {missing}")
    return d


def _num(v: Any, ctx: str, *, positive: bool = False, nonneg: bool = False) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ConfigError(f"{ctx}: expected a number, got {v!r}")
    x = float(v)
    if positive and not x > 0:
        raise ConfigError(f"{ctx}: must be > 0")
    if nonneg and x < 0:
        raise ConfigError(f"{ctx}: must be >= 0")
    return x


def _int(v: Any, ctx: str, minimum: int = 1) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise ConfigError(f"{ctx}: expected an integer, got {v!r}")
    if v < minimum:
        raise ConfigError(f"{ctx}: must be >= {minimum}")
    return int(v)


def _vec(v: Any, ctx: str, n: int = 3, **kw: bool) -> tuple[float, ...]:
    if not isinstance(v, list) or len(v) != n:
        raise ConfigError(f"{ctx}: expected a list of {n} numbers")
    return tuple(_num(x, f"{ctx}[{i}]", **kw) for i, x in enumerate(v))


def _str(v: Any, ctx: str) -> str:
    if not isinstance(v, str) or not v.strip():
        raise ConfigError(f"{ctx}: expected a non-empty string")
    return v


def _opt_str(v: Any, ctx: str) -> str | None:
    return None if v is None else _str(v, ctx)


def _bool(v: Any, ctx: str) -> bool:
    if not isinstance(v, bool):
        raise ConfigError(f"{ctx}: expected true/false")
    return v


# --------------------------------------------------------------------- types
@dataclass(frozen=True)
class RotationSpec:
    """Legacy ``setRotationAxis``/``setRotationAngle`` (active +angle, SH-2)."""

    axis: tuple[float, float, float]
    angle_deg: float

    def as_tuple(self) -> tuple[tuple[float, float, float], float]:
        return (self.axis, self.angle_deg)


def _rotation(d: Any, ctx: str) -> RotationSpec | None:
    if d is None:
        return None
    r = _keys(d, ctx, ("axis", "angle_deg"), ("axis", "angle_deg"))
    return RotationSpec(_vec(r["axis"], f"{ctx}.axis"), _num(r["angle_deg"], ctx))  # type: ignore[arg-type]


@dataclass(frozen=True)
class DetectorConfig:
    """CT-1 detector tree and the D-007 extent switch."""

    variant: str
    scanner_size_mm: tuple[float, float, float]
    scanner_translation_mm: tuple[float, float, float]
    scanner_material: str
    module_size_mm: tuple[float, float, float]
    module_material: str
    cluster_size_mm: tuple[float, float, float]
    cluster_material: str
    pixel_size_mm: tuple[float, float, float]
    pixel_material: str
    pixel_repeat: tuple[int, int, int]
    pixel_pitch_mm: tuple[float, float, float]
    auto_center: bool = True
    extent: str = "full"  # D-007 (owner decision); "as_written" = shipped macro


@dataclass(frozen=True)
class SourceConfig:
    """CT-2 X-ray source; ``axis_sign`` is decision D-008."""

    particle: str
    activity_Bq: float
    spectrum: str
    emin_keV: float
    emax_keV: float
    interpolation: str
    focal_spot_half_mm: tuple[float, float]
    centre_mm: tuple[float, float, float]
    theta_deg: tuple[float, float]
    phi_deg: tuple[float, float]
    axis_sign: int = 1
    cdf_knots_per_keV: int = 64


@dataclass(frozen=True)
class VoxelPhantomConfig:
    """``regularMatrix`` image (``voxelized_NEMA.mac``).

    ``image``/``label_table`` are paths relative to ``$INVEON_LEGACY_DIR``
    (the extracted ``inveon/`` directory) or absolute. ``cache_dir`` receives
    the converted MetaImage (default ``<output_dir>/cache``); never commit it.
    """

    image: str
    label_table: str
    cache_dir: str | None = None


@dataclass(frozen=True)
class TestObjectConfig:
    """Analytic validation object -- **not part of the legacy model**."""

    shape: str
    material: str
    radius_mm: float | None = None
    height_mm: float | None = None
    size_mm: tuple[float, float, float] | None = None
    translation_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation: RotationSpec | None = None


@dataclass(frozen=True)
class PhantomConfig:
    """CT-3 phantom tree (or none / an analytic test object)."""

    type: str
    rotate_box_size_mm: tuple[float, float, float] | None = None
    rotate_rotation: RotationSpec | None = None
    rotate_material: str | None = None
    box_size_mm: tuple[float, float, float] | None = None
    box_rotation: RotationSpec | None = None
    box_material: str | None = None
    voxel: VoxelPhantomConfig | None = None
    test_object: TestObjectConfig | None = None


@dataclass(frozen=True)
class DigitizerConfig:
    """CT-5 (``digitizer.mac``): adder, readout depth 2, thresholder."""

    threshold_keV: float
    readout_depth: int = 2


@dataclass(frozen=True)
class ToRawConfig:
    """Arguments of the legacy ``toRaw`` program (``binsize``, ``maxsize``)."""

    binsize: int
    maxsize: int


@dataclass(frozen=True)
class OutputConfig:
    """Output options (CT-8)."""

    rebin: int = 1
    write_hits: bool = True
    toraw: ToRawConfig | None = None


@dataclass(frozen=True)
class DoseConfig:
    """Optional dose scoring (CT-7): off by default, **not validated**.

    Defaults are the settings of ``inveonCT.mac:75-85`` as far as they are
    meaningful: dose only, size 5 x 5 x 5 mm, resolution 1 x 1 x 3000,
    ``stepHitType random``. The legacy block attaches to ``phantom`` (no such
    volume); the port attaches to ``Phantom`` unless configured otherwise.
    """

    enabled: bool = False
    attached_to: str = "Phantom"
    size_mm: tuple[float, float, float] = (5.0, 5.0, 5.0)
    resolution: tuple[int, int, int] = (1, 1, 3000)
    hit_type: str = "random"


@dataclass(frozen=True)
class CTConfig:
    """Validated ``ct:`` section."""

    detector: DetectorConfig
    source: SourceConfig
    phantom: PhantomConfig
    digitizer: DigitizerConfig
    output: OutputConfig = field(default_factory=OutputConfig)
    dose: DoseConfig = field(default_factory=DoseConfig)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


# --------------------------------------------------------------------- parsers
_DET_KEYS = (
    "variant",
    "scanner_size_mm",
    "scanner_translation_mm",
    "scanner_material",
    "module_size_mm",
    "module_material",
    "cluster_size_mm",
    "cluster_material",
    "pixel_size_mm",
    "pixel_material",
    "pixel_repeat",
    "pixel_pitch_mm",
    "auto_center",
    "extent",
)


def _detector(d: Any) -> DetectorConfig:
    ctx = "detector"
    req = tuple(k for k in _DET_KEYS if k not in ("auto_center", "extent"))
    d = _keys(d, ctx, _DET_KEYS, req)
    rep = d["pixel_repeat"]
    if not isinstance(rep, list) or len(rep) != 3:
        raise ConfigError(f"{ctx}.pixel_repeat: expected [nx, ny, nz]")
    repeat = tuple(_int(v, f"{ctx}.pixel_repeat[{i}]") for i, v in enumerate(rep))
    if repeat[2] != 1:
        raise ConfigError(f"{ctx}.pixel_repeat: nz must be 1 (CT-1)")
    extent = d.get("extent", DetectorConfig.extent)
    if extent not in EXTENTS:
        raise ConfigError(f"{ctx}.extent: expected one of {EXTENTS}, got {extent!r}")
    cfg = DetectorConfig(
        variant=_str(d["variant"], f"{ctx}.variant"),
        scanner_size_mm=_vec(
            d["scanner_size_mm"], f"{ctx}.scanner_size_mm", positive=True
        ),  # type: ignore[arg-type]
        scanner_translation_mm=_vec(
            d["scanner_translation_mm"], f"{ctx}.scanner_translation_mm"
        ),  # type: ignore[arg-type]
        scanner_material=_str(d["scanner_material"], f"{ctx}.scanner_material"),
        module_size_mm=_vec(
            d["module_size_mm"], f"{ctx}.module_size_mm", positive=True
        ),  # type: ignore[arg-type]
        module_material=_str(d["module_material"], f"{ctx}.module_material"),
        cluster_size_mm=_vec(
            d["cluster_size_mm"], f"{ctx}.cluster_size_mm", positive=True
        ),  # type: ignore[arg-type]
        cluster_material=_str(d["cluster_material"], f"{ctx}.cluster_material"),
        pixel_size_mm=_vec(d["pixel_size_mm"], f"{ctx}.pixel_size_mm", positive=True),  # type: ignore[arg-type]
        pixel_material=_str(d["pixel_material"], f"{ctx}.pixel_material"),
        pixel_repeat=repeat,  # type: ignore[arg-type]
        pixel_pitch_mm=_vec(d["pixel_pitch_mm"], f"{ctx}.pixel_pitch_mm", nonneg=True),  # type: ignore[arg-type]
        auto_center=_bool(d.get("auto_center", True), f"{ctx}.auto_center"),
        extent=extent,
    )
    if not cfg.auto_center:
        raise ConfigError(f"{ctx}.auto_center: only true is used by the legacy macros")
    if cfg.pixel_pitch_mm[0] <= 0 or cfg.pixel_pitch_mm[1] <= 0:
        raise ConfigError(f"{ctx}.pixel_pitch_mm: x and y pitch must be > 0")
    return cfg


_SRC_KEYS = (
    "particle",
    "activity_Bq",
    "spectrum",
    "emin_keV",
    "emax_keV",
    "interpolation",
    "focal_spot_half_mm",
    "centre_mm",
    "theta_deg",
    "phi_deg",
    "axis_sign",
    "cdf_knots_per_keV",
)


def _source(d: Any) -> SourceConfig:
    ctx = "source"
    req = tuple(k for k in _SRC_KEYS if k not in ("axis_sign", "cdf_knots_per_keV"))
    d = _keys(d, ctx, _SRC_KEYS, req)
    sign = d.get("axis_sign", 1)
    if sign not in (1, -1) or isinstance(sign, bool):
        raise ConfigError(f"{ctx}.axis_sign: expected +1 or -1 (D-008)")
    interp = _str(d["interpolation"], f"{ctx}.interpolation")
    if interp != "Lin":
        raise ConfigError(f"{ctx}.interpolation: only 'Lin' (source_80v.mac:99)")
    particle = _str(d["particle"], f"{ctx}.particle")
    if particle != "gamma":
        raise ConfigError(f"{ctx}.particle: only 'gamma' (source_80v.mac:6)")
    theta = _vec(d["theta_deg"], f"{ctx}.theta_deg", 2, nonneg=True)
    phi = _vec(d["phi_deg"], f"{ctx}.phi_deg", 2, nonneg=True)
    if not (theta[0] < theta[1] <= 180.0):
        raise ConfigError(f"{ctx}.theta_deg: need 0 <= min < max <= 180")
    if not (phi[0] < phi[1] <= 360.0):
        raise ConfigError(f"{ctx}.phi_deg: need 0 <= min < max <= 360")
    emin = _num(d["emin_keV"], f"{ctx}.emin_keV", nonneg=True)
    emax = _num(d["emax_keV"], f"{ctx}.emax_keV", positive=True)
    if not emax > emin:
        raise ConfigError(f"{ctx}: emax_keV must be > emin_keV")
    return SourceConfig(
        particle=particle,
        activity_Bq=_num(d["activity_Bq"], f"{ctx}.activity_Bq", positive=True),
        spectrum=_str(d["spectrum"], f"{ctx}.spectrum"),
        emin_keV=emin,
        emax_keV=emax,
        interpolation=interp,
        focal_spot_half_mm=_vec(
            d["focal_spot_half_mm"], f"{ctx}.focal_spot_half_mm", 2, nonneg=True
        ),  # type: ignore[arg-type]
        centre_mm=_vec(d["centre_mm"], f"{ctx}.centre_mm"),  # type: ignore[arg-type]
        theta_deg=theta,  # type: ignore[arg-type]
        phi_deg=phi,  # type: ignore[arg-type]
        axis_sign=int(sign),
        cdf_knots_per_keV=_int(
            d.get("cdf_knots_per_keV", 64), f"{ctx}.cdf_knots_per_keV"
        ),
    )


def _test_object(d: Any) -> TestObjectConfig:
    ctx = "phantom.test_object"
    d = _keys(
        d,
        ctx,
        (
            "shape",
            "material",
            "radius_mm",
            "height_mm",
            "size_mm",
            "translation_mm",
            "rotation",
        ),
        ("shape", "material"),
    )
    shape = d["shape"]
    if shape not in TEST_SHAPES:
        raise ConfigError(f"{ctx}.shape: expected one of {TEST_SHAPES}")
    cfg = TestObjectConfig(
        shape=shape,
        material=_str(d["material"], f"{ctx}.material"),
        radius_mm=None
        if d.get("radius_mm") is None
        else _num(d["radius_mm"], ctx, positive=True),
        height_mm=None
        if d.get("height_mm") is None
        else _num(d["height_mm"], ctx, positive=True),
        size_mm=None
        if d.get("size_mm") is None
        else _vec(d["size_mm"], f"{ctx}.size_mm", positive=True),  # type: ignore[arg-type]
        translation_mm=_vec(
            d.get("translation_mm", [0, 0, 0]), f"{ctx}.translation_mm"
        ),  # type: ignore[arg-type]
        rotation=_rotation(d.get("rotation"), f"{ctx}.rotation"),
    )
    if shape == "cylinder" and (cfg.radius_mm is None or cfg.height_mm is None):
        raise ConfigError(f"{ctx}: cylinder needs radius_mm and height_mm")
    if shape == "box" and cfg.size_mm is None:
        raise ConfigError(f"{ctx}: box needs size_mm")
    return cfg


def _phantom(d: Any) -> PhantomConfig:
    ctx = "phantom"
    allowed = (
        "type",
        "rotate_box_size_mm",
        "rotate_rotation",
        "rotate_material",
        "box_size_mm",
        "box_rotation",
        "box_material",
        "voxel",
        "test_object",
    )
    d = _keys(d, ctx, allowed, ("type",))
    ptype = d["type"]
    if ptype not in PHANTOM_TYPES:
        raise ConfigError(f"{ctx}.type: expected one of {PHANTOM_TYPES}")
    voxel = None
    test = None
    if ptype == "voxel":
        for k in (
            "rotate_box_size_mm",
            "rotate_rotation",
            "box_size_mm",
            "box_rotation",
            "voxel",
        ):
            if k not in d:
                raise ConfigError(f"{ctx}: type voxel needs {k}")
        v = _keys(
            d["voxel"],
            f"{ctx}.voxel",
            ("image", "label_table", "cache_dir"),
            ("image", "label_table"),
        )
        voxel = VoxelPhantomConfig(
            _str(v["image"], f"{ctx}.voxel.image"),
            _str(v["label_table"], f"{ctx}.voxel.label_table"),
            _opt_str(v.get("cache_dir"), f"{ctx}.voxel.cache_dir"),
        )
    elif ptype == "test_object":
        if "test_object" not in d:
            raise ConfigError(f"{ctx}: type test_object needs test_object")
        test = _test_object(d["test_object"])
    elif any(k in d for k in ("voxel", "test_object")):
        raise ConfigError(f"{ctx}: type none takes no voxel/test_object")

    def vec(k: str) -> Any:
        return None if d.get(k) is None else _vec(d[k], f"{ctx}.{k}", positive=True)

    return PhantomConfig(
        type=ptype,
        rotate_box_size_mm=vec("rotate_box_size_mm"),
        rotate_rotation=_rotation(d.get("rotate_rotation"), f"{ctx}.rotate_rotation"),
        rotate_material=_opt_str(d.get("rotate_material"), f"{ctx}.rotate_material"),
        box_size_mm=vec("box_size_mm"),
        box_rotation=_rotation(d.get("box_rotation"), f"{ctx}.box_rotation"),
        box_material=_opt_str(d.get("box_material"), f"{ctx}.box_material"),
        voxel=voxel,
        test_object=test,
    )


def _digitizer(d: Any) -> DigitizerConfig:
    ctx = "digitizer"
    d = _keys(d, ctx, ("threshold_keV", "readout_depth"), ("threshold_keV",))
    depth = _int(d.get("readout_depth", 2), f"{ctx}.readout_depth", minimum=0)
    if depth != 2:
        raise ConfigError(
            f"{ctx}.readout_depth: only 2 (digitizer.mac:6, cluster level) is implemented"
        )
    return DigitizerConfig(
        _num(d["threshold_keV"], f"{ctx}.threshold_keV", nonneg=True), depth
    )


def _output(d: Any) -> OutputConfig:
    ctx = "output"
    d = _keys(d or {}, ctx, ("rebin", "write_hits", "toraw"))
    toraw = None
    if d.get("toraw") is not None:
        t = _keys(
            d["toraw"], f"{ctx}.toraw", ("binsize", "maxsize"), ("binsize", "maxsize")
        )
        toraw = ToRawConfig(
            _int(t["binsize"], f"{ctx}.toraw.binsize"),
            _int(t["maxsize"], f"{ctx}.toraw.maxsize"),
        )
    return OutputConfig(
        rebin=_int(d.get("rebin", 1), f"{ctx}.rebin"),
        write_hits=_bool(d.get("write_hits", True), f"{ctx}.write_hits"),
        toraw=toraw,
    )


def _dose(d: Any) -> DoseConfig:
    ctx = "dose"
    d = _keys(
        d or {}, ctx, ("enabled", "attached_to", "size_mm", "resolution", "hit_type")
    )
    res = d.get("resolution", [1, 1, 3000])
    if not isinstance(res, list) or len(res) != 3:
        raise ConfigError(f"{ctx}.resolution: expected [nx, ny, nz]")
    hit = d.get("hit_type", "random")
    if hit not in ("random", "pre", "post", "middle"):
        raise ConfigError(f"{ctx}.hit_type: expected random/pre/post/middle")
    return DoseConfig(
        enabled=_bool(d.get("enabled", False), f"{ctx}.enabled"),
        attached_to=_str(d.get("attached_to", "Phantom"), f"{ctx}.attached_to"),
        size_mm=_vec(
            d.get("size_mm", [5.0, 5.0, 5.0]), f"{ctx}.size_mm", positive=True
        ),  # type: ignore[arg-type]
        resolution=tuple(_int(v, f"{ctx}.resolution[{i}]") for i, v in enumerate(res)),  # type: ignore[arg-type]
        hit_type=hit,
    )


def validate_ct_section(section: dict[str, Any]) -> CTConfig:
    """Validate the ``ct:`` mapping and return a :class:`CTConfig`."""
    d = _keys(
        section,
        "ct",
        ("detector", "source", "phantom", "digitizer", "output", "dose"),
        ("detector", "source", "phantom", "digitizer"),
    )
    cfg = CTConfig(
        detector=_detector(d["detector"]),
        source=_source(d["source"]),
        phantom=_phantom(d["phantom"]),
        digitizer=_digitizer(d["digitizer"]),
        output=_output(d.get("output")),
        dose=_dose(d.get("dose")),
    )
    if cfg.dose.enabled and cfg.phantom.type == "none":
        raise ConfigError("dose.enabled needs a phantom")
    return cfg


register_modality_schema("ct", validate_ct_section, replace=True)
