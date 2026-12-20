# Handoff: SPECT (M4–M5, I-20, I-21, SPECT IQ phantoms, `Forbid` of I-90)

* Worktree: `.claude/worktrees/agent-ae1a42860aa409613`
* Branch: `worktree-agent-ae1a42860aa409613`, based on `2df85d9`
* No core files were changed.

## Commits
* `bc5600a` feat(spect): interpreter, geometry, digitizer, sources, projections, simulation
* `a4b4cde` feat(spect): protocol, combination and paper-reconstructed configurations
* `8113686` fix(spect): per-copy dynamic placement, overlap check off for runs, empty-section defaults
* `05b44e2` fix(spect): as-written GateLab translation, 5e6 primaries for the paper runs
* `1d3e1ee` test(spect): unit, legacy and Geant4 tests
* `47e9c1c` feat(spect): paper comparison script
* one more commit: docs, example, handoff

## Public API (`inveon.spect`)

**Simulation**
* `SPECTSimulation` and `SIMULATION_CLASS`, both loaded lazily.
* `interpret` and `MacroModel`, from `legacy`.
* Importing `inveon.spect` registers the `spect:` schema.
* `simulation.SPECTSimulation(config, output_dir=, seed=, verbose_level=)`.
  * `.run(start_new_process=, dry_run=)` writes:
    * `hits.root`, `singles.root` (one tree `Singles_<stage>` per stage, plus `Singles`);
    * `projection_run<k>.bin`, `projection_merged.bin` and `.stat`;
    * the Interfile output when the macro or the config asks for it;
    * `stats.txt`, `spect_outputs.json`;
    * `run_manifest.json`, with a `spect` block.
  * Also: `.model`, `.overrides`, `.run_angles`, `.chain`, `.head_transforms(run)`.
* `simulation`: `load_hits`, `postprocess`, `MissingLegacyInputError`.

**Configuration**
* `config.SPECTConfig` with these fields: `macros`, `ror_mm`, `heads`,
  `head_orbit_speed_deg_per_s`, `user_files`, `paper_sources`, `paper_phantoms`,
  `histogram_semantics`, `force_crystal_sd`, `outputs`, `test_source`.

**Geometry, motion and IDs**
* `geometry`: `head_translation_from_ror`, `ror_from_head_translation`,
  `GeometryOverrides`, `placement_of`, `copies_of`, `world_transforms`,
  `build_volumes`.
* `collimators`: `COLLIMATORS`, `apertures`, `project_point`, `Aperture`,
  `Projection`.
* `ids`: `row_col`, `ids_from_row_col`, `flat_index`, `from_flat_index`,
  `copies_from_unique_volume_id`, `pixel_centre_table`.
* `motion`: `orbit_speeds`, `orbit_angles`.

**Digitizer, projections, sources**
* `digitizer`: `adder`, `readout`, `blurring`, `spblurring`, `threshold`,
  `uphold`, `chain_from_spec`, `run_chain`, `energy_resolution`.
* `projections`: `id_projection`, `write_id_projection`/`read_id_projection`,
  `decode_projection_file`, `merge_projections`, `interfile_projection`,
  `write_interfile`.
* `sources`: `add_sources`, `gps_user_histogram_components`,
  `sample_gps_user_histogram`.
* `phantoms.spect_phantoms`: `PAPER_TC99M_SPHERE`, `PAPER_PHANTOMS`, `locate`,
  `forbid_partition`.

**Other**
* `g4checks.spect_state_hook` (Geant4 read-back).
* `inveon simulate spect --config configs/spect/smoke.yaml --output-dir <tmp>`
  works. It was run through `python -m inveon.cli`.

## Tests (all run on this machine; exact counts)
* Full suite, all markers:
  `INVEON_LEGACY_DIR=<archive>/inveon PYTHONPATH=src python -m pytest -q -p no:cacheprovider tests`
  → **504 passed, 2 failed, 0 skipped** (106 s).
* The 2 failures are **core tests that assert SPECT is not implemented**:
  * `tests/unit/test_cli.py::test_simulate_not_implemented[spect]` (exit code 2 instead of 3);
  * `tests/unit/test_simulation_base.py::test_simulation_class_for_unimplemented_modalities`
    (`simulation_class_for("spect")` no longer raises).

  These tests are not mine to edit. See the core change requests below.
* SPECT tests only: 353 collected. Of the whole suite, 34 tests are `geant4`,
  134 `legacy` and 10 `slow`.
  * Without `INVEON_LEGACY_DIR`, `-m "not geant4"` on `tests/unit/test_spect_*.py`
    gives 192 passed, 130 skipped.
* `ruff check` and `ruff format --check` pass on every SPECT file (`src`, tests,
  `validation/spect`, `examples/spect`).

## Measured Monte Carlo numbers (single thread)

**Smoke** (`configs/spect/smoke.yaml`)
* Seed 12345; 0.2 s × 740 kBq; 147 962 events.
* 35 hits → 31 after the adder → 21 after the thresholder → 19 Singles.

**V-SPECT-PIN** (122 keV test point source, 4π, ROR 30)
* Window centroid vs central-ray prediction, in pixels (row, col). Every case is
  within 1 pixel; the largest deviation is 0.7 px (5MWB10 hole 4, row).
  * 1MGP10, isocentre, 1e6 primaries, seed 1000: head 0 (36.14, 35.89),
    predicted (36, 36), N = 56.
  * 1MGP10, off-centre (0, 4, 6), seed 1001: (27.96, 30.75), predicted
    (27.82, 30.55). Measured magnification ≈ 2.95; predicted 3.0.
  * 1MHR05: 3e6 primaries, N = 39–70.
  * 1MME30: M = 2.286 (80/35; see the findings).
  * 5MWB10: 2e6 primaries. The five spots per head are at the predicted
    positions within 0.71 px.
* The test `tests/integration/test_spect_geant4.py::test_pinhole_projection_positions`
  uses the same seeds and primaries.

**V-SPECT-EN** (1MGP10; 2e5 photons from a test point in HousingInterior;
pre-window `Singles_blurring`; seeds 2000 + E)

| digitizer | peak (keV) | FWHM/peak (%) | R0 (%) |
|---|---|---|---|
| I125 | 26.97 | 43.86 ± 0.32 | 44 |
| COBALT57 | 121.81 | 14.07 ± 0.14 | 14 |
| COBALT57_15 | 121.71 | 15.14 ± 0.13 | 15 |
| COBALT57_16 | 121.73 | 16.14 ± 0.13 | 16 |
| T99M_sp20 | 139.70 | 14.32 ± 0.14 | 14 |
| I123_HI | 158.87 | 8.09 ± 0.05 | 7.9 |
| I123_LO | 158.65 | 14.38 ± 0.12 | 14 |

**Paper comparison** (`validation/spect/paper_comparison.py`)
* Setup: tc99m_sphere, 7.4 MBq × 0.675 s = 4.995e6 expected primaries, seed
  20131031, full isotropic emission, no biasing, window 126–154 keV.

| collimator, ROR 30 | events | head 0 (cps/MBq) | head 1 (cps/MBq) | both heads (cps/MBq) |
|---|---|---|---|---|
| 1MGP10 | 4 998 373 | 56.5 ± 3.4 (282 counts) | 50.7 ± 3.2 (253 counts) | 107.1 ± 4.6 |
| 5MWB10 | 4 997 735 | 191.0 ± 6.2 | 195.4 ± 6.3 | 386.4 ± 8.8 |

* **1MGP10** published: 214 cps/MBq simulated, 219 measured.
  * The port gives about half, even if "single pinhole" means both heads summed.
  * For orientation, the geometric d²/16h² with no penetration and no efficiency
    is 69 cps/MBq per head (138.9 for both).
  * FWHM 14.39 ± 0.78 % (published 14.53 %).
* **5MWB10** published, from Fig. 8: about 540.
  * The port gives 386 ± 9 for both heads (geometric 580.8).
  * FWHM 14.61 ± 0.55 % (published 14.44 %).
* Nothing was tuned. Possible causes, none of them established:
  * the paper's ROR or source definition differs;
  * the paper counted another collection or window;
  * the paper's Fig. 8 values are read off a plot.

  V-SPECT-SENS (factor 1.5 against an analytic formula *with penetration*) was
  **not** evaluated, because computing the penetration term needs a tungsten μ
  that I did not take from a cited source.

## Deviations, specification errors and findings (evidence)
1. **SP-1 table, ROR 25 → 123.5 is inconsistent with the rule.**
   * `T = ROR − 2.5 + 100` gives 122.5.
   * The legacy comment makes an arithmetic slip, "ROR(25mm) - d(2.5mm) = 23.5mm"
     (`gatelab_run_COBALT57_1MGP10_25.mac:50`, `template_1MGP10.mac:50`).
   * The as-written GateLab pinhole is at 26 mm. The GateLab config uses
     `ror_mm: null` to keep 123.5.
   * The paper ROR-25 config uses the rule value, 122.5.
   * The fixture test asserts the +1 mm offset.
2. **1MME30.**
   * The keel is at local z 0, which is head x −92.5 (`1MME30.mac` keel
     placement, SP-3 table), so the pinhole is at 35 mm for T = 127.5.
   * The crystal is FL 90 at x −12.5, which gives an effective focal length of
     80 mm and M = 2.286.
   * The header says FL 30 (`1MME30.mac:14`) and lines 23-24 say "95 FL".
3. **opengate 10.1.2 bug** (worked around in `spect/geometry.py`). For a
   joint translation + rotation dynamic parametrisation with
   `repetition_index = i`, the rotation changer is applied to copy 0, because
   `create_changers` pops `repetition_index` in the translation branch
   (`opengate/geometry/volumes.py:498-514`). Before the workaround, the orbiting
   heads were built wrong; the Geant4 T-MOTION test found it.
   **Report this upstream.**
4. **opengate's init-time overlap check is fatal** for the as-written 5MWB10.
   SPECT runs set `sim.check_volumes_overlap = False` (SH-7). The overlaps are
   asserted by T-OVERLAP with resolution 10000 and max_errors 50: exactly 22
   pairs. Beyond F-SP1/2, it finds:
   * the inner tungsten boxes protruding from their tilted carriers;
   * hole 0 overlapping carriers 1 and 3.

   With max_errors = 1, fewer pairs are reported.
5. **5MWB10 axes** pass the z axis at z ≈ ±3.4 and ±6.1 mm, not at a common
   focus (`test_5mwb10_pinhole_centres_and_axes`).
6. **SP-7b.** Legacy GATE bins `GetLocalPos()` (pixel frame,
   `GateToProjectionSet.cc:349-356`), which gives a degenerate image. The default
   port bins the head frame; `frame: pixel_local` gives the legacy behaviour.
7. **SPECTIQ.** 51.7 % of the main-cylinder activity is emitted in the world,
   outside the phantom, as written. NEMA IQ has 0 %.
8. **F-SP7.** In Geant4 9.4 order, the `I123_hist.mac:63-64` pair smears
   30.995 keV over [30.944, 30.995]. The default is discrete lines, with a
   `geant4_9.4` option.
9. **F-SP10.** I123_sphere emits 8 × 30 µCi; `setIntensity` is ignored and the
   yield-weighted variant is not implemented.
10. **Primaries.** `setTotalNumberOfPrimaries` (GateLab, line 228) is replaced by
    activity × time with Poisson statistics; the two give the same mean.
11. **Transcription rules.** `/gate/physics/` lines other than `SetCutInRegion`
    are not transcribed (physics comes from the config, SH-5). `setFileName`
    lines are excluded (personal paths).
12. **`inveonSPECT.mac`** has two active translations (lines 54 and 57); 457.5
    wins. It has no crystal SD (line 155 is commented out), so it produces no
    output as written.
13. **`%1.projection`** decodes as big-endian u4 (INVENTORY §7). The numbers are
    reproduced exactly (9019 / 9858 counts, maxima 103 / 143, centroids
    (41.9, 44.6) and (39.2, 27.5)).
14. **Paper notes.**
    * Detectors are at 90/270° in the paper and 0/180° in the macros; the
      as-written default is kept.
    * 5MBR05 vs 5MWB10: the archive is authoritative.
    * "~2 cm water sphere" is read as a 20 mm diameter (assumption, labelled).

## Core change requests
* **Required.** Update the two core tests listed above: SPECT is now
  implemented.
  * `test_cli.py::test_simulate_not_implemented` should drop `spect`.
  * `test_simulation_base.py::test_simulation_class_for_unimplemented_modalities`
    should drop `spect`.
* **Suggested.** `BaseSimulation` could expose a hook to disable opengate's
  fatal overlap check for legacy geometries (SH-7). SPECT sets it locally for now.
* **Suggested.** Add a note in `core/g4inspect` or the architecture document
  about the opengate dynamic-parametrisation `repetition_index` bug (item 3),
  since PET and CT orbits could hit it too.

## Not done
* GATE Compton flags and phantom-SD bookkeeping, so the scatter fraction cannot
  be computed. The paper scatter-fraction and flood-uniformity configs exist and
  load, but were not run.
* `/gate/source/voxel` commands (needed by a calibration phantom replacement).
* `analysis/spect_*.py`: no root2ascii/thresholder/.hist adapters. The projections
  are built from the singles IDs directly.
* A Geant4-level `Forbid` test (the Forbid test uses the navigator emulation plus
  the sub-source activities).
* V-SPECT-SENS with a penetration term.
