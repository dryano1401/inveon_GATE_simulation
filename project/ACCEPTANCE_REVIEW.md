# Final acceptance review (scientific architect)

Date: 2026-12-20. Commit reviewed: `a2dbb6d`.

## Verdict: conditionally accepted as a development release (0.1.0.dev0)

The software migration is complete for everything the legacy archive defines and
that can run without missing inputs. **Scientific equivalence with the legacy
GATE 6.1 model or with the scanner is not established** and must not be claimed.
No version tag is created.

## Evidence

| Item | Result |
|---|---|
| Full local suite with the legacy archive (all markers) | 875 passed (at commit `981f08c`; CT subset re-run at `a2dbb6d`: 481 passed) |
| Local suite without the archive | 529 passed, 346 skipped (legacy-only) |
| GitHub Actions `tests` on `a2dbb6d` | success: lint + unit (py3.10, py3.13), Geant4 smoke tests (run 50582240738) |
| GitHub Actions `build` on `a2dbb6d` | success (run 50582240801) |
| `validation` workflow (manual, heavy) | never run |
| Independent review of the PET coincidence sorter against GATE v7.0 source | no discrepancy found in window test, dispatch, waiting list, multiples drop |
| Independent re-runs of tests after each merge | consistent with the engineers' reports |

Legacy-marked tests (346) need the original archive, which is not
redistributed, so CI does not run them.

## Conditions / open scientific issues

1. **PET sensitivity** is above the published GATE 6.1 value (10.5–10.6 % vs
   9.1 % at 250–750 keV; 8.9 % vs 6.6 % at 350–650 keV). Randoms, multiples
   policy, de-excitation and source model are ruled out as the cause; the narrow
   window is strongly sensitive to the energy-summing level. Unexplained.
2. **SPECT sensitivity** is below the published values (1MGP10 108 vs 214
   cps/MBq; 5MWB10 394 vs ≈ 540). Counting before the energy window matches
   5MWB10 (555) but not 1MGP10 (163). Unexplained. The port agrees with
   simple pinhole geometry for the as-written dimensions.
   *Update 2026-12-20:* explained by the development archive — published values
   are pre-threshold singles and 214 belongs to ROR 25 in the original data; the
   port is 3-5 % above the legacy runs (`project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md`).
3. **V-PET-GEOM** not met as originally written (81.1 % vs ≥ 95 %).
4. **Provisional decisions** awaiting the owner: D-004, D-005/D-006, D-010.
   *Update 2026-12-20:* decided by the owner and implemented — D-007 (CT
   detector extent, default `full`), D-017 (CT cone 11.0123°), D-018 (PET
   multiples policy `takeWinnerOfGoods`); D-019 records the terms of use
   ("free for use but must cite"). *Update:* licence BSD-3-Clause chosen
   and the original archive committed (D-019 resolved, D-010 superseded).
5. **Blocked**: SPECT calibration protocols (missing files), legacy-output and
   experimental comparison (no data).
6. **Not implemented**: GATE scatter flags / scatter fraction, legacy text
   adapters for SPECT, V-SPECT-SENS, full-length protocol runs. Windows:
   audited; the CI job (opengate 10.0.3 and 10.1.2) passes the tests and
   smoke simulations, nothing else executed on Windows.
7. **opengate 10.0.3 support** (owner environment): full suite 982 passed,
   2 failed (V-PET-GEOM, V-CT-FLAT default; statistical, see
   VALIDATION_RESULTS "opengate 10.0.3 vs 10.1.2"); 10.1.2: 984 passed.

Items 1 and 2 are the priority: they need either legacy outputs / the exact
macros used for the paper, or a GATE 6.1 run of the shipped macros.
