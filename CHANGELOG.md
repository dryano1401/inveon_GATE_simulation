# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
PEP 440.

## [Unreleased]

### Added
- Phase-1 analysis in `project/`: inventory of the legacy archive, scientific
  specification, decision log, validation plan, migration matrix.
- M0: packaging (`pyproject.toml`, package `inveon-opengate`, import `inveon`,
  `opengate==10.1.2`), CI workflow definitions, issue/PR templates,
  documentation skeleton, `tools/fetch_legacy.py`.
- M1 shared core (`inveon.core`): explicit units; legacy GATE placement,
  cubicArray, ring and orbiting maths (pure numpy); packaged
  `InveonMaterials.db` with parser and registration; SH-5 physics
  configuration (D-003, D-004); YAML configuration schema with provenance and
  a modality-schema registry; `BaseSimulation` with seed policy, run timing
  and JSON run manifest; legacy-style geometry builders including `trpd`;
  structured Geant4 overlap check; Geant4 state read-back hook.
- `inveon.phantoms.voxel_io`: GATE ASCII voxel images to MetaImage.
- `inveon` command-line interface (`info`, `validate-config`, `simulate`,
  `convert voxel`).

- PET model (`inveon.pet`, M2–M3): ring geometry and ID map, F-18/Na-22 and
  back-to-back sources, NEMA IQ / mouse / rat phantoms with `Forbid`
  emulation, singles digitizer chain (adder, head readout, blurring,
  thresholder/upholder, paralysable dead time), offline coincidence sorter,
  paper-sensitivity protocol configurations.
- SPECT model (`inveon.spect`, M4–M5): two heads with housing, five pinhole
  collimators, pixelated detector, legacy digitizer macros, ID-binned
  projections and Interfile output, orbit, SPECT IQ phantoms.
- CT model (`inveon.ct`, M6–M7): 80 kVp spectrum (packaged CSV), cone
  source, position-binned detector, event-sum digitizer, count/energy
  projections, raw-image adapter, optional dose actor (not validated).
- Multimodality frames (`inveon.multimodality`, M8).
- Core: post-run hook merged into the run manifest; configurable opengate
  overlap check (`geometry.opengate_overlap_check`); parsing of Geant4
  "fully encapsulating" overlap messages.
- Validation diagnostics in `validation/reports/` (PET and SPECT
  sensitivity, PET dead-time model) and the V-PET-DT unit test.
- Documentation: user guide, scientific methodology, migration notes,
  validation summary, examples, `CITATION.cff` with the reference paper.
- Packaging: `MANIFEST.in` ships configs, tests, docs, examples and
  validation scripts in the sdist; outputs are git-ignored.
- `inveon gui` / `run_gui.py`: local web GUI to configure, launch and follow
  PET, SPECT and CT simulations (`docs/gui.md`).

### Known limitations
- Legacy and experimental equivalence are not assessed. PET and SPECT
  paper-sensitivity comparisons are discrepant (see
  `project/VALIDATION_RESULTS.md`). V-PET-GEOM is not met as originally
  written. CI workflows are defined but have not run. No licence yet.
