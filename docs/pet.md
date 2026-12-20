# PET model (Inveon PET, specification §2)

Package `inveon.pet` (tasks I-10, I-11, I-90). Binding requirements:
`project/SCIENTIFIC_SPECIFICATION.md` PET-1 … PET-7. Every legacy number
lives once in `inveon.pet.constants` (or `inveon.phantoms.pet_phantoms` for
phantoms) with its `file:line`; protocol numbers live in the YAML files of
`configs/pet/` with `provenance` entries. Both are checked against the archive
by the `legacy` tests.

## Running

```bash
export INVEON_LEGACY_DIR=/path/to/extracted/inveon   # needed for voxel images
inveon validate-config configs/pet/smoke.yaml --legacy-dir "$INVEON_LEGACY_DIR"
inveon simulate pet --config configs/pet/smoke.yaml --output-dir out/smoke
PYTHONPATH=src python examples/pet/run_smoke.py out/smoke
```

Outputs in the output directory:

| File | Content |
|---|---|
| `pet.root` | trees `Singles`, `Coincidences`, `delay` (+ `finalCoinc` with `coincidence.write_final_coinc: true`), string `metadata` (units, seed, window, policy) |
| `hits.root` | raw LSO hits (opengate, tree `Hits`); removed with `output.keep_hits: false` |
| `stats.txt`, `stats-run<i>.txt` | opengate statistics (merged; the per-run files are written by opengate 10.1.x only) |
| `events_per_run.json` | Geant4 events of each run (all opengate releases, single-threaded runs; manifest `pet.events_per_run`) |
| `run_manifest.json` | OUT-2 manifest + `pet` block (counts per stage, sorter counts, events, source plans, image conversions) |
| `cache/` | converted voxel images / phase-space files (never committed) |

Units in the trees: time ns, energy MeV, position mm. Branches of
`Singles`: `runID eventID time energy globalPosX/Y/Z rsectorID moduleID
submoduleID crystalID layerID` (legacy meaning, PET-2), the opengate copy
numbers `headCopyNo blockCopyNo crystalCopyNo`, and the diagnostic
`nCrystals` (crystal pulses merged by the readout, not a legacy branch).
`Coincidences`/`delay` carry the same columns with suffix `1`/`2` plus
`coincStartTime` and `sectorDifference`.

### Configurations

| File | Protocol | Notes |
|---|---|---|
| `default.yaml` | `inveonPET.mac` as written: eppen voxel phantom + 200 µCi eppen voxel source, 10 × 1 s | images converted on demand (~160 MB cache), ~3.7 GB RSS |
| `nema_mouse_line.yaml` | `NEMA_NU_4_MOUSE_F18_250m.mac` at the source slot | F-PET7 (25 µCi, not 250) |
| `nema_rat_line.yaml` | `NEMA_NU_4_RAT_F18_500m.mac` at the source slot | F-PET8 (source at y −17.5, hole at +17.5) |
| `voxel_nema_emission.yaml` | `voxelized_NEMA_emission.mac` swapped into the source slot | keeps the eppen phantom (literal one-line swap); true e+ |
| `nemaiq.yaml` | `NEMAIQ_part1.mac` (phantom slot) + `NEMAIQ_part2.mac` (source slot) | F-PH1, **not validated**; Forbid emulated (below) |
| `smoke.yaml` | test only: back-to-back point source, two 10 ms runs | |
| `as_shipped.yaml` | `default.yaml` with the multiples policy the shipped macro ran with (`keepIfAllAreGoods`) | **not the model default** (D-018) |
| `paper/*.yaml` | **reconstructed from paper text**, not legacy macros | see "Paper protocols" |
| `paper/archive_na22_sensitivity_{350_650,250_750}.yaml` | **ARCHIVE-RECONSTRUCTED** from the archived July 2012 Na-22 sensitivity split macros (older model package, not committed); early geometry `archive_2012_07`, Na-22 ion in air, 740 kBq, 3 µs block dead time, `keepIfAllAreGoods` | `_250_750` is an extrapolation (no 250-750 macro archived); see "Archived Na-22 sensitivity run" |

All defaults of the `pet:` section are the legacy values **except the
coincidence multiples policy**: by owner decision D-018 (2026-12-20) the
model default is `takeWinnerOfGoods`, the policy of the published model. The
shipped digitizer macro sets no policy, so the archive ran with GATE's class
default `keepIfAllAreGoods`; that is `configs/pet/as_shipped.yaml` (or
`pet.coincidence.multiples_policy: keepIfAllAreGoods` in any config). Every
config above except `as_shipped.yaml` writes the default explicitly with a
`D-018` provenance entry. Unknown keys raise `ConfigError` (schema in
`inveon/pet/config.py`).

## What is modelled

* **PET-1 geometry, as written** (`inveon.pet.geometry`): `cylindricalPET`,
  `carter`, `carter2`, 16 `head` (ring), 4 `block` (cubicArray), 4 light
  guides, 400 `crystal` (cubicArray), `LSO`, `BACK`, `BED`; explicit
  placements (`core.transforms`), copy number = legacy index (verified in a
  Geant4 run: `PreStepUniqueVolumeID` = `LSO-0_0_<head>_<block>_<crystal>_0`).
  Expected overlaps (T-OVERLAP, asserted as a set):
  * F-PET1 every `head` protrudes from `cylindricalPET`, every `block` from `head`;
  * F-PET2 `BACK` lies outside `crystal` (lead backing very probably never entered);
  * F-PET3 `lightguide1` overlaps `lightguide3`; `lightguide2..4` protrude
    from `block`; the 76 outer crystals of each block overlap a light guide;
  * F-PET4 `carter`/`carter2` overlap `cylindricalPET`;
  * F-PET5 `BED` is polyethylene and transported;
  * F-PET9 and analogues: `BED` overlaps the mouse phantom (inserted after
    `BED`), lies wholly inside the rat phantom, and overlaps `Body`/`bottom`
    of the IQ phantom; F-PH1: `lower` protrudes from `Body`, `upper_top`,
    `water_cylinder`, `air_cylinder` overlap `upper` (`upper` encapsulates
    `upper_top`). Overlap checks: `tests/geometry/test_pet_geometry_geant4.py`.
* **Opt-in geometry variant** `pet.geometry_variant: archive_2012_07`
  (default `v1_1` = the above, unchanged): the early geometry of the archived
  July 2012 Na-22 sensitivity macros — `cylindricalPET` > 16 `head`
  (10 × 31.8 × 127.8 mm at 85.5 mm) > 4 `block` (10 × 31.8 × 31.8 mm, pitch
  31.8 mm) > 400 `crystal` (10 × 1.59 × 1.59 mm, pitch 1.59 mm) > `LSO`; no
  shields, light guides, `BACK` or `BED`. Constants `A12_*` of
  `inveon.pet.constants` cite the macro lines (`kind="archive"`, checked
  against the older package when `INVEON_ARCHIVE_2012_DIR` is set). Overlap
  check: only the 16 heads protrude from `cylindricalPET`. Same IDs.
* **PET-2 IDs** (`inveon.pet.ids`): `rsectorID = head`, `moduleID = block`,
  `crystalID = iy + 20 iz`, `submoduleID = layerID = 0`; bijection and the
  analytic table of 25 600 crystal centres, equal to the Geant4 placements
  within 1e-6 mm.
* **PET-5 sources** (`inveon.pet.sources`): `back_to_back` (511 keV, collinear;
  the legacy `e+`/`Fluor18` lines are overridden by the later gamma/backtoback
  lines) or `e+` with `F18_analytic` (proved identical to GATE `Fluor18`:
  same polynomial, bounds and rejection); forced half-life 6586 s via
  opengate `half_life` (expected decays per run integrated exactly);
  voxel sources (activity = scale × Σ value, centre = legacy corner + n·d/2).
  Opt-in `particle: "ion Z A"` (e.g. `ion 11 22`, Na-22): ion at rest,
  Geant4 radioactive decay, decay at the event time (lifetime 0, as GATE).
* Phantoms (`inveon.phantoms.pet_phantoms`): eppen voxel phantom (label
  table `eppen.map`), NEMA NU-4 mouse/rat (and their `_F18` variants), NEMA
  IQ part 1, all with the legacy volume names, mothers, insertion order and
  materials (including F-PH1 swapped materials).

### Native and offline stages

| Stage | Where | Classification |
|---|---|---|
| geometry, materials, physics (SH-5), sources, decay timing | Geant4/opengate | native |
| LSO hits (`DigitizerHitsCollectionActor`) | opengate | native |
| adder, readout (depth 1), blurring, thresholder, upholder, dead time (PET-3) | `inveon.pet.digitizer` (numpy, offline) | emulation (port of GATE v7.0) |
| prompt sorter `Coincidences`, delayed sorter `delay`, `finalCoinc` chain (PET-4) | `inveon.pet.coincidence` (offline) | emulation (port of GATE v7.0) |
| NEMA IQ `Forbid` | pre-sampled positions + opengate `PhaseSpaceSource` | emulation (exact solid semantics) |

Why the digitizer is offline: the opengate 10.1.2 actors differ from v7.0 in
tested cases — `GateDigiAdderInVolume.cpp:44-63` keeps the *earliest time*
of the group with `EnergyWinnerPosition` (v7.0 keeps all winner attributes)
and uses "max energy" rather than the v7.0 running-sum rule;
`GateDigitizerEnergyWindowsActor.cpp:133` keeps `E < max` (legacy `E <= 750`);
`GateDigitizerDeadTimeActor.cpp:110` keeps `t > end` on double times after
sorting (legacy `t_ps >= rebirth` on truncated integer picoseconds); the
native coincidence sorter uses a transaxial distance instead of a sector
difference and has no chain. The offline chain is deterministic: the
blurring generator is `numpy.random.default_rng([seed, 0x50455433])`.

Semantics reproduced (GATE v7.0 source, D-002 proxy):

* hits with zero energy are ignored; hit time = post-step global time;
* adder: per event and crystal, energy sum, energy-weighted centroid, minimum time;
* readout depth 1 (head): **running-sum rule** of `GateReadout.cc:39-59` —
  the winner is replaced only if a new pulse exceeds the *running sum*;
* blurring: σ = 0.146 √(511 keV/E) E / 2.35482;
* thresholder `E >= 250 keV`, upholder `E <= 750 keV` (zero energy dropped);
* dead time per block (`id = block + 4 head`, after readout the winner's
  block), 7 000 000 ps, paralysable: every pulse sets `rebirth = t + τ`,
  kept iff `t_ps >= rebirth`; state persists across events and runs;
* sorters (`GateCoincidenceSorter.cc:123-436`): one call per event, window
  `[start+offset, start+offset+window)`, waiting list, minSectorDifference 2
  (cyclic over 16), `allPulseOpenCoincGate false`, depth 1; multiples
  (`coincidence.multiples_policy`) `takeWinnerOfGoods` (**model default**,
  D-018: of a window with > 2 pulses the valid pair with the largest summed
  energy is kept) or `keepIfAllAreGoods` (GATE class default, what the
  shipped macro ran with; `GateCoincidenceDigiMaker` then writes only 2-pulse
  coincidences, so multiples are dropped); the window still open at the end
  is lost. The low-level `inveon.pet.coincidence.CoincidenceSorter` keeps the
  GATE class default when called directly;
* `finalCoinc`: per-event insertion by `GetTime()` with `usePriority true`.

The delayed window is 37 ns against 3.432 ns prompt (F-PET6): a randoms
estimate from `delay` must be scaled by 3.432/37; the port does not do it
(nor did the legacy).

### NEMA IQ `Forbid`

GATE locates the sampled point with the tracking navigator using a relative
search (`GateSPSPosDistribution.cc:257`); with the overlapping world-level
siblings of the IQ phantom the result depends on navigator history (from a
state in `upper`, a point inside `water_cylinder` is located as `upper`).
OpenGATE's `confine` uses the same relative search with one volume name, and
a confine-based partition was measured to emit 33 of 9 495 decays inside the
forbidden solids (geantinos, 0.02 s). The port therefore implements the
specified semantics exactly: positions uniform in the source cylinder minus
the forbidden *solids*, F18 energies, isotropic directions, pre-sampled with
numpy (seeded from the simulation seed) into `cache/<source>_forbid_seed<N>.root`
and emitted by a `PhaseSpaceSource` with the legacy activity and half-life.
T-SRC-FORBID shows zero emission inside the forbidden solids.

## Paper protocols (`configs/pet/paper/`)

Reconstructed from Lee, Gregor, Osborne, Mol Imaging 2013;12(7):434-445;
**not** legacy macros. Differences between paper and archive, as found:

* the paper used the `takeWinnerOfGoods` multiples policy; the shipped macro
  relies on the v7.0 default `keepIfAllAreGoods`. The model default is
  `takeWinnerOfGoods` (owner decision D-018); `as_shipped.yaml` keeps
  `keepIfAllAreGoods`;
* the paper's energy windows 250–750 and 350–650 keV (configurable:
  `digitizer.energy_window_keV`);
* the paper's Fig. 1B shows a *spatial blurring* stage and dead time after
  Singles; the shipped macro has no PET spatial blurring — not added;
* the paper states GATE v6.1 (Geant4 "4.9.1" as printed);
* sensitivity: 22Na point source (0.3 mm, 20 µCi) in an acrylic cube; here a
  back-to-back 511 keV point source in a 10 mm cube of legacy `Plastic`
  (C5H8O2, 1.18 g/cm3 = PMMA; the database entry named `PMMA`, containing
  sulfur, is not used), at 2e4 Bq. The 1275 keV gamma and positron range are
  omitted;
* NEMA mouse scatter fraction: paper 11C up to 500 MBq; the config uses the
  archive's mouse line macro (F18-like, 25 µCi) with 350–650 keV and
  `takeWinnerOfGoods`; no 11C half-life or activity sweep is configured.

`validation/pet/paper_sensitivity.py` runs the sensitivity protocol once and
applies both windows and both policies to the same hits; the numbers are
reported in `project/handoff/pet.md` and `project/VALIDATION_RESULTS.md` (a
comparison, not pass/fail). With the default policy `takeWinnerOfGoods`:
10.604 % (250–750 keV) and 8.936 % (350–650 keV), paper 9.1 ± 0.2 % and
6.6 ± 0.3 %.

### Archived Na-22 sensitivity run (B5)

`configs/pet/paper/archive_na22_sensitivity_350_650.yaml` reproduces the
archived GATE cluster-split macro of the published 350-650 keV sensitivity
run (`PET/mac/.Gate/run_NA22_sensitivity/run_NA22_sensitivity1.mac` of the
older package; provenance in the YAML and in
`project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md` §10): early geometry, Na-22 ion
point in world air (no cube), 740 kBq, 5 s, adder / readout depth 1 /
14.6 % blurring / 350-650 keV / 3 µs paralysable dead time on `block`,
3.432 ns prompts, delay 10 ns at 500 ns, `finalCoinc`. Deviations: physics
`option4` (D-003) instead of the macro's process list; multiples policy
`keepIfAllAreGoods` (the GATE default; the macro sets none); Geant4 11.4
decay data. Result (ten 0.5 s splits, 3.70e6 decays,
`validation/reports/B5_pet_archived_na22_sensitivity.md`): **4.64 %** per
decay (`takeWinnerOfGoods` 4.94 %), published 6.6 ± 0.3 % — port vs
published, not explained. A bare positron emitter in air is not a physical
model of the NEMA source in its cube, and its result depends on the
material near the source (bed, shields).

## Limitations

* Phantom/source insertion order of the combined `_F18` macros (executed at
  the source slot, i.e. after `BED` and after `/gate/run/initialize`) is an
  interpretation; see the handoff.
* The IQ phantom (F-PH1) is reproduced as written and not validated (D-006).
* No GATE scatter flags (`comptonPhantom`, …) are written; V-PET-GEOM selects
  "trues" as same-event coincidences without inter-crystal scatter
  (`nCrystals == 1`).
* The default protocol is long (7.4 MBq × 10 s ≈ 7.4e7 decays); the tests
  run only small configurations.
