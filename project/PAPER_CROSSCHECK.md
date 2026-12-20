# Cross-check against the published paper

Lee S, Gregor J, Osborne D. *Development and Validation of a Complete GATE Model
of the Siemens Inveon Trimodal Imaging Platform.* Molecular Imaging 2013;12(7):
434–445. doi:10.2310/7290.2013.00058. Supplied by the model owner on 2026-12-20.

The archive (v1.1 macros) remains the source for the as-written model. The paper
is used to (a) settle open questions, (b) flag where the shipped macros differ
from the runs that were published, (c) provide published reference numbers.

## Questions settled

| Question | Paper says | Effect |
|---|---|---|
| Q-VER | "GATE v6.1 and GEANT 4.9.1" (as printed; GATE 6.1 was built on Geant4 9.4, so "4.9.1" is probably 9.4 patch 1 — not verifiable here) | Legacy version = GATE 6.1. v7.0 remains the source proxy. |
| Q-CT2 | Fig. 5A: point source on one side of the centre of rotation, detector on the other, cone opening towards the detector | D-008 (+Z) confirmed as the intended geometry. |
| SP-5/SP-7 | Interfile projection output was wrong in v6.1 for a YZ-plane head rotating about Z; projections were built from the ASCII output; only the central 68 × 68 pixels are used | Confirms D-012. |

## Archive differs from the published runs

| Item | Shipped macro | Paper | Handling |
|---|---|---|---|
| PET multiples policy | not set (default `keepIfAllAreGoods`, multiples dropped) | `takeWinnerOfGoods` | **default `takeWinnerOfGoods`** (owner decision D-018, 2026-12-20); shipped policy in `configs/pet/as_shipped.yaml` |
| PET energy window | 250–750 keV | 250–750 and 350–650 keV | configurable |
| PET chain | no spatial blurring | Fig. 1B lists spatial blurring | as written; documented |
| PET line sources | F-18, 25 µCi (mouse), 500 µCi (rat) | C-11, 500 MBq (mouse), 600 MBq (rat) | as written; paper protocol as separate labelled config |
| PET sensitivity source | not in archive | Na-22 point, 0.3 mm, in 10 mm acrylic cube, 20 µCi | paper-reconstructed config (back-to-back approximation, labelled) |
| SPECT head angles | 0° / 180° (±X) | 90° / 270° | as written; documented |
| SPECT Tc-99m sphere | `T99M_sphere.mac` missing | 200 µCi in 250 µL water sphere, r = 3.91 mm | paper-reconstructed source, labelled (partly resolves Q-FILES) |
| CT cone half-angle | 6.8° active, 11.0123° commented | 11° | **default 11.0123°** (owner decision D-017, 2026-12-20; commented line `source_80v.mac:111`); 6.8° in `configs/ct/as_shipped.yaml` |
| CT detector | sensitive area limited by mm/cm cluster size (F-CT1) | full 125 mm detector; full-field projection in Fig. 11 | **default `full`** (owner decision D-007, 2026-12-20; Q-CT1 closed); `as_written` in `configs/ct/as_shipped.yaml` |
| CT phantom / time | polyethylene mouse voxel phantom, 1 s | voxelised NEMA IQ phantom, 16 s | as written |
| CT dose | malformed DoseActor block | dose actor at phantom centre, ≈ 0.02 mGy/s | dosimetry not claimed (CT-7) |

## Published reference numbers (GATE 6.1 simulation / empirical)

These are the only quantitative legacy results available. Comparisons against
them are **reported, not gated**: the port differs in Geant4 version and physics
lists, and the shipped macros differ from the published protocols as listed
above. Nothing is tuned to match them.

| Quantity | Simulation (paper) | Empirical (paper) |
|---|---|---|
| PET sensitivity, 250–750 keV | 9.1 ± 0.2 % | 9.32 % |
| PET sensitivity, 350–650 keV | 6.6 ± 0.3 % | 6.72 % |
| PET scatter fraction, mouse / rat | 7.2 ± 1.1 % / 16.9 ± 1.2 % | 7.8 % / 17.2 % |
| PET peak NEC (mouse, 350–650 keV) | 1.56 Mcps at 130 MBq | 1.67 Mcps |
| SPECT sensitivity, single pinhole, ROR 30 mm (paper text; the development spreadsheet places 214 as the manufacturer value at ROR 25, simulated 209.5, and gives 160.6 simulated at ROR 30 — Q-SENS, see `project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md`) | 214 cps/MBq | 219 cps/MBq |
| SPECT energy resolution Tc-99m 1MGP10 / 5MWB10, ROR 30 | 14.53 % / 14.44 % | 14.1 % (≤ 14 % spec) |
| SPECT energy resolution Co-57 | 14.32 % | 14.7 % |
| SPECT scatter fraction Co-57, 5MWB10, ROR 30 | 2.83 % | 2.75 % |
| SPECT integral uniformity, ROR 360 | 2.11 % | 3.7 % |
| SPECT image SNR, Tc-99m, 1MGP10 | 10.77 % | 11.28 % |
| CT dose rate at phantom centre | ≈ 0.02 mGy/s (matched) | ≈ 0.02 mGy/s |

The paper states overall agreement of "approximately ± 5 %".
