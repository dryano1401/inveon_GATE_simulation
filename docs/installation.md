# Installation

## Requirements

* Python ≥ 3.10. Linux x86-64 is the platform on which everything was
  executed; Windows: see [Windows](#windows) (CI job defined, nothing
  executed by the developers); macOS not tested.
* About 10 GB of disk for opengate, its bundled Geant4 libraries and the
  Geant4 data files.
* Network access to PyPI and, once, to the Geant4 data server.

### Supported opengate releases

| opengate / opengate-core | bundled Geant4 | status |
|---|---|---|
| 10.1.2 | 11.4.3 (`geant4-11-04-patch-03`) | full test suite run (Linux, Python 3.13) |
| 10.0.3 | 11.3.2 (`geant4-11-03-patch-02`) | full test suite run (Linux, Python 3.12) |

The dependency is `opengate>=10.0.3,<=10.1.2,!=10.1.0,!=10.1.1`, i.e.
exactly the two releases above (10.1.0 and 10.1.1 were not tested). The
list is `TESTED_OPENGATE_VERSIONS` in `src/inveon/_versions.py`; any other
release logs a warning, and `inveon info` and every run manifest record the
versions actually used. The differences between the two releases that matter
here are handled in `src/inveon/core/compat.py`; physics results can differ
slightly because the Geant4 versions differ
(`project/VALIDATION_RESULTS.md`, "opengate 10.0.3 vs 10.1.2").

## Install (new environment)

```bash
git clone <this repository> inveon-opengate && cd inveon-opengate
python -m venv .venv && . .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"     # or: pip install -r requirements.txt && pip install -e .
```

Runtime dependencies: opengate, numpy, scipy, pyyaml, itk, uproot.
Development extras (`[dev]`): pytest, ruff, build, twine.

## Use an existing conda environment

If you already have an environment with opengate (e.g. a "GATE" conda
environment) and do not want pip to touch it, install this package without
its dependencies:

```bash
conda activate my_gate_env
cd inveon-opengate
pip install -e . --no-deps
```

`--no-deps` installs only `inveon-opengate` itself (editable: the code is
used from this checkout) and the `inveon` command. Nothing else is installed,
upgraded or downgraded, so these must already be present in the environment:

* `opengate` 10.0.3 or 10.1.2 (with the matching `opengate-core`),
* `numpy` ≥ 1.24, `scipy` ≥ 1.10, `pyyaml` ≥ 6.0, `itk` ≥ 5.3, `uproot` ≥ 5.0,
* for running the tests: `pytest` ≥ 8.

Without installing anything, `python run_gui.py` (see `docs/gui.md`) also
works from the checkout in such an environment.

Check the versions with `importlib.metadata` (opengate has no
`__version__` attribute, so `opengate.__version__` raises
`AttributeError`):

```bash
python -c "from importlib.metadata import version as v; import sys; print('opengate', v('opengate'), '| opengate-core', v('opengate-core'), '| Python', sys.version.split()[0])"
inveon info        # also prints Geant4, the tested releases and the data paths
```

`inveon info` marks an untested opengate release with "(NOT a tested
release)".

## Geant4 data

opengate needs the Geant4 data sets (~1.9 GB, different sets for each
Geant4 version). They are downloaded automatically the first time
`opengate_core` is imported (first `inveon info`, first simulation), into
the installed `opengate_core` package folder (`inveon info` prints it). To
download them explicitly:

```bash
python -c "import opengate_core"   # every release
opengate_download_data             # opengate 10.1.x only (no such command in 10.0.3)
```

In an existing environment the data are usually present already.

## Check the installation

```bash
inveon info
pytest -m "not geant4 and not slow"
pytest -m "geant4 and not slow"        # runs small Geant4 simulations
```

## Legacy archive

The original model archive `siemens_inveon_gate_model_v1.1.zip` is committed
unchanged in `legacy/` (owner approval, D-019; `legacy/README.md`). Extract
it once:

```bash
python -I tools/fetch_legacy.py
pytest -m legacy
```

`fetch_legacy.py` verifies the SHA-256 of the zip and of the nested
`gate.zip`, rejects unsafe paths, skips macOS resource forks, makes the
extracted files read-only and never downloads anything. It writes
`legacy/inveon/` (about 600 MB, git-ignored). The code, the CLI, the GUI and
the tests use `legacy/inveon` automatically; `INVEON_LEGACY_DIR` (or a
configuration's `pet.legacy_dir`, the CLI's `--legacy-dir`) overrides it,
e.g. for a copy elsewhere (`python -I tools/fetch_legacy.py OTHER.zip --dest
DIR`).

## Windows

**What has been executed on Windows: nothing.** All runs reported in this
repository were made on Linux. What has been done for Windows:

* a source audit for POSIX-only assumptions, with fixes (text files read and
  written with an explicit encoding instead of the Windows default cp1252;
  checksum-verified data files protected from Git's CRLF conversion by
  `.gitattributes`; console output that cannot fail on a cp1252 console;
  deletion of intermediate ROOT files that tolerates files still in use;
  archive extraction mapping `/`-separated member names to native paths;
  the GUI's process-group handling already covers Windows);
* a GitHub Actions job (`windows-latest`, Python 3.12, opengate 10.0.3 and
  10.1.2, installation with `pip install -e . --no-deps` after the
  dependencies, as in the conda setup above) that runs the unit tests, the
  GUI launcher with a dry run through its HTTP API, the three CLI smoke
  simulations and the Geant4 tests. Its results are reported in
  `project/VALIDATION_RESULTS.md` once it has run; until then treat Windows
  as untested.

Known Windows constraints (from opengate itself): simulations are
single-threaded (`number_of_threads` must be 1; all shipped configurations
use 1), and scripts that run Geant4 with `start_new_process=True` must guard
their entry point with `if __name__ == "__main__":` (all scripts in
`examples/` and `validation/` do).

Commands differ only in the shell syntax for environment variables, e.g.
`set "INVEON_LEGACY_DIR=D:\data\inveon"` (cmd) or
`$env:INVEON_LEGACY_DIR = "D:\data\inveon"` (PowerShell); with the
in-repository archive no variable is needed.
