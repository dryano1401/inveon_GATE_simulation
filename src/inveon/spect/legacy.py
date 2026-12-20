"""Interpreter of the transcribed legacy SPECT macro commands.

:data:`inveon.spect.constants.MACRO_COMMANDS` holds the commands of every
shipped SPECT macro as ``(line, text)`` pairs. :func:`interpret` replays them
in order, following ``/control/execute`` exactly as GATE does, and returns a
:class:`MacroModel`: the volume tree (in insertion order, with mothers,
shapes, dimensions, placements, materials, repeaters and moves), the sources,
the digitizer chain and the protocol settings (timing, projection, output
flags, random engine, region cuts, sensitive detectors). Every value is a
:class:`Cited` carrying the ``file:line`` it was parsed from, so the geometry
and source builders never contain a legacy number themselves.

Units are converted to the port's internal units: **mm, deg, keV, Bq, s**
(``deg/s`` for speeds). GPS ``histpoint`` energies carry no unit in the
macros and are MeV (Geant4 default energy unit); they are converted to keV.

Semantics reproduced from GATE (v7.0 proxy, D-002):

* a later ``setTranslation`` / ``setRotation*`` / ``setMaterial`` /
  geometry setter overrides an earlier one (the history is kept in
  :attr:`VolumeSpec.history`, e.g. the two active ``setTranslation`` lines of
  ``inveonSPECT.mac:54,57``);
* a volume without ``setMaterial`` has material ``None`` (the builder maps it
  to ``Vacuum``, SH-4);
* ``/control/execute`` of a macro that is not transcribed is recorded in
  :attr:`MacroModel.skipped` (visualisation/verbosity) or
  :attr:`MacroModel.missing` (files absent from the archive, Q-FILES). A
  user-supplied replacement file can be given with ``user_files``; it is then
  read with the same command extraction and interpreted.

Commands that do not affect the model (physics process lists, ``run``
control, ``describe``) are recorded in :attr:`MacroModel.ignored` with their
source so nothing is dropped silently.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .constants import MACRO_COMMANDS, UNTRANSCRIBED_MACROS, macro_key

__all__ = [
    "UNITS",
    "Cited",
    "DigitizerSpec",
    "MacroError",
    "MacroModel",
    "MissingInputError",
    "MoveSpec",
    "RepeaterSpec",
    "SourceSpec",
    "VolumeSpec",
    "extract_commands",
    "interpret",
    "parse_quantity",
    "resolve_root",
]

#: Unit factors to the internal units mm, deg, keV, Bq, s, deg/s.
UNITS: dict[str, tuple[str, float]] = {
    "nm": ("length", 1e-6),
    "um": ("length", 1e-3),
    "mm": ("length", 1.0),
    "cm": ("length", 10.0),
    "m": ("length", 1000.0),
    "deg": ("angle", 1.0),
    "rad": ("angle", 57.29577951308232),
    "eV": ("energy", 1e-3),
    "keV": ("energy", 1.0),
    "MeV": ("energy", 1000.0),
    "Bq": ("activity", 1.0),
    "becquerel": ("activity", 1.0),
    "kBq": ("activity", 1e3),
    "MBq": ("activity", 1e6),
    "Ci": ("activity", 3.7e10),
    "mCi": ("activity", 3.7e7),
    "uCi": ("activity", 3.7e4),
    "s": ("time", 1.0),
    "ms": ("time", 1e-3),
    "ns": ("time", 1e-9),
    "deg/s": ("speed", 1.0),
}


class MacroError(ValueError):
    """A transcribed command could not be interpreted."""


class MissingInputError(FileNotFoundError):
    """A legacy input file is absent from the archive (Q-FILES)."""


@dataclass(frozen=True)
class Cited:
    """A value with the ``file:line`` it was parsed from."""

    value: Any
    source: str

    def __float__(self) -> float:
        return float(self.value)


@dataclass
class RepeaterSpec:
    """A ``repeaters/insert`` with its parameters (``cubicArray``, ``ring``)."""

    kind: str
    source: str
    params: dict[str, Cited] = field(default_factory=dict)


@dataclass
class MoveSpec:
    """A ``moves/insert`` with its parameters (``orbiting``)."""

    kind: str
    source: str
    params: dict[str, Cited] = field(default_factory=dict)


@dataclass
class VolumeSpec:
    """A legacy volume as described by the macros."""

    name: str
    mother: str
    shape: str
    inserted_at: str
    params: dict[str, Cited] = field(default_factory=dict)
    translation: Cited | None = None
    rotation_axis: Cited | None = None
    rotation_angle: Cited | None = None
    material: Cited | None = None
    repeaters: list[RepeaterSpec] = field(default_factory=list)
    moves: list[MoveSpec] = field(default_factory=list)
    history: list[tuple[str, Cited]] = field(default_factory=list)

    def p(self, key: str, default: float | None = None) -> float:
        """Numeric geometry parameter (mm or deg) or ``default``."""
        c = self.params.get(key)
        if c is None:
            if default is None:
                raise KeyError(f"{self.name}: geometry parameter {key} not set")
            return float(default)
        return float(c.value)


@dataclass
class SourceSpec:
    """A legacy GPS source (``/gate/source/<name>/...``)."""

    name: str
    added_at: str
    params: dict[str, Cited] = field(default_factory=dict)
    histpoints: list[Cited] = field(default_factory=list)  # (E_kev, weight)
    forbid: list[Cited] = field(default_factory=list)  # volume names

    def get(self, key: str, default: Any = None) -> Any:
        c = self.params.get(key)
        return default if c is None else c.value


@dataclass
class DigitizerSpec:
    """The ``/gate/digitizer/Singles`` chain: modules in insertion order."""

    modules: list[Cited] = field(default_factory=list)  # module names
    params: dict[str, Cited] = field(default_factory=dict)  # "module.key"

    def get(self, key: str) -> float:
        c = self.params.get(key)
        if c is None:
            raise KeyError(f"digitizer parameter {key} not set")
        return float(c.value)


@dataclass
class MacroModel:
    """Everything the interpreted macros describe."""

    root: str
    volumes: dict[str, VolumeSpec] = field(default_factory=dict)
    world: dict[str, Cited] = field(default_factory=dict)
    sources: dict[str, SourceSpec] = field(default_factory=dict)
    digitizer: DigitizerSpec = field(default_factory=DigitizerSpec)
    aliases: dict[str, Cited] = field(default_factory=dict)
    executed: list[tuple[str, str]] = field(default_factory=list)  # (key, by)
    skipped: list[tuple[str, str, str]] = field(default_factory=list)
    missing: list[tuple[str, str, str]] = field(default_factory=list)
    systems: dict[str, Cited] = field(default_factory=dict)  # level -> volume
    crystal_sd: list[Cited] = field(default_factory=list)
    phantom_sd: list[Cited] = field(default_factory=list)
    region_cuts: dict[str, dict[str, Cited]] = field(default_factory=dict)
    application: dict[str, Cited] = field(default_factory=dict)
    random: dict[str, Cited] = field(default_factory=dict)
    projection: dict[str, Cited] = field(default_factory=dict)
    output: dict[str, Cited] = field(default_factory=dict)
    ignored: list[tuple[str, str]] = field(default_factory=list)
    voxel_source: dict[str, Cited] = field(default_factory=dict)

    def daughters(self, mother: str) -> list[VolumeSpec]:
        """Daughters of ``mother`` in insertion order."""
        return [v for v in self.volumes.values() if v.mother == mother]


# ---------------------------------------------------------------------------
# parsing helpers
# ---------------------------------------------------------------------------


def parse_quantity(tokens: list[str], n: int, where: str) -> tuple[float, ...]:
    """Parse ``n`` numbers optionally followed by a unit into internal units."""
    if len(tokens) == n:
        nums, unit = tokens, None
    elif len(tokens) == n + 1:
        nums, unit = tokens[:n], tokens[n]
    else:
        raise MacroError(f"{where}: expected {n} value(s) and a unit, got {tokens}")
    try:
        vals = [float(t) for t in nums]
    except ValueError as exc:
        raise MacroError(f"{where}: bad number in {tokens}") from exc
    factor = 1.0
    if unit is not None:
        if unit not in UNITS:
            raise MacroError(f"{where}: unknown unit {unit!r}")
        factor = UNITS[unit][1]
    return tuple(v * factor for v in vals)


def extract_commands(text: str) -> tuple[tuple[int, str], ...]:
    """Command lines of a macro text, as stored in ``MACRO_COMMANDS``.

    Comments (``#`` to end of line) are stripped, whitespace collapsed;
    visualisation, verbosity, ``describe``/``dump`` and output file names are
    dropped. Used for user-supplied replacement files and by the
    transcription test.
    """
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        s = line.split("#")[0].strip()
        if not s or not re.match(r"^/(gate|control)/", s):
            continue
        low = s.lower()
        if "/vis/" in s or "verbose" in low or "/dump" in s or "describe" in s:
            continue
        if "setFileName" in s:
            continue
        out.append((i, " ".join(s.split())))
    return tuple(out)


_GEOM_KEYS = {
    "setXLength": "XLength",
    "setYLength": "YLength",
    "setZLength": "ZLength",
    "setX1Length": "X1Length",
    "setY1Length": "Y1Length",
    "setX2Length": "X2Length",
    "setY2Length": "Y2Length",
    "setXBoxLength": "XBoxLength",
    "setYBoxLength": "YBoxLength",
    "setZBoxLength": "ZBoxLength",
    "setXBoxPos": "XBoxPos",
    "setYBoxPos": "YBoxPos",
    "setZBoxPos": "ZBoxPos",
    "setRmin": "Rmin",
    "setRmax": "Rmax",
    "setRmin1": "Rmin1",
    "setRmax1": "Rmax1",
    "setRmin2": "Rmin2",
    "setRmax2": "Rmax2",
    "setHeight": "Height",
    "setPhiStart": "PhiStart",
    "setDeltaPhi": "DeltaPhi",
    "setThetaStart": "ThetaStart",
    "setDeltaTheta": "DeltaTheta",
}
_SHAPES = ("box", "trpd", "cylinder", "cone", "sphere")


class _Interpreter:
    def __init__(self, model: MacroModel, user_files: Mapping[str, Path]):
        self.m = model
        self.user_files = {macro_key(k): Path(v) for k, v in user_files.items()}
        self.pending_name: dict[str, str] = {}  # mother -> pending daughter name
        self.stack: list[str] = []

    # -- entry
    def run(self, key: str, commands: tuple[tuple[int, str], ...]) -> None:
        if key in self.stack:
            raise MacroError(f"recursive /control/execute of {key}")
        self.stack.append(key)
        for line, cmd in commands:
            self.command(f"{key}:{line}", cmd)
        self.stack.pop()

    def command(self, src: str, cmd: str) -> None:
        tok = cmd.split()
        path = tok[0].split("/")[1:]  # ['gate', ...]
        args = tok[1:]
        if path[0] == "control":
            self.control(src, path, args)
            return
        p = path[1:]
        if not p:
            raise MacroError(f"{src}: cannot interpret {cmd!r}")
        head = p[0]
        if head == "world" and len(p) >= 2 and p[1] == "geometry":
            self.m.world[p[2]] = Cited(parse_quantity(args, 1, src)[0], src)
        elif head == "source":
            self.source(src, p[1:], args, cmd)
        elif head == "digitizer":
            self.digitizer(src, p[1:], args, cmd)
        elif head == "systems":
            # /gate/systems/SPECThead/<level>/attach <volume>
            self.m.systems[p[2]] = Cited(args[0], src)
        elif head == "application":
            self.application(src, p[1], args)
        elif head == "random":
            self.m.random[p[1]] = Cited(args[0], src)
        elif head == "output":
            self.output(src, p[1:], args)
        elif head == "physics":
            self.physics(src, p[1:], args, cmd)
        elif head in ("run", "geometry"):
            self.m.ignored.append((src, cmd))
        else:
            self.volume(src, head, p[1:], args, cmd)

    # -- /control
    def control(self, src: str, path: list[str], args: list[str]) -> None:
        if path[1] == "alias":
            self.m.aliases[args[0]] = Cited(" ".join(args[1:]), src)
        elif path[1] == "execute":
            key = macro_key(args[0])
            self.m.executed.append((key, src))
            if key in self.user_files:
                text = self.user_files[key].read_text(encoding="latin-1")
                self.run(key, extract_commands(text))
            elif key in MACRO_COMMANDS:
                self.run(key, MACRO_COMMANDS[key])
            elif key in UNTRANSCRIBED_MACROS:
                reason = UNTRANSCRIBED_MACROS[key]
                if reason.startswith("missing"):
                    self.m.missing.append((key, src, reason))
                else:
                    self.m.skipped.append((key, src, reason))
            else:
                raise MacroError(f"{src}: /control/execute of unknown macro {key}")
        else:
            self.m.ignored.append((src, "/control/" + "/".join(path[1:])))

    # -- volumes
    def volume(
        self, src: str, name: str, p: list[str], args: list[str], cmd: str
    ) -> None:
        if p[0] == "daughters":
            if p[1] == "name":
                self.pending_name[name] = args[0]
            elif p[1] == "insert":
                shape = args[0]
                if shape not in _SHAPES:
                    raise MacroError(f"{src}: unsupported shape {shape!r}")
                dname = self.pending_name.pop(name, None)
                if dname is None:
                    raise MacroError(f"{src}: insert without daughters/name")
                if dname in self.m.volumes:
                    raise MacroError(f"{src}: volume {dname} inserted twice")
                if name != "world" and name not in self.m.volumes:
                    raise MacroError(f"{src}: unknown mother {name}")
                self.m.volumes[dname] = VolumeSpec(dname, name, shape, src)
            else:
                raise MacroError(f"{src}: cannot interpret {cmd!r}")
            return
        vol = self.m.volumes.get(name)
        if vol is None:
            raise MacroError(f"{src}: command for unknown volume {name!r}: {cmd}")
        if p[0] == "geometry":
            key = _GEOM_KEYS.get(p[1])
            if key is None:
                raise MacroError(f"{src}: unknown geometry command {p[1]}")
            vol.params[key] = Cited(parse_quantity(args, 1, src)[0], src)
            vol.history.append((key, vol.params[key]))
        elif p[0] == "placement":
            if p[1] == "setTranslation":
                vol.translation = Cited(parse_quantity(args, 3, src), src)
                vol.history.append(("translation", vol.translation))
            elif p[1] == "setRotationAxis":
                vol.rotation_axis = Cited(parse_quantity(args, 3, src), src)
                vol.history.append(("rotation_axis", vol.rotation_axis))
            elif p[1] == "setRotationAngle":
                vol.rotation_angle = Cited(parse_quantity(args, 1, src)[0], src)
                vol.history.append(("rotation_angle", vol.rotation_angle))
            else:
                raise MacroError(f"{src}: cannot interpret {cmd!r}")
        elif p[0] == "setMaterial":
            vol.material = Cited(args[0], src)
            vol.history.append(("material", vol.material))
        elif p[0] == "repeaters" and p[1] == "insert":
            vol.repeaters.append(RepeaterSpec(args[0], src))
        elif p[0] == "moves" and p[1] == "insert":
            vol.moves.append(MoveSpec(args[0], src))
        elif p[0] in ("cubicArray", "ring"):
            rep = next((r for r in vol.repeaters if r.kind == p[0]), None)
            if rep is None:
                raise MacroError(f"{src}: {p[0]} command before repeaters/insert")
            if (
                p[1] in ("setRepeatNumber", "setRepeatNumberX", "setRepeatNumberY")
                or p[1] == "setRepeatNumberZ"
            ):
                rep.params[p[1]] = Cited(int(args[0]), src)
            elif p[1] == "setRepeatVector":
                rep.params[p[1]] = Cited(parse_quantity(args, 3, src), src)
            else:
                raise MacroError(f"{src}: cannot interpret {cmd!r}")
        elif p[0] == "orbiting":
            mv = next((m for m in vol.moves if m.kind == "orbiting"), None)
            if mv is None:
                raise MacroError(f"{src}: orbiting command before moves/insert")
            if p[1] == "setSpeed":
                mv.params["speed"] = Cited(parse_quantity(args, 1, src)[0], src)
            elif p[1] in ("setPoint1", "setPoint2"):
                mv.params[p[1][3:].lower()] = Cited(parse_quantity(args, 3, src), src)
            else:
                raise MacroError(f"{src}: cannot interpret {cmd!r}")
        elif p[0] in ("attachCrystalSD",):
            self.m.crystal_sd.append(Cited(name, src))
        elif p[0] in ("attachPhantomSD",):
            self.m.phantom_sd.append(Cited(name, src))
        else:
            raise MacroError(f"{src}: cannot interpret {cmd!r}")

    # -- sources
    def source(self, src: str, p: list[str], args: list[str], cmd: str) -> None:
        if p[0] == "addSource":
            name = args[0]
            if name in self.m.sources:
                raise MacroError(f"{src}: source {name} added twice")
            self.m.sources[name] = SourceSpec(name, src)
            return
        if p[0] == "voxel":
            self.m.voxel_source[p[1]] = Cited(" ".join(args), src)
            return
        s = self.m.sources.get(p[0])
        if s is None:
            raise MacroError(f"{src}: command for unknown source: {cmd}")
        key = "/".join(p[1:])
        if key == "setActivity":
            s.params["activity_bq"] = Cited(parse_quantity(args, 1, src)[0], src)
        elif key == "setIntensity":
            s.params["intensity"] = Cited(float(args[0]), src)
        elif key in ("gps/particle", "gps/energytype", "gps/type", "gps/shape"):
            s.params[key.split("/")[1]] = Cited(args[0], src)
        elif key == "gps/angtype":
            s.params["angtype"] = Cited(args[0], src)
        elif key == "gps/histname":
            s.params["histname"] = Cited(args[0], src)
        elif key == "gps/monoenergy":
            s.params["monoenergy_kev"] = Cited(parse_quantity(args, 1, src)[0], src)
        elif key in ("gps/radius", "gps/halfz", "gps/halfx", "gps/halfy"):
            s.params[key.split("/")[1] + "_mm"] = Cited(
                parse_quantity(args, 1, src)[0], src
            )
        elif key == "gps/centre":
            s.params["centre_mm"] = Cited(parse_quantity(args, 3, src), src)
        elif key == "gps/histpoint":
            # GPS histpoint: energy in Geant4 internal units (MeV), weight
            e_mev, w = (float(a) for a in args)
            s.histpoints.append(Cited((e_mev * 1000.0, w), src))
        elif key == "gps/Forbid":
            s.forbid.append(Cited(args[0], src))
        else:
            raise MacroError(f"{src}: cannot interpret {cmd!r}")

    # -- digitizer
    def digitizer(self, src: str, p: list[str], args: list[str], cmd: str) -> None:
        if p[0] != "Singles":
            raise MacroError(f"{src}: only the Singles chain is supported: {cmd}")
        if p[1] == "insert":
            self.m.digitizer.modules.append(Cited(args[0], src))
            return
        module, setter = p[1], p[2]
        names = [c.value for c in self.m.digitizer.modules]
        if module not in names:
            raise MacroError(f"{src}: {module} configured before insert")
        if setter == "setDepth":
            val: Any = int(args[0])
        elif setter == "setResolution":
            val = float(args[0])
        else:
            val = parse_quantity(args, 1, src)[0]
        self.m.digitizer.params[f"{module}.{setter}"] = Cited(val, src)

    # -- application / output / physics
    def application(self, src: str, key: str, args: list[str]) -> None:
        if key == "setTotalNumberOfPrimaries":
            self.m.application[key] = Cited(int(args[0]), src)
        elif key in ("setTimeSlice", "setTimeStart", "setTimeStop"):
            self.m.application[key] = Cited(parse_quantity(args, 1, src)[0], src)
        else:
            self.m.ignored.append((src, f"/gate/application/{key}"))

    def output(self, src: str, p: list[str], args: list[str]) -> None:
        key = "/".join(p)
        if p[0] == "projection" and p[1] in ("pixelSizeX", "pixelSizeY"):
            self.m.output[key] = Cited(parse_quantity(args, 1, src)[0], src)
        elif args and re.fullmatch(r"-?\d+", args[0]):
            self.m.output[key] = Cited(int(args[0]), src)
        else:
            self.m.output[key] = Cited(" ".join(args), src)

    def physics(self, src: str, p: list[str], args: list[str], cmd: str) -> None:
        if len(p) == 2 and p[1] == "SetCutInRegion":
            particle = {"Gamma": "gamma", "Electron": "electron"}.get(p[0])
            if particle is None:
                raise MacroError(f"{src}: cannot interpret {cmd!r}")
            self.m.region_cuts.setdefault(args[0], {})[particle] = Cited(
                parse_quantity(args[1:], 1, src)[0], src
            )
        else:
            self.m.ignored.append((src, cmd))


def resolve_root(root: str) -> tuple[str, int | None, int | None]:
    """Split ``"SPECT/mac/x.mac:44-62"`` / ``"x"`` into ``(key, first, last)``."""
    m = re.fullmatch(r"(?P<f>[^:]+?)(?::(?P<a>\d+)(?:-(?P<b>\d+))?)?", root.strip())
    if m is None:
        raise MacroError(f"bad macro reference {root!r}")
    f = m.group("f")
    key = f if f.startswith("SPECT/") else macro_key(f)
    a = int(m.group("a")) if m.group("a") else None
    b = int(m.group("b")) if m.group("b") else a
    return key, a, b


def interpret(
    *roots: str,
    user_files: Mapping[str, str | Path] | None = None,
) -> MacroModel:
    """Interpret one or more transcribed macros (in order) into one model.

    ``roots`` are ``MACRO_COMMANDS`` keys or basenames (``"template_1MGP10"``),
    optionally restricted to a line range (``"SPECT/mac/template_1MGP10.mac:44-62"``
    replays only the ``SPECThead`` definition). Interpreting a protocol macro
    follows its ``/control/execute`` lines. Raises :class:`MacroError` for
    anything that cannot be interpreted (never ignores a model-relevant
    command silently).
    """
    if not roots:
        raise ValueError("at least one macro is required")
    model = MacroModel(root=", ".join(roots))
    it = _Interpreter(model, user_files or {})
    for root in roots:
        key, a, b = resolve_root(root)
        if key in it.user_files:
            text = it.user_files[key].read_text(encoding="latin-1")
            cmds = extract_commands(text)
        elif key in MACRO_COMMANDS:
            cmds = MACRO_COMMANDS[key]
        else:
            raise MacroError(f"macro {key} is not transcribed")
        if a is not None:
            cmds = tuple(c for c in cmds if a <= c[0] <= (b or a))
            if not cmds:
                raise MacroError(f"{root}: no commands in that line range")
        it.run(key, cmds)
    return model
