# Implementation tasks

Status values: todo / doing / done / blocked. "done" requires the listed tests
to have been run and passed.

| ID | Milestone | Task | Depends | Tests | Status |
|---|---|---|---|---|---|
| I-00 | M0 | Repo skeleton, `pyproject.toml` (opengate==10.1.2), `.gitignore`, CI workflows, templates, README, docs skeleton, CLI entry point | — | install, lint, `inveon --help` | todo |
| I-01 | M1 | `core.units`, `core.configuration` (schema, YAML loader, provenance) | I-00 | T-CFG | todo |
| I-02 | M1 | `core.transforms` (legacy placement, cubicArray, ring, orbit) | I-00 | T-GEO-ROT, T-GEO-REP | todo |
| I-03 | M1 | `core.materials` (DB loading, worldDefaultAir), `core.physics` | I-00 | T-MAT, T-PHY-CUT | todo |
| I-04 | M1 | `core.simulation` base (run timing, RNG, manifest), `phantoms.voxel_io` | I-01 | T-VOX, T-RNG | todo |
| I-10 | M2 | PET geometry + ID map + configs | I-02, I-03 | T-GEO-*, T-IDS, T-OVERLAP | todo |
| I-11 | M3 | PET sources/phantoms, singles digitizer, offline coincidence sorter, simulation class | I-10 | T-DIG-*, T-COINC, T-SRC-*, V-SMOKE-PET | todo |
| I-20 | M4 | SPECT head, housing, five collimators, detector, ID map, configs | I-02, I-03 | T-GEO-*, T-IDS, T-OVERLAP | todo |
| I-21 | M5 | SPECT sources, digitizers, ID-binned projection + merge, Interfile projection, orbit, simulation class | I-20 | T-PROJ, T-MOTION, V-SMOKE-SPECT | todo |
| I-30 | M6 | CT geometry, spectrum, source, position-binned detector, configs | I-02, I-03 | T-CT-BIN, T-SRC-SPEC, T-SRC-DIR | todo |
| I-31 | M7 | CT digitizer (event sum, 10 keV), projections (counts + energy), `toRaw` adapter, simulation class | I-30 | V-SMOKE-CT, V-CT-* | todo |
| I-40 | M8 | Frame transforms, common-phantom check | I-11, I-21, I-31 | V-MM | todo |
| I-50 | M9 | L2 validation runs and report; comparison harness for future legacy data | all | V-* | todo |
| I-60 | M10 | Docs, examples, CHANGELOG, CITATION.cff, build check | all | build, docs links | todo |
| I-90 | — | Analytic IQ phantoms and `Forbid` emulation | I-11 | T-SRC-FORBID | todo |
| I-91 | — | SPECT calibration / `inveonSPECT` protocols | missing files | — | **blocked (Q-FILES)** |
| I-92 | — | L3/L4 validation | legacy / measured data | — | **blocked (Q-REF)** |
