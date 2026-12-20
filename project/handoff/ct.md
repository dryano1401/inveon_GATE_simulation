# Hand-off: CT model (M6–M7, I-30/I-31) and multimodality frames (M8, I-40)

Date: 2026-12-20. Worktree branch `worktree-agent-a453c4cd775472590`, based on
`2df85d9`. Nothing pushed, no tags, no PRs.

> **Later change (historical record below left as written).** By owner
> decisions D-007 and D-017 (2026-12-20) the CT defaults became `extent: full`
> and the 11.0123° cone, i.e. what this hand-off calls the `paper.yaml`
> variant; `configs/ct/paper.yaml` was removed and the shipped-macro values
> moved to `configs/ct/as_shipped.yaml`. See `docs/ct.md` and
> `project/VALIDATION_RESULTS.md`.

## Commits

| Commit | Subject |
|---|---|
| `b72756c` | feat(ct): packaged 80 kVp spectrum with exact GPS Arb/Lin model |
| `27d79d5` | feat(ct): CT simulation (geometry, source, digitizer, projections) |
| `981b6c9` | feat(ct): configurations with legacy file:line provenance |
| `9c1d005` | feat(analysis): CT validation checks and analytic expectations |
| `13cf46b` | feat(multimodality): native frames and CT object-to-world transform |
| `cbcffbe` | test(ct): unit, legacy, overlap and Monte-Carlo validation tests |
| `1287498` | feat(ct): example script and validation runner |
| (this commit) | docs(ct): CT and multimodality documentation, hand-off |

Files are limited to the owned paths. No core, CLI, README, pyproject or
other `project/*` file was changed. No legacy file, converted image, output
or binary is committed. The only data file is the 84-row spectrum table
(`src/inveon/data/spectra/inveon_ct_80kVp.csv`), transcribed from
`source_80v.mac:13-96` and tagged with its source line on every row (D-010).

## Public API

* `inveon.ct`: `SIMULATION_CLASS`, `CTSimulation`, `PixelGrid`,
  `pixel_grid_from_config`, `digitize`. Importing it registers the `ct`
  schema and does not import Geant4.
* `inveon.ct.config`: `validate_ct_section`, `CTConfig` and its section
  dataclasses (`DetectorConfig`, `SourceConfig`, `PhantomConfig`,
  `TestObjectConfig`, `DigitizerConfig`, `OutputConfig`, `ToRawConfig`,
  `DoseConfig`).
* `inveon.ct.geometry`: `detector_volume_specs`, `phantom_volume_specs`,
  `sensitive_half_extent_mm`, `build_ct_geometry`, `prepare_voxel_image`,
  `resolve_legacy_path`, `PIXEL_VOLUME`.
* `inveon.ct.spectrum`: `load_spectrum`, `XRaySpectrum`,
  `sample_gps_arb_lin`, `spectrum_path`, `SPECTRUM_SHA256`.
* `inveon.ct.sources`: `add_xray_source`, `gps_theta_range_deg`,
  `sample_gps_iso_directions`, `XRaySource` (lazy opengate class).
* `inveon.ct.digitizer`: `Pulses`, `adder`, `readout`, `thresholder`,
  `digitize`.
* `inveon.ct.projections`: `counts_image`, `energy_image`, `rebin`,
  `toraw_histogram`, `write_toraw`, `write_position_txt`, `COUNTS_NAME`,
  `ENERGY_NAME`.
* `inveon.ct.acquisition`: `validate_acquisition`, `expected_primaries`.
* `inveon.analysis.ct_attenuation`, `ct_profiles`, `ct_validation`
  (`build_config`, `check_source`, `check_flat_field`,
  `check_attenuation`, `check_magnification`, `check_common_object`,
  `CRITERIA`).
* `inveon.multimodality.frames`: `ct_object_to_ct_world`,
  `ct_world_to_ct_object`, `ct_object_to_pet_world`,
  `ct_world_to_pet_world`, `pet_world_to_ct_world`, `transform_between`,
  `CTProjectionGeometry`, `FRAME_DESCRIPTIONS`.
* CLI: `inveon simulate ct --config configs/ct/smoke.yaml --output-dir <dir>`
  works (seen during this session: CLI smoke test and a manual run).
* Configs: `configs/ct/{default,165mm,air_scan,smoke,paper}.yaml`.
* Scripts: `examples/ct/run_smoke.py`, `validation/ct/run_validation.py`.
* Docs: `docs/ct.md`, `docs/multimodality.md`.

## Tests run

Environment: Python venv with opengate 10.1.2. Every command used
`PYTHONPATH=$PWD/src` and
`INVEON_LEGACY_DIR=<extracted legacy inveon/>`, from the worktree root.

```
ruff check  <all owned .py files>         -> All checks passed!
ruff format --check <all owned .py files> -> 30 files already formatted
python -m pytest -q -rs --durations=25 tests      (all markers)
  -> 243 passed, 2 failed, 0 skipped, 20 warnings in 207.20 s
```

The 2 failures are core tests that assert CT is **not implemented**:

* `tests/unit/test_cli.py::test_simulate_not_implemented[ct]`
* `tests/unit/test_simulation_base.py::test_simulation_class_for_unimplemented_modalities`

Both fail only because CT is now implemented. They are outside my paths,
so I did not edit them (see core change requests). All 92 CT and
multimodality tests pass: 65 deterministic, 16 legacy, 14 geant4, with 3
tests counted under both legacy and geant4. None takes more than 40 s, so
none is marked `slow`. The warnings are opengate's "multi-threaded
process, use of fork()" message, which the core smoke tests also show.

## Monte-Carlo results

Single thread, opengate 10.1.2. Numbers come from
`validation/ct/run_validation.py`, run once in full after the final code.
They match exactly an earlier run with the same seeds. The tests re-ran
each check and passed.

| Check | Config / seed / photons | Result | Criterion | Status |
|---|---|---|---|---|
| T-SRC-SPEC, axis +1 | air_scan, Vacuum world, probe at z = −140, seed 11, 1.1e6 Bq × 1 s (1,098,838 events) | χ² = 80.10 / 68 dof, p = 0.150; mean 42.931 vs 42.911 keV; range 11.7–81.3 keV | p > 0.001 at ≥ 1e6 | pass |
| T-SRC-DIR, axis +1 | same | fraction toward +Z = 1.0; cos θ min 0.99296551180 ≥ cos 6.8° = 0.99296550811; KS cos p = 0.125, φ p = 0.706 | exact θ bound, KS p > 0.001 | pass |
| focal spot, axis +1 | same | max \|x\| 0.0249999949, \|y\| 0.0249999972 mm; KS x p = 0.49, y p = 0.57 | inside ±0.025, uniform | pass |
| T-SRC-SPEC/DIR, axis −1 | probe at z = −160, seed 11, 1.1e6 (1,099,689 events) | χ² p = 0.105; fraction toward −Z = 1.0; KS cos p = 0.254, φ p = 0.121; spot KS p = 0.53 / 0.32 | same | pass |
| F-CT2 evidence | axis +1 vs −1, same runs | detector singles 3,454 vs **0** | — | confirmed |
| V-CT-FLAT 6.8°, full extent | air_scan, Air world, seed 101, 4e6 (4,000,440) | incident unscattered 3,959,471 vs expected 3,959,819 (acceptance 1.0 × T_air 0.98985), rel −8.8e-5; cos³ profile max dev 2.03 %; edge 32.788 vs 32.792 mm | 5 %; edge within 1 binned pixel (0.528 mm) | pass |
| V-CT-FLAT paper variant 11.0123°, full | paper.yaml with phantom none, seed 101, 4e6 (4,000,566) | acceptance 0.737973; incident 2,922,174 vs 2,922,160 (rel 4.8e-6); profile max dev 3.52 %; edge not on detector (R = 53.5 mm > half-sizes) | 5 % | pass |
| V-CT-ATT | Vacuum world, PE box 200×200×20 mm, full, seed 202, 1e6 (999,801) | T = 0.630282 ± 0.000483 vs NIST-XCOM spectrum/cone-weighted 0.632072, rel −0.28 % | 5 % | pass |
| V-CT-MAG | air_scan full, PE cylinder R 10 mm, h 60 mm, axis along Y, seed 303, 4e6 (4,002,785) | edges −18.449 / +18.329 mm vs exact tangent ±18.374 and R·SDD/SOD 18.333; R_fit 10.008 ± 0.042 mm; M 1.8389 vs 1.8333 | 1 binned pixel (0.528 mm), for both expectations | pass |
| V-MM (CT side) | air_scan full, 2 mm Lead cube at ct_object (3, −2, 8) → world (8, −0.232, −3.598), seed 404, 4e6 (4,002,060) | shadow centroid (15.064, −0.454) vs predicted (15.027, −0.436) mm; deviation 0.042 mm | 1 mm | pass |
| V-SMOKE-CT (CLI) | smoke.yaml (as written, voxel phantom), seed 20261220, 1e5 | 100,125 events; hits 331, adder 331, readout 322, singles 278; 29.2 s wall; all outputs written; 581 protruding PE voxels | runs, outputs | pass |
| Air-scan smoke | air_scan full, seed 1, 2e5 | runs without legacy files (test) | — | pass |
| T-OVERLAP | default / paper (resolution 2000) | only (`MOUSE`, `Phantom`, mother), depth 0.616 mm = 768·0.105771/2 − 40; air_scan as_written / full: none | expected list | pass |
| Dose option smoke | PE cylinder r 12.5 h 70, seed 5, 1e5 | writes `dose_dose.mhd`, `dose_edep.mhd`; **not validated** | runs | pass |

Earlier runs during development, not in the test suite:

* Smoke with 2e5 photons took 54.5 s and gave 522 singles, so `smoke.yaml`
  was reduced to 1e5.
* Air scan, `as_written`, 2e5 photons (example script): 593 singles.

## Deviations and approximations (with evidence)

1. **D-007, single sensitive volume.** Pixels are binned from hit
   positions and not placed as volumes. Two deviations follow:
   * The protruding edge pixels of the legacy tree are not reproduced:
     13.2 µm (x) and 19.8 µm (y) for the 125 mm detector, 6.6 µm for the
     165 mm detector (`inveon.ct.geometry` docstring).
   * Hit position is the PostStepPoint, as in `GateCrystalSD`.
2. **CDF energy mode instead of GPS Arb.** opengate has no Arb mode, so
   the exact Lin-interpolated CDF is used at 64 knots/keV. The maximum CDF
   error is 8.4e-8 (`cdf_knots_max_error`). χ² against the GPS density
   passes (table above).
3. **opengate overlap check disabled** in `CTSimulation.build_geometry`.
   F-CT3 makes it fatal (D-005: keep the model as written). The explicit
   `run_overlap_check` asserts the finding instead.
4. **Digitizer offline.** Hits are recorded by opengate. The adder,
   readout and threshold run in numpy and follow GATE v7.0 (D-002).
5. **Images:** `ct_counts` (legacy quantity) and `ct_energy_keV` (new,
   not legacy).
6. **`toRaw` adapter.** Out-of-range positions, which are undefined
   behaviour in `toRaw.cpp`, are dropped and counted. The C++ reads
   uninitialised `new int[]`; the port writes zeros. The legacy
   `AnalyzeCT` is a stub that never writes `position.txt`, so the port
   writes it directly.
7. **`paper.yaml`** deviates from the shipped macro on purpose. It uses
   `full` extent and `maxtheta 11.0123 deg`, taken from the commented-out
   `source_80v.mac:111`. It is labelled as a deviation (D-007, Q-CT1).
8. **Dose actor.** Optional and off by default, with the intended settings
   of `inveonCT.mac:75-85`. That block is malformed in legacy:
   * `addActor DoseActor` has no name, but later lines use `MyActor`.
   * `attachTo phantom` does not match the volume name `Phantom`.

   The port's dose output is not validated.
9. **D-008 default `+1`.** Paper Fig. 5A (Lee et al. 2013, p. 441) draws
   the cone opening from the source toward the 125 mm detector. I checked
   the rendered page. `-1` is kept.

## Specification errors and imprecisions (macro / source wins)

* **CT-5** (`SCIENTIFIC_SPECIFICATION.md:624`, "highest-energy pixel") is
  wrong as stated. GATE v7.0 `GateReadout.cc:56-59` (`source/digits_hits/src`) uses this rule:
  `energySum = stored + in; if (in > stored) *stored = *in; stored.SetEnergy(energySum)`.
  The stored energy is already the running sum, so the winner is
  order-dependent. Example: pulses of 3, 2, 4 keV keep the 3 keV pulse
  with 9 keV; a max rule would keep the 4 keV pulse. Implemented exactly
  and tested. The PET readout row (`SCIENTIFIC_SPECIFICATION.md:211`, "position/IDs
  of the highest-energy pulse") uses the same GATE class. Its owner should
  check it.
* **CT-2** (`SCIENTIFIC_SPECIFICATION.md:581`, "port as
  spectrum_type=interpolated") is not usable. opengate 10.1.2 accepts the
  value in its Python validation but has no C++ implementation for it.
  Its `spectrum_histogram` linear mode also builds a different density:
  * bin-midpoint construction;
  * activity rescaled by the weight sum;
  * out-of-range `weights[i+1]` access.

  I read this in `GateSPSEneDistribution.cpp` / `GateGenericSource.cpp`
  at tag 10.1.2. The CDF mode is used instead.
* **CT-1** (`SCIENTIFIC_SPECIFICATION.md:561`, "≈ 307 × 205 pixels") is
  more precisely as follows for 125 mm:
  * 306 × 204 fully sensitive pixels;
  * a partial ring with 0.6 (x) and 0.4 (y) of the pitch;
  * 307.2 × 204.8 pixel-equivalents in total.

  For 165 mm: 408 × 408 full pixels, edge fraction 0.8, 409.6² in total
  (unit test).
* **CT-3** calls the phantom "MOUSE". That is the GATE volume name
  (`voxelized_NEMA.mac:2`). The image is
  `NEMA-NU-4-8BIT_330_330_768_gate.raw`, uniform polyethylene with labels
  0/1 only: 52,287,005 / 31,348,195 voxels.
* `inveonCT.mac:111` executes `../mac/verbose.mac`, which is not in the
  archive. Verbosity only; not checked further.
* `NEMA_NU_4_MOUSE.mac` (not included by `inveonCT.mac`) has
  `setRmax 5.5 mm` with the comment "25mm/2" and `setHeight 20 mm` with
  the comment "70mm height". The comments disagree with the values. The
  paper's dose phantom is 25 mm Ø × 70 mm.
* Paper vs archive: see `docs/ct.md`. The paper's "3,702 × 2,048" is a
  typo for 3,072 (3072 × 33 µm = 101.376 mm = module size).

## Core change requests

1. Remove `"ct"` from the parametrisations of
   `tests/unit/test_cli.py::test_simulate_not_implemented` and
   `tests/unit/test_simulation_base.py::test_simulation_class_for_unimplemented_modalities`.
   The PET and SPECT worktrees will need the same change for their
   modalities.
2. Optional: `run_overlap_check` could accept a list of expected
   overlaps. Today each modality asserts its own list. Not critical.
3. Note for upstream opengate (no action needed here): the problems in
   `spectrum_histogram` linear interpolation listed above.
4. Optional performance item: Geant4 voxel navigation of the 330×330×768
   phantom costs ≈95 M steps per 2e5 photons (≈3,700 photons/s).
   Whether opengate offers a faster navigation option for image volumes
   was not investigated; it could be evaluated in core.

## Not done / open

* Full-statistics runs (9.25e8 photons) were not run, as instructed.
* Validated dosimetry (CT-7) and tomography/rotation (CT-6) are not
  ported, as specified (D-013).
* There is no comparison with the paper's ≈0.02 mGy/s dose rate or its
  16 s projection: the archive lacks the photon flux and the
  phantom/actor configuration that the paper used.
* V-MM is done for the CT side only. The PET/SPECT sides belong to those
  modules.
* `configs/multimodality/` is empty. The frames need no configuration.
* Q-CT1 / Q-CT2 remain provisional decisions for the project owner. Both
  switches are implemented and documented.
* The `adder` key is (event, pixel) and ignores `run_id`. This is correct
  for the single-run CT acquisition (CT-6). It must be extended if
  multiple runs are ever added.
