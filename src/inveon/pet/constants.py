"""Legacy numbers of the Inveon PET detector, digitizer and sorters (PET-1..PET-4).

Every number used by :mod:`inveon.pet` that is fixed by the legacy macros (the
scanner, the digitizer chain, the coincidence sorters) is defined **once**
here, as a :class:`Cited` value carrying the legacy ``file:line`` and the text
expected on that line. Protocol-dependent numbers (sources, phantom choice,
acquisition time) live in the YAML files under ``configs/pet/`` instead.
Phantom dimensions live in :mod:`inveon.phantoms.pet_phantoms`.

Paths are relative to the extracted legacy ``inveon/`` directory
(``$INVEON_LEGACY_DIR``). Values taken from GATE v7.0 source because the
macros do not set them are marked ``kind="gate_v7_proxy"`` (decision D-002);
their ``source`` is ``<GATE source file>:<line>``.

``tests/regression/pet/test_pet_constants_legacy.py`` (marker ``legacy``)
checks every ``kind="legacy"`` citation against the archive.

Owner-approved deviations from the shipped macros are marked
``kind="decision"``; their ``source`` is the decision ID of
``project/DECISION_LOG.md`` (``MULTIPLES_POLICY``, D-018).

Units: mm, keV, ns, s, Bq, degrees (as in the YAML configs).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = ["CITATIONS", "Cited", "c"]

INVEON_PET = "PET/mac/inveonPET.mac"
DIGITIZER = "PET/mac/inveonDigitizer250750_simple.mac"
SORTER_CC = "digits_hits/src/GateCoincidenceSorter.cc"


@dataclass(frozen=True)
class Cited:
    """A legacy number with its provenance."""

    value: Any
    source: str
    text: str | None = None
    kind: str = "legacy"
    note: str | None = None


#: name -> Cited (filled by :func:`_c`).
CITATIONS: dict[str, Cited] = {}


def _c(name: str, value: Any, source: str, text: str | None = None, **kw: Any) -> Any:
    CITATIONS[name] = Cited(value, source, text, **kw)
    return value


def c(name: str) -> Cited:
    """The :class:`Cited` record of constant ``name``."""
    return CITATIONS[name]


# ---------------------------------------------------------------- world
WORLD_SIZE_MM = _c(
    "WORLD_SIZE_MM",
    (500.0, 500.0, 500.0),
    f"{INVEON_PET}:29-31",
    "/gate/world/geometry/setXLength 50. cm",
)

# ---------------------------------------------------------------- PET-1 volumes
CYL_RMAX_MM = _c("CYL_RMAX_MM", 90.5, f"{INVEON_PET}:38", "setRmax 90.5 mm")
CYL_RMIN_MM = _c("CYL_RMIN_MM", 80.5, f"{INVEON_PET}:39", "setRmin 80.5 mm")
CYL_HEIGHT_MM = _c("CYL_HEIGHT_MM", 127.2, f"{INVEON_PET}:40", "setHeight 127.2 mm")
CYL_MATERIAL = _c("CYL_MATERIAL", "Air", f"{INVEON_PET}:41", "setMaterial Air")

CARTER_MATERIAL = _c("CARTER_MATERIAL", "Tungsten", f"{INVEON_PET}:48", "Tungsten")
CARTER_RMAX_MM = _c("CARTER_RMAX_MM", 120.0, f"{INVEON_PET}:49", "setRmax 120. mm")
CARTER_RMIN_MM = _c("CARTER_RMIN_MM", 50.0, f"{INVEON_PET}:50", "setRmin 50. mm")
CARTER_HEIGHT_MM = _c("CARTER_HEIGHT_MM", 10.0, f"{INVEON_PET}:51", "setHeight 10. mm")
CARTER_Z_MM = _c(
    "CARTER_Z_MM", -63.6, f"{INVEON_PET}:52", "setTranslation 0.0 0.0 -63.6 mm"
)
CARTER2_MATERIAL = _c("CARTER2_MATERIAL", "Tungsten", f"{INVEON_PET}:59", "Tungsten")
CARTER2_RMAX_MM = _c("CARTER2_RMAX_MM", 120.0, f"{INVEON_PET}:60", "setRmax 120. mm")
CARTER2_RMIN_MM = _c("CARTER2_RMIN_MM", 50.0, f"{INVEON_PET}:61", "setRmin 50. mm")
CARTER2_HEIGHT_MM = _c(
    "CARTER2_HEIGHT_MM", 10.0, f"{INVEON_PET}:62", "setHeight 10. mm"
)
CARTER2_Z_MM = _c(
    "CARTER2_Z_MM", 63.6, f"{INVEON_PET}:63", "setTranslation 0.0 0.0 63.6 mm"
)

HEAD_TRANSLATION_MM = _c(
    "HEAD_TRANSLATION_MM",
    (85.5, 0.0, 0.0),
    f"{INVEON_PET}:70",
    "setTranslation 85.5 0.0 0.0 mm",
)
HEAD_SIZE_MM = _c(
    "HEAD_SIZE_MM", (20.0, 31.8, 127.8), f"{INVEON_PET}:71-73", "setXLength 20 mm"
)
HEAD_MATERIAL = _c("HEAD_MATERIAL", "Air", f"{INVEON_PET}:74", "setMaterial Air")
HEAD_RING_N = _c("HEAD_RING_N", 16, f"{INVEON_PET}:189-190", "setRepeatNumber 16")

BLOCK_TRANSLATION_MM = _c(
    "BLOCK_TRANSLATION_MM",
    (0.0, 0.0, 0.0),
    f"{INVEON_PET}:81",
    "setTranslation 0.0 0.0 0.0 mm",
)
BLOCK_SIZE_MM = _c(
    "BLOCK_SIZE_MM", (20.0, 32.0, 32.0), f"{INVEON_PET}:82-84", "setYLength 32 mm"
)
BLOCK_MATERIAL = _c("BLOCK_MATERIAL", "Air", f"{INVEON_PET}:85", "setMaterial Air")
BLOCK_REPEAT_N = _c(
    "BLOCK_REPEAT_N", (1, 1, 4), f"{INVEON_PET}:177-179", "setRepeatNumberZ 4"
)
BLOCK_PITCH_MM = _c(
    "BLOCK_PITCH_MM",
    (0.0, 0.0, 32.0),
    f"{INVEON_PET}:180",
    "setRepeatVector 0.0 0 32 mm",
)


def _lightguide(i: int, first: int, t: tuple, size: tuple) -> tuple:
    """Cite one light guide: translation, X/Y/Z lengths and material lines."""
    n = f"lightguide{i}"
    _c(
        f"LG{i}_TRANSLATION_MM",
        t,
        f"{INVEON_PET}:{first}",
        f"/gate/{n}/placement/setTranslation",
    )
    _c(
        f"LG{i}_SIZE_MM",
        size,
        f"{INVEON_PET}:{first + 1}-{first + 3}",
        f"/gate/{n}/geometry/setXLength",
    )
    mat = _c(
        f"LG{i}_MATERIAL",
        "Plastic",
        f"{INVEON_PET}:{first + 4}",
        f"/gate/{n}/setMaterial Plastic",
    )
    return (n, t, size, mat)


#: (name, translation, size, material) in insertion order (F-PET3).
LIGHTGUIDES = (
    _lightguide(1, 91, (-5.0, 15.9, 0.0), (10.0, 0.1, 32.0)),
    _lightguide(2, 102, (-5.0, -15.9, 0.0), (10.0, 1.0, 32.0)),
    _lightguide(3, 114, (-5.0, 0.0, 15.9), (10.0, 32.0, 1.0)),
    _lightguide(4, 125, (-5.0, 0.0, -15.9), (10.0, 32.0, 1.0)),
)

CRYSTAL_TRANSLATION_MM = _c(
    "CRYSTAL_TRANSLATION_MM",
    (0.0, 0.0, 0.0),
    f"{INVEON_PET}:136",
    "setTranslation 0.0 0.0 0.0 mm",
)
CRYSTAL_SIZE_MM = _c(
    "CRYSTAL_SIZE_MM", (10.0, 1.59, 1.59), f"{INVEON_PET}:137-139", "setYLength 1.59 mm"
)
CRYSTAL_MATERIAL = _c("CRYSTAL_MATERIAL", "Air", f"{INVEON_PET}:140", "setMaterial Air")
CRYSTAL_REPEAT_N = _c(
    "CRYSTAL_REPEAT_N", (1, 20, 20), f"{INVEON_PET}:169-171", "setRepeatNumberY 20"
)
CRYSTAL_PITCH_MM = _c(
    "CRYSTAL_PITCH_MM",
    (0.0, 1.6, 1.6),
    f"{INVEON_PET}:172",
    "setRepeatVector 0.0 1.6 1.6 mm",
)

LSO_TRANSLATION_MM = _c(
    "LSO_TRANSLATION_MM",
    (0.0, 0.0, 0.0),
    f"{INVEON_PET}:147",
    "setTranslation 0 0.0 0.0 mm",
)
LSO_SIZE_MM = _c(
    "LSO_SIZE_MM", (10.0, 1.59, 1.59), f"{INVEON_PET}:148-150", "setXLength 10 mm"
)
LSO_MATERIAL = _c("LSO_MATERIAL", "LSO", f"{INVEON_PET}:151", "setMaterial LSO")

BACK_TRANSLATION_MM = _c(
    "BACK_TRANSLATION_MM",
    (10.0, 0.0, 0.0),
    f"{INVEON_PET}:158",
    "setTranslation 10 0.0 0.0 mm",
)
BACK_SIZE_MM = _c(
    "BACK_SIZE_MM", (10.0, 1.59, 1.59), f"{INVEON_PET}:159-161", "setXLength 10 mm"
)
BACK_MATERIAL = _c("BACK_MATERIAL", "Lead", f"{INVEON_PET}:162", "setMaterial Lead")

BED_MATERIAL = _c("BED_MATERIAL", "Polyethylene", f"{INVEON_PET}:217", "Polyethylene")
BED_TRANSLATION_MM = _c(
    "BED_TRANSLATION_MM",
    (0.0, -12.5, 0.0),
    f"{INVEON_PET}:218",
    "setTranslation 0 -12.5 0 mm",
)
BED_SIZE_MM = _c(
    "BED_SIZE_MM", (25.0, 2.5, 80.0), f"{INVEON_PET}:219-221", "setXLength 25 mm"
)

SENSITIVE_VOLUME = _c(
    "SENSITIVE_VOLUME", "LSO", f"{INVEON_PET}:201", "/gate/LSO/attachCrystalSD"
)

# ---------------------------------------------------------------- PET-6 timing
TIME_SLICE_S = _c("TIME_SLICE_S", 1.0, f"{INVEON_PET}:269", "setTimeSlice 1 s")
TIME_START_S = _c("TIME_START_S", 0.0, f"{INVEON_PET}:270", "setTimeStart 0 s")
TIME_STOP_S = _c("TIME_STOP_S", 10.0, f"{INVEON_PET}:271", "setTimeStop 10 s")

# ---------------------------------------------------------------- PET-3 singles
READOUT_DEPTH = _c("READOUT_DEPTH", 1, f"{DIGITIZER}:7", "setDepth 1")
BLUR_RESOLUTION = _c("BLUR_RESOLUTION", 0.146, f"{DIGITIZER}:10", "setResolution 0.146")
BLUR_EREF_KEV = _c(
    "BLUR_EREF_KEV", 511.0, f"{DIGITIZER}:11", "setEnergyOfReference 511. keV"
)
THRESHOLD_KEV = _c("THRESHOLD_KEV", 250.0, f"{DIGITIZER}:14", "setThreshold 250. keV")
UPHOLD_KEV = _c("UPHOLD_KEV", 750.0, f"{DIGITIZER}:16", "setUphold 750. keV")
DEADTIME_PS = _c("DEADTIME_PS", 7000000, f"{DIGITIZER}:20", "setDeadTime 7000000. ps")
DEADTIME_MODE = _c(
    "DEADTIME_MODE", "paralysable", f"{DIGITIZER}:21", "setMode paralysable"
)
DEADTIME_VOLUME = _c(
    "DEADTIME_VOLUME", "block", f"{DIGITIZER}:22", "chooseDTVolume block"
)
#: GATE v7.0 ``GateBlurring.cc:39``: sigma = R(E) * E / 2.35482.
FWHM_TO_SIGMA = _c(
    "FWHM_TO_SIGMA",
    2.35482,
    "digits_hits/src/GateBlurring.cc:39",
    kind="gate_v7_proxy",
)

# ---------------------------------------------------------------- PET-4 sorters
PROMPT_WINDOW_NS = _c(
    "PROMPT_WINDOW_NS", 3.432, f"{DIGITIZER}:28", "setWindow 3.432 ns"
)
PROMPT_OFFSET_NS = _c("PROMPT_OFFSET_NS", 0.0, f"{DIGITIZER}:29", "setOffset 0. ns")
DELAY_NAME = _c("DELAY_NAME", "delay", f"{DIGITIZER}:32", "/gate/digitizer/name delay")
DELAY_WINDOW_NS = _c("DELAY_WINDOW_NS", 37.0, f"{DIGITIZER}:34", "setWindow 37. ns")
DELAY_OFFSET_NS = _c("DELAY_OFFSET_NS", 535.0, f"{DIGITIZER}:35", "setOffset 535. ns")
CHAIN_INPUTS = ("delay", "Coincidences")
_c("CHAIN_INPUT_0", CHAIN_INPUTS[0], f"{DIGITIZER}:41", "addInputName delay")
_c("CHAIN_INPUT_1", CHAIN_INPUTS[1], f"{DIGITIZER}:42", "addInputName Coincidences")
CHAIN_USE_PRIORITY = _c(
    "CHAIN_USE_PRIORITY", True, f"{DIGITIZER}:43", "usePriority true"
)
MIN_SECTOR_DIFFERENCE = _c(
    "MIN_SECTOR_DIFFERENCE", 2, f"{SORTER_CC}:44", kind="gate_v7_proxy"
)
SORTER_DEPTH = _c("SORTER_DEPTH", 1, f"{SORTER_CC}:45", kind="gate_v7_proxy")
#: GATE v7.0 class default of the multiples policy. The shipped digitizer
#: macro sets none, so the shipped model ran with this value
#: (``configs/pet/as_shipped.yaml``); also the default of the low-level
#: :class:`inveon.pet.coincidence.CoincidenceSorter` port.
GATE_MULTIPLES_POLICY = _c(
    "GATE_MULTIPLES_POLICY",
    "keepIfAllAreGoods",
    f"{SORTER_CC}:49",
    kind="gate_v7_proxy",
)
#: Model default (``pet.coincidence.multiples_policy``): ``takeWinnerOfGoods``,
#: the policy of the published model (Lee et al. 2013), by owner decision
#: D-018 (2026-12-20). Deliberate deviation from the shipped macro.
MULTIPLES_POLICY = _c(
    "MULTIPLES_POLICY",
    "takeWinnerOfGoods",
    "D-018",
    kind="decision",
    note="owner decision 2026-12-20; shipped macro: GATE default keepIfAllAreGoods",
)
ALL_PULSE_OPEN_COINC_GATE = _c(
    "ALL_PULSE_OPEN_COINC_GATE", False, f"{SORTER_CC}:50", kind="gate_v7_proxy"
)
#: ``GateCoincidencePulse.hh:17`` ``MIN_COINC_OFFSET 500.0E-09`` (s).
MIN_COINC_OFFSET_NS = _c(
    "MIN_COINC_OFFSET_NS",
    500.0,
    "digits_hits/include/GateCoincidencePulse.hh:17",
    kind="gate_v7_proxy",
)

# ---------------------------------------------------------------- PET-5 sources
FORCED_HALF_LIFE_S = _c(
    "FORCED_HALF_LIFE_S",
    6586.0,
    "PET/mac/voxelized_eppen_200micro_F18.mac:42",
    "setForcedHalfLife 6586 s",
)
ANNIHILATION_ENERGY_KEV = _c(
    "ANNIHILATION_ENERGY_KEV",
    511.0,
    "PET/mac/voxelized_eppen_200micro_F18.mac:38",
    "monoenergy 511. keV",
)

# ---------------------------------------------------------------- archived early geometry
# Opt-in geometry variant ``pet.geometry_variant: archive_2012_07`` (not the
# model default). Numbers of the fully expanded GATE cluster-split macro of the
# July 2012 Na-22 sensitivity run, found in the older model package
# ``siemens_inveon_gate_model.zip`` (project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md
# section 10). That package is NOT part of the v1.1 legacy archive and is not
# committed (owner decision pending), so these citations have
# ``kind="archive"``: their ``source`` is relative to the older package's
# ``inveon/`` directory; ``tests/regression/pet/test_pet_archive_geometry.py``
# checks them against the file when ``INVEON_ARCHIVE_2012_DIR`` points to it.
# All 30 split macros of the three sets are identical apart from seed, time
# window and output file name.
ARCHIVE_NA22_MAC = "PET/mac/.Gate/run_NA22_sensitivity/run_NA22_sensitivity1.mac"


def _a(name: str, value: Any, line: str, text: str) -> Any:
    return _c(name, value, f"{ARCHIVE_NA22_MAC}:{line}", text, kind="archive")


A12_WORLD_SIZE_MM = _a(
    "A12_WORLD_SIZE_MM", (500.0, 500.0, 500.0), "2-4", "setXLength 50. cm"
)
A12_CYL_TRANSLATION_MM = _a(
    "A12_CYL_TRANSLATION_MM", (0.0, 0.0, 0.0), "8", "setTranslation 0.0 0.0 0.0 cm"
)
A12_CYL_RMAX_MM = _a("A12_CYL_RMAX_MM", 90.5, "9", "setRmax 90.5 mm")
A12_CYL_RMIN_MM = _a("A12_CYL_RMIN_MM", 80.5, "10", "setRmin 80.5 mm")
A12_CYL_HEIGHT_MM = _a("A12_CYL_HEIGHT_MM", 127.2, "11", "setHeight 127.2 mm")
A12_CYL_MATERIAL = _a("A12_CYL_MATERIAL", "Air", "12", "setMaterial Air")
A12_HEAD_TRANSLATION_MM = _a(
    "A12_HEAD_TRANSLATION_MM",
    (85.5, 0.0, 0.0),
    "17",
    "setTranslation 85.5 0.0 0.0 mm",
)
A12_HEAD_SIZE_MM = _a(
    "A12_HEAD_SIZE_MM", (10.0, 31.8, 127.8), "18-20", "setXLength 10 mm"
)
A12_HEAD_MATERIAL = _a("A12_HEAD_MATERIAL", "Air", "21", "setMaterial Air")
A12_BLOCK_TRANSLATION_MM = _a(
    "A12_BLOCK_TRANSLATION_MM",
    (0.0, 0.0, 0.0),
    "26",
    "setTranslation 0.0 0.0 0.0 mm",
)
A12_BLOCK_SIZE_MM = _a(
    "A12_BLOCK_SIZE_MM", (10.0, 31.8, 31.8), "27-29", "setYLength 31.8 mm"
)
A12_BLOCK_MATERIAL = _a("A12_BLOCK_MATERIAL", "Air", "30", "setMaterial Air")
A12_CRYSTAL_TRANSLATION_MM = _a(
    "A12_CRYSTAL_TRANSLATION_MM",
    (0.0, 0.0, 0.0),
    "34",
    "setTranslation 0.0 0.0 0.0 mm",
)
A12_CRYSTAL_SIZE_MM = _a(
    "A12_CRYSTAL_SIZE_MM", (10.0, 1.59, 1.59), "35-37", "setYLength 1.59 mm"
)
A12_CRYSTAL_MATERIAL = _a("A12_CRYSTAL_MATERIAL", "Air", "38", "setMaterial Air")
A12_LSO_TRANSLATION_MM = _a(
    "A12_LSO_TRANSLATION_MM",
    (0.0, 0.0, 0.0),
    "42",
    "setTranslation 00 0.0 0.0 mm",
)
A12_LSO_SIZE_MM = _a("A12_LSO_SIZE_MM", (10.0, 1.59, 1.59), "43-45", "setXLength 10 mm")
A12_LSO_MATERIAL = _a("A12_LSO_MATERIAL", "LSO", "46", "setMaterial LSO")
A12_CRYSTAL_REPEAT_N = _a(
    "A12_CRYSTAL_REPEAT_N", (1, 20, 20), "49-51", "setRepeatNumberY 20"
)
A12_CRYSTAL_PITCH_MM = _a(
    "A12_CRYSTAL_PITCH_MM",
    (0.0, 1.59, 1.59),
    "52",
    "setRepeatVector 0.0 1.59 1.59 mm",
)
A12_BLOCK_REPEAT_N = _a("A12_BLOCK_REPEAT_N", (1, 1, 4), "54-56", "setRepeatNumberZ 4")
A12_BLOCK_PITCH_MM = _a(
    "A12_BLOCK_PITCH_MM",
    (0.0, 0.0, 31.8),
    "57",
    "setRepeatVector 0.0 0 31.8 mm",
)
A12_HEAD_RING_N = _a("A12_HEAD_RING_N", 16, "61", "setRepeatNumber 16")
A12_SENSITIVE_VOLUME = _a(
    "A12_SENSITIVE_VOLUME", "LSO", "66", "/gate/LSO/attachCrystalSD"
)

# ---------------------------------------------------------------- derived
N_HEADS: int = HEAD_RING_N
N_BLOCKS: int = BLOCK_REPEAT_N[2]
N_CRYSTALS_Y: int = CRYSTAL_REPEAT_N[1]
N_CRYSTALS_Z: int = CRYSTAL_REPEAT_N[2]
N_CRYSTALS_PER_BLOCK: int = N_CRYSTALS_Y * N_CRYSTALS_Z
N_CRYSTALS_TOTAL: int = N_HEADS * N_BLOCKS * N_CRYSTALS_PER_BLOCK
