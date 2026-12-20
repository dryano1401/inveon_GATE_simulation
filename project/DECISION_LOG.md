# Decision log

Status: **decided** (within the architect's authority), **provisional** (default
chosen so work can continue; owner confirmation requested), **open**.

| ID | Date | Decision | Status | Rationale / consequence |
|---|---|---|---|---|
| D-001 | 2026-12-20 | Target opengate 10.1.2 (Geant4 11.4.3), Python ≥ 3.10; pinned exactly in `pyproject.toml`. | decided | Latest release on PyPI at project start; installed and surveyed. |
| D-002 | 2026-12-20 | GATE v7.0 source is the proxy for legacy (v6.1/6.2) defaults not written in the macros. | decided | No v6 tag is public. Every such item is marked `[v7.0 proxy]` in the specification. |
| D-003 | 2026-12-20 | Physics lists: PET `G4EmStandardPhysics_option4`; SPECT and CT `G4EmPenelopePhysics`; 1 mm production cuts. | decided (semantic change, documented) | OpenGATE has no per-process model mixing. Sensitivity runs V-PHY bound the effect. |
| D-004 | 2026-12-20 | Atomic de-excitation off by default (`legacy_off`), switchable. | **provisional** (Q-DEX) | Matches Geant4 9.4 Standard photoelectric behaviour of the published model; `on` is physically more complete (W/Pb K X-rays). |
| D-005 | 2026-12-20 | Default geometry is the legacy model **as written**, including overlaps; expected overlaps are asserted in tests. | **provisional** (Q-GEO) | Preserves the validated/published model; navigator-dependent regions are documented as limitations. |
| D-006 | 2026-12-20 | "Clean" geometry variants (PET lead backing/light guides, 5MWB10 carriers, analytic IQ phantoms) are **not implemented** until approved. | open (Q-GEO) | They are scientifically consequential changes. |
| D-007 | 2026-12-20 | CT detector modelled as one position-binned sensitive Silicon volume; `extent: as_written` (cluster footprint 10.1376 × 6.7584 mm sensitive) is the default, `full` is opt-in. | **provisional** (Q-CT1) | 6.3 M placed pixels are not viable; binning is tested to reproduce pixel centres/IDs. |
| D-008 | 2026-12-20 | CT cone axis defaults to **+Z (towards the detector)**; the literal GPS reading (−Z) is available as `axis_sign: -1`. | **provisional** (Q-CT2) | Literal reading gives zero detected signal; almost certainly not what produced the published results. |
| D-009 | 2026-12-20 | PET coincidence sorting is an offline Python port of the legacy algorithm; the native OpenGATE sorter is optional. | decided (emulation) | Native sorter lacks sector-difference validity and the legacy multiples semantics. |
| D-010 | 2026-12-20 | The original archive, its macros and data are **not committed**; no LICENSE file is added. Small numeric tables transcribed from the macros (CT spectrum, constants) live in configs with file:line citations. | **provisional** (Q-LIC) | Archive carries no licence; redistribution rights unknown. |
| D-011 | 2026-12-20 | All work is committed to branch `claude/youthful-cori-vk6736`; no main/develop/feature branches, tags or PRs are created. | decided (environment constraint) | The session may push to that branch only. Deviation from the suggested branching model. |
| D-012 | 2026-12-20 | SPECT reference projection is the ID-binned 72 × 72 image (GateMonitor `convert` semantics); the position-binned Interfile projection is secondary. | decided | Follows the legacy README workflow; independent of the buggy v6.1 `spblurring`. |
| D-013 | 2026-12-20 | CT dosimetry and CT tomographic rotation are not ported (absent / non-functional in legacy). | decided | Specification CT-6, CT-7. |
| D-014 | 2026-12-20 | The published paper (Lee, Gregor, Osborne 2013) is adopted as secondary evidence; see `PAPER_CROSSCHECK.md`. Legacy version fixed as GATE 6.1 (Q-VER closed). D-008 confirmed by Fig. 5A (Q-CT2 closed). | decided | Paper supplied by the owner. |
| D-015 | 2026-12-20 | Where the paper's protocols differ from the shipped macros, the macro stays the default and the paper protocol is a separate, labelled config under `configs/<modality>/paper/`. | decided | Keeps the as-written model traceable while enabling comparison with published numbers. |
| D-016 | 2026-12-20 | Comparisons with published numbers are reported with uncertainties but are not acceptance gates, and nothing is tuned to match them. | decided | Physics, Geant4 version and protocol details differ. |
