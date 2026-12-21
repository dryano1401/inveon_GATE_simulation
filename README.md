# inveon-opengate

A Python port of the **Siemens Inveon PET/SPECT/CT GATE v6 macro model**
(`siemens_inveon_gate_model_v1.1`, University of Tennessee, 2013; published
in Lee, Gregor, Osborne, *Mol Imaging* 2013;12(7):434-445) to **OpenGATE 10**
(tested with opengate 10.1.2 / Geant4 11.4.3 and opengate 10.0.3 / Geant4
11.3.2).

> **Status: development version 0.1.0.dev0 — not validated.**
> All three modalities run end-to-end and pass their own unit, Geant4 and
> small-statistics checks (see [project/VALIDATION_RESULTS.md](project/VALIDATION_RESULTS.md)).
> **Legacy equivalence: not assessed. Experimental equivalence: not assessed.**
> Summary counts from the original GATE 6.1 development runs have been compared
> for SPECT sensitivity only: the port is 3-5 % above them
> ([project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md](project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md)).
> The port's **PET absolute sensitivity differs from the published GATE 6.1
> value** and the cause is not established: with the paper-reconstructed
> source in an acrylic cube the port is above it (10.6 % vs 9.1 % at
> 250-750 keV; 8.9 % vs 6.6 % at 350-650 keV); reproducing the archived
> 2012 Na-22 sensitivity macro (early geometry, bare Na-22 in air) the port
> is below it (4.6 % vs 6.6 % at 350-650 keV;
> [validation/reports/B5_pet_archived_na22_sensitivity.md](validation/reports/B5_pet_archived_na22_sensitivity.md)). Do not use results from this code for scientific conclusions.

> **Licence: BSD 3-Clause** ([`LICENSE`](LICENSE)) with a citation request:
> "free for use but must cite" (model owner, decision D-019) — see
> [Terms of use](#terms-of-use). The original legacy archive is included,
> unchanged, in [`legacy/`](legacy/README.md).

## Status per modality

| Modality | Implemented | Executed checks (local, one thread) | Main limitations |
|---|---|---|---|
| PET (M2-M3) | geometry, legacy IDs, sources (incl. voxel, IQ `Forbid`), offline singles chain and coincidence sorter, all legacy protocols as configs | smoke, V-PET-EN, V-PET-SENS, V-PET-DECAY, T-SRC-FORBID, T-IDS, T-OVERLAP pass; V-PET-GEOM **not met as written** (81.1 % of same-event coincidences; 95.5 % without inter-crystal scatter, at the 95 % threshold: fails on opengate 10.0.3 and at 10× statistics on both releases); V-PET-DT offline model check passes | no scatter flags; sensitivity differs from the published value (above with the cube source, B1; below for the reproduced archived run, B5) |
| SPECT (M4-M5) | macro interpreter over transcribed macros, five collimators, digitizers, ID-binned and Interfile projections, orbits, paper configs | smoke, V-SPECT-PIN, V-SPECT-EN, T-PROJ, T-MOTION, T-OVERLAP pass; V-SPECT-SENS not evaluated | sensitivity below the published value (B2); protocols needing missing legacy macros cannot run; no scatter flags |
| CT (M6-M7) | geometry, 80 kVp spectrum, cone source (default 11.0123°, D-017), position-binned detector (default fully sensitive, D-007), offline digitizer, counts/energy images, `toRaw` adapter | T-SRC-SPEC/DIR, V-CT-FLAT, V-CT-ATT, V-CT-MAG, V-SMOKE-CT, T-OVERLAP pass (V-CT-FLAT default cone fails on opengate 10.0.3: under-powered per-bin test) | single static projection; dosimetry not ported (optional actor not validated) |
| Multimodality (M8) | native frames, CT object-to-world transform | V-MM (CT side) passes | PET/SPECT sides of V-MM not done |

## Install

Linux x86-64, Python ≥ 3.10 (Windows: test suite and smoke simulations pass
in CI on GitHub's Windows runners, nothing else executed on Windows; see
[docs/installation.md](docs/installation.md#windows)).

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"     # installs opengate (10.1.2 or 10.0.3) and its Geant4 libraries
inveon info                 # versions and data paths
```

In an existing environment that already has opengate 10.0.3 or 10.1.2 and
the other dependencies (e.g. a conda "GATE" environment), install without
touching it: `pip install -e . --no-deps` (see
[docs/installation.md](docs/installation.md#use-an-existing-conda-environment)),
or run `python run_gui.py` without installing.

The first `import opengate` downloads the Geant4 data files (≈ 1.9 GB); see
[docs/installation.md](docs/installation.md).

**Configurations are not part of the wheel.** They live in `configs/` (in the
repository and in the source distribution). After a plain
`pip install inveon-opengate` you still need a checkout or an unpacked sdist
for the YAML files; the wheel contains the package and its data (materials
database, CT spectrum table).

## The legacy archive

The original model archive `siemens_inveon_gate_model_v1.1.zip` is committed
unchanged in [`legacy/`](legacy/README.md) (SHA-256 `51ccae99…685dfa`).
Some protocols (voxel phantoms and emission images), the provenance checks
and the `legacy` tests need it extracted once:

```bash
python -I tools/fetch_legacy.py      # -> legacy/inveon (≈ 600 MB, git-ignored)
```

`legacy/inveon` is then found automatically; `INVEON_LEGACY_DIR` overrides
it.

## Quick start

```bash
inveon --help
inveon validate-config configs/pet/smoke.yaml        # schema (+ provenance with INVEON_LEGACY_DIR)
inveon simulate pet   --config configs/pet/smoke.yaml   --output-dir output/pet_smoke
inveon simulate spect --config configs/spect/smoke.yaml --output-dir output/spect_smoke
inveon simulate ct    --config configs/ct/air_scan.yaml --output-dir output/ct_air
inveon simulate ct    --config configs/ct/smoke.yaml    --output-dir output/ct_smoke   # needs INVEON_LEGACY_DIR
```

Every run writes `run_manifest.json` (versions, seed used, configuration,
input checksums, outputs). Python equivalents: `examples/{pet,spect,ct}/run_smoke.py`.

### Default, as-shipped and paper-variant configurations

The default configurations reproduce the shipped legacy macros **as
written**, including their anomalies (geometry overlaps, the SPECT
translation slip), with **three owner-approved exceptions** (2026-12-20)
where the default is the configuration of the published model:

| Parameter | Default | Shipped macro |
|---|---|---|
| CT detector extent | `full`: whole pixel array sensitive (D-007) | `as_written`: cluster footprint only (mm/cm mismatch) |
| CT cone half-angle | 11.0123° (commented line `source_80v.mac:111`, D-017) | 6.8° (active line `:112`) |
| PET multiples policy | `takeWinnerOfGoods` (D-018) | `keepIfAllAreGoods` (GATE default; the macro sets none) |

The shipped-macro values are kept as explicit, labelled variants:
`configs/ct/as_shipped.yaml` and `configs/pet/as_shipped.yaml`. Protocols
that the paper describes differently are separate, labelled configurations
reconstructed from the paper text — `configs/pet/paper/`,
`configs/spect/paper/` (decision D-015). They are not legacy macros.

## Limitations (read before use)

* No legacy-equivalence or experimental validation (no reference data).
* Physics differs from GATE 6.1 / Geant4 9.4 (reference EM lists, D-003;
  atomic de-excitation off by default, D-004).
* Digitizers and the PET coincidence sorter are offline ports of GATE v7.0
  source (D-002, D-009), not the GATE 6.1 binaries.
* Published-value comparisons (L3p) show unresolved PET and SPECT sensitivity
  differences; see [validation/reports/](validation/reports/).
* No GATE scatter flags: no scatter fractions; V-PET-GEOM criterion not met as
  originally written.
* The defaults deviate from the shipped macros in exactly the three
  owner-decided parameters above (D-007, D-017, D-018).
* Legacy geometry anomalies are reproduced, not fixed; opengate's fatal
  overlap check is disabled for the as-written geometries (overlaps are
  asserted in tests instead).
* Several SPECT protocols need macros that are missing from the archive.
* CI workflows are defined but have **never run** on GitHub.

Full list: [project/KNOWN_LIMITATIONS.md](project/KNOWN_LIMITATIONS.md).

## Tests

```bash
pytest -m "not geant4 and not legacy and not slow"   # fast, no Geant4 run
pytest -m "geant4 and not slow"                      # small real opengate runs
INVEON_LEGACY_DIR=/path/to/legacy/inveon pytest      # everything, incl. legacy comparisons
```

## Documentation

* [docs/user_guide.md](docs/user_guide.md), [docs/installation.md](docs/installation.md)
* [docs/geometry_gallery.md](docs/geometry_gallery.md) — renders of the scanner geometries as built in Geant4 (`tools/render_geometry.py`)
* [docs/gui.md](docs/gui.md) — local web GUI (`inveon gui` or `python run_gui.py`), laid out as an acquisition console: study registration, protocol, prescan check, simulated acquisition and data review
* Modalities: [docs/pet.md](docs/pet.md), [docs/spect.md](docs/spect.md),
  [docs/ct.md](docs/ct.md), [docs/multimodality.md](docs/multimodality.md)
* [docs/scientific_methodology.md](docs/scientific_methodology.md),
  [docs/migration_notes.md](docs/migration_notes.md) (incl. opengate 10.1.2 issues and 10.0.3 differences),
  [docs/validation.md](docs/validation.md), [docs/architecture.md](docs/architecture.md)
* [project/SCIENTIFIC_SPECIFICATION.md](project/SCIENTIFIC_SPECIFICATION.md) — the binding contract
* [project/DECISION_LOG.md](project/DECISION_LOG.md), [project/VALIDATION_RESULTS.md](project/VALIDATION_RESULTS.md),
  [project/PAPER_CROSSCHECK.md](project/PAPER_CROSSCHECK.md)

## Terms of use

Licence: **BSD 3-Clause** ([`LICENSE`](LICENSE)), copyright (c) 2013-2026
Sanghyeb Lee, Jens Gregor, Dustin Osborne and contributors (owner decision
D-019). The model owner's terms of use are:

> **"free for use but must cite"**

i.e. use is free, and any use (of the model, the port or results obtained
with them) is asked to cite the paper below; citation metadata are in
[`CITATION.cff`](CITATION.cff). The citation request is a request by the
authors, made in addition to the BSD 3-Clause terms. The original legacy
archive in `legacy/` is covered by the same terms (owner approval, D-019).

## Citation

See `CITATION.cff`. Please also cite the original model paper:
Lee S, Gregor J, Osborne D. Development and Validation of a Complete GATE
Model of the Siemens Inveon Trimodal Imaging Platform. *Molecular Imaging*
2013;12(7):434-445. doi:10.2310/7290.2013.00058.
