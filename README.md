# inveon-opengate

A Python port of the **Siemens Inveon PET/SPECT/CT GATE v6 macro model**
(`siemens_inveon_gate_model_v1.1`, University of Tennessee, 2013) to
**OpenGATE 10** (`opengate==10.1.2`, Geant4 11.4.3).

> **Status: early development (0.1.0.dev0).**
> Only the shared core (milestones M0/M1) exists. The PET, SPECT and CT models
> are **not implemented yet**. Nothing in this repository has been validated
> against the legacy GATE model or against measured Inveon data: legacy
> equivalence and experimental equivalence are **not assessed** (no legacy
> outputs or measurements are available, see `project/VALIDATION_PLAN.md`).
> Do not use results from this code for scientific conclusions.

> **No licence.** The legacy archive carries no licence and the
> redistribution rights of the original model are unresolved (decision D-010,
> open question Q-LIC). This repository therefore contains **no LICENSE
> file**, and no permission to use, copy or redistribute it is granted until
> the rights holders decide. The legacy archive itself is not included.

## What is here

| Path | Content |
|---|---|
| `project/` | Phase-1 analysis: scientific specification (binding), decision log, validation plan and results, migration matrix, task list |
| `src/inveon/core/` | Shared core: units, legacy placement/repeater maths, materials, physics, configuration, geometry helpers, simulation base class, run manifest |
| `src/inveon/phantoms/` | GATE ASCII voxel image reader and MetaImage writer |
| `src/inveon/{pet,spect,ct,analysis}/` | Placeholders for the modality models (empty) |
| `src/inveon/data/materials/InveonMaterials.db` | Materials of the model, transcribed from the legacy `GateMaterials.db` |
| `configs/` | One YAML per legacy protocol (to be added with the modality models) |
| `tests/` | pytest suite (`unit`, `geometry`, `physics`, `integration`, `regression`) |
| `tools/fetch_legacy.py` | Verifies and extracts *your own copy* of the legacy archive into `legacy/` |
| `docs/` | Installation, architecture, user guide, methodology, migration notes, validation |

## Install

Linux x86-64, Python ≥ 3.10.

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"          # installs opengate==10.1.2 and its Geant4 libraries
inveon info                      # versions and data paths
```

OpenGATE downloads the Geant4 data files (several GB) the first time a
simulation is initialised; see [docs/installation.md](docs/installation.md).

## Quick start

```bash
inveon --help
inveon validate-config my_config.yaml            # schema check (+ provenance with INVEON_LEGACY_DIR)
inveon convert voxel phantom.raw.gate phantom.mhd   # GATE ASCII image -> MetaImage, centred at 0
inveon simulate pet --config my_config.yaml      # exits with "not implemented yet" (status 3) for now
```

Python:

```python
from inveon.core.transforms import ring_transforms, cubic_array_positions

heads = ring_transforms(16, (85.5, 0.0, 0.0))  # PET rsector ring (SH-3)
crystals = cubic_array_positions((1, 20, 20), (0, 1.6, 1.6))  # legacy copy order
```

## Tests

```bash
pytest -m "not geant4 and not legacy and not slow"   # fast, no Geant4 run
pytest -m "geant4 and not slow"                      # small real opengate runs
INVEON_LEGACY_DIR=/path/to/legacy/inveon pytest -m legacy   # compare with the legacy files
```

To obtain `INVEON_LEGACY_DIR`, run
`python -I tools/fetch_legacy.py /path/to/siemens_inveon_gate_model_v1.1.zip`
(checksum-verified, extracts into the git-ignored `legacy/`; no download).

## Documentation

* [docs/installation.md](docs/installation.md)
* [docs/architecture.md](docs/architecture.md) — package layout and the core API
* [docs/user_guide.md](docs/user_guide.md), [docs/scientific_methodology.md](docs/scientific_methodology.md),
  [docs/migration_notes.md](docs/migration_notes.md), [docs/validation.md](docs/validation.md)
* [project/SCIENTIFIC_SPECIFICATION.md](project/SCIENTIFIC_SPECIFICATION.md) — the binding contract
* [project/DECISION_LOG.md](project/DECISION_LOG.md), [project/KNOWN_LIMITATIONS.md](project/KNOWN_LIMITATIONS.md)

## Citation

See `CITATION.cff`. If you use the underlying model, also cite the original
work requested by its authors (listed in `project/INVENTORY.md` §1).
