# validation/reports

Diagnostic reports written during integration (M9). Each report states the
command, seed, commit and statistics; the scripts are small and re-runnable.
No outputs are committed (they are written to the directory given on the
command line). Nothing in these reports is an acceptance gate unless it says
so (only B3 has a fixed criterion, V-PET-DT).

| Report | Script | Topic |
|---|---|---|
| [B1_pet_sensitivity.md](B1_pet_sensitivity.md) | [pet_sensitivity_diagnostics.py](pet_sensitivity_diagnostics.py) | PET paper sensitivity: Na-22 source, normalisation, readout level, de-excitation, singles spectrum |
| [B2_spect_sensitivity.md](B2_spect_sensitivity.md) | [spect_sensitivity_diagnostics.py](spect_sensitivity_diagnostics.py) | SPECT paper sensitivity per digitizer stage; legacy projection-tool input |
| [B3_pet_deadtime.md](B3_pet_deadtime.md) | [pet_deadtime_check.py](pet_deadtime_check.py) | V-PET-DT (offline, synthetic input) |

Summary and verdicts: `project/VALIDATION_RESULTS.md`.
