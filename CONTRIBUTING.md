# Contributing

This project ports a published simulation model. Scientific traceability
matters more than speed; please read `project/SCIENTIFIC_SPECIFICATION.md`
(binding) and `project/DECISION_LOG.md` before changing behaviour.

## Ground rules

1. **As-written first** (specification §0). The default build reproduces the
   legacy macros, including their anomalies (findings `F-*`). Corrections are
   opt-in configuration variants with a `DECISION_LOG.md` entry.
2. **No invented numbers.** Every physical or geometric value comes from the
   specification or from a legacy file, and configs cite it with a
   `provenance` entry `<file>:<line>` (relative to the legacy `inveon/`
   directory). GATE v7.0 defaults used as proxy are marked `gate_v7_proxy`.
3. **The original archive is committed once, unchanged**
   (`legacy/siemens_inveon_gate_model_v1.1.zip`, D-019): never modify it and
   never commit extracted files (`legacy/inveon/`) or anything copied from
   them except small transcribed tables with citations. Do not commit large
   binaries or simulation outputs (`.gitignore` covers the usual ones).
4. **Shared core is frozen after M1.** Changes to `src/inveon/core/` need a
   reason in the pull request and must keep the public API documented in
   `docs/architecture.md` backward compatible. Modality code goes in
   `src/inveon/<modality>/`, `configs/<modality>/` and `tests/`.
5. **Report honestly.** Do not mark a task done or a validation level reached
   unless the tests were run and passed; record executed runs in
   `project/VALIDATION_RESULTS.md` (command, commit, seed, numbers).

## Development setup

```bash
pip install -e ".[dev]"
ruff check . && ruff format --check .
pytest -m "not geant4 and not legacy and not slow"
pytest -m "geant4 and not slow"
```

Test markers: `geant4` (runs opengate/Geant4), `legacy` (needs
`INVEON_LEGACY_DIR`), `slow`. Tests that run Geant4 must use
`start_new_process=True`; Geant4 can be initialised only once per process.

## Adding a modality

* Configuration schema: `src/inveon/<modality>/config.py` calling
  `inveon.core.configuration.register_modality_schema("<modality>", validator)`.
* Simulation: `src/inveon/<modality>/simulation.py` defining a subclass of
  `inveon.core.simulation.BaseSimulation` and exposing it as
  `SIMULATION_CLASS`; the CLI dispatches to it.
* Use `inveon.core.transforms` for all placement/repeater maths and
  `inveon.core.geometry` builders (legacy default material `Vacuum`).

## Commits and pull requests

Conventional commits (`feat(pet): ...`, `fix(core): ...`, `test(spect): ...`,
`docs: ...`). Fill in `.github/pull_request_template.md`, including which
requirements (`PET-`, `SP-`, `CT-`, `SH-`) and tests the change covers.
