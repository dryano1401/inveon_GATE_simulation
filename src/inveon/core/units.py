"""Explicit unit helpers consistent with OpenGATE / Geant4 (CLHEP) units.

OpenGATE expresses every dimensioned quantity in Geant4 internal units
(``opengate.g4_units``): length in mm, energy in MeV, time in ns, angle in
rad, activity in 1/ns. This module re-exports the handful of units the port
needs as plain ``float`` constants so that code reads
``85.5 * mm`` or ``511 * keV`` and is correct inside OpenGATE.

The values are the CLHEP definitions written out explicitly, so that
pure-numpy modules (``transforms``, ``configuration``) can import this module
without importing Geant4. A unit test (``tests/unit/test_units.py``) asserts
that every constant equals the corresponding ``opengate.g4_units`` value.

Conventions used in configs and pure-numpy code
-----------------------------------------------
* YAML configs store numbers in **mm, keV, s, Bq, degrees** with the unit in
  the key name (``size_mm``, ``stop_s``) -- see ``inveon.core.configuration``.
* Pure-numpy maths in :mod:`inveon.core.transforms` works in mm and degrees.
* Conversion to OpenGATE internal units happens only where OpenGATE objects
  are configured.
"""

from __future__ import annotations

import math

__all__ = [
    "BQ_PER_CI",
    "Bq",
    "MBq",
    "MeV",
    "becquerel_from_microcurie",
    "becquerel_from_millicurie",
    "cm",
    "deg",
    "eV",
    "g_cm3",
    "kBq",
    "keV",
    "m",
    "mg_cm3",
    "mm",
    "ms",
    "ns",
    "ps",
    "rad",
    "s",
    "to_internal",
    "um",
    "us",
]

# CLHEP reference values (Geant4 internal unit system); test_units.py checks
# that they equal opengate.g4_units.
_CLHEP = {
    "mm": 1.0,
    "ns": 1.0,
    "MeV": 1.0,
    "rad": 1.0,
    "eplus": 1.0,
}
_CLHEP["cm"] = 10.0 * _CLHEP["mm"]
_CLHEP["m"] = 1000.0 * _CLHEP["mm"]
_CLHEP["um"] = 1e-3 * _CLHEP["mm"]
_CLHEP["s"] = 1e9 * _CLHEP["ns"]
_CLHEP["ms"] = 1e-3 * _CLHEP["s"]
_CLHEP["us"] = 1e-6 * _CLHEP["s"]
_CLHEP["ps"] = 1e-12 * _CLHEP["s"]
_CLHEP["keV"] = 1e-3 * _CLHEP["MeV"]
_CLHEP["eV"] = 1e-6 * _CLHEP["MeV"]
_CLHEP["deg"] = math.pi / 180.0 * _CLHEP["rad"]
_CLHEP["Bq"] = 1.0 / _CLHEP["s"]
# mass: kg = joule*s^2/m^2 with joule = 1/1.602176634e-13 MeV (e_SI)
_E_SI = 1.602176634e-19
_joule = _CLHEP["MeV"] / (_E_SI * 1e6)
_kg = _joule * _CLHEP["s"] ** 2 / _CLHEP["m"] ** 2
_CLHEP["g"] = 1e-3 * _kg
_CLHEP["mg"] = 1e-3 * _CLHEP["g"]
_CLHEP["cm3"] = _CLHEP["cm"] ** 3


_U = dict(_CLHEP)

#: length
mm: float = _U["mm"]
cm: float = _U["cm"]
m: float = _U["m"]
um: float = _U["um"]
#: energy
eV: float = _U["eV"]
keV: float = _U["keV"]
MeV: float = _U["MeV"]
#: time
s: float = _U["s"]
ms: float = _U["ms"]
us: float = _U["us"]
ns: float = _U["ns"]
ps: float = _U["ps"]
#: angle
rad: float = _U["rad"]
deg: float = _U["deg"]
#: activity
Bq: float = _U["Bq"]
kBq: float = 1e3 * Bq
MBq: float = 1e6 * Bq
#: density
g_cm3: float = _U["g"] / _U["cm3"]
mg_cm3: float = _U["mg"] / _U["cm3"]

#: Definition of the curie: 1 Ci = 3.7e10 Bq (exact).
BQ_PER_CI: float = 3.7e10


def becquerel_from_microcurie(value_uCi: float) -> float:
    """Convert an activity in µCi to Bq (plain number, not internal units).

    >>> becquerel_from_microcurie(25.0)
    925000.0
    """
    return float(value_uCi) * BQ_PER_CI * 1e-6


def becquerel_from_millicurie(value_mCi: float) -> float:
    """Convert an activity in mCi to Bq (plain number, not internal units).

    >>> becquerel_from_millicurie(2.0)
    74000000.0
    """
    return float(value_mCi) * BQ_PER_CI * 1e-3


def to_internal(value: float, unit: str) -> float:
    """Return ``value`` expressed in a named unit, converted to internal units.

    ``unit`` is one of the names exported by this module (``"mm"``, ``"keV"``,
    ``"s"``, ``"Bq"``, ``"deg"`` ...). Raises ``KeyError`` for unknown units.
    """
    table = {
        "mm": mm,
        "cm": cm,
        "m": m,
        "um": um,
        "eV": eV,
        "keV": keV,
        "MeV": MeV,
        "s": s,
        "ms": ms,
        "us": us,
        "ns": ns,
        "ps": ps,
        "rad": rad,
        "deg": deg,
        "Bq": Bq,
        "kBq": kBq,
        "MBq": MBq,
        "g_cm3": g_cm3,
        "mg_cm3": mg_cm3,
    }
    return float(value) * table[unit]
