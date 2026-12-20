# B3 — V-PET-DT: PET dead time vs the paralysable model (offline, synthetic)

Date 2026-12-20. Script [`pet_deadtime_check.py`](pet_deadtime_check.py),
default arguments (seed 20261220, 200 000 events per block, four blocks:
head/block 0/0, 0/3, 5/1, 11/2). Code commit `929ae92` plus this script.
A smaller version runs in the test suite
(`tests/unit/test_pet_deadtime_model.py`, 40 000 events per block).

Synthetic Poisson singles (one 511 keV hit per event, independent
exponential inter-arrival times per block, merged in time order) are fed
through the **complete** offline PET singles chain (`SinglesChain`: adder,
readout, blurring, 250-750 keV window, dead time 7 µs paralysable on the
block level, `inveonDigitizer250750_simple.mac:20-22`). Every event passed the
window, so the surviving fraction is `singles / window`. Expected:
`exp(−n·τ)`, `n` = rate per block, `τ` = 7 µs.

Criterion (VALIDATION_PLAN.md, fixed): within 5 %. The plan does not say
whether the 5 % applies to the surviving fraction or to the loss; both
relative deviations were required to be within 5 %.

| n·τ | rate per block (cps) | surviving fraction | exp(−n·τ) | rel. dev. (surviving) | rel. dev. (loss) | verdict |
|---|---|---|---|---|---|---|
| 0.01 | 1 428.6 | 0.99009 ± 0.00011 | 0.99005 | +0.00 % | −0.45 % | pass |
| 0.05 | 7 142.9 | 0.95119 ± 0.00024 | 0.95123 | −0.00 % | +0.07 % | pass |
| 0.10 | 14 285.7 | 0.90493 ± 0.00033 | 0.90484 | +0.01 % | −0.10 % | pass |
| 0.30 | 42 857.1 | 0.74154 ± 0.00049 | 0.74082 | +0.10 % | −0.28 % | pass |
| 0.50 | 71 428.6 | 0.60729 ± 0.00055 | 0.60653 | +0.13 % | −0.19 % | pass |
| 1.00 | 142 857.1 | 0.36775 ± 0.00054 | 0.36788 | −0.03 % | +0.02 % | pass |
| 2.00 | 285 714.3 | 0.13570 ± 0.00038 | 0.13534 | +0.27 % | −0.04 % | pass |

**Verdict: pass** for the offline dead-time element and chain with synthetic
input. **Scope:** this does not test dead-time loss *versus activity* in a
Geant4 simulation (singles rates per block from a phantom at several
activities); such a run was not executed. Inter-crystal scatter (several
pulses per event in one head) and the per-block rates of a real acquisition
are therefore not covered.
