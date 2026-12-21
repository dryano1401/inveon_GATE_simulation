# Known limitations

1. **No legacy-equivalence or experimental validation.** The archive contains no
   usable legacy outputs and no measured data; legacy GATE cannot be run here.
2. **Physics is not identical to legacy**: Geant4 11.4 reference EM lists replace
   the per-process Geant4 9.4 model selection (specification SH-5). In
   addition, the shipped low-energy SPECT configurations (every I-125 combo,
   and the I-123 combos with the 25-45 keV window `I123_digitizer_LO.mac`)
   run with atomic de-excitation **on** (owner decision D-020), whereas GATE
   6.1 ran without fluorescence; their results are therefore not legacy
   physics. Set `physics.atomic_deexcitation: legacy_off` to reproduce it.
   All other configurations keep `legacy_off` (D-004).
3. **Legacy geometry anomalies are reproduced, not fixed** (findings F-*): PET
   lead backing outside its mother, light-guide overlaps, SPECT 5MWB10 vacuum
   carriers, overlapping analytic IQ phantoms, CT phantom vacuum boxes. The CT
   detector cluster mm/cm mismatch (F-CT1) is reproduced only in
   `configs/ct/as_shipped.yaml` (`extent: as_written`); the default is the
   fully sensitive detector (owner decision D-007). Results in overlap regions are
   navigator-dependent and may differ between Geant4 versions.
   **Update 2026-12-21 (D-022, owner confirmed 2026-12-21):** an opt-in
   `geometry.mode: clean` builds an overlap-free PET `v1_1` (phantom none or
   cube) and SPECT 1MGP10/5MWB10 geometry, identical outside the overlap
   regions, one material per overlap region by a documented precedence
   table. It is **not** a validated correction: the precedence is a modelling
   choice, the PET lead backing is not built (it is never entered as written
   either), and clean mode changes PET sensitivity by about +3 % (report
   B6). CT, the IQ/NEMA phantoms and the `archive_2012_07` PET variant are
   as-written only; requesting `clean` for them raises `ConfigError`.
4. **CT**: single static projection only; photon-counting silicon detector; no
   filtration, gantry rotation, reconstruction or dosimetry (none exists in the
   legacy model). Cone direction default deviates from the literal macro (D-008).
   **The CT default deliberately deviates from the shipped macro** in the
   detector extent (`full`, D-007) and the cone half-angle (11.0123° from the
   commented line `source_80v.mac:111` instead of the active 6.8°, D-017), by
   owner decision, to match the published configuration; the shipped values
   are `configs/ct/as_shipped.yaml`. With 11.0123° 26.2 % of the cone misses
   the 125 mm detector face (corners).
5. **SPECT**: protocols depending on files missing from the archive
   (`T99M_sphere`, `T99M_digitizer`, `voxelized_calibration*`) cannot run;
   `spblurring` follows GATE v7.0 semantics, not the buggy v6.1 behaviour.
6. **PET**: coincidence sorting is an offline re-implementation from GATE v7.0
   source; the default source has no positron range or acollinearity (as legacy).
7. **Multimodality**: no physical inter-modality registration exists in the
   legacy model; none is introduced.
8. Validated on Linux only. Windows: only the CI job on GitHub's Windows
   runners has executed the code there (tests and smoke simulations pass
   for opengate 10.0.3 and 10.1.2; browser front end, conda route and
   validation runs not exercised; docs/installation.md "Windows").
   Licence: BSD 3-Clause with the citation request "free for use but must
   cite" (D-019); the original archive is committed unchanged in `legacy/`.

## Added at M9/M10 integration (from the PET, SPECT and CT hand-offs and the diagnostics)

9. **Published-value discrepancies (not resolved, nothing tuned).** PET
   absolute sensitivity is 10.60 ± 0.03 % (250-750 keV) and 8.94 ± 0.03 %
   (350-650 keV) per decay against the published 9.1 ± 0.2 % / 6.6 ± 0.3 %;
   SPECT windowed sensitivity is 108.4 ± 1.5 (1MGP10) and 393.5 ± 2.8
   (5MWB10) cps/MBq (both heads) against 214 and ≈ 540. **SPECT update 2026-12-20:**
   the original development spreadsheet shows that the published values are
   singles *before* the energy threshold and places 214 cps/MBq at ROR 25; on
   that basis the port is 3-5 % above the legacy GATE runs (see
   `project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md`). The archive-reconstructed
   uniform cylinder (source in air by assumption) gives windowed totals
   1.226 ± 0.010 (1MGP10) and 1.081 ± 0.005 (5MWB10) times the legacy
   totals, not explained (same document, §6). **PET update 2026-12-20
   (B5):** the archived July 2012 Na-22 sensitivity macro (older model
   package, 350-650 keV) was reproduced with the opt-in early geometry
   (`pet.geometry_variant: archive_2012_07`), a bare Na-22 ion in air at
   740 kBq and the archived digitizer (3 µs block dead time): the port gives
   4.64 ± 0.01 % per decay (`keepIfAllAreGoods`, the GATE default the macro
   ran with; 4.94 % with `takeWinnerOfGoods`), i.e. **below** the published
   6.6 ± 0.3 %; the v1.1 geometry with the same source gives 5.79 / 6.08 %.
   The 10.6 / 8.9 % above are for the paper-reconstructed cube source. With
   a bare source the result depends on nearby material (bed, shields) where
   the positrons annihilate. PET remains unexplained. See
   `validation/reports/B1_pet_sensitivity.md`, `B2_spect_sensitivity.md`,
   `B5_pet_archived_na22_sensitivity.md`.
10. **No GATE scatter flags** (`comptonPhantom`, `comptonCrystal`,
    `Rayleigh*`), no phantom-SD bookkeeping, no `sourceID`/`sourcePos*`:
    scatter fractions cannot be computed; PET "trues" for V-PET-GEOM are
    approximated by `nCrystals == 1` (diagnostic branch). V-PET-GEOM is
    **not met as originally written** for all same-event coincidences
    (81.1 %).
11. **Digitizers are offline numpy ports** of GATE v7.0 modules (D-002), not
    the GATE 6.1 binaries and not opengate's native actors; the readout uses
    the v7.0 running-sum winner rule (PET, CT; SPECT uses "highest energy",
    equivalent at the as-written depth). No PET spatial blurring (the paper's
    Fig. 1B lists one; the macro has none).
12. **PET**: the default multiples policy is the paper's `takeWinnerOfGoods`
    (owner decision D-018), a deliberate deviation from the shipped macro,
    which ran with GATE's `keepIfAllAreGoods` (`configs/pet/as_shipped.yaml`);
    no randoms scaling of the delayed window;
    the IQ `Forbid` uses pre-sampled positions (solid semantics), not the
    legacy navigator history; insertion slot of the combined `_F18` macros is
    an open question; the paper protocols (Na-22, C-11 NEMA at 500 MBq) are
    approximated by labelled paper configs (back-to-back source).
13. **SPECT**: `setTotalNumberOfPrimaries` replaced by activity × time
    (Poisson); `/gate/physics/` lines other than cuts not transcribed;
    `I123_sphere` `setIntensity` ignored (F-SP10); the SP-1 ROR-25
    translation slip (+1 mm) kept as written; `inveonSPECT.mac` produces no
    output as written (no crystal SD); 5MWB10 has 22 overlapping pairs as
    written; the default projection bins the head frame (legacy
    `GetLocalPos()` binning available as `frame: pixel_local`); SPECTIQ emits
    51.7 % of the main-cylinder activity outside the phantom, as written;
    no `/gate/source/voxel`.
14. **CT**: one position-binned sensitive volume instead of 6.3 M pixels
    (D-007; protruding edge pixels of 6.6-19.8 µm not reproduced); GPS Arb
    replaced by exact Lin-interpolated CDF sampling; DoseActor optional and
    **not validated** (legacy block malformed); no comparison with the
    paper's dose rate or 16 s projection (flux not in the archive); the
    adder key ignores `run_id` (single run only).
15. **opengate 10.1.2 workarounds** (also needed and verified on 10.0.3): dynamic-parametrisation
    `repetition_index` bug (SPECT orbit), fatal init-time overlap check
    (disabled for as-written geometries, overlaps asserted separately;
    on by default in `geometry.mode: clean`, which has no overlaps);
    see `docs/migration_notes.md`.
16. **Configurations are not in the wheel**: they ship in the repository and
    in the sdist (`configs/`).
17. **CI has never run** on GitHub; all results are local (4 cores, one
    thread per Monte-Carlo run).
18. **Two opengate releases supported** (10.0.3 / Geant4 11.3.2 and 10.1.2 /
    Geant4 11.4.3; 10.1.0 and 10.1.1 untested and excluded). Physics results
    differ slightly between them (different Geant4); see
    `project/VALIDATION_RESULTS.md`. On 10.0.3 two tests fail for statistical
    reasons, not because of a version difference: V-PET-GEOM (the trues
    fraction is at the 95 % threshold on both releases: 0.947 / 0.945 at
    2e5 decays) and V-CT-FLAT default (5 % per-bin criterion evaluated in
    bins with 6.9 % statistical error). Both need an owner decision; no
    criterion was changed.
19. **Per-run event counts** (`events_per_run.json`) are only available in
    single-threaded runs (opengate-core does not expose the current run of
    `G4MTRunManager`); multi-threaded runs record `null`.
