# Implementation tasks

Status values: todo / doing / done / blocked. "done" requires the listed tests
to have been run and passed.

| ID | Milestone | Task | Depends | Tests | Status |
|---|---|---|---|---|---|
| I-00 | M0 | Repo skeleton, `pyproject.toml` (opengate==10.1.2), `.gitignore`, CI workflows, templates, README, docs skeleton, CLI entry point | — | install, lint, `inveon --help` | done (CI workflows defined, **not executed** on GitHub) |
| I-01 | M1 | `core.units`, `core.configuration` (schema, YAML loader, provenance) | I-00 | T-CFG | done (core schema/loader/provenance checker; per-protocol T-CFG runs with the modality configs) |
| I-02 | M1 | `core.transforms` (legacy placement, cubicArray, ring, orbit) | I-00 | T-GEO-ROT, T-GEO-REP | done |
| I-03 | M1 | `core.materials` (DB loading, worldDefaultAir), `core.physics` | I-00 | T-MAT, T-PHY-CUT | done |
| I-04 | M1 | `core.simulation` base (run timing, RNG, manifest), `phantoms.voxel_io` | I-01 | T-VOX, T-RNG | done |
| I-10 | M2 | PET geometry + ID map + configs | I-02, I-03 | T-GEO-*, T-IDS, T-OVERLAP | done |
| I-11 | M3 | PET sources/phantoms, singles digitizer, offline coincidence sorter, simulation class | I-10 | T-DIG-*, T-COINC, T-SRC-*, V-SMOKE-PET | done (V-PET-GEOM not met as written; see notes) |
| I-20 | M4 | SPECT head, housing, five collimators, detector, ID map, configs | I-02, I-03 | T-GEO-*, T-IDS, T-OVERLAP | done |
| I-21 | M5 | SPECT sources, digitizers, ID-binned projection + merge, Interfile projection, orbit, simulation class | I-20 | T-PROJ, T-MOTION, V-SMOKE-SPECT | done |
| I-30 | M6 | CT geometry, spectrum, source, position-binned detector, configs | I-02, I-03 | T-CT-BIN, T-SRC-SPEC, T-SRC-DIR | done |
| I-31 | M7 | CT digitizer (event sum, 10 keV), projections (counts + energy), `toRaw` adapter, simulation class | I-30 | V-SMOKE-CT, V-CT-* | done |
| I-40 | M8 | Frame transforms, common-phantom check | I-11, I-21, I-31 | V-MM | done (CT side measured; frame maths tested) |
| I-50 | M9 | L2 validation runs and report; comparison harness for future legacy data | all | V-* | done for L0–L2 and L3p (reported); L3/L4 blocked |
| I-60 | M10 | Docs, examples, CHANGELOG, CITATION.cff, build check | all | build, docs links | done (build + twine checked locally) |
| I-90 | — | Analytic IQ phantoms and `Forbid` emulation | I-11 | T-SRC-FORBID | done |
| I-91 | — | SPECT calibration / `inveonSPECT` protocols | missing files | — | **blocked (Q-FILES)** |
| I-92 | — | L3/L4 validation | legacy / measured data | — | **blocked (Q-REF)** |

Notes on M0/M1 (2026-12-20, commit `0bb2f66`):

* "done" above means the listed tests were run locally with the commands in
  `VALIDATION_RESULTS.md` and passed. The GitHub workflows have never run.
* I-01: the core part of T-CFG (strict schema, unknown keys, D-006 rejection,
  `file:line` provenance checked against the legacy files) is tested; the
  per-protocol check that every config value matches its legacy line becomes
  executable when the modality configs exist.
* I-04: T-RNG = MersenneTwister engine, explicit seed passed to opengate and
  recorded; `auto` drawn before the run and written to the manifest; the seed
  used by opengate in a real run equals the recorded one.
* Not done in M1 (belongs to later tasks): T-OVERLAP expected-finding lists
  (I-10/I-20; the structured overlap-check infrastructure exists and is
  tested), T-IDS (I-10/I-20; `chain_positions` and `g4inspect` provide the
  analytic and Geant4 sides).

Notes on M2–M10 (2026-12-20, integration on the main branch):

* M2–M8 were implemented in separate worktrees and merged (`bd54b0b` PET,
  `f5845e1` SPECT, `a46bb72` CT/multimodality); results in
  `VALIDATION_RESULTS.md` and `handoff/`.
* M9: full suite on the integrated tree, 875 passed with the legacy
  directory, 529 passed / 346 skipped without (commit `981f08c`). B1–B3
  diagnostics in `validation/reports/`.
* I-11: V-PET-GEOM is **not met as originally written** (81.1 % vs ≥ 95 %);
  95.5 % with no inter-crystal scatter. The criterion was not changed.
* I-21: V-SPECT-SENS (analytic with penetration) was not evaluated.
* I-50: the paper comparisons (L3p) are discrepant for PET and SPECT
  sensitivity; not explained by the B1/B2 diagnostics.
* I-60: CI workflows defined and read-checked only; they have never run.
  LICENSE file still pending: terms of use stated ("free for use but must
  cite", D-019), formal licence text not yet chosen.
