# User guide

> To be written at **M10** (task I-60), once the PET, SPECT and CT models
> exist. Only the core commands are available now.

Available now:

* `inveon info` — versions and data paths.
* `inveon validate-config CONFIG.yaml` — schema check; with
  `INVEON_LEGACY_DIR` set, also checks every `provenance` citation against the
  legacy macro lines. The configuration format is documented in
  `src/inveon/core/configuration.py` and `docs/architecture.md`.
* `inveon convert voxel IMAGE.gate OUT.mhd [--centre X Y Z]` — GATE ASCII
  voxel image to MetaImage, image centre at the given position (mm).
* `inveon simulate {pet,spect,ct} --config ...` — exits with status 3
  ("not implemented yet") until the modality is implemented.

Every simulation run will write `run_manifest.json` in its output directory
(versions, seed, configuration, input checksums).
