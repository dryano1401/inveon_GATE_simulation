# B5 — the archived July 2012 Na-22 PET sensitivity run, reproduced with the port

Date 2026-12-20. Reported findings, **nothing tuned**, no threshold or
default changed; the comparison with the paper is not an acceptance gate
(D-016). Legacy equivalence and experimental equivalence are **not assessed**.
Port-vs-published and port-vs-legacy comparisons are labelled as such below.

## Question

B1 found the port above the published GATE 6.1 sensitivity (Lee, Gregor,
Osborne, *Mol Imaging* 2013;12(7):434-445: 9.1 ± 0.2 % at 250-750 keV,
6.6 ± 0.3 % at 350-650 keV) with a back-to-back or Na-22 source in a 10 mm
Plastic cube (10.6-10.8 % / 8.6-8.9 %), and a probe with a bare Na-22 ion in
air in the v1.1 geometry gave 8.84 / 5.82 % with the v1.1 digitizer's 7 µs
dead time (`project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md` §10; see
"Reconciliation with the probe" below). The owner then supplied an
older model package (`siemens_inveon_gate_model.zip`, not committed, owner
decision pending) holding the fully expanded GATE cluster-split macros of the
published Na-22 sensitivity run, 350-650 keV (`PET/mac/.Gate/run_NA22_sensitivity{,1,2}/`,
17-19 July 2012; three sets of ten 0.5 s jobs that differ only in seeds, time
window and output name). What does the port give when that macro is
reproduced as closely as the port allows?

## What the archived macro does (provenance)

`PET/mac/.Gate/run_NA22_sensitivity/run_NA22_sensitivity1.mac` (148 lines,
SHA-256 `2594ff28…e4427be9b6f`), lines quoted as needed:

| Item | Macro lines | Content |
|---|---|---|
| world | 2-4 | 50 cm cube (air by default) |
| `cylindricalPET` | 8-12 | tube R 80.5-90.5 mm, height 127.2 mm, Air |
| `head` | 17-21, 60-61 | box 10 × 31.8 × 127.8 mm at x = 85.5 mm, Air, ring × 16 |
| `block` | 26-30, 53-57 | box 10 × 31.8 × 31.8 mm, Air, cubicArray 1 × 1 × 4 at 31.8 mm |
| `crystal` | 34-38, 48-52 | box 10 × 1.59 × 1.59 mm, Air, cubicArray 1 × 20 × 20 at 1.59 mm |
| `LSO` | 42-46, 66 | box 10 × 1.59 × 1.59 mm, LSO, `attachCrystalSD` |
| (absent) | — | no `carter`/`carter2` (tungsten), no light guides, no lead `BACK`, no `BED`, no phantom |
| physics | 68-85 | standard photoelectric/Compton, Penelope Rayleigh, standard e± ionisation/bremsstrahlung, annihilation, e± msc, RadioactiveDecay |
| singles | 88-101 | adder; readout depth 1; blurring 0.146 at 511 keV; thresholder 350 keV; upholder 650 keV; deadtime 3000000 ps paralysable, `chooseDTVolume block` |
| sorters | 102-115 | Coincidences 3.432 ns offset 0; `delay` 10 ns offset 500 ns; `finalCoinc` chain (delay, Coincidences, usePriority true); no multiples policy |
| source | 117-126 | `posiNa22`: `gps/particle ion`, `gps/ion 11 22 0 0`, 0.000020 Ci, Point at 0 0 0 mm, forced unstable, forced half-life 984680064 s, iso, 0 keV; attached to nothing |
| time | 141-147 | slice 5 s, 0-5 s; `startDAQCluster 0 0.5 0 s` (split 1 of 10) |

## What was added to the port (opt-in; defaults unchanged)

* `pet.geometry_variant: archive_2012_07` (`inveon.pet.geometry.GEOMETRY_VARIANTS`):
  the geometry above, every number a `kind="archive"` citation
  (`inveon.pet.constants.A12_*`, source = the macro line). Default
  `v1_1` (the shipped `inveonPET.mac`), unchanged. Same hierarchy and copy
  numbering, so the legacy IDs and the offline chain apply unchanged; no
  `BED`. Geant4 overlap check: the only findings are the 16 heads
  protruding from `cylindricalPET` (outer corners and z, as F-PET1).
* source particle `"ion Z A"` (opengate syntax), here `ion 11 22`: ion at
  rest, Geant4 radioactive decay enabled, decay at the event time.
* `configs/pet/paper/archive_na22_sensitivity_350_650.yaml`
  (ARCHIVE-RECONSTRUCTED) and `…_250_750.yaml` (**EXTRAPOLATION**: no
  250-750 macro is archived; only the thresholder/upholder changed).

## Deviations from the archived run (stated, not tuned)

* **Physics**: OpenGATE 10 has reference constructors only; the port's PET
  mapping `G4EmStandardPhysics_option4` (D-003) replaces the macro's process
  list; `G4RadioactiveDecayPhysics` is enabled by the ion source; atomic
  de-excitation off (D-004); 1 mm production cut (GATE default,
  `GatePhysicsList.cc:62`; the macro sets none). Geant4 11.4.3 instead of the
  Geant4 9.x of GATE 6.1.
* **Multiples policy**: the macro sets none; the port models the GATE class
  default as `keepIfAllAreGoods` (GATE v7.0 `GateCoincidenceSorter.cc:49`,
  proxy for 6.1, D-002, as `configs/pet/as_shipped.yaml`). This is the
  configured policy; `takeWinnerOfGoods` (paper, model default D-018) is
  reported alongside.
* **Na-22 decay**: opengate `ion 11 22`, Geant4 RadioactiveDecay6.1.2 data
  (β+ branching 0.89904 + 0.00055 = 0.89959, 1274.537 keV level), lifetime
  of the primary set to 0 (`user_particle_life_time = 0`), as GATE v7.0
  `GateVSource.cc:254-255` does ("Force life time to 0, time is managed by
  GATE not G4"). The GATE 6.1 / Geant4 9.x decay data and the 6.1 handling
  of the decay chain are not known.
* **Forced half-life** 984680064 s (31.2 y; Na-22 is 2.60 y) used as
  written; over 5 s the activity changes by 3.5e-9 (relative).
* **Digitizer**: the port's offline numpy emulation of the GATE v7.0 chain
  (proxy for 6.1).
* **Splits**: ten independent opengate runs, each one 0.5 s interval
  `[0.5 k, 0.5 (k+1)]` with its own seed, like the ten cluster jobs; the
  dead-time table and the sorters start empty in every split (as in ten
  separate GATE jobs).

## Method

Script [`pet_archived_na22_sensitivity.py`](pet_archived_na22_sensitivity.py):
`run GEOMETRY K OUT` for K = 0…9 and GEOMETRY ∈ {`archive_2012_07`,
`v1_1`}, then `analyse OUT --jobs 4`. Each run is the 350-650 keV archive
config with the geometry and the time interval replaced. Seeds (Geant4 and
the blurring generator `[seed, 0x50455433]`): **2012071700 + K** (archive
geometry), **2012071710 + K** (v1.1 geometry). opengate 10.1.2 / Geant4
11.4.3, one thread per run, four runs in parallel; 66-75 s per split.
Code: the commit that adds this report (parent `610538b`); `src/` and
`configs/` were not changed after the runs (only formatting by `ruff
format`; the diagnostic `--bed`/`analyse-dir` options of the script were
added after the 20 main runs and used only for the diagnostic below).

The singles chain and the sorters run offline, so the window, the dead time
and the multiples policy are re-applied to the same hits of every split
(same blurred energies): (a) archive geometry + archived digitizer with
3 µs dead time, (b) the same without dead time, (c) v1.1 geometry with the
same source, digitizer and sorters. Sensitivity = prompts (`Coincidences`) /
decays (Geant4 events = Na-22 decays), Poisson error √n / N; "splits" = mean ±
standard deviation of the ten per-split values; per positron = per decay /
**0.9** (the branching ratio is not stated in the paper; with the Geant4
value 0.89959 the per-positron numbers would be 1.0005 × larger).
Positrons tracked (all origins): 0.9005 per decay (archive), 0.9027 (v1.1).

## Results

Decays: **3 699 692** (archive geometry, ten splits, 368 527-371 766 each),
**3 701 471** (v1.1). Expected 740 kBq × 5 s = 3.70e6.

### Prompts (`Coincidences`) per decay, % (configured policy `keepIfAllAreGoods`)

| Case | Geometry | Dead time | 350-650 keV (archived window) | 350-650 splits mean ± SD | 250-750 keV (extrapolation) | 250-750 splits mean ± SD | ratio |
|---|---|---|---|---|---|---|---|
| (a) | archive_2012_07 | 3 µs | **4.639 ± 0.011** | 4.640 ± 0.022 | **7.244 ± 0.014** | 7.244 ± 0.040 | 0.640 |
| (b) | archive_2012_07 | none | 4.756 ± 0.011 | 4.756 ± 0.026 | 7.474 ± 0.014 | 7.474 ± 0.038 | 0.636 |
| (c) | v1_1 | 3 µs | 5.791 ± 0.013 | 5.791 ± 0.052 | 8.366 ± 0.015 | 8.366 ± 0.048 | 0.692 |
| (c) | v1_1 | none | 5.967 ± 0.013 | 5.968 ± 0.052 | 8.673 ± 0.015 | 8.673 ± 0.049 | 0.688 |
| published GATE 6.1 simulation | | | 6.6 ± 0.3 | | 9.1 ± 0.2 | | 0.725 |

### Same with `takeWinnerOfGoods` (paper policy, model default D-018)

| Case | Geometry | Dead time | 350-650 keV | splits mean ± SD | 250-750 keV | splits mean ± SD | ratio |
|---|---|---|---|---|---|---|---|
| (a) | archive_2012_07 | 3 µs | 4.935 ± 0.012 | 4.935 ± 0.020 | 8.290 ± 0.015 | 8.290 ± 0.039 | 0.595 |
| (b) | archive_2012_07 | none | 5.064 ± 0.012 | 5.064 ± 0.023 | 8.579 ± 0.015 | 8.579 ± 0.038 | 0.590 |
| (c) | v1_1 | 3 µs | 6.082 ± 0.013 | 6.082 ± 0.048 | 9.324 ± 0.016 | 9.324 ± 0.050 | 0.652 |
| (c) | v1_1 | none | 6.274 ± 0.013 | 6.274 ± 0.049 | 9.692 ± 0.016 | 9.692 ± 0.050 | 0.647 |

### Per positron (per decay / 0.9), %

| Case | Dead time | 350-650 keepIfAll | 350-650 takeWinner | 250-750 keepIfAll | 250-750 takeWinner |
|---|---|---|---|---|---|
| (a) archive_2012_07 | 3 µs | 5.155 ± 0.012 | 5.483 ± 0.013 | 8.048 ± 0.016 | 9.212 ± 0.017 |
| (b) archive_2012_07 | none | 5.285 ± 0.013 | 5.627 ± 0.013 | 8.304 ± 0.016 | 9.532 ± 0.017 |
| (c) v1_1 | 3 µs | 6.434 ± 0.014 | 6.758 ± 0.014 | 9.295 ± 0.017 | 10.360 ± 0.018 |
| (c) v1_1 | none | 6.631 ± 0.014 | 6.971 ± 0.014 | 9.636 ± 0.017 | 10.769 ± 0.018 |

### Delayed and `finalCoinc` (the port models both; per decay, %, `keepIfAllAreGoods`, 3 µs)

| Geometry | Window | prompts | delayed (10 ns at 500 ns) | finalCoinc (delay + Coincidences, priority) |
|---|---|---|---|---|
| archive_2012_07 | 350-650 | 171 647 (4.639) | 1 781 (0.0481) | 173 428 (4.688 ± 0.011) |
| archive_2012_07 | 250-750 | 267 988 (7.244) | 2 592 (0.0701) | 270 580 (7.314 ± 0.014) |
| v1_1 | 350-650 | 214 334 (5.791) | 2 401 (0.0649) | 216 735 (5.855 ± 0.013) |
| v1_1 | 250-750 | 309 654 (8.366) | 3 331 (0.0900) | 312 985 (8.456 ± 0.015) |

`finalCoinc` is the union (prompts + delayed), as the chain merges and does
not subtract. The delayed window (10 ns) is 2.91 × the prompt window, so the
randoms in the prompts are ≈ delayed × 3.432/10 ≈ 0.36 % of the prompts at
350-650 keV: at 740 kBq randoms do not matter. With `takeWinnerOfGoods`
`finalCoinc` is 4.997 / 8.390 % (archive) and 6.165 / 9.447 % (v1.1).
Dead time removes 1.3-2.1 % of the singles and 2.4-3.8 % of the prompts.

### The spreadsheet row "350-650 keV, 740 kBq, 5 s, 20 799 counts → 0.56 %"

0.56 % = 20 799 / (740 kBq × 5 s). Prompts in **one** 0.5 s split, 350-650
keV, 3 µs (ten splits each, min-max):

| Geometry | keepIfAllAreGoods | takeWinnerOfGoods | finalCoinc (keepIfAll) |
|---|---|---|---|
| archive_2012_07 | 17 033-17 239 (mean 17 165) | 18 133-18 329 | 17 217-17 428 |
| v1_1 | 21 207-21 759 (mean 21 433) | 22 291-22 796 | 21 457-21 997 |

The 5 s totals are 171 647-345 123 (all cases), an order of magnitude above
20 799. **20 799 is of the size of the prompts of a single 0.5 s split**,
i.e. of one of the ten archived jobs, and dividing one split by the decays
of all ten gives exactly the 10× low "0.56 %". Read per 0.5 s split it
would be 20 799 / 370 000 = 5.62 % per decay, between the port's archive
geometry (4.64-4.94 %) and the port's v1.1 geometry (5.79-6.08 %), and
below the published 6.6 %. None of the port's ten splits of the archive
geometry is within 3σ (√20 799 ≈ 144) of 20 799 (+21 % vs. the archive-
geometry mean); this is a hypothesis about the spreadsheet, not a finding.

### Diagnostic (one split each): the bed and where the positrons annihilate

Single 0.5 s splits, `run … --bed on|off`, 3 µs, `keepIfAllAreGoods`:

| Geometry | Seed | Decays | 350-650 % | 250-750 % | prompts 350-650 |
|---|---|---|---|---|---|
| archive_2012_07 (ten-split mean, no BED) | | | 4.639 | 7.244 | 17 165 / split |
| archive_2012_07 + v1.1 BED | 2012071700 | 370 157 | 5.361 | 7.733 | 19 845 |
| v1_1 (ten-split mean, with BED) | | | 5.791 | 8.366 | 21 433 / split |
| v1_1 without BED | 2012071710 | 369 638 | 5.448 | 8.364 | 20 138 |

(Poisson error per split ≈ 0.04 % at 350-650, 0.05 % at 250-750.) With a
bare positron emitter in air most positrons do not annihilate at the source:
the 2.5 mm polyethylene `BED` (25 × 2.5 × 80 mm, 12.5 mm below the source)
stops part of them close to the centre, the rest annihilate in the ring, the tungsten shields
or escape. Adding the bed raises the archive-geometry sensitivity by 16 %
(350-650); removing it lowers v1.1 by 6 % at 350-650 and not at 250-750.
The remaining v1.1 vs archive difference (without bed 5.45 vs 4.64 %) is
from the shields, light guides and the other v1.1 differences, not
separated here. With `takeWinnerOfGoods` the archive + BED split gives
20 837 prompts at 350-650 keV (5.629 %).

## Reconciliation with the §10 probe

The probe of `DEVELOPMENT_ARCHIVE_CROSSCHECK.md` §10 (v1.1 geometry, Na-22
ion in air, 740 kBq, seed 20261240, 998 732 decays; 8.84 / 5.82 %
takeWinnerOfGoods, 7.96 / 5.55 % keepIfAllAreGoods) was quoted as "no dead
time" when compared with case (c) here (no dead time: 9.692 / 6.274 % and
8.673 / 5.967 %). **Cause: the probe had the v1.1 dead time, 7 µs
paralysable on `block`.** Its config (`run_manifest.json`) is
`configs/pet/paper/sensitivity_250_750.yaml` with the phantom removed and
the activity raised; that file sets no `dead_time_ns`, so the schema default
7000 ns (`inveonDigitizer250750_simple.mac:20`) applied, and
`pet_sensitivity_diagnostics.py analyse` re-processes with the same config.
At 2e4 Bq (B1) this dead time is negligible; at 740 kBq it is not.

Evidence (scratch script, the port's offline chain on the probe's own
`hits.root`, blurring seed 20261240):

| Probe hits, per decay % | 250-750 takeWinner | 250-750 keepIfAll | 350-650 takeWinner | 350-650 keepIfAll |
|---|---|---|---|---|
| dead time 7 µs (= probe as reported) | 8.837 (88 262 prompts, identical) | 7.959 | 5.822 | 5.552 |
| dead time 3 µs | 9.306 | 8.353 | 6.060 | 5.770 |
| no dead time | 9.669 ± 0.031 | 8.653 | 6.252 ± 0.025 | 5.947 |
| B5 case (c), ten splits, no dead time | 9.692 ± 0.016 | 8.673 | 6.274 ± 0.013 | 5.967 |
| B5 case (c), ten splits, 3 µs | 9.324 | 8.366 | 6.082 | 5.791 |

The probe's prompt count is reproduced exactly with 7 µs; without dead time
(and with 3 µs) the probe's hits agree with case (c) within ≈ 1σ in every
cell. Ruled out as causes, with evidence: the Geant4 part (hits, adder and
readout pulses per decay: 12.545 / 1.636 / 1.075 probe vs 12.464 / 1.631 /
1.071 for v1.1 split 0); the diagnostic script's own readout
(`_readout_at("head")` gives the same prompts as the port's `readout`, on
both hit sets); the delay sorter (37 ns at 535 ns vs 10 ns at 500 ns: an
independent sorter, prompts unchanged); bed, phantom, world, physics list,
cuts and ion set-up (both: v1.1 geometry with `BED`, phantom `none`, 50 cm
air world, option4, de-excitation off, 1 mm cuts, `ion 11 22` at 0 keV with
lifetime 0 and decay enabled; positrons tracked 0.9025 vs 0.9027 per
decay); the forced half-life (only in B5, 3.5e-9 effect); denominators
(Geant4 events in both). **The B5 numbers stand; for "v1.1 geometry,
archived source and digitizer (3 µs)" the value is 6.082 % (350-650,
takeWinner) / 5.791 % (keepIfAll), case (c).** The §10 probe table has
been relabelled as including the 7 µs dead time.

## Reading

* **Port vs published (GATE 6.1 paper)**: reproducing the archived macro as
  closely as the port allows (case a, the configured policy) gives
  **4.64 ± 0.01 %** per decay at 350-650 keV, **2.0 % absolute (30 %) below
  the published 6.6 ± 0.3 %**; per positron 5.16 %; with `takeWinnerOfGoods`
  4.94 % (5.48 % per positron). The 250-750 keV extrapolation gives 7.24 %
  (keepIfAll) to 8.29 % (takeWinner) per decay, 8.05-9.21 % per positron,
  against 9.1 ± 0.2 %; only "takeWinner, per positron" falls inside the
  published error, and the 350-650 value does not then. No combination of
  policy, normalisation and dead time reproduces both published values or
  their ratio (0.725; port 0.59-0.69).
* Removing the 3 µs dead time changes the result by +2.5 % (relative) at
  350-650 keV and +3.2 % at 250-750 keV: dead time does not explain the
  difference.
* The archived early geometry gives **fewer** coincidences than the v1.1
  geometry with the same source (−20 % at 350-650 keV). The diagnostic
  points to positron annihilation sites: with a bare Na-22 point in air the
  sensitivity depends on what material lies near the source (bed, shields),
  so it is not a property of the detector alone.
* B1 (port above published) was a consequence of the source model (cube vs.
  bare source); with the archived source and geometry the port is **below**
  the published value. **The PET sensitivity discrepancy is not explained.**
  The archived macro is the run of the 350-650 keV table entry; the port's
  result for it differs from the published number by far more than the
  published error.
* The policy matters much more with a Na-22 source than with back-to-back
  photons (5-14 % relative here vs < 1 % with back-to-back photons in B1): the 1274.5 keV gamma
  makes multiple coincidences. How GATE 6.1 handled the multiples, and
  whether its ion source emitted the 1274.5 keV gamma ("secondary ions of
  the decay chain not properly treated", GATE v7.0 `GateVSource.cc:445`),
  directly moves the result.

## What remains unexplained / not done

* The −2.0 % absolute (350-650 keV) port-vs-published difference for the
  archived macro. Candidates, **none tested**: GATE 6.1 / Geant4 9.x positron
  transport and annihilation in air and LSO vs `option4` in Geant4 11.4;
  the GATE 6.1 ion source and Na-22 decay chain (1274.5 keV gamma); the GATE
  6.1 multiples-policy default and implementation; the GATE 6.1 dead-time
  and readout implementation (the port emulates v7.0). Whether the paper's
  number was computed from these splits at all (the ROOT outputs
  `run_Na22_sensitivity_350650{1..10}.root` are not archived) is unknown.
* No 250-750 keV macro is archived; the 250-750 numbers are an
  extrapolation with the 350-650 digitizer otherwise unchanged.
* What count the spreadsheet's 20 799 is (one split is the only reading
  consistent with its size; not confirmed).
* Only one diagnostic split for the bed; shields and light guides were not
  separated.
* Q-PETSRC (owner): which source model the published values correspond to.
  **Answered 2026-12-21 (D-021):** bare source in air, from the owner's
  memory. The open item is now the geometry revision of the published runs.
