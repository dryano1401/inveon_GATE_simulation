# Project status

_Last updated: 2026-12-20 — M0–M10 complete locally (version 0.1.0.dev0, unreleased); owner-decided defaults D-007, D-017, D-018 implemented._

| Phase / milestone | State |
|---|---|
| Phase 1 — inventory, specification, migration matrix, validation plan | **complete** |
| M0 repository and environment | **complete** (CI defined, not executed) |
| M1 shared core | **complete** |
| M2–M3 PET | **complete** (V-PET-GEOM not met as originally written) |
| M4–M5 SPECT | **complete** (calibration / `inveonSPECT` protocols blocked, I-91) |
| M6–M7 CT | **complete** (dose output not validated) |
| M8 multimodality | **complete** |
| M9 validation (L0–L2, L3p reported) | **complete**; PET and SPECT paper sensitivities discrepant |
| M10 documentation and packaging | **complete** (build + twine checked locally) |

Local test state (commit `b70eb23`, owner-decided defaults D-007/D-017/D-018):
886 passed with `INVEON_LEGACY_DIR`; 533 passed, 353 skipped without it
(earlier, `981f08c`: 875; 529 + 346 skipped). See `VALIDATION_RESULTS.md`.

Owner decisions of 2026-12-20 implemented: CT default detector extent `full`
(D-007) and cone 11.0123° (D-017), PET default multiples policy
`takeWinnerOfGoods` (D-018), with the shipped-macro values in
`configs/{ct,pet}/as_shipped.yaml`; terms of use "free for use but must cite"
(D-019) recorded in the README. See `VALIDATION_RESULTS.md` for the re-runs.

Blocked: SPECT calibration protocols (missing legacy files); legacy and
experimental equivalence (no reference data). Pending: formal licence text
(no LICENSE file until it is chosen, D-019).

Open: see `NEXT_STEPS.md` and `KNOWN_LIMITATIONS.md`.

Nothing has been tagged or released. CI has not run.
