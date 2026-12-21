# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
PEP 440.

## [Unreleased]

### Changed (owner decisions, 2026-12-20)
- **CT default = configuration of the published model**:
  `ct.detector.extent` defaults to `full` (D-007, schema default and every
  default CT config) and the cone half-angle is 11.0123° (D-017, the commented
  line `CT/mac/source_80v.mac:111`) in `default`, `165mm`, `air_scan` and
  `smoke`. The shipped-macro values (`as_written`, 6.8°) are in the new
  `configs/ct/as_shipped.yaml`. `configs/ct/paper.yaml` was identical to the
  new default and has been **removed**. `axis_sign` stays +1 (D-008).
- **PET default multiples policy `takeWinnerOfGoods`** (D-018):
  `inveon.pet.constants.MULTIPLES_POLICY` and the `pet.coincidence` schema
  default; written explicitly in every PET config representing the default.
  The shipped policy `keepIfAllAreGoods` is `configs/pet/as_shipped.yaml`;
  the GATE class default is kept as `GATE_MULTIPLES_POLICY` and remains the
  default of the low-level `CoincidenceSorter`.
- `check_attenuation` (V-CT-ATT) normalises the measured transmission by the
  geometric acceptance of the scanner face (1.0 at 6.8°, 0.738 at 11.0123°);
  previously it assumed the whole cone hit the detector.
- `examples/ct/run_smoke.py`: `--full-extent` replaced by
  `--extent {full,as_written}`.
- Terms of use recorded (D-019): "free for use but must cite"; README section
  "Terms of use".
- **Licence BSD-3-Clause** (`LICENSE`) with the citation request (D-019
  resolved, D-010 superseded); PEP 639 metadata.
- **Original legacy archive committed** unchanged as
  `legacy/siemens_inveon_gate_model_v1.1.zip`; `tools/fetch_legacy.py`
  defaults to it and extracts to `legacy/inveon`, which code, CLI, GUI and
  tests find automatically (`inveon.core.legacy.find_legacy_dir`).
- **opengate 10.0.3 supported** in addition to 10.1.2 (dependency
  `opengate>=10.0.3,<=10.1.2,!=10.1.0,!=10.1.1`); `inveon.core.compat`
  isolates the differences. Fixed on 10.0.3: CT X-ray spectrum (was
  mono-energetic), multi-threaded source activity (was multiplied by the
  thread count), Geant4 read-back hooks, overlap checks with voxel phantoms.
  `inveon info` and the manifest record whether the release is tested.
- PET manifest `pet.events_per_run` / `events_per_run.json` (run-level
  event counter, same on every release).
- Windows readiness (not executed on Windows): explicit text encodings,
  `.gitattributes` for checksum-verified data, console-safe CLI output,
  tolerant deletion of intermediate files; CI job on `windows-latest`.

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
- GUI laid out as an acquisition console: status strip (gantry, system state
  from the job, software versions), study registration (bookkeeping only,
  `study.json`, sanitised run-folder name), activity entry in MBq/µCi/Bq,
  protocol parameters in scanner terms including `geometry.mode` and
  `clean_precedence`, scanner schematic and as-built geometry images
  (`GET /api/geometry/image`, fixed file list), prescan checklist (validate +
  dry run), acquisition monitor, study list and data review; the previous
  form, YAML editor and session controls are under *Service / advanced*.
  Presentation only: no physics, geometry, default or schema change.

### Known limitations
- Legacy and experimental equivalence are not assessed. PET and SPECT
  paper-sensitivity comparisons are discrepant (see
  `project/VALIDATION_RESULTS.md`). V-PET-GEOM is not met as originally
  written. CI workflows are defined but have not run. No LICENSE file yet
  (terms of use stated, formal licence pending, D-019).
