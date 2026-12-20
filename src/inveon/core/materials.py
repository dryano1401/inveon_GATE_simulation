"""Materials of the Inveon model (specification SH-4).

The package ships its own GATE-format database,
``inveon/data/materials/InveonMaterials.db``, transcribed value-for-value from
the legacy ``GateMaterials.db`` (only the materials of SH-4 and their
elements) plus ``worldDefaultAir``, which legacy GATE creates in C++.

* :func:`register_materials` adds that file to an ``opengate.Simulation``.
* :func:`read_material_db` is a small independent parser (no Geant4) used by
  tests to compare densities and compositions with the legacy file.

Densities returned by the parser are in **g/cm3**; atomic masses in
**g/mole**; mass fractions are dimensionless.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

__all__ = [
    "DEFAULT_MATERIAL",
    "INVEON_MATERIALS",
    "WORLD_DEFAULT_MATERIAL",
    "Component",
    "ElementDef",
    "MaterialDB",
    "MaterialDef",
    "materials_db_path",
    "read_material_db",
    "register_materials",
]

log = logging.getLogger(__name__)

#: Material of a legacy volume without ``setMaterial`` (specification SH-4).
DEFAULT_MATERIAL = "Vacuum"
#: Material of the legacy world when no material is set (PET, SPECT).
WORLD_DEFAULT_MATERIAL = "worldDefaultAir"

#: Every material the Inveon port may use (specification SH-4 table).
INVEON_MATERIALS: tuple[str, ...] = (
    "Air",
    "Vacuum",
    "worldDefaultAir",
    "LSO",
    "Lead",
    "Tungsten",
    "Plastic",
    "NaI",
    "Glass",
    "Polyethylene",
    "Water",
    "Silicon",
    "PMMA",
)

_DENSITY_UNITS_G_CM3 = {"g/cm3": 1.0, "mg/cm3": 1e-3, "kg/m3": 1e-3}
_A_UNITS_G_MOLE = {"g/mole": 1.0, "mg/mole": 1e-3, "kg/mole": 1e3}


@dataclass(frozen=True)
class ElementDef:
    """An ``[Elements]`` entry: name, symbol, Z, A (g/mole), source line."""

    name: str
    symbol: str
    Z: float
    A_g_mole: float
    line: int


@dataclass(frozen=True)
class Component:
    """One ``+el:`` line of a material: by atom count ``n`` or mass fraction ``f``."""

    name: str
    n: int | None = None
    f: float | None = None


@dataclass
class MaterialDef:
    """A ``[Materials]`` entry. ``density_g_cm3`` in g/cm3."""

    name: str
    density_g_cm3: float
    n_components: int
    state: str | None
    components: list[Component] = field(default_factory=list)
    line: int = 0

    def mass_fractions(self, elements: dict[str, ElementDef]) -> dict[str, float]:
        """Mass fraction per element name (atom counts converted with A)."""
        if all(c.f is not None for c in self.components):
            return {c.name: float(c.f) for c in self.components}  # type: ignore[arg-type]
        if any(c.n is None for c in self.components):
            raise ValueError(f"material {self.name}: mixes n= and f= components")
        masses = {c.name: c.n * elements[c.name].A_g_mole for c in self.components}  # type: ignore[operator]
        total = sum(masses.values())
        return {k: v / total for k, v in masses.items()}


@dataclass
class MaterialDB:
    """Parsed material database."""

    path: Path
    elements: dict[str, ElementDef]
    materials: dict[str, MaterialDef]

    def mass_fractions(self, material: str) -> dict[str, float]:
        """Mass fractions of ``material`` keyed by element name."""
        return self.materials[material].mass_fractions(self.elements)


def materials_db_path() -> Path:
    """Path of the packaged ``InveonMaterials.db`` (installed package data)."""
    ref = resources.files("inveon").joinpath("data/materials/InveonMaterials.db")
    path = Path(str(ref))
    if not path.is_file():  # pragma: no cover - only for zipped installs
        raise FileNotFoundError(
            f"packaged materials database not found at {path}; "
            "the package must be installed from a source tree or wheel"
        )
    return path


def _split_fields(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"[;,]", text) if p.strip()]


def _tag(fields: list[str], tag: str) -> str | None:
    for f in fields:
        if "=" in f:
            k, v = f.split("=", 1)
            if k.strip() == tag:
                return v.strip()
    return None


def _value_with_unit(text: str, units: dict[str, float], what: str) -> float:
    parts = text.split()
    if len(parts) != 2 or parts[1] not in units:
        raise ValueError(f"cannot parse {what} {text!r}; expected '<value> <unit>'")
    return float(parts[0]) * units[parts[1]]


def read_material_db(path: str | Path) -> MaterialDB:
    """Parse a GATE material database (``[Elements]`` / ``[Materials]``).

    Supports the subset of the format used by ``GateMaterials.db``:
    element lines ``Name: S= X ; Z= z ; A= a g/mole``, material headers
    ``Name: d=<value> <unit> ; n=<k> [; state=<s>]`` followed by ``k`` lines
    ``+el: name=<Element|auto> ; n=<count>|f=<fraction>``. ``name=auto``
    resolves to the material name (as GATE and opengate do). Isotopes and
    ``+mat:`` sub-materials are rejected (not used by the Inveon model).
    Lines starting with ``#`` and blank lines are ignored.
    """
    path = Path(path)
    elements: dict[str, ElementDef] = {}
    materials: dict[str, MaterialDef] = {}
    section: str | None = None
    current: MaterialDef | None = None
    with path.open("r", encoding="utf-8", errors="strict") as fh:
        for lineno, raw in enumerate(fh, start=1):
            line = raw.replace("\t", " ").strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("["):
                section = line.split()[0]
                current = None
                continue
            if section == "[Elements]":
                name, _, rest = line.partition(":")
                fields = _split_fields(rest)
                sym, z, a = _tag(fields, "S"), _tag(fields, "Z"), _tag(fields, "A")
                if sym is None or z is None or a is None:
                    raise ValueError(f"{path}:{lineno}: cannot parse element {line!r}")
                elements[name.strip()] = ElementDef(
                    name.strip(),
                    sym,
                    float(z),
                    _value_with_unit(a, _A_UNITS_G_MOLE, "atomic mass"),
                    lineno,
                )
            elif section == "[Materials]":
                if line.startswith("+el:"):
                    if current is None:
                        raise ValueError(f"{path}:{lineno}: +el: outside a material")
                    fields = _split_fields(line[len("+el:") :])
                    el = _tag(fields, "name")
                    if el is None:
                        raise ValueError(f"{path}:{lineno}: missing name=")
                    if el == "auto":
                        el = current.name
                    n, f = _tag(fields, "n"), _tag(fields, "f")
                    current.components.append(
                        Component(
                            el,
                            int(n) if n is not None else None,
                            float(f) if f is not None else None,
                        )
                    )
                elif line.startswith("+"):
                    raise ValueError(
                        f"{path}:{lineno}: unsupported component line {line!r}"
                    )
                else:
                    name, _, rest = line.partition(":")
                    fields = _split_fields(rest)
                    d, n = _tag(fields, "d"), _tag(fields, "n")
                    if d is None or n is None:
                        raise ValueError(
                            f"{path}:{lineno}: cannot parse material {line!r}"
                        )
                    state = _tag(fields, "state")
                    current = MaterialDef(
                        name=name.strip(),
                        density_g_cm3=_value_with_unit(
                            d, _DENSITY_UNITS_G_CM3, "density"
                        ),
                        n_components=int(n),
                        state=state.lower() if state else None,
                        line=lineno,
                    )
                    materials[current.name] = current
            else:
                raise ValueError(f"{path}:{lineno}: content outside a section")
    for m in materials.values():
        if len(m.components) != m.n_components:
            raise ValueError(
                f"{path}:{m.line}: material {m.name} declares n={m.n_components} "
                f"but has {len(m.components)} components"
            )
    return MaterialDB(path=path, elements=elements, materials=materials)


def register_materials(sim: Any, path: str | Path | None = None) -> Path:
    """Add the Inveon material database to an ``opengate.Simulation``.

    Calls ``sim.volume_manager.add_material_database`` (opengate 10.1.2) with
    the packaged ``InveonMaterials.db`` (or ``path``). Registering the same
    file twice is a no-op. Returns the absolute path that was registered so
    callers can record it (and its SHA-256) in the run manifest.

    Note: opengate looks up NIST names (``G4_*``) first and then database
    names; the Inveon names do not collide with NIST names. The default
    material of an opengate volume is ``G4_AIR``, **not** the legacy default
    ``Vacuum``; use :mod:`inveon.core.geometry` helpers, which apply the legacy
    default.
    """
    db_path = Path(path) if path is not None else materials_db_path()
    db_path = db_path.resolve()
    filenames = [str(f) for f in sim.volume_manager.material_database.filenames]
    if str(db_path) in filenames:
        log.debug("material database %s already registered", db_path)
        return db_path
    sim.volume_manager.add_material_database(str(db_path))
    log.info("registered material database %s", db_path)
    return db_path
