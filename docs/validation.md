# Validation

The plan, with acceptance criteria fixed before any result existed, is
[`project/VALIDATION_PLAN.md`](../project/VALIDATION_PLAN.md). Executed
results — command, seed, commit and verdict — are recorded only in
[`project/VALIDATION_RESULTS.md`](../project/VALIDATION_RESULTS.md).

**Legacy equivalence: not assessed. Experimental equivalence: not assessed.**
No legacy GATE 6.1 outputs or measured data were available; L3/L4 are
blocked (I-92).

## Levels

| Level | Meaning | State |
|---|---|---|
| L0 | data equality (materials, spectra, configuration values vs. legacy lines) | executed, pass |
| L1 | deterministic geometry/ID/maths checks | executed, pass |
| L2 | small Monte Carlo runs against analytic expectations (V-*) | executed for PET, SPECT and CT; see below |
| L3p | comparison with the published values of Lee et al. 2013 | executed, reported (not gated); discrepancies |
| L3 / L4 | legacy-output / measurement equivalence | **not assessed** |

## Summary of L2 / L3p outcomes

* PET: smoke, energy resolution, decay, `Forbid`, IDs, overlaps and the
  dead-time module (V-PET-DT, synthetic) pass. **V-PET-GEOM is not met as
  originally written** (81.1 % of same-event coincidences within 2 mm vs.
  ≥ 95 %; 95.5 % without inter-crystal scatter). Paper sensitivity is
  higher than published (≈ 10.6 % / 8.9 % vs. 9.1 % / 6.6 %).
* SPECT: pinhole projection positions and energy resolution pass;
  V-SPECT-SENS was not evaluated. Paper sensitivity is lower than
  published (1MGP10 ≈ 108 vs. 214 cps/MBq; 5MWB10 ≈ 390 vs. ≈ 540) when the
  windowed counts are used. The original development spreadsheet (supplied
  later) counts singles before the energy threshold; compared that way, and
  with the legacy numbers at the same ROR, the port is 3-5 % above the
  legacy GATE 6.1 runs (`project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md`).
* CT: spectrum, direction, flat field, attenuation, magnification and the
  CT side of the multimodality check pass. Dose output is not validated.

## Diagnostic reports

* [`validation/reports/B1_pet_sensitivity.md`](../validation/reports/B1_pet_sensitivity.md)
  — PET sensitivity variants (source model, readout depth, policies,
  de-excitation). The discrepancy is not explained.
* [`validation/reports/B2_spect_sensitivity.md`](../validation/reports/B2_spect_sensitivity.md)
  — SPECT counts per digitizer stage; the legacy analysis tools. Not explained.
* [`validation/reports/B3_pet_deadtime.md`](../validation/reports/B3_pet_deadtime.md)
  — V-PET-DT on synthetic pulse trains.

Modality details: [PET](pet.md), [SPECT](spect.md), [CT](ct.md),
[multimodality](multimodality.md).

## Re-running

```bash
INVEON_LEGACY_DIR=/path/to/inveon python -m pytest            # all markers
python -m pytest -m "not geant4 and not legacy and not slow"  # fast subset
python validation/reports/pet_sensitivity_diagnostics.py --help
python validation/reports/spect_sensitivity_diagnostics.py --help
python validation/reports/pet_deadtime_check.py
```
