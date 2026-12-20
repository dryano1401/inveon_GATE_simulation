# Validation plan

Levels, per the migration plan. A level is reported only when its tests have
actually been executed; results go to `VALIDATION_RESULTS.md` with the command,
commit, seed and numbers.

| Level | Meaning | Achievable here? |
|---|---|---|
| L0 | Static: config values equal legacy macro values (file:line) | yes |
| L1 | Deterministic: geometry, ID maps, digitizer/coincidence logic, converters on synthetic input | yes |
| L2 | Monte-Carlo self-consistency: smoke runs, analytic expectations, statistical invariance | yes (small statistics) |
| L3 | Legacy GATE vs OpenGATE on identical configurations | **no** — no legacy outputs, no legacy GATE build (Q-REF) |
| L4 | Experimental (measured Inveon data, NEMA NU 4) | **no** — no measured data supplied |

Acceptance criteria are fixed here before results exist and must not be relaxed
to make a test pass.

## L0/L1 deterministic tests

| ID | Test | Criterion |
|---|---|---|
| T-CFG | Every YAML config loads, validates, and each numeric value matches the legacy macro line it cites (when `INVEON_LEGACY_DIR` is set) | exact |
| T-MAT | Material densities/compositions vs `GateMaterials.db`; `worldDefaultAir` | exact (rel 1e-9) |
| T-GEO-ROT | Legacy placement rotation = active +angle; three-point mapping | 1e-9 mm |
| T-GEO-REP | cubicArray and ring indices/positions (PET block, SPECT module/pixel) | 1e-9 mm |
| T-GEO-TREE / DIM / PLACE | Built volume tree (names, mothers, solids, sizes, translations, materials) equals the tables of the specification | exact |
| T-IDS | PET 25 600-crystal and SPECT 2 × 5184-pixel legacy ID maps are bijective; analytic centres equal Geant4 centres | 1e-6 mm |
| T-OVERLAP | Overlap check output equals the expected finding list (F-*) | set equality |
| T-DIG-* | Adder, readout, blurring σ(E), window bounds, paralysable dead time on synthetic pulses | exact / σ within 1 % at 1e5 samples |
| T-COINC | Offline sorter on hand-built singles: window edges, offset window, sector difference (incl. wrap 15↔0), multiples, chain merge | exact |
| T-VOX | ASCII→MetaImage: shape, spacing, origin, histogram, voxel (i,j,k) ordering | exact |
| T-SRC-SPEC | CT spectrum and line spectra sampling vs analytic PDF | χ² p > 0.001 at 1e6 samples |
| T-SRC-DIR | CT cone: θ ≤ 6.8°, uniform in cos θ, axis sign as configured | exact bounds; KS p > 0.001 |
| T-SRC-FORBID | Zero emissions inside forbidden solids; total activity preserved | exact / Poisson 4σ |
| T-PROJ | SPECT ID-binned projection and merge reproduce GateMonitor layout on synthetic singles; decode of the archive's `%1.projection` | exact |
| T-MOTION | Orbit angles per run; off-axis point source moves as predicted | 1 pixel |
| T-CT-BIN | CT position→pixel index reproduces legacy cubicArray centres | exact |

## L2 Monte-Carlo checks (small statistics, seeds recorded)

| ID | Check | Criterion |
|---|---|---|
| V-SMOKE-{PET,SPECT,CT} | Default config runs end-to-end, outputs readable, manifest written | completes; non-empty outputs |
| V-PET-SENS | Point/line source: singles and coincidence counts stable across two seeds | agreement within 4σ Poisson |
| V-PET-GEOM | Back-to-back point source at centre: coincidence LORs pass within 2 mm of the source; sector difference = 8 ± 1 dominant | ≥ 95 % of trues |
| | *Note 2026-12-20:* "trues" was not defined when this criterion was written. Measured: 81.1 % of all same-event coincidences, 95.5 % of those with no inter-crystal scatter. The criterion is **not met as originally written** for all same-event coincidences; the difference is crystal-identification error from inter-crystal scatter (LOR drawn through winner-crystal centres). Both numbers are reported; the original threshold is not altered. | |
| V-PET-EN | Singles energy spectrum: photopeak at 511 keV, FWHM 14.6 % ± 1 % (abs.) | as stated |
| V-PET-DT | Dead-time loss vs activity follows the paralysable model per block | within 5 % |
| V-PET-DECAY | Emitted primaries per run follow F-18 decay | 4σ Poisson |
| V-SPECT-PIN | Point source at isocentre projects to the pinhole-geometry position with magnification FL/ROR, each collimator | 1 pixel |
| V-SPECT-EN | Photopeak position and FWHM per digitizer macro | 1 % abs. |
| V-SPECT-SENS | Geometric sensitivity vs analytic pinhole formula (order-of-magnitude sanity incl. penetration) | factor 1.5 |
| V-CT-FLAT | Air scan: flat field within cone, edge at r = SDD·tan 6.8°; counts vs solid-angle estimate | 5 % |
| | *Binning rule (2026-12-20):* the flat-field profile (rebinned 16 × 16 counts, r < 0.9 min(R, half_x, half_y)) is compared with the cos³θ model in radial annuli of **equal expected counts**, as many as keep every annulus at ≥ 10⁴ expected counts (expected relative statistical error ≤ 1 %); the layout depends only on the expected statistics, is fixed before any deviation is computed, and no annulus is dropped (< 5 annuli = under-powered, not passed). The 5 % limit is unchanged. | |
| V-CT-ATT | Polyethylene slab/cylinder: transmission vs spectrum-weighted Beer–Lambert (NIST μ) for primaries | 5 % |
| V-CT-MAG | Edge of a known object projects with magnification SDD/SOD | 1 pixel (binned) |
| V-PHY-* | Sensitivity of key observables to physics list and de-excitation switch | reported, not pass/fail |
| V-MM | Common-object position consistency across modalities | 1 mm |

## L3p — comparison with published values

Added after the owner supplied the paper. Paper-protocol configs are run at
feasible statistics and the result is reported beside the published GATE 6.1
and empirical values (`PAPER_CROSSCHECK.md`). Reported, not gated (D-016).

| ID | Quantity |
|---|---|
| P-PET-SENS | PET centre-point sensitivity, 250–750 and 350–650 keV |
| P-SPECT-SENS | SPECT Tc-99m sphere sensitivity, 1MGP10 and 5MWB10 at ROR 30 |
| P-SPECT-ERES | SPECT energy resolution |

## L3/L4
Not executable. The comparison harness (`inveon.analysis.compare`) is written
so that legacy ROOT/ASCII outputs can be dropped in later; until then every
report states "legacy equivalence: not assessed; experimental equivalence: not
assessed".
