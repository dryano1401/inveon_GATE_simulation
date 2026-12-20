# Installation

## Requirements

* Linux x86-64 (the only platform tested; Windows/WSL2 untested, macOS not
  tested). Python ≥ 3.10 (developed with 3.13).
* About 10 GB of disk for opengate, its bundled Geant4 libraries and the
  Geant4 data files.
* Network access to PyPI and, once, to the Geant4 data server.

The dependency on OpenGATE is pinned exactly: `opengate==10.1.2`, which ships
`opengate-core 10.1.2` built against **Geant4 11.4.3** (decision D-001).

## Install

```bash
git clone <this repository> inveon-opengate && cd inveon-opengate
python -m venv .venv && . .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"     # or: pip install -r requirements.txt && pip install -e .
```

Runtime dependencies: opengate, numpy, scipy, pyyaml, itk, uproot.
Development extras (`[dev]`): pytest, ruff, build, twine.

## Geant4 data

opengate needs the Geant4 data sets. They are downloaded automatically the
first time a simulation is initialised, or explicitly with

```bash
opengate_download_data
```

They are stored inside the installed `opengate_core` package
(`inveon info` prints the folder).

## Check the installation

```bash
inveon info
pytest -m "not geant4 and not legacy and not slow"
pytest -m "geant4 and not slow"        # runs small Geant4 simulations
```

## Legacy archive (optional)

Tests marked `legacy` compare against the original macros and data. The
archive is not distributed (no licence, D-010). With your own copy:

```bash
python -I tools/fetch_legacy.py /path/to/siemens_inveon_gate_model_v1.1.zip
export INVEON_LEGACY_DIR=$PWD/legacy/inveon
pytest -m legacy
```

`fetch_legacy.py` verifies the SHA-256 of the outer zip and the nested
`gate.zip`, rejects unsafe paths, makes the files read-only and never
downloads anything. `legacy/` is git-ignored.
