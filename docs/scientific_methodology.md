# Scientific methodology

The binding contract is [project/SCIENTIFIC_SPECIFICATION.md](../project/SCIENTIFIC_SPECIFICATION.md);
decisions are in [project/DECISION_LOG.md](../project/DECISION_LOG.md), the test
strategy with fixed acceptance criteria in
[project/VALIDATION_PLAN.md](../project/VALIDATION_PLAN.md), and executed results
only in [project/VALIDATION_RESULTS.md](../project/VALIDATION_RESULTS.md).
This page summarises the principles; the modality pages
([pet.md](pet.md), [spect.md](spect.md), [ct.md](ct.md),
[multimodality.md](multimodality.md)) give the details.

## 1. Sources of truth, in order

1. **The shipped legacy macros (archive v1.1) as written** define the default
   model. Every configuration value carries a `provenance` citation
   (`<legacy file>:<line>`), checked against the archive by
   `inveon validate-config` and the `legacy` tests.
2. **GATE v7.0 source** (no v6 tag is public) is the proxy for defaults and
   algorithms not written in the macros (D-002): digitizer modules, sorter,
   ROOT/ASCII naming. Each such item is marked `[v7.0 proxy]`.
3. **The published paper** (Lee, Gregor, Osborne, *Mol Imaging*
   2013;12(7):434-445) is secondary evidence (D-014): it settles questions the
   archive leaves open and supplies the only published reference numbers.
   Where its protocols differ from the macros, a separate labelled
   paper-variant config exists (D-015) — except three parameters for which
   the model owner made the published configuration the default (CT
   detector extent `full` D-007, CT cone 11.0123° D-017, PET multiples policy
   `takeWinnerOfGoods` D-018); there the shipped-macro values are the
   labelled `configs/{ct,pet}/as_shipped.yaml`. Comparisons with published numbers are
   reported, never tuned to and never used as gates (D-016).

When the specification and the source disagree, the source wins and the
specification is corrected (e.g. the readout running-sum rule, PET-3 / CT-5).

## 2. Modelling choices that change semantics

| Item | Choice | Decision |
|---|---|---|
| Physics | one reference EM constructor per modality (PET `G4EmStandardPhysics_option4`; SPECT, CT `G4EmPenelopePhysics`), 1 mm cuts; no per-process model mixing as in GATE 6.1 | D-003 |
| Atomic de-excitation | off by default (`legacy_off`, GATE 6.1 behaviour), switchable to `on`; **`on` in the shipped low-energy SPECT configs** (I-125; I-123 with the 25-45 keV window), a documented deviation from the legacy physics for those protocols only | D-004, D-020 |
| Geometry | as written, overlaps included; opengate's fatal overlap check disabled, overlaps asserted by tests | D-005 |
| Clean geometry variants | opt-in `geometry.mode: clean` for PET `v1_1` (phantom none/cube) and SPECT 1MGP10/5MWB10: overlap-free, unchanged outside the overlap regions, one material per overlap region by a documented precedence table; changes PET sensitivity by about +3 % (report B6); `as_written` stays the default; CT and phantoms as-written only | D-006, D-022 (owner confirmed 2026-12-21) |
| CT detector | one position-binned Silicon volume; `full` extent default (owner decision), `as_written` cluster extent in `as_shipped.yaml` | D-007 |
| CT cone half-angle | 11.0123° default (commented macro line, owner decision); 6.8° (active line) in `as_shipped.yaml` | D-017 |
| CT cone direction | +Z (towards the detector) default; literal GPS reading `-1` available | D-008 |
| PET multiples policy | `takeWinnerOfGoods` default (owner decision); `keepIfAllAreGoods` in `as_shipped.yaml` | D-018 |
| PET sorter | offline port of the legacy algorithm | D-009 |
| SPECT reference projection | ID-binned 72 × 72 (GateMonitor `convert` layout) | D-012 |
| CT dosimetry / tomography | not ported | D-013 |

Digitizers (adder, readout, blurring, thresholder/upholder, dead time,
spatial blurring) are applied **offline in numpy** on raw opengate hits,
reproducing the GATE v7.0 modules exactly where they can be read (e.g. the
readout winner rule compares each new pulse with the running energy sum),
because opengate's native actors differ in small but unverifiable ways
([migration_notes.md](migration_notes.md)).

## 3. Verification levels

* **L0/L1** — deterministic: transforms, IDs, materials, configuration,
  digitizer and sorter algorithms on hand-built input, voxel conversion,
  spectrum sampling. Exact or analytic criteria.
* **L2** — small Monte-Carlo runs with recorded seeds: smoke runs, energy
  resolution, pinhole positions, flat field, attenuation, magnification,
  decay, dead-time model. Criteria fixed in `VALIDATION_PLAN.md` before
  results; a failing criterion is reported as failing (V-PET-GEOM).
* **L3p** — comparison with published values (reported, not gated).
* **L3/L4** — legacy outputs / measurements: **not executable** (no data).

Every statement of a result names the command, configuration, seed, commit
and statistics. One thread per run for reproducibility.

## 4. What is not claimed

No legacy equivalence and no experimental equivalence are claimed. The
published-value comparisons show unresolved differences in absolute
sensitivity (PET, SPECT); see [validation.md](validation.md).
