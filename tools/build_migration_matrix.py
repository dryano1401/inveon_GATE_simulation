#!/usr/bin/env python3
"""Generate project/MIGRATION_MATRIX.csv from the legacy GATE macros.

Every active (non-comment) macro command becomes one row, classified by rule.
The rules are the single place where the mapping legacy-command -> OpenGATE 10
is declared; edit them here and regenerate rather than editing the CSV.

Usage: python -I tools/build_migration_matrix.py <legacy_root> [out.csv]
(<legacy_root> is the extracted ``inveon`` directory of the v1.1 archive.)
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

# (regex on command path, category, classification, OpenGATE target, risk, test id)
# First match wins.  classification in {direct, semantic_change, emulation,
# unsupported, not_applicable}.
RULES: list[tuple[str, str, str, str, str, str]] = [
    (r"^/vis/|^/tracking/storeTrajectory|^/gate/.*/vis/|^/gate/geometry/enableAutoUpdate", "visualisation", "not_applicable", "sim.visu (optional)", "none", ""),
    (r"^/control/verbose|^/run/verbose|^/event/verbose|^/tracking/verbose|^/gate/.*[vV]erbose|^/gate/.*/describe|^/gate/physics/(print|processList)|^/gate/.*/list|^/gate/systems/.*/describe|^/gate/random/verbose|^/control/saveHistory", "verbosity", "not_applicable", "sim.verbose_level / logging", "none", ""),
    (r"^/control/execute", "control", "direct", "Python module composition / YAML include", "low", "T-CFG"),
    (r"^/control/alias", "control", "semantic_change", "YAML config value (legacy alias unused, F-SP4)", "low", "T-CFG"),
    (r"^/gate/geometry/setMaterialDatabase", "materials", "direct", "volume_manager.add_material_database", "low", "T-MAT"),
    (r"^/gate/world/", "geometry", "direct", "sim.world (size, material; worldDefaultAir when unset)", "low", "T-GEO-WORLD"),
    (r"/daughters/name", "geometry", "direct", "sim.add_volume(type, name) with mother", "low", "T-GEO-TREE"),
    (r"/daughters/insert\s*$|/daughters/insert", "geometry", "direct", "Box/Tubs/Cons/Trd volume; trpd -> Trd minus Box (boolean); regularMatrix -> ImageVolume", "medium", "T-GEO-TREE"),
    (r"/geometry/set(X|Y|Z)?Length|/geometry/set(Rmin|Rmax|Height|Rmin1|Rmax1|Rmin2|Rmax2|X1Length|X2Length|Y1Length|Y2Length|ZLength|XBoxLength|YBoxLength|ZBoxLength|Radius|PhiStart|DeltaPhi)", "geometry", "direct", "volume size attributes (full -> half lengths where required)", "low", "T-GEO-DIM"),
    (r"/placement/setTranslation", "geometry", "direct", "volume.translation", "low", "T-GEO-PLACE"),
    (r"/placement/(setRotationAxis|setRotationAngle|alignToX|alignToY|alignToZ)", "geometry", "semantic_change", "volume.rotation = active rotation(+angle, axis) (SH-2)", "medium", "T-GEO-ROT"),
    (r"/setMaterial", "materials", "direct", "volume.material", "low", "T-MAT"),
    (r"/repeaters/insert|/cubicArray/|/ring/|/linear/", "geometry", "semantic_change", "explicit translations/rotations from core repeater maths (SH-3)", "medium", "T-GEO-REP"),
    (r"/moves/insert|/orbiting/|/rotation/", "motion", "semantic_change", "dynamic parametrisation, one transform per run (SH-3)", "medium", "T-MOTION"),
    (r"/attachCrystalSD|^/gate/systems/", "detector", "semantic_change", "hits collection on SD volume + tested legacy ID map", "medium", "T-IDS"),
    (r"/attachPhantomSD", "detector", "emulation", "scatter bookkeeping (OUT-1); optional", "medium", "T-SCATTER"),
    (r"/geometry/(SetImage|setImage|insertReader|setRangeToMaterialFile|setHUToMaterialFile)|/imageReader/|/interfileReader/", "phantom", "semantic_change", "GATE ASCII -> MetaImage; ImageVolume + label-to-material table", "medium", "T-VOX"),
    (r"^/gate/physics/addProcess|^/gate/physics/processes/|^/gate/physics/removeProcess", "physics", "semantic_change", "reference EM list (SH-5, D-003)", "high", "V-PHY"),
    (r"^/gate/physics/.*[cC]ut|^/gate/physics/(Gamma|Electron|Positron)", "physics", "direct", "physics_manager production cuts (global / region)", "medium", "T-PHY-CUT"),
    (r"^/gate/physics/", "physics", "semantic_change", "physics_manager", "medium", "V-PHY"),
    (r"^/gate/run/initialize|^/run/initialize", "control", "direct", "sim.run()", "low", "T-SMOKE"),
    (r"^/gate/actor/|^/gate/output/.*DoseActor", "actor", "unsupported", "non-functional in legacy (CT-7)", "low", ""),
    (r"^/gate/digitizer/Singles/insert\s+adder|/adder/", "digitizer", "direct", "DigitizerAdderActor", "medium", "T-DIG-ADDER"),
    (r"/readout", "digitizer", "semantic_change", "DigitizerReadoutActor / adder winner policy at legacy depth", "high", "T-DIG-READOUT"),
    (r"/spblurring", "digitizer", "semantic_change", "DigitizerSpatialBlurringActor (v7.0 semantics; SP-5)", "medium", "T-DIG-SPBLUR"),
    (r"/blurring", "digitizer", "direct", "DigitizerBlurringActor InverseSquare", "medium", "T-DIG-BLUR"),
    (r"/thresholder|/upholder", "digitizer", "direct", "DigitizerEnergyWindowsActor", "low", "T-DIG-WINDOW"),
    (r"/deadtime", "digitizer", "semantic_change", "DigitizerDeadTimeActor or offline port", "high", "T-DIG-DEADTIME"),
    (r"^/gate/digitizer/(Coincidences|delay|name|insert|finalCoinc)|coincidenceSorter|coincidenceChain", "coincidence", "emulation", "offline Python port of legacy sorter / chain (PET-4)", "high", "T-COINC"),
    (r"^/gate/digitizer/", "digitizer", "semantic_change", "digitizer chain", "medium", "T-DIG"),
    (r"^/gate/source/addSource", "source", "direct", "sim.add_source('GenericSource' | 'VoxelSource')", "low", "T-SRC"),
    (r"/gps/Forbid|/Forbid", "source", "emulation", "confine to boolean solid / activity image (PET-5)", "high", "T-SRC-FORBID"),
    (r"/gps/confine", "source", "semantic_change", "source.position.confine", "medium", "T-SRC-CONFINE"),
    (r"/gps/(energytype|ene/|histname|histpoint|emin|emax|arbpoint|arbint|monoenergy)|/setSpectrum|/gps/hist/|/gps/energy", "source", "semantic_change", "source.energy (mono / discrete / interpolated spectrum)", "medium", "T-SRC-SPEC"),
    (r"/gps/(angtype|ang/|mintheta|maxtheta|minphi|maxphi)", "source", "semantic_change", "source.direction (iso / theta-phi limits; GPS sign convention F-CT2)", "high", "T-SRC-DIR"),
    (r"/gps/(type|pos/|shape|radius|halfz|halfx|halfy|centre|posrot|position)", "source", "direct", "source.position", "low", "T-SRC-POS"),
    (r"/gps/particle|/setType|/gps/ion", "source", "semantic_change", "source.particle (back_to_back / e+ / gamma)", "medium", "T-SRC"),
    (r"/setActivity|/setIntensity", "source", "direct", "source.activity (intensity ignored outside total-primaries mode)", "low", "T-SRC-ACT"),
    (r"/setForcedUnstableFlag|/setForcedHalfLife|/useDefaultHalfLife", "source", "direct", "source.half_life", "low", "T-SRC-DECAY"),
    (r"/setAccolinearity", "source", "direct", "source.direction.accolinearity_flag", "low", "T-SRC"),
    (r"/reader/|/imageReader|/translator|/setPosition|/TimeActivity|/voxel", "source", "semantic_change", "VoxelSource from converted image; activity = value * scale", "medium", "T-VOX-SRC"),
    (r"^/gate/source/", "source", "semantic_change", "GenericSource attribute", "medium", "T-SRC"),
    (r"^/gate/output/projection|^/gate/output/interfile", "output", "semantic_change", "DigitizerProjectionActor + ID-binned projection (SP-7)", "medium", "T-PROJ"),
    (r"^/gate/output/(root|ascii|analysis|imageCT|sinogram|lmf1|ecat7)", "output", "semantic_change", "ROOT via opengate actors; legacy text adapters (OUT-1)", "medium", "T-OUT"),
    (r"^/gate/output/", "output", "semantic_change", "actor outputs", "low", "T-OUT"),
    (r"^/gate/random/|^/random/", "rng", "semantic_change", "sim.random_engine / sim.random_seed (recorded)", "low", "T-RNG"),
    (r"^/gate/application/(setTimeSlice|setTimeStart|setTimeStop|addSlice)", "acquisition", "direct", "sim.run_timing_intervals", "low", "T-TIME"),
    (r"^/gate/application/setTotalNumberOfPrimaries|^/gate/application/setNumberOfPrimariesPerRun", "acquisition", "semantic_change", "activity x time (equivalent total) or source.n", "medium", "T-TIME"),
    (r"^/gate/application/(startDAQ|start)", "control", "direct", "sim.run()", "low", "T-SMOKE"),
    (r"^/gate/application/", "acquisition", "semantic_change", "simulation settings", "low", "T-TIME"),
    (r"^/gate/timing/", "acquisition", "direct", "sim.run_timing_intervals", "low", "T-TIME"),
    (r"^/gate/.*/geometry/", "geometry", "direct", "volume attribute", "low", "T-GEO-DIM"),
]
COMPILED = [(re.compile(r), *rest) for r, *rest in RULES]

# Implementation status per rule (same order as RULES), set at M9/M10 from
# the merged modality code and the hand-offs (project/handoff/*.md):
#   implemented     - ported in Python/opengate (classification says how)
#   emulated        - reproduced by an offline re-implementation or a
#                     substitute mechanism (e.g. numpy digitizer, binning)
#   not_implemented - not ported (yet)
#   unsupported     - deliberately not ported (non-functional in legacy)
#   not_applicable  - no effect on results (visualisation, verbosity)
#   blocked         - needs a file that is missing from the legacy archive
# Overrides by (rule index, modality) and by command come after the table.
RULE_STATUS: list[str] = [
    "not_applicable",   # visualisation
    "not_applicable",   # verbosity
    "implemented",      # /control/execute
    "implemented",      # /control/alias (YAML value)
    "implemented",      # material database
    "implemented",      # world
    "implemented",      # daughters/name
    "implemented",      # daughters/insert
    "implemented",      # dimensions
    "implemented",      # translation
    "implemented",      # rotation
    "implemented",      # setMaterial
    "implemented",      # repeaters
    "implemented",      # moves / orbiting (SPECT)
    "implemented",      # crystal SD / systems
    "not_implemented",  # attachPhantomSD (no Compton/Rayleigh flags)
    "implemented",      # voxel phantoms
    "implemented",      # physics processes -> reference EM list (D-003)
    "implemented",      # cuts
    "implemented",      # other physics
    "implemented",      # run/initialize
    "unsupported",      # actors (CT dose, CT-7)
    "emulated",         # adder (offline numpy)
    "emulated",         # readout
    "emulated",         # spblurring
    "emulated",         # blurring
    "emulated",         # thresholder / upholder
    "emulated",         # dead time
    "emulated",         # coincidence sorter / chain
    "emulated",         # other digitizer
    "implemented",      # addSource
    "emulated",         # Forbid
    "implemented",      # confine
    "implemented",      # energy
    "implemented",      # direction
    "implemented",      # position
    "implemented",      # particle
    "implemented",      # activity
    "implemented",      # half-life
    "not_implemented",  # acolinearity
    "implemented",      # voxel sources
    "implemented",      # other source attributes
    "emulated",         # projection / Interfile output
    "emulated",         # ROOT output (legacy-named trees written with uproot)
    "emulated",         # other output
    "implemented",      # rng
    "implemented",      # time slices
    "emulated",         # total number of primaries -> activity x time
    "implemented",      # startDAQ
    "implemented",      # other application commands
    "implemented",      # timing
    "implemented",      # other geometry
]
assert len(RULE_STATUS) == len(RULES)
#: (rule index, modality) -> status
STATUS_OVERRIDES: dict[tuple[int, str], str] = {
    (7, "CT"): "emulated",    # pixel tree -> one position-binned volume (D-007)
    (12, "CT"): "emulated",   # pixel repeaters -> binning (D-007)
    (14, "CT"): "emulated",   # crystal SD on pixels -> binning (D-007)
    (40, "SPECT"): "not_implemented",  # /gate/source/voxel (SPECT handoff)
}


def classify(cmd: str) -> tuple[str, str, str, str, str]:
    for rx, cat, cls, tgt, risk, test in COMPILED:
        if rx.search(cmd):
            return cat, cls, tgt, risk, test
    return "unclassified", "unclassified", "REVIEW", "unknown", ""


def status(line: str, modality: str, mac: Path, root: Path) -> str:
    """Implementation status of one macro line (see RULE_STATUS)."""
    for i, (rx, *_rest) in enumerate(COMPILED):
        if rx.search(line):
            break
    else:
        return "unclassified"
    if "/ascii/" in line:
        return "not_implemented"  # GATE ASCII output is not written
    if line.startswith("/control/execute"):
        arg = line.split(None, 1)[1].strip() if len(line.split()) > 1 else ""
        candidates = [mac.parent / arg, root / modality / "mac" / Path(arg).name]
        if arg and not any(c.is_file() for c in candidates):
            if re.search(r"(?i)vis|verbose", Path(arg).name):
                return "not_applicable"  # missing visualisation/verbosity macro
            return "blocked"  # executed macro missing from the archive
    return STATUS_OVERRIDES.get((i, modality), RULE_STATUS[i])


def main() -> int:
    root = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("project/MIGRATION_MATRIX.csv")
    rows = []
    for mac in sorted(root.rglob("*.mac")):
        rel = mac.relative_to(root).as_posix()
        modality = rel.split("/")[0]
        for n, raw in enumerate(mac.read_text(errors="replace").splitlines(), 1):
            line = raw.split("#", 1)[0].strip()
            if not line.startswith("/"):
                continue
            parts = line.split(None, 1)
            cmd, args = parts[0], (parts[1] if len(parts) > 1 else "")
            cat, cls, tgt, risk, test = classify(line)
            rows.append([modality, rel, n, cmd, args, cat, cls, tgt, risk, test,
                         status(line, modality, mac, root)])
    with out.open("w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["id", "modality", "legacy_file", "line", "command", "arguments", "category",
                    "classification", "opengate_target", "risk", "test_id", "status"])
        for i, r in enumerate(rows, 1):
            w.writerow([f"M{i:05d}", *r])
    n_un = sum(1 for r in rows if r[5] == "unclassified")
    print(f"{len(rows)} rows, {n_un} unclassified -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
