# PET handoff (milestones M2-M3: I-10, I-11, I-90)

Worktree `.claude/worktrees/agent-a128a22d080695390`, branch
`worktree-agent-a128a22d080695390`, based on `2df85d9`. Commits are listed
by `git log 2df85d9..HEAD` (feat/test/docs(pet)). Nothing is pushed.

## Public API

* `inveon.pet.PETSimulation` (lazy import) = `inveon.pet.simulation.SIMULATION_CLASS`;
  `PETSimulation(config, *, output_dir=None, seed=None, verbose_level="INFO",
  particle_override=None).run(start_new_process=False, dry_run=False)`;
  `postprocess()`; `read_stats_events(path)`. Output `pet.root`
  (`Singles`, `Coincidences`, `delay`, optional `finalCoinc`), `hits.root`,
  `stats*.txt`, manifest `pet` block.
* `inveon.pet.config`: `validate_pet_section` (registered for `pet`),
  `PETConfig`, `PhantomConfig`, `SourceConfig`, `DigitizerConfig`
  (`energy_window_keV`, blur, dead time), `CoincidenceConfig`
  (`multiples_policy: keepIfAllAreGoods | takeWinnerOfGoods`, windows,
  offset, `min_sector_difference`, `write_final_coinc`), `OutputConfig`.
* `inveon.pet.constants`: every legacy number + `CITATIONS` (`Cited`).
* `inveon.pet.geometry`: `build_pet_detector`, `build_bed`,
  `head_transforms`, `block_transforms`, `crystal_transforms`, `DETECTOR_TREE`.
* `inveon.pet.ids`: `legacy_ids`, `legacy_ids_inverse`, `flat_index`,
  `flat_index_inverse`, `parse_unique_volume_ids`, `crystal_centres`.
* `inveon.pet.digitizer`: `adder`, `readout`, `blurring`, `energy_window`,
  `DeadTime`, `SinglesChain`, `hits_from_opengate`.
* `inveon.pet.coincidence`: `CoincidenceSorter`, `sort_coincidences`,
  `digimaker`, `chain_merge`, `coincidence_table`, `sector_difference`.
* `inveon.pet.sources`: `plan_sources`, `build_sources`,
  `expected_primaries_per_run`, `fluor18_pdf`, `sample_fluor18_kinetic`,
  `forbidden_solids`, `inside_tubes`, `sample_cylinder_minus`,
  `write_forbid_phase_space`.
* `inveon.pet.processing`: `Pipeline`, `iterate_hits`, `process_hits_file`,
  `write_pet_root`.
* `inveon.phantoms.pet_phantoms`: `build_pet_phantom`, `PHANTOM_VOLUMES`,
  `convert_cached`.
* Configs `configs/pet/{default,nema_mouse_line,nema_rat_line,voxel_nema_emission,nemaiq,smoke}.yaml`,
  `configs/pet/paper/{sensitivity_250_750,sensitivity_350_650,nema_mouse_scatter}.yaml`;
  `examples/pet/run_smoke.py`; `validation/pet/paper_sensitivity.py`; `docs/pet.md`.

## Tests run (executed, results as seen)

Environment: opengate 10.1.2, Geant4 11.4.3, 1 thread.
Command (repository root):

```
INVEON_LEGACY_DIR=<extracted inveon/> PYTHONPATH=src python -m pytest -q
```

* Full suite, all markers: **418 collected, 414 passed, 4 failed, 0 skipped**
  (45 s). The 4 failures are core tests that assert that PET is *not*
  implemented (see core change request CR-1); they passed on the base commit
  (153 passed there).
* PET tests only (`tests/unit/test_pet_*.py tests/geometry/test_pet_*.py
  tests/integration/test_pet_*.py tests/regression/pet`): **265 passed**
  (11 `geant4`, 196 `legacy`, no `slow`: every Geant4 test takes < 10 s).
* `ruff check` and `ruff format --check` on all PET files: clean.

## Measured numbers (small statistics)

| Check | Set-up | Result | Criterion |
|---|---|---|---|
| V-SMOKE-PET | `inveon simulate pet --config configs/pet/smoke.yaml`, seed 12345, 2 runs × 1000 expected | 2025 events, 2075 hits, 1009 singles, 230 prompts, 0 delayed; identical counts from the CLI and `examples/pet/run_smoke.py` | completes, non-empty: **pass** |
| V-PET-GEOM | point source, no phantom, seed 4242, 2e4 expected decays | 2072 prompts, all same-event; single-crystal trues (`nCrystals==1` both) 739: **95.53 %** within 2 mm; all same-event coincidences: 81.13 %; sector difference 8 ± 1: 99.32 %, mode 8 | ≥ 95 %: **pass (marginal, ~0.7 σ), with the trues definition below** |
| V-PET-EN | same run | photopeak 510.65 keV, FWHM 14.83 % (7754 singles in the ±1.5σ fit) | 511 ± 1 %, 14.6 ± 1 %: **pass** |
| V-PET-SENS | seeds 101 / 202, 1e4 expected each | singles/prompts/events (5120, 1094, 10058) vs (5053, 1098, 10134) | 4σ: **pass** |
| V-PET-DECAY | geantino, A0 1e5 Bq, runs [0,0.05], [6586,6586.05], [13172,13172.05] s, seed 77 | 4907 / 2551 / 1208 events vs 5000 / 2500 / 1250 expected | 4σ: **pass** |
| T-SRC-FORBID | NEMA IQ main cylinder only, geantino, 0.02 s, seed 3 | 9507 events (9308.0 expected, +2.1σ), 0 inside the forbidden solids, vertex volumes {BED, upper, upper_top}, middle-slab fraction 0.4227 vs 0.4288 analytic | exact zero / 4σ: **pass** |
| T-IDS | Geant4 placements vs analytic centres | 25 600 centres equal within 1e-6 mm | **pass** |
| T-OVERLAP | Geant4 `CheckOverlaps` (resolution 1000) for smoke, nemaiq, mouse, rat | equals the expected sets (docs/pet.md) | **pass** |
| default protocol, short | `default.yaml` with one 0.5 ms run, seed 2024 (not a test) | 3754 events (3700 expected), 1278 singles (35 % dead-time loss between window and dead time, as written at 7.4 MBq), 165 prompts, 53 delayed; max RSS 3.7 GB; 10 s | end-to-end works |

V-PET-GEOM "trues": the port writes no GATE scatter flags. With all
same-event coincidences the criterion is **not** met (81.1 %): the readout
winner of a head with inter-crystal scatter is not on the LOR. The test uses
same-event coincidences without inter-crystal scatter (new diagnostic column
`nCrystals`, number of crystal pulses merged by the readout). The
specification should define "trues" (e.g. via `comptonCrystal`/`comptonPhantom`
flags, not yet implemented).

### Paper sensitivity comparison (reported, not pass/fail, nothing tuned)

`validation/pet/paper_sensitivity.py` with `configs/pet/paper/sensitivity_250_750.yaml`:
back-to-back 511 keV point source at the centre of a 10 mm `Plastic` cube,
2e4 Bq × 10 s, one Geant4 run, then each window/policy offline on the same hits.

| Window | Policy | seed 20130701 (199 994 decays) | seed 7 (199 750 decays) | Paper simulated | Paper measured |
|---|---|---|---|---|---|
| 250-750 | keepIfAllAreGoods | 10.493 ± 0.069 % | 10.570 ± 0.069 % | 9.1 ± 0.2 % | 9.32 % |
| 250-750 | takeWinnerOfGoods | 10.563 ± 0.069 % | 10.633 ± 0.069 % | | |
| 350-650 | keepIfAllAreGoods | 8.842 ± 0.063 % | 8.935 ± 0.064 % | 6.6 ± 0.3 % | 6.72 % |
| 350-650 | takeWinnerOfGoods | 8.843 ± 0.063 % | 8.935 ± 0.064 % | | |

Delayed counts 13-21 per configuration (randoms negligible). The port is
1.4 % (abs.) above the paper at 250-750 keV and 2.2-2.3 % above at
350-650 keV. Not investigated or corrected. Known differences: no 22Na
(sensitivity here is per back-to-back pair, not per 22Na decay; the paper's
normalisation is not stated in what I was given), no 1275 keV gamma, no
positron range, physics list D-003, paper used GATE 6.1, and the narrow
window depends on the energy-resolution model.

## Deviations, spec errors and findings (with evidence)

1. **Readout winner rule (spec PET-3 says "highest-energy pulse").** GATE
   v7.0 `digits_hits/src/GateReadout.cc:39-59` compares a new pulse with the
   *running sum* (`if new.E > current.E` after `current.E = energySum`), so
   for ≥ 3 pulses in a head the winner is not the largest pulse. Ported as
   written (test `test_readout_running_sum_winner_rule`). The spec text
   should be corrected or a decision recorded.
2. **Forbid (I-90).** Legacy `GateSPSPosDistribution.cc:257` uses
   `LocateGlobalPointAndSetup(p, 0, true)` (relative search on the tracking
   navigator), so with the overlapping IQ siblings the legacy Forbid is
   itself history dependent. Geant4 `G4SPSPosDistribution::IsSourceConfined`
   (opengate's `confine`) uses the same call with a single name. A
   confine-based exact partition (sub-sources confined to `upper` and `BED`)
   was implemented first and **measured**: 33 of 9 495 decays inside the
   forbidden solids plus `G4GPS001 LoopCount = 100000` warnings (the `BED`
   sub-source cannot leave a navigator state in `upper`). Replaced by
   pre-sampled positions (uniform in cylinder minus forbidden solids, numpy
   seeded with `[seed, 0x46424944]`) and an opengate `PhaseSpaceSource`
   (legacy activity, half-life). This implements the specification's
   solid-based semantics; it does not reproduce the legacy navigator history.
   The spec's suggested boolean-solid confine was not used: it would add a
   volume to the transported geometry, and confine would still use relative
   search.
3. **Overlap parser (core).** `inveon.core.geometry.parse_overlap_message`
   returns `kind="unparsed"` for Geant4's "apparently fully encapsulating
   volume … at the same level" messages (rat `Phantom`/`BED`, IQ
   `upper`/`upper_top`). The PET test parses them itself (CR-2).
4. **New overlap findings (F-PET9 analogues, as written):** `BED` overlaps
   the mouse `Phantom`, lies wholly inside the rat `Phantom`, overlaps IQ
   `Body` and `bottom`. Located volumes therefore depend on insertion order
   (the mouse/rat line configs insert the phantom after `BED`).
5. **Insertion slot of the combined `_F18` macros (open question).** They
   contain phantom and source and are referenced only by the commented
   `inveonPET.mac:244` (source slot, after `BED` and after
   `/gate/run/initialize` at :233). Configs use `insertion: after_bed`.
   Whether GATE 6.1 accepted geometry commands after initialisation is not
   established from the archive.
6. **`voxel_nema_emission.yaml`**: the literal one-line swap at the source
   slot keeps the eppen phantom; nothing in the archive pairs the NEMA
   emission image with a phantom. Activity = 4 Bq × 16 079 478 = 64 317 912 Bq
   (matches the macro header comment); spacing 0.211542 mm from the image
   header (macro comment 0.105771 is stale, as the spec says).
7. **`NEMA_NU_4_RAT_F18_500m.mac:55`** says `0.000500 Ci # ... = 250 micro
   curie`; the value (500 µCi = 1.85e7 Bq) is used.
8. **Default activity**: eppen voxel source total = 7 399 999.93 Bq
   (200 µCi), conversion summary in the manifest.
9. **Paper vs archive** (coordinator request): paper used
   `takeWinnerOfGoods` (archive: v7.0 default `keepIfAllAreGoods`, kept as
   default); paper windows 250-750 and 350-650 keV (configurable); paper Fig.
   1B shows spatial blurring and dead time after Singles — the macro has no
   PET spatial blurring (not added); paper GATE v6.1 (Geant4 printed as
   "4.9.1"); paper NEMA used 11C up to 500 MBq vs archive F18-like 25 µCi.
10. **`FWHM_TO_SIGMA` citation**: `GateBlurring.cc:39` (2.35482).
11. **F-PET6**: the delayed window (37 ns vs 3.432 ns) is reproduced; no
    randoms scaling is applied (documented).
12. **Dead-time element**: after readout the pulse carries the winner's
    `block`, so dead time is charged to the winner's block
    (`GateDeadTime.cc:111-120`).
13. **Diagnostic branches added** (not legacy): `headCopyNo`, `blockCopyNo`,
    `crystalCopyNo`, `nCrystals`.

## Core change requests

* **CR-1 (tests invalidated by PET).** `tests/unit/test_cli.py::test_simulate_not_implemented[pet]`,
  `tests/unit/test_simulation_base.py::test_simulation_class_for_unimplemented_modalities`
  (loops over pet, spect, ct), `tests/unit/test_configuration.py::test_good_config`
  (`d["pet"] is None`) and `::test_unregistered_section_passes_through_with_warning`
  (a `pet: {anything: 1}` section) assume PET has no schema/simulation. They
  should use a modality without an implementation (e.g. a test-registered
  dummy modality) or drop `pet` from the parametrisation. Not edited here
  (core-owned); SPECT/CT will hit the same tests.
* **CR-2.** `parse_overlap_message` should parse the "fully encapsulating"
  form (kind e.g. `encapsulates`).
* **CR-3.** `pyproject.toml` per-file ignores: unit-suffixed and legacy
  branch names (`activity_Bq`, `energy_window_keV`, `rsectorID`) trip N803/N815;
  the PET modules use a file-level `# ruff: noqa: N803, N815` instead.
* **CR-4 (optional).** The manifest of `BaseSimulation.run` is written before
  post-processing; PET rewrites it with a `pet` block (status
  `failed_postprocessing` on error). A post-run hook in the base class would
  avoid writing it twice.

## Not done / open

* GATE scatter flags (`comptonPhantom`, `comptonCrystal`, `Rayleigh*`) and
  `sourceID`/`sourcePos*` branches are not written.
* V-PET-DT (dead-time loss vs activity) not implemented as a test.
* No full-length protocol run (default 10 × 1 s, NEMA, IQ) was executed.
* The NEMA mouse scatter-fraction paper config is not run (config only).
* Clean geometry variants (D-006) not implemented, as required. (Later: an opt-in `geometry.mode: clean` exists for the `v1_1` scanner, D-022, report B6.)
