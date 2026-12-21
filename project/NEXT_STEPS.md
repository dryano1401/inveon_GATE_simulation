# Next steps

_Updated 2026-12-20 after M9/M10 integration (PET, SPECT, CT merged)._

## 1. Owner decisions (blocking further scientific claims)

* Q-LIC (formal licence text; the terms of use "free for use but must cite"
  are recorded, D-019 — add a LICENSE file once the text is chosen), Q-REF
  (legacy outputs or measurements for L3/L4), Q-FILES (missing SPECT macros
  `T99M_sphere.mac`, `T99M_digitizer.mac`, `voxelized_calibration*.mac`),
  Q-GEO (clean geometry variants, D-006; opt-in clean mode built for PET `v1_1` and SPECT 1MGP10/5MWB10, precedence table D-022 awaits owner review, report B6). Q-DEX is answered (D-020:
  `legacy_off` general default, `on` for the shipped low-energy SPECT
  configs). Q-CT1 and the CT cone angle are closed (D-007, D-017); the PET
  multiples policy is decided (D-018).
* Define "trues" for V-PET-GEOM (needs GATE scatter flags, see §3) — the
  criterion is not met as originally written (VALIDATION_RESULTS.md).
* Paper sensitivities (B1, B2): which source model, normalisation, window and
  digitizer stage the published GATE 6.1 values used. The diagnostics do not
  settle it; the authors' run scripts would.

## 2. Push and CI

* The coordinator pushes; the first push is the first CI run. Check the
  `tests` workflow (unit job now restores/downloads the Geant4 data, ≈ 1.9 GB)
  and record the outcome; `ci_executed` in `state.json` stays `false` until then.

## 3. Missing functionality (from the hand-offs)

* GATE scatter flags (`comptonPhantom`, `comptonCrystal`, `Rayleigh*`) and
  phantom-SD bookkeeping for PET and SPECT → scatter fractions (PET mouse/rat,
  SPECT Co-57) and a "trues" definition. Paper scatter-fraction and
  flood-uniformity configs exist but were not run.
* PET `sourceID` / `sourcePos*` branches.
* SPECT `/gate/source/voxel` commands; Geant4-level `Forbid` test; root2ascii /
  thresholder / `.hist` adapters; V-SPECT-SENS with a penetration term
  (needs a cited tungsten μ).
* V-PET-DT versus activity in a Geant4 run (the offline model check passes,
  B3).
* Full-length protocol runs (PET default 10 × 1 s, NEMA, IQ; SPECT
  templates; CT 9.25e8 photons).
* `configs/multimodality/` is empty (the frames need no configuration); V-MM
  is done for the CT side only.
* CLI: a missing legacy file in the CT voxel path surfaces as a
  `FileNotFoundError` traceback instead of a clean exit code.

## 4. Technical debt (do not refactor before the owner review)

Identical or near-identical logic implemented separately per modality:

| Logic | Where | Note |
|---|---|---|
| GATE adder (per event, per volume: energy sum, energy-weighted centroid, minimum time, first-hit order) | `pet/digitizer.py:165`, `spect/digitizer.py:116`, `ct/digitizer.py:103` | three implementations |
| GATE readout winner rule | `pet/digitizer.py:191` (running sum), `ct/digitizer.py:143` (running sum), `spect/digitizer.py:141` (**argmax**, "highest-energy pulse") | SPECT does not use the GATE v7.0 running-sum rule; at the as-written `setDepth 2` (pixel level, after a per-pixel adder) groups have one pulse, so the outputs are not affected, but other depths would differ. Unify on the running-sum rule. |
| Inverse-square energy blurring `σ = R0·sqrt(Eref/E)·E/2.35482` | `pet/digitizer.py:230`, `spect/digitizer.py:166` | identical law |
| Event grouping / table take helpers | `pet/digitizer.py:115-158`, `spect/digitizer.py:90-115`, `ct/digitizer.py:75-102` | three table types (dict, dict, dataclass) |
| Expected-overlap assertions | each `tests/geometry/test_*_overlap*` | CT CR-2: `run_overlap_check` could accept the expected list |
| Run post-processing | PET/CT use `BaseSimulation.post_run`; SPECT still overrides `run()` (also records its block in dry runs) | move SPECT to `post_run` + `manifest_content` |
| Readout diagnostic in `validation/reports/pet_sensitivity_diagnostics.py` | re-implements the PET readout at other levels | diagnostic only |

## 5. Upstream (opengate) reports to file

See `docs/migration_notes.md` ("opengate 10.1.2 issues found"): the
`repetition_index` dynamic-parametrisation bug, the fatal overlap check, the
unimplemented `interpolated` spectrum mode / `histogram` linear-mode density,
and the Geant4-data download on import. None has been filed yet.
