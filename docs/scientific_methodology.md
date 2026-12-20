# Scientific methodology

> To be written at **M10** (task I-60). The authoritative description is
> currently `project/SCIENTIFIC_SPECIFICATION.md`, with decisions in
> `project/DECISION_LOG.md` and the test strategy in
> `project/VALIDATION_PLAN.md`.

Principles already in force in the code (specification §0):

1. *As written first*: the default model reproduces the legacy macros,
   including their anomalies; corrections are opt-in and recorded.
2. Legacy defaults not written in the macros are taken from GATE v7.0 source
   (D-002) and marked `[v7.0 proxy]`.
3. Physics cannot be identical to Geant4 9.4 per-process model selection
   (D-003); atomic de-excitation is off by default (D-004, provisional).
4. No claim of legacy or experimental equivalence is made: no reference data
   are available.
