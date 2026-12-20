# Project status

_Last updated: 2026-12-20 — M0–M10 complete locally (version 0.1.0.dev0, unreleased)._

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

Local test state (commit `981f08c`): 875 passed with `INVEON_LEGACY_DIR`;
529 passed, 346 skipped without it. See `VALIDATION_RESULTS.md`.

Blocked: SPECT calibration protocols (missing legacy files); legacy and
experimental equivalence (no reference data); LICENSE (rights unresolved).

Open: see `NEXT_STEPS.md` and `KNOWN_LIMITATIONS.md`.

Nothing has been tagged or released. CI has not run.
