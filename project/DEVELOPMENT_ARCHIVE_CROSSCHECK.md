# Development-archive cross-check

Date 2026-12-20. Two archives from the original development of the model
were supplied by the model owner after the port was built. Neither is in the
repository (see "Redistribution"). They were unpacked read-only in scratch
directories and used as *reference data*; nothing in the port was tuned to
them.

| Archive | SHA-256 | Content |
|---|---|---|
| `Gate_Validation.zip` | `e4c00678780b06bedaedb735ea62e22e6af264eed8a686058395a250ecaa1505` | 19 documents: reference papers, Siemens Inveon specification / datasheets, early macro drafts (`InveonPET.doc`, `inveonSPECT.doc`), development notes and slides. No simulation output. |
| `Result.zip` | `59f360fe2c87bea88ade9b6735ee335f9a9350d4a2b8316942239b968f2dc81c` | 312 files, 213 MB: legacy GATE output (2 ROOT files, 74 SPECT `.proj` projections, energy histograms, CT projection `.raw`), validation spreadsheets and result documents, simulation logs, measured scanner spectra (`Siemens Spectrum Data/*.kev`, `*.xlsx`), ROOT/C analysis macros, STIR example data. |

"Additional macros" in `Result.zip` are ROOT/C analysis macros
(`extrac.C`, `Bin_GATE_v1.0.c`, `convert.cpp~`) and STIR parameter files.
The only GATE macro text is the uniform-cylinder source block in
`SPECT/T99M_UNIFORM_CYLINDER_SPECIFICATION.DOC`. **The digitizer and source
macros of the published PET runs are not in either archive**, and neither
are the voxelised calibration source macros (Q-FILES stays open).

## 1. SPECT sensitivity — discrepancy B2 explained

`MISC/IEEE NSS MIC Validation result.xlsx` (sheet `SPECT`) and
`Result Documents/InveonSPECT.docx` hold the numbers behind the paper's
SPECT sensitivity (Fig. 8). Protocol: 99mTc 200 µCi (7.4 MBq), 600 s, both
heads, 4.44e9 emissions. The spreadsheet gives, per point, the hits, the
singles **before thresholding** and the singles **after thresholding**, and
computes the sensitivity from the singles *before* thresholding:

    sensitivity = Singles(before thresholding) / 600 s / 7.4 MBq

Two consequences for `validation/reports/B2_spect_sensitivity.md`:

1. The published values count all singles regardless of energy. That was
   the hypothesis of B2; it is now confirmed by the original spreadsheet.
2. The paper's text (p. 441) reads "simulated and empirical sensitivities
   with a single-pinhole collimator at 30 mm ROR are 214 cps/MBq and
   219 cps/MBq". The development spreadsheet and result document disagree
   with that sentence: there 214 cps/MBq is the **manufacturer** value at
   **ROR 25 mm** (legacy simulation 209.5), and at ROR 30 the legacy
   simulation gave 160.6 against a manufacturer value of 150. The port was
   therefore being compared at ROR 30 with a number that the original data
   place at ROR 25. Which is right is a question for the authors (Q-SENS,
   below); this document compares against the spreadsheet because it holds
   the actual counts.

Port runs (`validation/reports/spect_sensitivity_diagnostics.py`,
`configs/spect/paper/paper_sensitivity_*.yaml`, 27 s ≈ 2.0e8 primaries each,
one thread, opengate 10.1.2, `atomic_deexcitation: legacy_off`, seeds
20261231-20261236, code commit `9dc161f`). Errors are Poisson (port only;
the legacy counts in the spreadsheet look rounded to 1e3 in several cells).

| Collimator | ROR (mm) | Legacy GATE, before thr. | Port, before window | Port / legacy | Legacy GATE, after thr. | Port, final (126-154 keV) | Port / legacy | Mfg. |
|---|---|---|---|---|---|---|---|---|
| 1MGP10 | 25 | 209.5 (*) | 234.0 ± 1.1 | 1.117 (*) | 144.5 (*) | 160.2 ± 0.9 | 1.109 (*) | 214 |
| 1MGP10 | 30 | 160.6 | 164.9 ± 0.9 | 1.027 | 105.2 | 109.0 ± 0.7 | 1.036 | 150 |
| 1MGP10 | 35 | 121.6 | 126.6 ± 0.8 | 1.041 | 77.0 | 81.0 ± 0.6 | 1.052 | 110 |
| 5MWB10 | 30 | 537.4 | 555.5 ± 1.7 | 1.034 | 377.3 | 395.5 ± 1.4 | 1.048 | 572 |
| 5MWB10 | 35 | 467.8 | 482.2 ± 1.6 | 1.031 | 326.6 | 340.5 ± 1.3 | 1.043 | 442 |
| 5MWB10 | 40 | 387.4 (*) | 392.0 ± 1.4 | 1.012 (*) | 271.9 (*) | 274.7 ± 1.2 | 1.010 (*) | 350 |

All values in cps/MBq, both heads. (*) The spreadsheet marks these two
legacy runs "SIMULATION DIDN'T FINISH PROPERLY"; their counts are lower
bounds and the ratio is not meaningful.

Reading: at the four points whose legacy run completed, the port is
**2.7-5.2 % above** the legacy GATE 6.1 result, before and after the energy
window, with the same window-acceptance fraction (legacy 0.655 / 0.702,
port 0.661 / 0.712 at ROR 30). The residual is several σ and is *not*
explained here; candidates (not tested) are the Geant4 9.4 → 11 Penelope
cross-section and Rayleigh changes, the legacy source of these runs (not
archived — the port uses the paper's 3.91 mm water sphere), and rounding of
the spreadsheet counts. This is a legacy-versus-port comparison of summary
counts; it is not an event-level equivalence test and not an experimental
comparison.

Status change: SPECT sensitivity moves from "unexplained factor ~2" to
"agrees with legacy output within about 5 %; definition of the published
quantity identified".

## 2. PET sensitivity — discrepancy B1 not explained

`Result Documents/InveonPET.docx` repeats the published values (9.1 ± 0.2 %
at 250-750 keV, 6.6 ± 0.3 % at 350-650 keV, "ran ten times", Na-22 20 µCi,
3.432 ns, "based on NEMA NU-4") without the macro, the digitizer or the
count arithmetic. The simulation log lists `run_NA22_sensitivity250750` and
`run_NA22_sensitivity350650` (5 s each, started 6 August 2012); neither the
macros nor their outputs are in the archive. The one PET row in the
validation spreadsheet (350-650 keV, 740 kBq, 20 799 counts in 5 s →
0.56 %) is an order of magnitude from both the published value and the
port and looks like an unfinished early entry.

Other PET facts recorded for later use: energy blurring "14.6 %" was used
for the published energy resolution (simulated 14.35 %, empirical 14.6 %);
count-rate peak NECR 1.56 Mcps simulated / 1.67 Mcps empirical (C-11,
350-650 keV); scatter fraction 7.2 ± 1.1 % (mouse) and 16.9 ± 1.2 % (rat)
simulated. The early draft `InveonPET.doc` (24 Feb 2012) differs from the
shipped v1.1 model (ring radius, 1.59 mm pitch, 26 % blurring) and is not a
reference for v1.1.

The port's 10.5 % / 8.9 % therefore remains unexplained. What would settle
it: the two `run_NA22_sensitivity*.mac` files with the digitizer they
include, or one of their ROOT outputs.

## 3. Other legacy numbers now available as references

Not yet compared with the port unless stated.

| Quantity | Legacy value | Source in `Result.zip` | Port status |
|---|---|---|---|
| 99mTc energy resolution, ROR 30 | 14.53 % (1MGP10), 14.44 % (5MWB10); FWHM from 129.47-149.82 keV | validation xlsx | matches (within 1 %, earlier check) |
| Flood, no collimator, ROR 360, 99mTc 20 µCi, 10 h | 331 676 779 "hits" of 2.664e10 emissions (1.245 %); integral uniformity 5.78 % / 5.77 % unfiltered, 2.11 % published | validation xlsx; `SPECT/T99M_flood_10h/*.proj` (68×68) | config exists, not run |
| Uniform cylinder (r 12.8 mm, half-z 25.4 mm, 200 µCi, 60 × 45 s, ROR 30) | final counts per head 610 255 / 611 300 (1MGP10), 2 312 942 / 2 310 911 (5MWB10), per-projection lists | `SPECT/T99M_*_uniform*/**.proj(.stat)` | no config yet |
| Co-57 calibration, ROR 30, 30 × 45 s | 676 831 / 675 611 counts per head (5MWB10) + per-projection images | `SPECT/calibration/**` | blocked: voxelised source macro still missing |
| Co-57 scatter fraction, 5MWB10, ROR 30 | 2.84 % (phantom only), 10.0 % (phantom + detector) in water; 1.9 % / 17.9 % in air | validation xlsx | not implemented (scatter flags) |
| 99mTc scatter fraction, NEMA mouse, ROR 30 | 6.55 % (1MGP10), 6.39 % (5MWB10) | validation xlsx | not implemented |
| Co-57 / 99mTc simulated spectra, three digitizers (14/15/16 % blurring) | histograms | `SPECT/COBALT57_SPECTRUM/*.hist`, `SPECT/Tc99M_spectrum/*.hist` | not compared |
| Measured scanner spectra (Co-57, 99mTc, background) | `.kev` binaries, xlsx | `Siemens Spectrum Data/`, `SPECT/Tc99m Spectrum from Scanner-*` | not compared; first *measured* data available to the project |
| SPECT IQ phantom projections, ROR 35 | 68×68 projections | `SPECT/SPECTIQ/**` | not compared |
| CT NEMA-IQ projections (normal / upper spectrum, several durations) | `.raw` images | `CT/*.raw` | not compared |
| CT dose (water phantom, 81 s) | empirical 13.97 ± 0.74 cGy; no simulated value | `Result Documents/Inveon CT.docx` | dose not in legacy model, not ported |
| Early model (March 2012) Co-57 ROOT output, ROR 25 | Hits and 6 singles stages | `MISC/cobalt57_*_25.root` | early geometry (72×72 NaI, plastic "crystal" layer); stage names confirm the adder → blurring → spblurring → thresholder → upholder chain |

Manufacturer values found in the Siemens specification documents of
`Gate_Validation.zip` (comparison only): PET peak absolute sensitivity
≥ 10 % (250-750 keV, 4.1 ns), energy resolution ≤ 18 %, timing window
2.808-4.680 ns; SPECT 99mTc energy resolution ≤ 14 %; collimator
sensitivities as in the table above.

## 4. Redistribution

Not committed, pending an explicit decision by the owner: the Siemens
specification/datasheet PDFs and third-party papers in `Gate_Validation.zip`
(vendor and publisher copyright; some pages are marked confidential) and
everything in `Result.zip` (it contains measured scanner data and personal
file names). The numbers quoted above are the minimum needed to document
the comparison.

## 5. Follow-up

1. Q-SENS (owner): confirm that the paper's "214 / 219 cps/MBq at 30 mm
   ROR" should read 25 mm (spreadsheet: 209.5 simulated, 214 manufacturer at
   ROR 25; 160.6 simulated at ROR 30). Notes pointing here were added to
   `PAPER_CROSSCHECK.md`, `B2_spect_sensitivity.md`, `VALIDATION_RESULTS.md`,
   `KNOWN_LIMITATIONS.md` and the README.
2. Add a uniform-cylinder protocol (source block quoted in the archive) and
   compare per-head final counts and projections with the legacy `.proj`.
3. Run the flood configuration and compare count fraction and uniformity.
4. Compare simulated spectra with the legacy histograms and, separately and
   labelled as such, with the measured scanner spectra.
5. PET: obtain `run_NA22_sensitivity*.mac` and its digitizer.
