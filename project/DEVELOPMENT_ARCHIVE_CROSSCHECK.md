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

*Update (§10, B5):* the 350-650 keV split macros were found in an older
package and reproduced: the port gives 4.64 % (archived geometry and
digitizer), below the published 6.6 %; still not explained.

## 3. Other legacy numbers now available as references

Not yet compared with the port unless stated.

| Quantity | Legacy value | Source in `Result.zip` | Port status |
|---|---|---|---|
| 99mTc energy resolution, ROR 30 | 14.53 % (1MGP10), 14.44 % (5MWB10); FWHM from 129.47-149.82 keV | validation xlsx | matches (within 1 %, earlier check) |
| Flood, no collimator, ROR 360, 99mTc 20 µCi, 10 h | 331 676 779 "hits" of 2.664e10 emissions (1.245 %); integral uniformity 5.78 % / 5.77 % unfiltered, 2.11 % published | validation xlsx; `SPECT/T99M_flood_10h/*.proj` (68×68) | config exists, not run |
| Uniform cylinder (r 12.8 mm, half-z 25.4 mm, 200 µCi, 60 × 45 s, ROR 30) | final counts per head 610 255 / 611 300 (1MGP10), 2 312 942 / 2 310 911 (5MWB10), per-projection lists | `SPECT/T99M_*_uniform*/**.proj(.stat)` | compared (summary counts), §6: port / legacy 1.226 (1MGP10), 1.081 (5MWB10) |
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
2. ~~Add a uniform-cylinder protocol and compare per-head final counts~~
   done for the totals (§6); the per-projection comparison with the legacy
   `.proj` is not done (uneven legacy projections, see §6).
3. Run the flood configuration and compare count fraction and uniformity.
4. Compare simulated spectra with the legacy histograms and, separately and
   labelled as such, with the measured scanner spectra.
5. PET: obtain `run_NA22_sensitivity*.mac` and its digitizer.

## 6. Uniform cylinder

**Source.** `SPECT/T99M_UNIFORM_CYLINDER_SPECIFICATION.DOC` quotes the GPS
block ("Actual Macro"): `addSource T99M`, `setActivity 0.00020 Ci`
(200 µCi = 7.4 MBq), `gps/particle gamma`, `energytype Mono`,
`monoenergy 140 keV`, `type Volume`, `shape Cylinder`, `radius 1.28 cm`,
`centre 0. 0. 0. cm`, `halfz 2.54 cm`, `angtype iso`. The document's inline
comments say "5.08cm height and radius 2.56cm"; 2.56 cm is the diameter of
the commanded radius, and the commands are used. The block attaches the
source to no phantom, and no phantom macro of that run is archived:
**assumption — the source is in air.**

**Configurations.** `configs/spect/paper/uniform_cylinder_1MGP10_ror30.yaml`
and `..._5MWB10_ror30.yaml`, labelled ARCHIVE-RECONSTRUCTED (development
archive, not a shipped legacy macro and not the paper). Source
`paper_sources: [tc99m_uniform_cylinder]`
(`inveon.phantoms.spect_phantoms.ARCHIVE_TC99M_UNIFORM_CYLINDER`), built by
the legacy GPS code path (`Volume`/`Cylinder`, axis z, `halfz` = half-length;
a unit test checks it against the interpreted block). Acquisition: 60 views
× 45 s over 360° (heads orbit 6°/45 s, as the GateLab protocol), ROR 30,
template head lines, `T99M_digitizersp20.mac` (126-154 keV),
`atomic_deexcitation: legacy_off`.

**Legacy reference.** `SPECT/T99M_1MGP10_30_uniformcylinder_200_smaller/1MGP10.proj.stat`
and `SPECT/T99M_5MWB10_30_uniform_cylinder_200_smaller/5MWB10.proj.stat`:
"Total events seen by Detector" 610 255 / 611 300 (1MGP10) and
2 312 942 / 2 310 911 (5MWB10), 60 projections per detector; the `.proj`
files (68 × 68 × 120, `<u4`) sum to the same totals. The per-projection
counts are uneven: three to four plateaus per detector (1MGP10 about 8 700-9 300,
10 500-11 400 and 13 700-14 100 counts per view; 5MWB10 about 30 500-31 500,
35 700-36 500, 37 300-38 900 and 60 500-61 500), which a rotationally
symmetric source on the rotation axis should not produce. The cause is not
known (restarted runs with different settings are one possibility), so
**only the totals are compared**.

**Port run.** Full 60-view geometry, but 0.45 s per view instead of 45 s
(27 s × 7.4 MBq ≈ 2.0e8 primaries per collimator; orbit speed rescaled so
that each view keeps its 6° angle), one thread each, opengate 10.1.2,
`validation/reports/spect_count_summary.py --slice-s 0.45`, seeds 20261221
(1MGP10) and 20261222 (5MWB10), 1.998e8 expected primaries each
(199 797 298 and 199 833 436 generated). Port head 0 is compared with legacy
"Detector 1" (assumed correspondence; the totals of the two heads agree to
1-2 % in both codes, so the assignment hardly matters).

| Collimator | Head | Port final counts (primaries) | Port cps/MBq | Legacy cps/MBq (60 × 45 s, 7.4 MBq) | Port / legacy |
|---|---|---|---|---|---|
| 1MGP10 | 0 | 7 549 (1.998e8) | 37.78 ± 0.43 | 30.543 ± 0.039 | 1.237 ± 0.014 |
| 1MGP10 | 1 | 7 421 | 37.14 ± 0.43 | 30.596 ± 0.039 | 1.214 ± 0.014 |
| 1MGP10 | both | 14 970 | 74.92 ± 0.61 | 61.139 ± 0.055 | **1.226 ± 0.010** |
| 5MWB10 | 0 | 24 934 (1.998e8) | 124.79 ± 0.79 | 115.763 ± 0.076 | 1.078 ± 0.007 |
| 5MWB10 | 1 | 25 030 | 125.28 ± 0.79 | 115.661 ± 0.076 | 1.083 ± 0.007 |
| 5MWB10 | both | 49 964 | 250.07 ± 1.12 | 231.424 ± 0.108 | **1.081 ± 0.005** |

Errors are Poisson on both counts. Port pre-window singles
(`Singles_spblurring`, both heads): 112.65 ± 0.75 (1MGP10) and
347.5 ± 1.3 (5MWB10) cps/MBq; window acceptance 0.665 / 0.720.

**Reading.** The port is **23 % (1MGP10) and 8 % (5MWB10) above** the
legacy totals, many σ, larger than the 3-5 % found for the point-like
sensitivity source (§1). This is a summary-count comparison of a
reconstructed protocol: not an event-level equivalence test, not an
experimental comparison, and nothing was tuned. Candidate causes, none
tested: the unexplained legacy plateaus (the port's per-head rate lies
inside the range spanned by the legacy plateaus for 1MGP10, about 26-42 cps/MBq
per view-equivalent); an attenuating phantom or a different source in the
legacy run (the in-air assumption); the Geant4 9.4 → 11 physics changes
named in §1. Shortening the views from 45 s to 0.45 s changes only the
statistics of the port (no dead time or pile-up is modelled and the source
does not decay); the legacy run may have had count-rate effects.

**Other content found.** The sibling directories without the `_smaller`
suffix (`T99M_1MGP10_30_uniformcylinder_200/T99M_1MGP10_30_uniform_200.proj`,
`T99M_5MWB10_30_uniform_cylinder_200/run_T99m_5MWB10_30_uniform_200.proj`)
have no `.stat` and a different encoding: read as `<u4` every value is a
multiple of 256; divided by 256 they total 658 640 / 658 862 and
2 212 735 / 2 210 669 per head. Their source block is not documented (the
suffix suggests the quoted r = 1.28 cm block is the "smaller" cylinder and
these runs used another one). This decoding is a guess and these runs are
not compared.

## 7. `Roque.zip` — a later experiment built on the legacy model

Supplied 2026-12-20, SHA-256
`8cdb2b32c5e749ec70b70c34c1972313f679d501fb975c35b829528ba86d87b9`.
16 files (41 kB): one self-contained GATE macro set `GATETEST/` (also as
`GATETEST.tar.gz`), **no output data**. Not committed (same reasoning as
section 4). Read only; nothing was executed.

What it is: a PET run of 300 s in 0.1 s slices with a 22Na point source
(310.69 kBq) inside a 15 mm Plastic box in a half-cylinder Plastic phantom
(r 31.5 mm, 137 mm long), prepared for moving sources (the header calls it
"MPTwoApproachingSources"; the motion macros reference volumes
`plasticShaft` and `Na22_2` that are not defined in this set, and
`volumePlacement2.mac` / `volumeVelocities2.mac` are not executed by
`Sources2.mac`). Output: ASCII coincidences only.

Compared with the shipped v1.1 model:

| Item | `GATETEST` | Shipped v1.1 | Port |
|---|---|---|---|
| Scanner geometry (`Geometry.mac`) | identical to `PET/mac/inveonPET.mac` lines 18-204 apart from the material-database path and world visibility; no bed, no phantom include | — | implemented |
| `GateMaterials.db` | byte-identical to `PET/data/GateMaterials.db` (after line endings) | — | implemented |
| Physics | shipped `physics.mac` **plus** `/gate/physics/addPhysicsList QGSP_BERT_EMV` | process-by-process list only | not supported (reference list not mapped) |
| Energy blurring | `crystalblurring`: resolution drawn uniformly in 0.15-0.35 per pulse, reference 511 keV, **QE 0.85** (GATE sets the pulse energy to 0 with probability 0.15) | `blurring` 0.146 at 511 keV | `crystalblurring` not implemented |
| Energy window | 425-625 keV | 250-750 / 350-650 keV | configurable |
| Coincidence window | 3.438 ns | 3.432 ns | configurable |
| Multiples policy | `killAll` | not set (GATE default) | `killAll` not implemented |
| Source | `e+` with `UserSpectrum` energy file (22Na β+ spectrum, 0-0.2155 MeV), `setType backtoback` on the same source, forced half-life 8.227e7 s, theta fixed at 90° | back-to-back or ion sources | `UserSpectrum` e+ source not implemented |
| Engine / seed | MersenneTwister, `auto` | JamesRandom | n/a |

Consequences:

* It is independent confirmation that the shipped v1.1 PET geometry and
  material file were the ones in use after publication.
* It cannot be reproduced by the port today: `crystalblurring` with QE,
  the `killAll` policy and the `UserSpectrum` positron source are GATE
  features that the shipped v1.1 macros never use and that were therefore
  not ported. Porting them is an extension of scope (decision for the
  owner), not a missing piece of the v1.1 migration.
* PET sensitivity (section 2): a crystal quantum-efficiency factor is the
  kind of digitizer element that lowers coincidence sensitivity without
  touching geometry. Arithmetic check against B1 only, no simulation: a QE
  of 0.85 scales coincidences by 0.7225, giving 10.60 → 7.66 % (published
  9.1 %) and 8.94 → 6.46 % (published 6.6 %). Matching each published
  value separately needs QE ≈ 0.93 and ≈ 0.86, so one QE alone does not
  explain both windows, and nothing in the archives shows that the
  published runs used `crystalblurring`. Recorded as an untested
  hypothesis; the published-run macros are still what is needed.

## 8. `dual isotope.zip` — I-123 / I-125 dual-isotope study

Supplied 2026-12-20, SHA-256
`5c521dc92175156c34afd98fd65b747148571b13685eba720ee12839c2e962c2`.
124 files, 280 MB. Not committed (manuscript drafts, reviewer
correspondence, reconstructed images, a CT scan; section 4 applies).
Content: drafts of the dual-isotope manuscript ("GATE Validation of
Standard Dual Energy Corrections in Small Animal SPECT-CT", which cites the
model paper), 51 legacy projection files (`.raw`, 68×68×(60 views × 2
heads), 32-bit unsigned) for I-123, I-125 and mixed I-125/I-123 runs with
1MGP10 and 5MWB10, in several energy windows (15-25, 25-45, 45-55,
127-143, 143-175, 175-191 keV), four `.stat` count files, one
`simulation_configuration.txt`, isotope line tables, two reconstructed
volumes. **No GATE macros.**

Documented legacy runs (1MGP10, ROR 30, 60 × 45 s, "200 micro-curie
eppendorph I123", no phantom) and their totals:

| Run | Window | Counts head 1 / head 2 | cps/MBq, both heads (7.4 MBq, 2700 s) |
|---|---|---|---|
| `output_1` | LO | 136 164 / 136 151 | 13.63 |
| `output_2` | HI | 722 940 / 720 190 | 72.23 |
| `output_4` (windows + plastic + carbon bed) | HI | 732 249 / 732 648 | 73.32 |
| `I125_NOATTEN` (activity not documented) | 25-45 keV | 851 974 / 850 520 | 85.21 if 7.4 MBq |

Legacy low/high ratio for I-123 without medium: 0.189.

Port, shipped macros only (`validation/reports/spect_count_summary.py`,
`configs/spect/combos/1MGP10_i123hist_i123{lo,hi}.yaml` and
`1MGP10_i125hist_i125dig.yaml`, static heads, ≈ 2.0e8 primaries each,
seeds 20261231-20261234, opengate 10.1.2, code `232e7eb`):

| Configuration | De-excitation | Before window | Final | 
|---|---|---|---|
| I-123 hist, HI digitizer (147.87-170.13 keV, 7.9 %) | legacy_off | 289.6 ± 1.2 | 105.6 ± 0.7 |
| I-123 hist, LO digitizer (25-45 keV, 14 % at 159 keV) | legacy_off | 286.4 ± 1.2 | 25.5 ± 0.4 |
| I-123 hist, LO digitizer | on | 294.5 ± 1.2 | 31.2 ± 0.4 |
| I-125 hist, I-125 digitizer (25-45 keV, 44 % at 27 keV) | on | 139.5 ± 0.8 | 97.4 ± 0.7 |

cps/MBq, both heads. Port low/high ratio for I-123: 0.241 ± 0.004
(`legacy_off`), 0.296 ± 0.004 (`on`).

**This is not a like-for-like comparison and no conclusion is drawn from
it.** The port is 46 % (HI) and 87 % (LO, `legacy_off`) above the legacy
totals, far more than in sections 1 and 6, and the evidence is that the
archived runs did not use the shipped source and digitizer macros:

* the manuscript describes other settings than the shipped macros: I-123
  lines 528 keV (1.1 %), 159 keV (48.4 %), 31 keV (9.3 %), 27.5 keV
  (41.1 %) against the shipped `I123_hist.mac` (159 keV weight 0.83 of
  ≈ 0.98); high window 148-170 keV with 11 % blurring (shipped 7.9 %); low
  window 25-45 keV with 28 % blurring (shipped LO digitizer 14 % at
  159 keV; `I125_digitizer.mac` carries the comment "changed from 28 to
  44");
* the manuscript uses ROR 25 for the MGP collimator, the configuration
  file ROR 30;
* "eppendorph" source: the shipped `I123_hist.mac` is a 3.91 mm water
  sphere; an Eppendorf-tube source is not in the v1.1 archive.

Relevant to decision D-020: the I-123 low-window count depends on the
de-excitation setting by 23 % (31.2 vs 25.5), confirming the earlier
low-statistics measurement. The legacy ratio (0.189) is below both port
values, so this archive does not tell which setting is closer to legacy.

What would make these data usable as a reference: the source and digitizer
macros of the dual-isotope runs (in particular `output_1`/`output_2`).

## 9. `v1.1.zip` — second copy of the release

Supplied 2026-12-20, SHA-256
`ccf44b48cd1d2326e98cf010ea2448c33b21c71639bba11f839c1d7b51437f71`.
Contains `inveon_v1.1.zip` — byte-identical to the archive this migration
was built from and that is committed under `legacy/` (SHA-256
`51ccae99…5dfa`) — plus `inveon_v1.1b.zip`, its two members unpacked
(`gate.zip`, `gate_no_executable.zip`) and the same `README.docx` three
times. `gate.zip` unpacks to the same 143 files as the working tree, all
hashes equal. `gate_no_executable.zip` (the "b" release) is the same tree
without the 8 compiled utilities and 5 macOS resource-fork files, plus 8
`.DS_Store` files; the 130 files in common are identical. **No macro
differs; there is no additional digitizer information.**

## 10. `siemens_inveon_gate_model.zip` — older package with the Na-22 sensitivity run macros

Supplied 2026-12-20, SHA-256
`5b7a554f885f2662ffe07777d314fecb055927a9c1034c1ce416e75a6d2cf033`
(`inveon.zip` dated 20 Aug 2013 + `README.pdf` dated 6 Jul 2013). Not
committed yet (owner decision pending). 158 files; compared with v1.1:
123 identical, 2 differ, 18 only in v1.1 (the Eppendorf voxel phantom and
its macros, utility sources), 33 only here.

Differences that matter:

* `PET/mac/inveonDigitizer250750_simple.mac`: delay offset 435 ns
  (v1.1: 535 ns). Nothing else.
* `PET/mac/inveonPET.mac` is an **earlier geometry** (header "Created
  02/24/12"): no tungsten end shields, head/block 10 mm deep (v1.1 20 mm),
  no lead backing, no light guides, crystal pitch 1.59 mm without gaps
  (v1.1 1.6 mm), block pitch 31.8 mm (v1.1 32 mm), no bed. Same ring
  (R 80.5-90.5 mm), same 16 × 4 × 20 × 20 layout.
* **`PET/mac/.Gate/run_NA22_sensitivity{,1,2}/`**: three sets of ten
  cluster-split macros (GATE job splitter output, fully expanded, dated
  17-19 July 2012; the sets differ only in the seeds) of the Na-22
  sensitivity run, 350-650 keV. This is the first primary evidence of how
  the PET sensitivity was simulated:

| Item | Archived Na-22 sensitivity macro | What the port's paper configuration assumed |
|---|---|---|
| Source | `gps/particle ion`, `ion 11 22 0 0`, point at the origin, 20 µCi, forced half-life 9.8468e8 s, **attached to nothing: in world air, no cube** | back-to-back 511 keV point in a 10 mm Plastic cube, 2e4 Bq |
| Geometry | the early geometry above | v1.1 geometry |
| Digitizer | adder, readout depth 1, blurring 14.6 % at 511 keV, 350-650 keV, **dead time 3 µs paralysable on `block`**, window 3.432 ns, delay 10 ns at 500 ns, `finalCoinc` chain | v1.1 simple digitizer, no dead time at 2e4 Bq |
| Physics | standard photoelectric/Compton, Penelope Rayleigh, e± ionisation/bremsstrahlung/msc, annihilation, radioactive decay | option4 |
| Time | 5 s split into ten 0.5 s jobs ("ran ten times") | 10-50 s |

A 250-750 keV version is not archived. The validation spreadsheet's PET row
(350-650 keV, 740 kBq, 5 s, 20 799 counts) carries the parameters of this
run.

### Probe (port, v1.1 geometry, source as archived)

One run, not a reproduction of the archived macro: v1.1 geometry and v1.1
digitizer **including its 7 µs paralysable block dead time**
(`inveonDigitizer250750_simple.mac:19-22`, the schema default inherited
from `configs/pet/paper/sensitivity_250_750.yaml`; delay 37 ns at 535 ns),
but the source as archived (opengate `ion 11 22` point source in
air, **no cube**, 740 kBq), 1.35 s = 998 732 decays, seed 20261240,
opengate 10.1.2, code `3a82fcf`
(`validation/reports/pet_sensitivity_diagnostics.py` machinery).
Coincidences per decay, `takeWinnerOfGoods`, 7 µs dead time (at 740 kBq it
removes ≈ 9 % of the prompts at 250-750 keV, see the B5 reconciliation):

| Readout level | 250-750 keV | 350-650 keV | ratio |
|---|---|---|---|
| head (as shipped, depth 1) | 8.84 ± 0.03 % | 5.82 ± 0.02 % | 0.659 |
| block | 9.06 ± 0.03 % | 5.88 ± 0.02 % | 0.649 |
| published (GATE 6.1) | 9.1 ± 0.2 % | 6.6 ± 0.3 % | 0.725 |
| port, back-to-back in Plastic cube (B1) | 10.60 % | 8.94 % | 0.843 |
| port, Na-22 ion in Plastic cube (B1) | 10.84 % | 8.56 % | 0.790 |

Reading: with the source modelled as in the archived macro — a bare Na-22
ion in air, so that positrons leave the centre and annihilate in scanner
material — the port's 250-750 keV sensitivity agrees with the published
value within the published error, and the 350-650 keV value moves from
+2.3 % absolute to −0.8 % absolute. **The source model, not the detector
model, was the main cause of B1.** The remaining 350-650 keV difference is
not explained; the archived run used the early geometry (no lead backing,
no shields, no light guides) and a 3 µs block dead time instead of the
probe's 7 µs; none of the early-geometry features is in this probe. *Correction
(B5 reconciliation):* the probe numbers include the 7 µs dead time; without
dead time the same hits give 9.67 % / 6.25 % (takeWinnerOfGoods), with 3 µs
9.31 % / 6.06 %, in agreement with B5 case (c). Next step: reproduce the archived macro itself (early
geometry, dead time, both windows) — done, see "Reproduction of the
archived macro (B5)" below: the result is lower, not closer.

Note for users: a bare positron emitter in air is not a physical model of
the NEMA Na-22 source in its acrylic cube. With the cube, the same port
gives 10.6-10.8 % / 8.6-8.9 %. Which of the two the published 9.1 % / 6.6 %
should be compared with was a question for the authors (Q-PETSRC).
**Answered 2026-12-21 (D-021):** the owner recalls a bare source in air,
so the published values are compared with the bare-source runs.

### Reproduction of the archived macro (B5)

`validation/reports/B5_pet_archived_na22_sensitivity.md`. The port can now
build the archived early geometry (opt-in `pet.geometry_variant:
archive_2012_07`, every dimension cited to the macro line; default `v1_1`
unchanged) and an `ion 11 22` source;
`configs/pet/paper/archive_na22_sensitivity_350_650.yaml`
(ARCHIVE-RECONSTRUCTED) reproduces the macro (source in air, 740 kBq, 5 s,
3 µs paralysable block dead time, 350-650 keV, delay 10 ns at 500 ns,
`finalCoinc`; multiples policy = GATE default `keepIfAllAreGoods`, as the
macro sets none); `…_250_750.yaml` is an extrapolation (no 250-750 macro
is archived). Run as ten independent 0.5 s splits (seeds 2012071700-09 and
2012071710-19), 3.70e6 decays per geometry, opengate 10.1.2. Prompts per
decay (Poisson error; ten-split SD in brackets):

| Case | 350-650 keV (archived) | 250-750 keV (extrapolation) |
|---|---|---|
| (a) archive geometry, archived digitizer, 3 µs, keepIfAll | **4.639 ± 0.011 %** (0.022) | 7.244 ± 0.014 % (0.040) |
| (a) same, takeWinnerOfGoods | 4.935 ± 0.012 % (0.020) | 8.290 ± 0.015 % (0.039) |
| (b) archive geometry, no dead time, keepIfAll | 4.756 ± 0.011 % | 7.474 ± 0.014 % |
| (c) v1.1 geometry, same source/digitizer, keepIfAll | 5.791 ± 0.013 % | 8.366 ± 0.015 % |
| (c) same, takeWinnerOfGoods | 6.082 ± 0.013 % | 9.324 ± 0.016 % |
| published GATE 6.1 | 6.6 ± 0.3 % | 9.1 ± 0.2 % |

Per positron = ÷ 0.9. `finalCoinc` = prompts + delayed (delayed 1.0 % of
the prompts). **Port vs published: the reproduced archived run is 2.0 %
absolute (30 %) below the published 350-650 keV value; not explained.**
The archived early geometry gives 20 % fewer coincidences than v1.1 with
the same bare source; a one-split diagnostic shows that the v1.1 `BED`
alone accounts for part of that (positrons of the bare source annihilate on
nearby material). The spreadsheet's 20 799 counts are of the size of the
prompts of one 0.5 s split (port: 17 033-17 239 archive geometry,
21 207-21 759 v1.1), not of the 5 s total (171 647-345 123); read per split
it would be 5.62 % per decay. Hypothesis, not confirmed.
