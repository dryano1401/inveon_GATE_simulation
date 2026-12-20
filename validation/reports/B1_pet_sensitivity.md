# B1 — PET paper-sensitivity discrepancy: diagnostics

Date 2026-12-20. Reported findings, **nothing tuned**; the paper comparison is
not an acceptance gate (D-016). Legacy equivalence and experimental
equivalence are **not assessed**.

## Question

The port gives a higher absolute sensitivity than the published GATE 6.1
simulation (Lee, Gregor, Osborne, *Mol Imaging* 2013;12(7):434-445, Table 1):

| Window | Published simulation | Published empirical | Port (PET handoff, 2e5 decays) |
|---|---|---|---|
| 250-750 keV | 9.1 ± 0.2 % | 9.32 % | 10.49-10.63 % |
| 350-650 keV | 6.6 ± 0.3 % | 6.72 % | 8.84-8.94 % |
| ratio 350-650 / 250-750 | 0.725 | 0.721 | 0.84 |

What the paper states about the measurement (p. 436, "PET Model Validation"):
"The system sensitivity, defined as the number of coincidence events detected
per unit of radioactive concentration, was measured with a ²²Na point source
according to the NEMA NU-4 standard … A ²²Na point source with a nominal size
of 0.3 mm was embedded in an acrylic cube that was 10.0 mm wide on all sides …
The ²²Na point source of 20 µCi was scanned until 10,000 true coincidences had
been acquired. Standard deviations of the simulated data were obtained by
repeating each simulation 10 times." It does not say whether the simulated
value is per decay, per positron, or branching-corrected, and it does not say
how the simulated source was modelled.

## Method

Script: [`pet_sensitivity_diagnostics.py`](pet_sensitivity_diagnostics.py)
(`run VARIANT OUT --seed S --duration-s 50`, then `analyse OUT`).
Configuration: `configs/pet/paper/sensitivity_250_750.yaml` (10 mm `Plastic`
= PMMA cube at the centre, 2e4 Bq), duration overridden to 50 s → ≈ 1e6
decays per variant, one thread, seed **20261220** for all three Geant4 runs.
Code: commit `929ae92` (`src/` identical to `95c8248`) plus the diagnostic
script committed with this report. Wall time 18.7 s (baseline), 74.6 s
(Na-22), 18.4 s (de-excitation on).

Geant4 variants:

* **baseline** — committed config: opengate `back_to_back` 511 keV pairs, no
  positron range, no 1274.5 keV gamma, `atomic_deexcitation: legacy_off`.
* **na22** — opengate `GenericSource` with `particle = "ion 11 22"`, kinetic
  energy 0, `user_particle_life_time = 0` (each nucleus decays at its event
  time; otherwise the ²²Na mean life of 3.75 y would be added to every event
  time), `physics_manager.enable_decay = True` (adds `G4DecayPhysics` and
  `G4RadioactiveDecayPhysics`). Branching, positron spectrum and the
  1274.537 keV de-excitation gamma come from Geant4's own decay data
  (`RadioactiveDecay6.1.2/z11.a22`: β+ 89.959 %, K/L/M EC 9.26/0.77/0.01 %,
  99.94 % of decays to the 1274.537 keV level). The positron range in PMMA
  is simulated. Positrons were counted with
  `SimulationStatisticsActor.track_types_flag`: **904 568 e+ in 1 002 273
  decays (0.9025)**; this count also includes any e+ from pair production
  by the 1274.5 keV gamma (not separated).
* **dex_on** — baseline with `physics.atomic_deexcitation: on`.

Offline variants (same hits file and blurring seed `[seed, 0x50455433]` for
each Geant4 run): readout summing level `head` (as written, GATE depth 1),
`block` and `crystal` (no readout), each with the GATE v7.0 running-sum winner
rule inside the group; windows 250-750 / 350-650 keV; multiples policy
`takeWinnerOfGoods` (paper) and `keepIfAllAreGoods` (archive default). The
`head` rows reproduce the official PET chain exactly (2e5-decay check with the
handoff seed 20130701: identical counts, e.g. 20 985 / 199 994 = 10.493 %).

Uncertainties: binomial `sqrt(p(1-p)/N)`, N = decays (or positrons). Randoms:
delayed-window counts were 30-106 per configuration (< 0.1 % of prompts).
Prompts formed by singles of two different events: ≤ 10 per configuration.

## (a, b, c, e) Sensitivity, `takeWinnerOfGoods`, readout as written (head)

| Variant | Decays | 250-750 keV | 350-650 keV | ratio |
|---|---|---|---|---|
| (a) baseline, per decay (= per annihilation pair) | 998 226 | **10.604 ± 0.031 %** | **8.936 ± 0.029 %** | 0.843 |
| (b) Na-22, per decay | 1 002 273 | 10.839 ± 0.031 % | 8.558 ± 0.028 % | 0.790 |
| (c) Na-22, per positron | 904 568 e+ | 12.010 ± 0.034 % | 9.482 ± 0.031 % | 0.790 |
| (e) de-excitation `on`, per decay | 998 443 | 10.627 ± 0.031 % | 8.953 ± 0.029 % | 0.843 |
| published simulation | | 9.1 ± 0.2 % | 6.6 ± 0.3 % | 0.725 |
| published empirical | | 9.32 % | 6.72 % | 0.721 |

`keepIfAllAreGoods` (archive default), head readout: baseline 10.533 / 8.936 %;
Na-22 per decay 10.153 / 8.268 % (ratio 0.814); de-excitation on 10.559 /
8.953 %.

## (d) Readout summing level (pure diagnostic; as written = head)

Per decay, `takeWinnerOfGoods` (`keepIfAllAreGoods` in brackets):

| Variant | Level | 250-750 keV | 350-650 keV | ratio |
|---|---|---|---|---|
| baseline | head (as written) | 10.604 ± 0.031 (10.533) | 8.936 ± 0.029 (8.936) | 0.843 (0.848) |
| baseline | block | 10.566 ± 0.031 (10.458) | 8.619 ± 0.028 (8.619) | 0.816 (0.824) |
| baseline | crystal | 9.451 ± 0.029 (9.369) | 4.402 ± 0.021 (4.402) | 0.466 (0.470) |
| Na-22 | head | 10.839 ± 0.031 (10.153) | 8.558 ± 0.028 (8.268) | 0.790 (0.814) |
| Na-22 | block | 11.032 ± 0.031 (10.175) | 8.463 ± 0.028 (8.136) | 0.767 (0.800) |
| Na-22 | crystal | 10.821 ± 0.031 (9.765) | 4.967 ± 0.022 (4.718) | 0.459 (0.483) |
| de-exc. on | head | 10.627 ± 0.031 (10.559) | 8.953 ± 0.029 (8.953) | 0.843 (0.848) |
| de-exc. on | block | 10.577 ± 0.031 (10.464) | 8.615 ± 0.028 (8.615) | 0.815 (0.823) |
| de-exc. on | crystal | 9.462 ± 0.029 (9.375) | 4.393 ± 0.021 (4.393) | 0.464 (0.469) |

## (f) Singles energy spectrum (baseline, after readout and blurring, before the window)

| Level | singles | < 250 keV (of all) | 250-350 | 350-650 | 650-750 (fractions of the 250-750 singles) | > 750 keV (of all) |
|---|---|---|---|---|---|---|
| head (as written) | 692 705 | 0.269 | **0.105** | **0.893** | **0.0015** | 0.0001 |
| block | 707 060 | 0.284 | 0.122 | 0.878 | 0.0003 | 0.0000 |
| crystal | 942 477 | 0.484 | 0.347 | 0.653 | 0.0000 | 0.0000 |
| Na-22, head | 841 573 | 0.249 | 0.131 | 0.846 | 0.023 | 0.129 |

(Band edges: 250 ≤ E < 350, 350 ≤ E ≤ 650, 650 < E ≤ 750 keV.)

## What the data support

1. **No single tested variant reproduces both published numbers or their
   ratio.** The largest shift of the 350-650 keV value with the as-written
   readout is the Na-22 source: −0.38 % abs. (8.94 → 8.56 % per decay); it
   remains 2.0 % abs. (≈ 6.5 σ of the published simulation) above 6.6 %, and
   the 250-750 keV value moves *away* from 9.1 % (10.60 → 10.84 %).
2. **Normalisation (c).** Expressing the Na-22 result per positron (Geant4's
   β+ fraction 0.90) *raises* the sensitivity by the factor 1/0.9025, i.e.
   further from the paper. If the published simulated value were
   branching-corrected (NEMA NU-4 convention), the discrepancy would be
   larger, not smaller. A per-decay definition is the one that is closest.
3. **Ratio.** The ratio 350-650 / 250-750 keV is 0.843 (baseline), 0.790
   (Na-22, mostly 1274.5 keV Compton events at 250-750 keV), 0.816 (block
   readout), 0.466 (no readout). The published 0.725 lies between the
   block-level and crystal-level values; it is not reproduced by any tested
   variant. The singles spectrum shows why: with the as-written head readout,
   89 % of the 250-750 keV singles fall in 350-650 keV, so the 350-650 keV
   coincidence sensitivity is close to (0.89)² ≈ 0.80 of the wide-window one.
   A published ratio of 0.725 implies more counts in the 250-350 / 650-750
   bands (≈ 0.85 per single if independent) than the port produces.
4. **Readout level (d).** Summing per crystal (no readout) brings 250-750 keV
   to 9.45 % (closer to 9.1 %) but drops 350-650 keV to 4.40 %, far below
   6.6 %; the block level changes the head-level numbers by < 0.4 % abs.
   This is a diagnostic only; the macro's depth-1 readout is the model as
   written and is not changed.
5. **Atomic de-excitation (e)** has no effect within statistics (+0.02 % abs.).
6. **Multiples policy.** For back-to-back pairs the policy changes 250-750 keV
   by 0.07 % abs.; with Na-22 by 0.69 % abs. (plausibly because the 1274.5 keV gamma adds
   a third single to many events; not analysed further). The paper used `takeWinnerOfGoods`.
7. Randoms and dead time are negligible at 2e4 Bq (delayed < 0.1 % of
   prompts), so they cannot explain the difference at this activity. The
   paper's 20 µCi (0.74 MBq) source was not simulated here.

Not explained by these data. Candidate causes that were **not** tested: the
energy-resolution model (port: inverse-square law, R = 14.6 % at 511 keV; the
narrow-window value depends directly on it), crystal light yield/energy
response differences, the LSO physics list (D-003: Geant4 11.4
`G4EmStandardPhysics_option4` vs GATE 6.1 / Geant4 9.4 standard models), the
0.3 mm source extent, a different source/cube placement, and the GATE 6.1
digitizer actually used for the published runs (the archive's macro is the
only evidence). The published standard deviations (0.2 / 0.3 %, 10 repeats until 10 000
trues) are about twice the binomial error expected for 10 000 trues at ≈ 9 %
(≈ 0.09 %); the statistical uncertainty of the port's numbers is ≈ 0.03 %.

Uncertainty of these conclusions: the definition of the published simulated
sensitivity (per decay, per positron, branching-corrected) is not stated in
the paper; item 2 only says which definition is closest.
