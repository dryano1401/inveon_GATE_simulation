# User guide

Version 0.1.0.dev0. Nothing here is validated against the legacy GATE model
or measurements; see [validation.md](validation.md) for what has been checked.

## 1. Install

See [installation.md](installation.md). In short (Linux x86-64, Python ≥ 3.10):

```bash
git clone <this repository> && cd inveon_GATE_simulation
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
inveon info          # first import of opengate downloads ~1.9 GB of Geant4 data
```

**Configurations are not in the wheel.** `pip install inveon-opengate`
(from a wheel) installs the package with its data (materials database,
CT spectrum), but the YAML configurations live in `configs/` of the
repository and of the source distribution. Use a checkout (or an unpacked
sdist) and pass `--config configs/...` paths.

## 2. The legacy archive

The original Inveon GATE model (`siemens_inveon_gate_model_v1.1.zip`) is
committed unchanged in `legacy/` (D-019, `legacy/README.md`). Some protocols
need files from it (voxel phantoms and emission images; legacy-provenance
checks; legacy tests). Extract it once:

```bash
python -I tools/fetch_legacy.py          # -> legacy/inveon, found automatically
# another copy elsewhere: export INVEON_LEGACY_DIR=/path/to/inveon
```

`fetch_legacy.py` verifies the archive checksum and extracts it into
`legacy/inveon` (git-ignored); it does not download anything. The directory
used is, in this order: the modality's `legacy_dir` key / `--legacy-dir`,
`INVEON_LEGACY_DIR`, then `legacy/inveon` of the checkout if extracted
(`inveon info` shows which). Configs that need the archive stop with a
message naming `INVEON_LEGACY_DIR` (PET: configuration error; CT: a
`FileNotFoundError` traceback) if none of these is available. Checked
without the archive (dry runs from an unpacked sdist): `configs/pet/smoke.yaml`,
`configs/pet/paper/sensitivity_250_750.yaml`, `configs/spect/smoke.yaml`,
`configs/spect/template_5MWB10.yaml` and `configs/ct/air_scan.yaml` build;
`configs/pet/default.yaml` and `configs/ct/default.yaml` need the archive.
SPECT macros are transcribed in `src/inveon/spect/constants.py`, so SPECT
configs do not read the archive at run time (except user-supplied files).

## 3. Commands

| Command | Purpose |
|---|---|
| `inveon info [--json]` | versions (opengate, Geant4), data paths, `INVEON_LEGACY_DIR` |
| `inveon validate-config CONFIG [--legacy-dir DIR] [--strict]` | schema check; with a legacy directory also checks every `provenance` citation against the cited legacy line |
| `inveon simulate {pet,spect,ct} --config CONFIG [--output-dir DIR] [--seed N\|auto] [--dry-run]` | build and run; `--dry-run` builds and writes the manifest only |
| `inveon convert voxel IMAGE.gate OUT.mhd [--centre X Y Z]` | GATE ASCII voxel image → MetaImage |
| `inveon gui [--host H] [--port P] [--no-browser] [--work-dir D]` | local web GUI to configure and launch simulations; see [gui.md](gui.md) |

Exit codes: 0 ok, 1 error, 2 usage/invalid configuration, 3 modality not
implemented.

## 4. Quick start per modality

```bash
# PET: back-to-back point source, 2 runs (no legacy files needed)
inveon simulate pet --config configs/pet/smoke.yaml --output-dir output/pet_smoke
# SPECT: 1MGP10 pair, ROR 30, 57Co point, 0.2 s
inveon simulate spect --config configs/spect/smoke.yaml --output-dir output/spect_smoke
# CT: air scan, no legacy files needed
inveon simulate ct --config configs/ct/air_scan.yaml --output-dir output/ct_air
# CT: default model with the voxel phantom (needs INVEON_LEGACY_DIR)
inveon simulate ct --config configs/ct/smoke.yaml --output-dir output/ct_smoke
```

Equivalent Python scripts: `examples/{pet,spect,ct}/run_smoke.py`
(see [../examples/README.md](../examples/README.md)).

Outputs (details in the modality documents):

* PET ([pet.md](pet.md)): `pet.root` (`Singles`, `Coincidences`, `delay`,
  optional `finalCoinc`), optional `hits.root`, `stats.txt`.
* SPECT ([spect.md](spect.md)): `singles.root` (`Singles_<stage>` per
  digitizer stage and `Singles`), ID-binned projections
  `projection_run<k>.bin`, `projection_merged.bin`, optional Interfile,
  `spect_outputs.json`.
* CT ([ct.md](ct.md)): `ct_counts.mha`, `ct_energy_keV.mha`,
  `projections.json`, optional `toRaw` output.
* Every run: `run_manifest.json` (versions, seed actually used, configuration,
  SHA-256 of input files, expected primaries, modality block, status).

## 5. Default, as-shipped and paper-variant configurations

Decision D-015: the shipped legacy macros define the **default** model, *as
written* — including their anomalies (overlaps, the SPECT translation slip).
Where the published paper (Lee, Gregor, Osborne, *Mol Imaging*
2013;12(7):434-445) describes different protocols, a separate configuration
reconstructed from the paper text exists under `configs/<modality>/paper/`.
These are labelled "PAPER PROTOCOL / PAPER-RECONSTRUCTED" in their header and
in `provenance` (`kind: specification`), and they are **not** legacy macros.

**Owner-approved exceptions** (2026-12-20). For three parameters the model
owner chose the configuration of the published model as the default; the
default therefore deliberately deviates from the shipped macro there, and the
shipped values are kept in an explicit, labelled `as_shipped.yaml`:

| Parameter | Default (decision) | Shipped macro (`as_shipped.yaml`) |
|---|---|---|
| CT `ct.detector.extent` | `full`: whole pixel array sensitive (D-007) | `as_written`: only the cluster footprint (mm/cm mismatch, F-CT1) |
| CT `ct.source.theta_deg` | `[0, 11.0123]`: commented line `CT/mac/source_80v.mac:111` (D-017) | `[0, 6.8]`: active line `:112` |
| PET `pet.coincidence.multiples_policy` | `takeWinnerOfGoods` (D-018) | `keepIfAllAreGoods` (GATE class default; the macro sets none) |

| Modality | Default | As shipped | Paper variant |
|---|---|---|---|
| PET | `configs/pet/{default,nema_mouse_line,nema_rat_line,nemaiq,voxel_nema_emission,smoke}.yaml` | `configs/pet/as_shipped.yaml` | `configs/pet/paper/{sensitivity_250_750,sensitivity_350_650,nema_mouse_scatter}.yaml` |
| SPECT | `configs/spect/{template_*,gatelab_*,inveonSPECT_ror360,calibration_*,combos/*}.yaml` | (= default) | `configs/spect/paper/paper_*.yaml` |
| CT | `configs/ct/{default,165mm,air_scan,smoke}.yaml` | `configs/ct/as_shipped.yaml` | (= default; the former `configs/ct/paper.yaml` was removed) |

## 6. Configuration file

YAML with the common keys `name`, `modality`, `description`, `seed`
(integer or `auto`; `auto` is drawn before the run and recorded),
`number_of_threads`, `output_dir`, `world`, `physics`
(`atomic_deexcitation: legacy_off|on`, `production_cut_mm`,
`region_cuts_mm`, `physics_list`), `timing` (`intervals_s` or
`start_s/stop_s/slice_s`), `geometry` (`mode: as_written|clean`;
`clean_precedence: effective|intended`, only with `mode: clean`;
`opengate_overlap_check: null|true|false`), `provenance` (citations,
`<legacy file>:<line>` checked by `validate-config`), and one modality
section `pet:`, `spect:` or `ct:` (schemas in
`src/inveon/{pet,spect,ct}/config.py`). Unknown keys are errors.

`geometry.opengate_overlap_check`: opengate's own init-time overlap check is
fatal on any overlap; the as-written geometries overlap, so PET, SPECT and
CT turn it off by default (`null` = modality default) and the overlaps are
asserted in tests with `inveon.core.geometry.run_overlap_check`. Set `true`
only for geometries you know to be overlap-free.

`geometry.mode` (decision D-022, **owner review requested**): `as_written`
(default) builds the legacy geometry exactly as the macros write it,
overlaps included. `clean` is an opt-in overlap-free rebuild: identical
outside the overlap regions, and each overlap region holds exactly one
material chosen by a documented precedence table
(`inveon.pet.clean.PRECEDENCE`, `inveon.spect.clean.PRECEDENCE_5MWB10`;
volumes, masses and the effect on results in
`validation/reports/B6_clean_vs_as_written_geometry.md`). Crystal and
pixel IDs, centres and counts are the same in both modes, and opengate's
overlap check defaults to on (fatal) in `clean` mode. `clean` is
implemented for the PET `v1_1` geometry with phantom `none` or `cube` and
for SPECT with the `1MGP10` and `5MWB10` collimators;
`clean_precedence: intended` replaces the 5MWB10 aperture carriers by the
tungsten plate minus the apertures (1MGP10 has no overlaps; both
precedences build it unchanged). Every other combination (CT,
the IQ/NEMA phantoms, `archive_2012_07`, other collimators, PET `intended`)
raises a `ConfigError`; there is no silent fallback to `as_written`.

```yaml
geometry:
  mode: clean
  clean_precedence: effective   # or intended (SPECT only)
```

## 7. Reproducibility

* One random engine (MersenneTwister) and one integer seed per run, recorded
  in the manifest; the PET/SPECT offline digitizers derive their numpy seeds
  from it (recorded too).
* Use `number_of_threads: 1` for bit-reproducible results; the validation
  numbers in this project were all produced with one thread.
* Geant4 can be initialised once per process; run several simulations from one
  Python process with `run(start_new_process=True)` behind
  `if __name__ == "__main__":`.

## 8. Limitations

Read [../project/KNOWN_LIMITATIONS.md](../project/KNOWN_LIMITATIONS.md) before
using any result. In particular: no legacy-equivalence or experimental
validation; physics differs from GATE 6.1 / Geant4 9.4 (D-003); the PET and
SPECT absolute sensitivities differ from the published values (see
[validation.md](validation.md)); no GATE scatter flags (no scatter fractions).
