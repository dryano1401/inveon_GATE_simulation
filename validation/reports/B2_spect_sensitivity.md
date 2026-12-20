# B2 — SPECT paper-sensitivity discrepancy: diagnostics

Date 2026-12-20. Reported findings, **nothing tuned**; not an acceptance gate
(D-016). Legacy equivalence and experimental equivalence are **not assessed**.

> **Update 2026-12-20.** The original development spreadsheet confirms the
> hypothesis below (published values = singles before thresholding) and shows
> that the 214 cps/MBq figure belongs to ROR 25 in the original data. Like for
> like, the port is 3-5 % above the legacy runs: see
> `project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md`.

## Question

After the 126-154 keV window (`T99M_digitizersp20.mac`), the port gave
(SPECT handoff, 5e6 primaries, seed 20131031) 107.1 ± 4.6 cps/MBq (1MGP10,
both heads) and 386.4 ± 8.8 cps/MBq (5MWB10, both heads) at ROR 30, against
the published 214 cps/MBq simulated / 219 measured ("single pinhole",
1MGP10) and ≈ 540 cps/MBq (5MWB10, read off Fig. 8) (Lee, Gregor, Osborne,
*Mol Imaging* 2013;12(7):434-445, p. 441 and Fig. 8). The paper defines
sensitivity as "the number of detected events divided by the number of
emitted/simulated events" (p. 437) and does not state the energy window or
the digitizer stage used for it.

**Hypothesis under test (not assumed):** the published values counted all
detected singles regardless of energy — singles written after energy
blurring and before the window.

## Method

Script [`spect_sensitivity_diagnostics.py`](spect_sensitivity_diagnostics.py):
`configs/spect/paper/paper_sensitivity_{1MGP10,5MWB10}_ror30.yaml`
(paper-reconstructed: 200 µCi = 7.4 MBq Tc-99m in a 3.91 mm water sphere,
both heads stationary, ROR 30), duration overridden to **6.75 s**
(≈ 5.0e7 primaries, 10 × the handoff), one thread. Code commit `929ae92`
plus this script. Every stage tree written by the port is counted per head
(`headID`). Errors are Poisson. Wall time ≈ 215-235 s per run.

* Runs A (as written physics, `atomic_deexcitation: legacy_off`): seed
  **20261221**; 49 960 138 (1MGP10) and 49 955 759 (5MWB10) events.
* Runs B (diagnostic only, `atomic_deexcitation: on`): seed **20261222**;
  49 951 925 and 49 950 333 events.

## Sensitivity per stage (cps/MBq)

Runs A (`legacy_off`):

| Collimator | Stage | head 0 | head 1 | both heads | counts | published |
|---|---|---|---|---|---|---|
| 1MGP10 | `Singles_adder` | 83.1 ± 1.3 | 80.1 ± 1.3 | **163.3 ± 1.8** | 8 155 | 214 (sim.), 219 (meas.) |
| | `Singles_readout` | 83.1 | 80.1 | 163.3 | 8 155 | |
| | `Singles_blurring` | 83.1 | 80.1 | 163.3 | 8 155 | |
| | `Singles_spblurring` | 83.1 | 80.1 | 163.3 | 8 155 | |
| | `Singles_thresholder` (≥ 126 keV) | 57.5 ± 1.1 | 55.9 ± 1.1 | 113.4 ± 1.5 | 5 662 | |
| | `Singles_upholder` / `Singles` (final) | 54.8 ± 1.0 | 53.7 ± 1.0 | **108.4 ± 1.5** | 5 417 | |
| 5MWB10 | `Singles_adder` … `Singles_spblurring` | 279.5 ± 2.4 | 276.0 ± 2.4 | **555.4 ± 3.3** | 27 743 | ≈ 540 (Fig. 8) |
| | `Singles_thresholder` | 207.1 ± 2.0 | 205.6 ± 2.0 | 412.7 ± 2.9 | 20 616 | |
| | `Singles_upholder` / `Singles` (final) | 197.1 ± 2.0 | 196.4 ± 2.0 | **393.5 ± 2.8** | 19 655 | |

Runs B (`atomic_deexcitation: on`, diagnostic):

| Collimator | Stage | head 0 | head 1 | both heads |
|---|---|---|---|---|
| 1MGP10 | adder … spblurring (pre-window) | 85.9 ± 1.3 | 87.6 ± 1.3 | 173.5 ± 1.9 |
| | final (126-154 keV) | 53.0 ± 1.0 | 53.9 ± 1.0 | 106.9 ± 1.5 |
| 5MWB10 | adder … spblurring (pre-window) | 279.5 ± 2.4 | 283.9 ± 2.4 | 563.4 ± 3.4 |
| | final (126-154 keV) | 185.9 ± 1.9 | 189.6 ± 1.9 | 375.5 ± 2.7 |

The adder, readout, blurring and spblurring trees have identical counts:
these stages merge or smear pulses but do not remove any for a single
photon per event (as expected for the `readout setDepth 2` and blurring
modules). The final windowed values reproduce the handoff values (107.1 ± 4.6,
386.4 ± 8.8) within their errors.

## Pre-window energy spectrum (`Singles_spblurring`, runs A)

| Collimator | 0-50 keV | 50-100 | 100-126 | **126-154 (window)** | 154-200 | ≥ 200 | fraction in window |
|---|---|---|---|---|---|---|---|
| 1MGP10 | 700 | 924 | 864 | 5 417 | 245 | 0 | **0.664** (5 417 / 8 155) |
| 5MWB10 | 2 506 | 1 800 | 2 810 | 19 655 | 961 | 0 | **0.708** (19 655 / 27 743) |

Runs B: 0.616 (1MGP10, 5 338 / 8 667), 0.666 (5MWB10, 18 755 / 28 143).

## Which ASCII file did the legacy projection tool consume?

From the legacy archive (read-only, `UTILITY/` and `SPECT/mac/`):

* `UTILITY/GATEMONITOR/mainwindow.cpp:427` — the projection-conversion file
  dialog filters `"Gate ASCII files(*Singles.dat)"`.
* GATE names an ASCII singles file `<base><collection>.dat`
  (`GateToASCII.cc:341`, GATE v7.0 source); the collection name of a pulse
  processor output is built by removing `/` and capitalising
  (`GateVDigiMakerModule.cc:25-41`), so the blurring output is
  `<base>SinglesBlurring.dat` and the final chain output is
  `<base>Singles.dat`. Only the latter matches `*Singles.dat`.
* `mainwindow.cpp:439-500` (`convert`): counts every line by
  `headID/crystalID/pixelID` (column indices from the UI, defaults 6/7/8,
  `mainwindow.ui:657,675,693`); **no energy selection** (the energy column is
  only mentioned in the comment at :482; the Compton-scatter exclusion at
  :487-495 is commented out). Lines with ≤ 15 columns are skipped
  (`mainwindow.cpp:476`, default Compton-detector index 15,
  `mainwindow.ui:736`), i.e. the defaults expect GATE's native ASCII singles
  format.
* The only macros in the archive that enable ASCII output are the
  calibration runs, which write both the blurring and the final singles:
  `SPECT/mac/run_calibration_1MGP10_ROR30_CO57.mac:224-230`
  (`setOutFileSinglesBlurringFlag 1`, `setOutFileSinglesFlag 1`), same in
  `run_calibration_5MWB10_ROR30_CO57.mac:224-230`. The template macros write
  ROOT only (`template_1MGP10.mac:191-197`).
* A second path exists: `UTILITY/root2text/root2ascii.cpp:20,31-33,51,72`
  dumps a ROOT singles tree (default `"Singles"`, selectable on the command
  line) as `E 1 1 1 1 1 headID crystalID pixelID`, and
  `UTILITY/digitizer/thresholder.cpp:14,31` applies an inclusive energy
  window `[lower, upper]` (keV) to that text and writes
  `<file>_<lower>_<upper>_Singles.dat` (matching the dialog filter, but with
  9 columns, which the default column check at `mainwindow.cpp:476` would
  skip unless the UI index fields are changed).

So the archive's tools point to a projection built from a *final* singles
file (`*Singles.dat`), or from an offline-windowed ROOT dump; they do **not**
show that the published sensitivity used the pre-window blurring output.
Which file and window were actually used for the published sensitivity is
not recorded in the archive or the paper.

## What the data support

1. **5MWB10:** the pre-window count (all detected singles, both heads,
   555.4 ± 3.3 cps/MBq; 563.4 ± 3.4 with de-excitation on) is close to the
   ≈ 540 cps/MBq read off Fig. 8 (+3 %; the plot reading itself is uncertain
   by more than that), whereas the windowed value (393.5 ± 2.8) is 27 % low.
   This is **consistent with** the hypothesis for 5MWB10.
2. **1MGP10:** the pre-window count is 163.3 ± 1.8 (both heads) or
   ≈ 82 per head, against 214 / 219. Even counting all detected singles of
   both heads, the port is 24 % below the published value. The hypothesis
   alone does **not** explain the 1MGP10 discrepancy (it removes about half
   of it if "single pinhole" means both heads summed; nothing if it means one
   head).
3. The window keeps 66 % (1MGP10) and 71 % (5MWB10) of the detected singles;
   the different fractions mean a single scale factor cannot map windowed to
   pre-window values for both collimators.
4. Atomic de-excitation (`on`) adds low-energy singles (pre-window +6 %
   1MGP10, +1.4 % 5MWB10) and lowers the 5MWB10 windowed value by 4.6 %
   (393.5 → 375.5, ≈ 4.6 σ), plausibly through iodine K-escape from the
   crystal (not analysed further). It does not close either gap.
5. The legacy tools (above) favour a final-singles input for the projections,
   which argues *against* the hypothesis for the projection workflow; but the
   sensitivity numbers need not have been computed from projections.

Overall: the hypothesis reproduces the 5MWB10 value within the plot-reading
uncertainty, but not the 1MGP10 value; the archive does not establish which
singles the published sensitivities counted. Other candidate causes (not
tested here): the source definition (sphere size and position), the ROR
definition, the published heads at 90°/270° vs the
macros' 0°/180°, collimator penetration/physics-list differences (D-003), and
the GATE 6.1 crystal/pixel geometry used for the published runs.
