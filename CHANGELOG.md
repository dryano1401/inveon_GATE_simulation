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

### Not yet available
- PET, SPECT and CT models; analysis tools. No validation against legacy
  outputs or measurements has been performed.
