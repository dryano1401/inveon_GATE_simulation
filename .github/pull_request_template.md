## Summary

<!-- What changes and why. -->

## Specification and decisions

- Requirements covered (e.g. `PET-2`, `SH-3`):
- Decision-log entries added/affected (`D-xxx`):
- Deviations from the as-written legacy model (must be opt-in):

## Tests

- [ ] `ruff check .` and `ruff format --check .`
- [ ] `pytest -m "not geant4 and not legacy and not slow"`
- [ ] `pytest -m "geant4 and not slow"` (if Geant4 behaviour is touched)
- [ ] `INVEON_LEGACY_DIR=... pytest -m legacy` (if legacy values are cited)

Paste the summary lines of the test runs you actually executed.

## Checklist

- [ ] Every new number cites its source (`file:line`, spec ID or decision)
- [ ] No legacy archive content, large binaries or outputs committed
- [ ] `project/IMPLEMENTATION_TASKS.md` / `VALIDATION_RESULTS.md` updated only with executed results
- [ ] Shared core API unchanged, or the change is documented in `docs/architecture.md`
