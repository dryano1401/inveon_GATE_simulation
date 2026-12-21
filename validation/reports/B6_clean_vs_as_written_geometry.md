# B6 — clean geometry vs as-written geometry

Date 2026-12-21. Reported findings only: **nothing tuned**, no threshold or
default changed, no acceptance criterion attached to the size of a
difference. `geometry.mode: as_written` stays the default (D-005); `clean`
is opt-in (D-022, owner confirmed 2026-12-21). opengate 10.1.2 /
Geant4 11.4.3, Linux, one thread per run.

## Question

The owner asked: "maybe test the clean geometry to see if it varies
significantly from the overlap." The as-written legacy geometry has
overlapping volumes (PET findings F-PET1..F-PET4, SPECT 5MWB10's 22
overlapping pairs). In overlaps, what Geant4 does depends on how the
navigator resolves them, and can depend on the track's history. The clean
mode rebuilds the geometry with no overlaps. It is unchanged outside the
overlap regions, and each overlap region holds exactly one material by a
written precedence. How much do the results change?

## Answer

**PET: yes. SPECT: no.**

* **PET sensitivity rises by about 3 % in clean mode.** This holds for the
  acrylic-cube source and for the bare Na-22 source in air, in both energy
  windows:

  | Source | 250-750 keV | 350-650 keV |
  |---|---|---|
  | acrylic cube | +3.19 ± 0.11 % | +2.82 ± 0.12 % |
  | bare Na-22 in air | +3.27 ± 0.26 % | +2.91 ± 0.31 % |

  All four are 9-29σ.
* **Other PET quantities also change significantly:**
  * singles rate: +1.6 to +3.3 %;
  * window fractions: changes of up to ±2 %;
  * the V-PET-GEOM LOR fraction: −0.3 to −0.6 %.
* **Where the PET difference comes from:**
  * the crystals that the tungsten end rings overlap become whole LSO:
    0.86 ± 0.13 %;
  * the light-guide/crystal overlaps are resolved: 1.10 ± 0.13 %;
  * the remaining 1.38 ± 0.13 % was not isolated by a toggle. It is spread
    over all crystals, with peaks at block edges.
* **SPECT 5MWB10: no difference at the precision reached.** Pre-window and
  final singles per head and both, the projections, and the spot
  positions/rates agree within 0.2-0.4 % (1σ), for both `effective` and
  `intended`.
* **SPECT 1MGP10: identical**, because it has no overlaps.

## What clean mode is

Implemented for:

* PET `v1_1` with phantom `none` or `cube` (`src/inveon/pet/clean.py`);
* SPECT heads with the 1MGP10 or 5MWB10 collimator
  (`src/inveon/spect/clean.py`).

Every other combination raises `ConfigError` and never falls back to
as-written silently: CT, the IQ/NEMA phantoms, the `archive_2012_07` PET
geometry, the other collimators, and PET `clean_precedence: intended`.

Construction rules (approved by the owner beforehand):

* Air envelopes are enlarged so their contents fit.
* Parts outside their mother are re-parented at the same world position.
* Crystal and pixel placements keep their names, transforms and copy
  numbers.

Default precedence (`clean_precedence: effective`): the material that Geant4
transport actually gives the region as written. This was measured with
geantinos, i.e. path-length shares of the materials the tracks were in. The
two exceptions are marked "deviation" in the tables below. For SPECT 5MWB10,
`clean_precedence: intended` gives the tungsten plate minus the union of the
15 tilted aperture solids, which is the physically intended collimator.

### Method

* **Overlap inventory.** A pure-numpy solid model of both trees
  (`inveon.core.solid_model`) tests every candidate point against every
  placed solid:
  * "claimants" = every volume whose solid contains the point;
  * "as written, navigator locate" = Geant4's locate rule (descend into the
    daughter that contains the point; among siblings the last one placed
    wins; a daughter outside its mother is never found).

  The oracle was checked against the real `G4Navigator`
  (`inveon.core.navigator_probe`), with **0 mismatches**:
  * PET as_written and clean, 158 492 points;
  * SPECT 5MWB10 as_written, effective and intended, 600 000 points.

  This check is `tests/geometry/test_clean_geometry_geant4.py`.
* **Transport-effective material** (geantinos, path-length weighted, rounded
  in the precedence tables):
  * PET: 1e5 decays of the cube source, seed 8;
  * SPECT: 2e6 geantinos from the Tc-99m sphere, seed 10.

  Locate and transport differ where tracks keep the volume they came from.
  For example, a track inside a crystal stays in LSO when it crosses into
  the tungsten end ring that overlaps the crystal.
* **Volumes and masses.** Monte Carlo on the oracle, seed 20261221:
  * PET: annulus 74 ≤ r ≤ 103 mm, |z| ≤ 70 mm;
  * SPECT: the head-0 collimator box.

  Masses use the same points for both modes, so mass differences are
  paired.

## Acceptance checks of the clean geometry

| Check | Result |
|---|---|
| opengate overlap check (fatal at init, on by default in clean mode), PET clean | 569 placements checked, **0 overlaps** |
| same, SPECT 5MWB10 effective / intended | 631 / 595 checked, **0 overlaps** (as written: the known 22 pairs) |
| same, SPECT 1MGP10 | 0 overlaps (the as-written 1MGP10 head has none) |
| oracle: points claimed by more than one sibling, PET clean, SPECT clean (both precedences) | **0** |
| geometry outside the overlap regions | PET: only worldDefaultAir → Air in the envelope enlargement, 57 525 mm³ (P-8; same density). SPECT effective: none. SPECT intended: 410 mm³ Vacuum → W in the carriers outside the apertures, as intended |
| PET crystal IDs, centres, counts (16 × 4 × 400 = 25 600) | identical in both modes (`test_pet_geometry_geant4.py::test_crystal_centres_match_ids`, parametrised over the mode) |
| SPECT pixel centres | identical (`test_clean_geometry_geant4.py`) |
| SPECT 1MGP10 clean vs as_written, same seed | **identical output** (all 91 branches of all 7 digitizer stages, and the projection, are byte-equal) at 1.147e8 primaries (seed 2026122601); the clean 1MGP10 head is the as-written one |
| default behaviour | unchanged; full non-Geant4 suite and the PET/SPECT Geant4 suite pass (below) |

## Overlap inventory and precedence

### PET (v1.1, `inveon.pet.clean.PRECEDENCE`)

Rules. "As written, effective" = transport (geantinos).

| Rule | Overlap | Region | As written, effective | Clean | Intended, if different |
|---|---|---|---|---|---|
| P-1 | LSO with carter/carter2, light guides 1-4, world, cylindricalPET (protruding crystals) | outer crystal rows/columns, the crystal rows at \|z\| > 58.6 mm, crystal back ends at r > 90.5 mm | history dependent:<br>• LSO & carter: LSO 70 % / W 30 %<br>• LSO & lightguide2: LSO 58 %<br>• LSO & lightguide3/4: LSO 56-59 %<br>• **LSO & lightguide3 & lightguide4: LSO 25 %**<br>• LSO & lightguide1: LSO 90-100 %<br>• LSO & world: LSO 100 % | LSO (crystals whole) — **deviation** for LSO & lightguide3 & lightguide4 (majority is plastic) | LSO |
| P-2 | head/head, head/cylindricalPET, block/head, block/world | inner head corners, r 90.5-97, \|z\| 63.6-64 | Air / worldDefaultAir | Air (each head owns a 22.5° sector of the enlarged envelope) | |
| P-3 | carter/carter2 with block, light guides, cylindricalPET | 58.6 ≤ \|z\| ≤ 64, 80.5 ≤ r ≤ 97 outside the crystals | W:<br>• block & carter: 97 %<br>• light guides & carter: 100 %<br>cylindricalPET & carter: Air (cylindricalPET 94 %) | W, Air where only cylindricalPET claimed — **deviation**: sub-0.1 mm inter-crystal gaps and light-guide slivers between the crystals stay Air/Plastic | |
| P-4 | light guide / light guide, neighbouring blocks | block edges | Plastic | Plastic (lightguide3/4 own the corners; each light guide clipped to its block) | |
| P-5 | light guides in front of the crystals at r < 80.5 mm (outside cylindricalPET) | x ∈ [−10, −5] of each block | world air 100 % | worldDefaultAir (not built) | |
| P-6 | lightguide2 overhang (y ∈ [−16.4, −16]) | block side | Plastic (lightguide2 96 %) | Plastic inside the owning head sector | |
| P-7 | BACK (lead), wholly outside its mother crystal | x ∈ [5, 15] of each crystal | never entered (block/world/carter 100 %) | not built | lead backing (**not implemented**) |
| P-8 | (no overlap) envelope enlargement | r 90.5-97, \|z\| 63.6-64 | worldDefaultAir | Air (same density, 1.29 mg/cm³) | |

Regions. Navigator locate as written, and the material each region gets in
clean mode. Sampling: 1 138 719 points in the annulus (2 257 611 mm³).
Volumes are ± 1σ. Regions under 100 mm³ are summed in the last row.

| Overlap region (claimants) | Volume (mm³) | As written, navigator locate | Clean | Intended, if different | Rule |
|---|---|---|---|---|---|
| BACK & block & world | 296 359 ± 714 | world (worldDefaultAir) | Air | Lead | P-7 |
| BACK & world | 296 195 ± 714 | world (worldDefaultAir) | worldDefaultAir 79 %, Air 21 % | Lead | P-7 |
| block & world | 248 559 ± 662 | world (worldDefaultAir) | worldDefaultAir 98 %, Air 2 % | | P-2 |
| LSO & world | 28 077 ± 234 | world (worldDefaultAir) | LSO | | P-1 |
| LSO & carter | 25 563 ± 224 | carter (Tungsten) | LSO | | P-1 |
| LSO & carter2 | 25 413 ± 223 | carter2 (Tungsten) | LSO | | P-1 |
| BACK & block & carter | 13 781 ± 165 | carter (Tungsten) | Tungsten | Lead | P-7 |
| BACK & carter2 | 13 694 ± 164 | carter2 (Tungsten) | Tungsten | Lead | P-7 |
| BACK & carter | 13 620 ± 164 | carter (Tungsten) | Tungsten | Lead | P-7 |
| BACK & block & carter2 | 13 311 ± 162 | carter2 (Tungsten) | Tungsten | Lead | P-7 |
| block & carter2 | 11 991 ± 154 | carter2 (Tungsten) | Tungsten 98 %, Air 2 % | | P-3 |
| block & carter | 11 874 ± 153 | carter (Tungsten) | Tungsten 97 %, Air 3 % | | P-3 |
| block & lightguide2 & world | 6 206 ± 111 | world (worldDefaultAir) | worldDefaultAir | | P-5 |
| LSO & lightguide3 & lightguide4 | 5 791 ± 107 | LSO | LSO | | P-1 |
| lightguide3 & lightguide4 & world | 5 077 ± 100 | world (worldDefaultAir) | worldDefaultAir | | P-5 |
| LSO & lightguide2 | 4 725 ± 97 | LSO | LSO | | P-1 |
| carter2 & lightguide3 | 3 545 ± 84 | carter2 (Tungsten) | Tungsten 99 %, Plastic 1 % | | P-3 |
| carter & lightguide4 | 3 426 ± 82 | carter (Tungsten) | Tungsten 99 %, Plastic 1 % | | P-3 |
| cylindricalPET & lightguide2 | 3 384 ± 82 | cylindricalPET (Air) | Plastic 89 %, Air 11 % | | P-6 |
| block & lightguide2 | 1 721 ± 58 | block (Air) 76 %, lightguide2 (Plastic) 24 % | Air 86 %, Plastic 14 % | | P-4 |
| LSO & carter2 & lightguide3 | 1 600 ± 56 | carter2 (Tungsten) | LSO | | P-1 |
| LSO & cylindricalPET | 1 574 ± 56 | cylindricalPET (Air) | LSO | | P-1 |
| LSO & carter & lightguide4 | 1 550 ± 55 | carter (Tungsten) | LSO | | P-1 |
| LSO & lightguide4 | 1 509 ± 55 | LSO | LSO | | P-1 |
| LSO & lightguide3 | 1 499 ± 54 | LSO | LSO | | P-1 |
| lightguide4 & world | 1 299 ± 51 | world (worldDefaultAir) | worldDefaultAir | | P-5 |
| lightguide3 & world | 1 265 ± 50 | world (worldDefaultAir) | worldDefaultAir | | P-5 |
| carter2 & cylindricalPET | 997 ± 44 | carter2 (Tungsten) | Air | | P-3 |
| LSO & cylindricalPET & lightguide2 | 971 ± 44 | cylindricalPET (Air) | LSO | | P-1 |
| carter & cylindricalPET | 932 ± 43 | carter (Tungsten) | Air | | P-3 |
| lightguide3 & lightguide4 | 759 ± 39 | lightguide3 / lightguide4 (Plastic) 50/50 % | Plastic | | P-4 |
| block & lightguide1 & world | 569 ± 34 | world (worldDefaultAir) | worldDefaultAir | | P-5 |
| LSO & cylindricalPET & lightguide1 | 381 ± 27 | cylindricalPET (Air) | LSO | | P-1 |
| LSO & lightguide1 | 331 ± 26 | LSO | LSO | | P-1 |
| block & carter & lightguide2 | 319 ± 25 | carter (Tungsten) | Tungsten | | P-3 |
| block & carter2 & lightguide2 | 289 ± 24 | carter2 (Tungsten) | Tungsten | | P-3 |
| lightguide1 & lightguide2 | 256 ± 23 | lightguide2 / lightguide1 (Plastic) 74/26 % | Plastic | | P-4 |
| LSO & carter2 & lightguide2 | 218 ± 21 | carter2 (Tungsten) | LSO | | P-1 |
| LSO & carter & lightguide2 | 184 ± 19 | carter (Tungsten) | LSO | | P-1 |
| carter & cylindricalPET & lightguide2 | 147 ± 17 | carter (Tungsten) | Tungsten 77 %, Air 22 %, Plastic 1 % | | P-3 |
| carter2 & cylindricalPET & lightguide2 | 129 ± 16 | carter2 (Tungsten) | Tungsten 89 %, Air 11 % | | P-3 |
| lightguide2 & lightguide3 & lightguide4 & world | 111 ± 15 | world (worldDefaultAir) | worldDefaultAir | | P-5 |
| 67 further regions, < 100 mm³ each | 1 398 in total | | | | |
| outside the overlaps | 57 525 | worldDefaultAir | Air | | P-8 |

Notes on the inventory:

* **The BACK regions are large because the lead backing sits wholly
  outside its mother.** Its solid lies outside `crystal`, so the
  navigator never enters it; the as-written effective material is whatever
  else is there, and clean mode keeps exactly that.
* **About 51 000 mm³ of LSO is located as tungsten** (LSO & carter /
  carter2). The navigator locates these points as tungsten, but transport
  gives LSO for 70 % of the path length, because tracks come from inside
  the crystal.

### SPECT 5MWB10 (`inveon.spect.clean.PRECEDENCE_5MWB10`)

| Rule | Overlap | As written, effective | Clean `effective` | Clean `intended` |
|---|---|---|---|---|
| S-1 | vacuum carriers collimatorhole{1-4}r1 / world, outside the plate | world air 100 % | worldDefaultAir (carrier clipped to the plate) | worldDefaultAir |
| S-2 | W boxes collimatorhole{1-4} / world (front), HousingHole (behind the plate) | front: world air 100 %; behind: W 99-100 % | front: worldDefaultAir; behind: W piece in HousingHole | Air (no W outside the plate) |
| S-3 | front cones collimatorhole{0-4}a / carrier, world | carrier vacuum 100 %, world air 100 % | cone clipped to its box | Air (aperture) |
| S-4 | back cones collimatorhole{1-4}b / their carrier | cone air ~98 % | Air piece in the carrier | Air |
| S-5 | back cones / plate, outside the carrier | cone air 65-68 %, W otherwise | Air piece in the plate | Air |
| S-6 | collimatorhole0b / plate, outside the hole0 box | W 82 % | W (cone clipped to its box) | Air (aperture) |
| S-7 | back cones / Housing (lead), HousingHole | lead 82-100 %; HousingHole air | lead / Air | lead / Air |
| S-8 | hole0 W box / carriers 1 and 3 | carrier vacuum 97-100 % | vacuum (hole0 box minus the carriers) | W (plate) |

Regions. Head 0, collimator box x 21.5..52.5 mm, |y|, |z| ≤ 45 mm; 3e6
points, 251 100 mm³. Regions under 10 mm³ are summed in the last row.

| Overlap region (claimants) | Volume (mm³) | As written, navigator locate | Clean `effective` | Clean `intended` |
|---|---|---|---|---|
| HousingHole & collimatorhole0b | 737.5 ± 7.8 | HousingHole (Air) | Air | Air |
| HousingHole & collimatorhole2b | 612.3 ± 7.1 | HousingHole (Air) | Air | Air |
| HousingHole & collimatorhole4b | 599.2 ± 7.1 | HousingHole (Air) | Air | Air |
| HousingHole & collimatorhole3b | 596.1 ± 7.1 | HousingHole (Air) | Air | Air |
| HousingHole & collimatorhole1b | 577.8 ± 6.9 | HousingHole (Air) | Air | Air |
| collimatorhole4r1 & world | 517.9 ± 6.6 | world (worldDefaultAir) | worldDefaultAir | worldDefaultAir |
| collimatorhole2r1 & world | 517.2 ± 6.6 | world (worldDefaultAir) | worldDefaultAir | worldDefaultAir |
| collimatorhole1r1 & world | 479.2 ± 6.3 | world (worldDefaultAir) | worldDefaultAir | worldDefaultAir |
| collimatorhole3r1 & world | 464.6 ± 6.2 | world (worldDefaultAir) | worldDefaultAir | worldDefaultAir |
| collimator & collimatorhole3b | 167.9 ± 3.7 | collimator (Tungsten) | Air | Air |
| collimator & collimatorhole1b | 167.7 ± 3.7 | collimator (Tungsten) | Air | Air |
| collimator & collimatorhole2b | 107.6 ± 3.0 | collimator (Tungsten) | Air | Air |
| collimator & collimatorhole4b | 106.7 ± 3.0 | collimator (Tungsten) | Air | Air |
| collimatorhole0a & world | 72.5 ± 2.5 | world (worldDefaultAir) | worldDefaultAir | worldDefaultAir |
| collimatorhole{1-4}a & collimatorhole{1-4}r1 & world (4 regions) | 65.5-67.1 each | world (worldDefaultAir) | worldDefaultAir | worldDefaultAir |
| collimatorhole1 & world, collimatorhole3 & world | 60.1 ± 2.2, 58.4 ± 2.2 | world (worldDefaultAir) | worldDefaultAir | worldDefaultAir |
| collimator & collimatorhole2, & collimatorhole4 | 58.3 ± 2.2, 51.6 ± 2.1 | collimator (Tungsten) | Tungsten | Tungsten |
| collimatorhole2 & world, collimatorhole4 & world | 45.7 ± 2.0, 44.9 ± 1.9 | world (worldDefaultAir) | worldDefaultAir | worldDefaultAir |
| Housing & collimatorhole4b, & collimatorhole2b | 33.8 ± 1.7, 33.6 ± 1.7 | Housing (Lead) | Lead | Lead |
| collimator & collimatorhole3, & collimatorhole1 | 32.6 ± 1.7, 31.8 ± 1.6 | collimator (Tungsten) | Tungsten | Tungsten |
| collimatorhole2b & collimatorhole2r1, 4b & 4r1 | 25.4 ± 1.5, 24.9 ± 1.4 | carrier (Vacuum) | Air | Air |
| HousingHole & collimatorhole{3,1,2,4} | 19.8, 18.3, 14.8, 12.4 (± 1.0-1.3) | HousingHole (Air) | **Tungsten** | Air |
| collimatorhole1b & collimatorhole1r1, 3b & 3r1 | 13.6 ± 1.1, 12.1 ± 1.0 | carrier (Vacuum) | Air | Air |
| collimatorhole1a & collimatorhole1r1 | 12.3 ± 1.0 | carrier (Vacuum) | Vacuum | Air |
| 20 further regions, < 10 mm³ each | 78.5 in total | | | |
| outside the overlaps | 410 | carrier (Vacuum) | Vacuum | **Tungsten** |

Where locate and transport disagree, `effective` follows transport:

* the back cones in the plate (S-5): located as W, transport-effective
  Air → Air;
* the W boxes behind the plate (S-2): located as HousingHole air,
  transport-effective W → W.

## Masses

Same sampling points for both modes; ± 1σ (Monte Carlo); differences are
paired.

**PET.** Annulus 74 ≤ r ≤ 103 mm, |z| ≤ 70 mm (5.94e6 mm³ box, 3e6 points).
"As written" uses navigator-locate semantics, which is not the same as
transport (see above).

| Material | as_written (g) | clean (g) | clean − as_written (g) |
|---|---|---|---|
| LSO | 4163 ± 7 | 4793 ± 8 | **+630.5 ± 3.0** |
| Tungsten | 6228 ± 15 | 5128 ± 14 | **−1099.6 ± 6.5** |
| Plastic | 2.93 ± 0.08 | 6.52 ± 0.12 | +3.59 ± 0.10 |
| Air | 0.0844 ± 0.0005 | 0.620 ± 0.001 | +0.535 ± 0.001 |
| worldDefaultAir | 1.681 ± 0.002 | 1.105 ± 0.002 | −0.576 ± 0.001 |
| Lead (BACK) | 0 (never located) | 0 (not built) | 0 |

The clean LSO mass equals the nominal mass of 25 600 crystals of
10 × 1.59 × 1.59 mm at 7.4 g/cm³ (4789 g). As written, the navigator
locates 13 % of the LSO volume as tungsten or air.

**SPECT 5MWB10.** Head-0 collimator box (251 100 mm³, 3e6 points).

| Material | as_written (g) | clean effective (g) | clean intended (g) | effective − as_written (g) | intended − as_written (g) |
|---|---|---|---|---|---|
| Tungsten | 958.1 ± 1.1 | 948.7 ± 1.1 | 955.4 ± 1.1 | **−9.34 ± 0.14** | **−2.69 ± 0.17** |
| Lead | 721.3 ± 0.7 | 721.3 ± 0.7 | 721.3 ± 0.7 | 0 | 0 |
| Air | 0.11491 ± 0.00009 | 0.11563 ± 0.00009 | 0.11576 ± 0.00009 | +0.00073 ± 0.00001 | +0.00085 ± 0.00001 |
| worldDefaultAir | 0.06268 | 0.06268 | 0.06268 | 0 | 0 |
| Vacuum | 5.2e-10 | 4.4e-10 | 0 | −7.8e-11 | −5.2e-10 |

## Results

Each mode was run with independent seeds; seeds are `base + k` for chunk k.
The statistical errors are 1σ Poisson. "z" = difference / σ.

### PET, back-to-back 511 keV source in the 10 mm acrylic cube

Configuration `configs/pet/paper/sensitivity_250_750.yaml`:

* 20 kBq, policy `takeWinnerOfGoods`;
* 16 chunks of 50 s (16.0e6 decays) per mode;
* seeds as_written 2026122200-15, clean 2026122300-15.

Both windows are applied offline to the same hits.

Precision of the difference: 0.11 % (250-750 keV) and 0.12 % (350-650 keV)
relative. A 1 % difference would therefore be 9σ / 8σ.

| Quantity | as_written | clean | clean / as_written − 1 | z |
|---|---|---|---|---|
| prompts / decay, 250-750 keV | 0.10594 ± 0.00008 | 0.10932 ± 0.00008 | **+3.19 ± 0.11 %** | +28.7 |
| prompts / decay, 350-650 keV | 0.08911 ± 0.00008 | 0.09162 ± 0.00008 | **+2.82 ± 0.12 %** | +23.3 |
| singles rate 250-750 keV (cps) | 10 132.9 ± 3.6 | 10 462.9 ± 3.6 | **+3.26 ± 0.05 %** | +64 |
| singles rate 350-650 keV (cps) | 9 046.3 ± 3.4 | 9 325.2 ± 3.4 | **+3.08 ± 0.05 %** | +57 |
| V-PET-GEOM LOR fraction (trues within 2 mm), 250-750 | 0.86733 ± 0.00042 | 0.86249 ± 0.00042 | **−0.56 ± 0.07 %** | −8.1 |
| V-PET-GEOM LOR fraction, 350-650 | 0.92900 ± 0.00036 | 0.92634 ± 0.00036 | **−0.29 ± 0.06 %** | −5.2 |
| pre-window singles fraction 0-250 keV | 0.26870 ± 0.00013 | 0.26828 ± 0.00013 | −0.15 ± 0.07 % | −2.2 |
| fraction 250-350 keV | 0.07750 ± 0.00008 | 0.07864 ± 0.00008 | **+1.46 ± 0.15 %** | +9.9 |
| fraction 350-650 keV | 0.65274 ± 0.00014 | 0.65201 ± 0.00014 | −0.11 ± 0.03 % | −3.6 |
| fraction 650-750 keV | 0.000992 ± 0.000010 | 0.001001 ± 0.000009 | +0.9 ± 1.3 % | +0.6 |
| fraction 750-1500 keV | 7.25e-5 ± 0.26e-5 | 7.19e-5 ± 0.25e-5 | −0.8 ± 4.9 % | −0.2 |

The as-written value at 250-750 keV, 10.59 %, matches B1's 10.60 ± 0.03 %.

#### Which resolution? Single-resolution toggles

The clean geometry was run with one resolution put back to its as-written
form (8 chunks = 8.0e6 decays each; opengate overlap check off because the
geometry overlaps again):

* **carter toggle**, seeds 2026122350-57: the clean tungsten end pieces and
  the clipped `carter`/`carter2` are replaced by the as-written
  `carter`/`carter2` tubes (P-3 and the LSO & carter part of P-1 undone);
* **light-guide toggle**, seeds 2026122370-77: the clean light-guide pieces
  are replaced by the four as-written light-guide boxes per block, placed
  before the crystals as in the macro (P-4/P-6 and the LSO & light-guide
  part of P-1 undone);
* **both toggles**, seeds 2026122390-97.

The toggles rebuild the as-written parts inside the clean envelopes.
Overlaps of the as-written parts with the head/block envelopes are
therefore not restored. The toggle results are a decomposition, not a
second as-written model.

| Variant (vs as_written) | prompts/decay 250-750 | prompts/decay 350-650 | singles 250-750 | LOR fraction 250-750 |
|---|---|---|---|---|
| clean | +3.19 ± 0.11 % | +2.82 ± 0.12 % | +3.26 ± 0.05 % | −0.56 ± 0.07 % |
| clean, carter as written | +2.33 ± 0.14 % | +2.24 ± 0.15 % | +1.72 ± 0.06 % | −0.28 ± 0.08 % |
| clean, light guides as written | +2.09 ± 0.14 % | +1.55 ± 0.15 % | +2.45 ± 0.06 % | −0.68 ± 0.09 % |
| clean, carter and light guides as written | +1.38 ± 0.13 % | +1.22 ± 0.15 % | +0.99 ± 0.06 % | −0.18 ± 0.08 % |

Contributions to the +3.19 % (250-750 keV prompts), from the differences of
the rows above:

| Resolution | Contribution |
|---|---|
| carter resolution (P-3, LSO & carter in P-1) | 0.86 ± 0.13 % |
| light-guide resolution (P-4/P-6, LSO & light guides in P-1) | 1.10 ± 0.13 % |
| both together | 1.81 ± 0.13 %, against a sum of 1.96 ± 0.18 % — additive within 0.8σ |
| **not attributed** to carter or light guides | **1.38 ± 0.13 %** (singles: 0.99 ± 0.06 %) |

Where is the unattributed part?

* A diagnostic re-run histogrammed the 250-750 keV singles in crystal-pitch
  bins of z and of the head-frame y coordinate:
  * 4 chunks per variant, 4.0e6 decays;
  * the same seeds as chunks 0-3 above, so this run is a diagnostic, not
    an independent measurement.
* The remaining +1.0 % of singles (both toggles vs as_written) is spread
  over all crystals: about +0.5 to +1.5 % per bin. It is larger in two
  places:
  * the transaxial edge column on the lightguide2 side: +6.6 %, against
    +13.3 % for full clean;
  * the first crystal row at the z = 0 block boundary: +15 %, against
    +20 % for full clean.
* At the axial ends (|z| > 58.6 mm) it is zero (−0.3 % of that region's
  counts). Full clean has +44 % there: the carter toggle accounts for the
  ends completely.

The rest of the resolutions were not toggled one by one:

* **P-1, LSO & world / cylindricalPET.** The crystal back ends protrude
  outside the r = 90.5 mm tube by up to 1.4 mm at the block edges,
  28 077 + 1 574 mm³ in total. A track already in LSO keeps it, but a
  photon that scatters out of one crystal and into the protruding part of
  the next crystal is in world air as written.
* **P-2**, the head sectors and the shrunk block.
* **P-8**, the envelope air.

The spatial pattern points mainly at the first: scattered photons crossing
between crystals at the block edges. **This is not proven by a toggle.**

### PET, bare Na-22 source in air on the v1.1 geometry (B5 case (c))

Configuration `configs/pet/paper/archive_na22_sensitivity_350_650.yaml`:

* forced to `geometry_variant: v1_1`;
* Na-22 ion at 740 kBq;
* 3 µs paralysable block dead time, `keepIfAllAreGoods`;
* 10 chunks of 0.5 s (3.70e6 decays) per mode;
* seeds as_written 2026122400-09, clean 2026122500-09.

Precision of the difference: 0.26 % (250-750 keV) and 0.31 % (350-650 keV).
A 1 % difference would be 3.8σ / 3.2σ.

| Quantity | as_written | clean | clean / as_written − 1 | z |
|---|---|---|---|---|
| prompts / decay, 250-750 keV | 0.08357 ± 0.00015 | 0.08630 ± 0.00015 | **+3.27 ± 0.26 %** | +12.5 |
| prompts / decay, 350-650 keV | 0.05773 ± 0.00013 | 0.05941 ± 0.00013 | **+2.91 ± 0.31 %** | +9.3 |
| singles rate 250-750 keV (cps) | 418 106 ± 290 | 426 341 ± 290 | **+1.97 ± 0.10 %** | +19.8 |
| singles rate 350-650 keV (cps) | 323 427 ± 250 | 328 579 ± 260 | **+1.59 ± 0.11 %** | +14.2 |
| pre-window fraction 0-250 keV | 0.31843 ± 0.00024 | 0.32525 ± 0.00024 | **+2.14 ± 0.11 %** | +20.1 |
| fraction 250-350 keV | 0.07865 ± 0.00014 | 0.07853 ± 0.00014 | −0.15 ± 0.25 % | −0.6 |
| fraction 350-650 keV | 0.41468 ± 0.00025 | 0.40759 ± 0.00025 | **−1.71 ± 0.09 %** | −20.2 |
| fraction 650-750 keV | 0.04528 ± 0.00011 | 0.04528 ± 0.00010 | −0.01 ± 0.33 % | −0.0 |
| fraction 750-1500 keV | 0.13998 ± 0.00018 | 0.14028 ± 0.00018 | +0.21 ± 0.18 % | +1.2 |

The as-written value at 350-650 keV, 5.77 %, matches B5 case (c), 5.79 %.

* **Sensitivity.** The change, +2.9 to +3.3 %, is the same as for the cube
  source.
* **Spectrum.** With a bare source the positrons annihilate in the
  material around the source, including the end rings and the crystals.
  The change in the pre-window spectrum differs from the cube source:
  0-250 keV +2.1 %, 350-650 keV −1.7 %. This fits the end-ring material
  that clean mode turns from W into LSO. The toggles were not run for this
  source.

### SPECT 5MWB10, ROR 30 mm, Tc-99m

Configuration `configs/spect/paper/paper_sensitivity_5MWB10_ror30.yaml`
(Tc-99m sphere, both heads stationary), run through
`validation/reports/spect_sensitivity_diagnostics.py`. Each chunk is
15.5 s × 7.4 MBq. Physics and digitizer are as configured.

| Mode | Chunks | Seeds | Primaries | Exposure (MBq·s) |
|---|---|---|---|---|
| as_written | 8 | 2026122101-08 | 917 617 258 | 917.6 |
| clean, `effective` | 8 | 2026122801-08 | 917 582 520 | 917.6 |
| clean, `intended` | 4 | 2026122901-04 | 458 788 941 | 458.8 |

Rates are counts / exposure in cps/MBq. "Pre-window" is
`Singles_spblurring`, the last stage before the energy window; "final" is
`Singles`, 126-154 keV.

Precision of the clean − as_written difference:

* both heads: 0.20 % (pre-window) and 0.24 % (final), so a 1 % difference
  would be ≥ 4σ;
* per head: 0.28 % and 0.33 %, i.e. 3.0-3.6σ;
* `intended`, with half the statistics: 0.24-0.29 % for both heads and
  0.34-0.41 % per head (2.5-2.9σ).

| Quantity | as_written | clean `effective` | Δ effective | clean `intended` | Δ intended |
|---|---|---|---|---|---|
| pre-window, head 0 | 278.38 ± 0.55 | 277.26 ± 0.55 | −0.40 ± 0.28 % (z −1.4) | 278.60 ± 0.78 | +0.08 ± 0.34 % (z +0.2) |
| pre-window, head 1 | 277.40 ± 0.55 | 277.55 ± 0.55 | +0.06 ± 0.28 % (z +0.2) | 277.69 ± 0.78 | +0.10 ± 0.34 % (z +0.3) |
| pre-window, both | 555.78 ± 0.78 | 554.82 ± 0.78 | −0.17 ± 0.20 % (z −0.9) | 556.29 ± 1.10 | +0.09 ± 0.24 % (z +0.4) |
| final, head 0 | 197.60 ± 0.46 | 197.00 ± 0.46 | −0.30 ± 0.33 % (z −0.9) | 197.73 ± 0.66 | +0.07 ± 0.41 % (z +0.2) |
| final, head 1 | 196.60 ± 0.46 | 196.83 ± 0.46 | +0.12 ± 0.33 % (z +0.4) | 197.25 ± 0.66 | +0.34 ± 0.41 % (z +0.8) |
| final, both | 394.19 ± 0.66 | 393.83 ± 0.66 | −0.09 ± 0.24 % (z −0.4) | 394.99 ± 0.93 | +0.20 ± 0.29 % (z +0.7) |
| pre-window fraction in 126-154 keV | 0.70926 ± 0.00064 | 0.70984 ± 0.00064 | +0.08 ± 0.13 % (z +0.6) | 0.71004 ± 0.00090 | +0.11 ± 0.16 % (z +0.7) |

**Projections** (the ID-binned 72 × 72 image per head, summed over the
chunks).

Per-pixel χ² of the two exposure-scaled images uses a pooled two-sample
test: common rate r = (A + B) / (e_A + e_B), variance r/e_A + r/e_B,
ndf = number of pixels with counts. It is given over all pixels with counts
and over the pixels with ≥ 20 counts:

| Comparison | Head | χ² / ndf (all pixels) | p | χ² / ndf (≥ 20 counts) | p |
|---|---|---|---|---|---|
| effective vs as_written | 0 | 2710.5 / 2725 | 0.57 | 548.6 / 573 | 0.76 |
| effective vs as_written | 1 | 2766.4 / 2749 | 0.40 | 553.9 / 570 | 0.68 |
| intended vs as_written | 0 | 2471.2 / 2438 | 0.31 | 571.7 / 549 | 0.24 |
| intended vs as_written | 1 | 2535.3 / 2494 | 0.28 | 521.4 / 543 | 0.74 |

**Pinhole spots.** For each of the five apertures per head, the counts and
the centroid are taken within 8 px of the spot predicted for the source
centre (`inveon.spect.collimators.project_point`):

* The 10 spot rates per mode are 26-52 cps/MBq, ± 0.6-0.9 % (effective) and
  ± 0.8-1.1 % (intended).
* Rate differences:
  * effective: −1.2 % to +0.6 %, except head 1 keel 4, +2.49 ± 0.92 %
    (z +2.7);
  * intended: −0.6 % to +1.0 %, all |z| ≤ 0.9.
* The head 1 keel 4 outlier: with 10 spots compared, one |z| ≥ 2.7 has
  about a 7 % chance. The as-written head 1 keel 4 rate is itself 2.3 %
  below head 0 keel 4 (z −2.6), while clean is symmetric. It is therefore
  not counted as significant.
* Centroid shifts: all ≤ 0.046 px, with |z| ≤ 2.1. The centroid errors are 0.015-0.026 px.

### SPECT 1MGP10, ROR 30 mm, Tc-99m

The 1MGP10 head has no overlaps as written. Clean mode builds it unchanged,
and both precedences give the same head. Run with the **same** seed in both
modes (2026122601, one 15.5 s chunk, 114 705 110 primaries):

* every branch of every digitizer stage is **identical** (91 branches,
  7 stages: 18 922 pre-window and 12 578 final singles, both heads), and so
  is the projection file;
* the difference is therefore exactly 0 at any statistics.

Runs with independent seeds were not made for 1MGP10. They would only
measure Poisson noise between two identical geometries.

## Plain answers

| Quantity | Significant difference clean vs as_written? |
|---|---|
| PET prompts/decay 250-750 keV, cube source | **yes**, +3.19 ± 0.11 % |
| PET prompts/decay 350-650 keV, cube source | **yes**, +2.82 ± 0.12 % |
| PET prompts/decay 250-750 keV, bare Na-22 in air | **yes**, +3.27 ± 0.26 % |
| PET prompts/decay 350-650 keV, bare Na-22 in air | **yes**, +2.91 ± 0.31 % |
| PET singles rate (both sources, both windows) | **yes**, +1.6 to +3.3 % |
| PET energy-window fractions | **yes** for 250-350 keV (+1.5 %, cube) and for 0-250 / 350-650 keV (Na-22, +2.1 / −1.7 %); no for 650-750 and 750-1500 keV |
| PET V-PET-GEOM LOR fraction | **yes**, −0.56 ± 0.07 % (250-750), −0.29 ± 0.06 % (350-650); small in absolute terms (0.867 → 0.862) |
| SPECT 5MWB10 singles before the window, per head and both (effective and intended) | **no**: \|Δ\| ≤ 0.40 % with σ 0.20-0.34 % |
| SPECT 5MWB10 final singles, per head and both (effective and intended) | **no**: \|Δ\| ≤ 0.34 % with σ 0.24-0.41 % |
| SPECT 5MWB10 projection (per-pixel χ²) | **no**: p = 0.24-0.76 |
| SPECT 5MWB10 pinhole spot rates and positions | **no**: one spot at z +2.7 among 10, consistent with chance; centroid shifts ≤ 0.05 px |
| SPECT 1MGP10 (all quantities) | **no**: identical output; the geometry is unchanged |

## Reproduction

```bash
export PYTHONPATH=src
# PET, one chunk (CASE cube|na22; MODE as_written|clean|clean_carter_as_written|
# clean_lightguides_as_written|clean_carter_lightguides_as_written; K = chunk)
python validation/reports/b6_clean_geometry.py pet-run cube clean 0 OUT/pet
python validation/reports/b6_clean_geometry.py pet-analyse OUT/pet --json OUT/pet/b6_pet_analysis.json
# SPECT, one chunk (15.5 s x 7.4 MBq = 1.147e8 Tc-99m photons)
python validation/reports/spect_sensitivity_diagnostics.py OUT/spect/5MWB10_clean/c1 \
    --tag 5MWB10_ror30 --duration-s 15.5 --seed 2026122801 \
    --geometry-mode clean --clean-precedence effective
python validation/reports/b6_clean_geometry.py spect-analyse 5MWB10_ror30 \
    as_written=OUT/spect/5MWB10_aw clean=OUT/spect/5MWB10_clean \
    intended=OUT/spect/5MWB10_intended --json OUT/spect/b6_5MWB10.json
# overlap inventory and masses
python validation/reports/b6_clean_geometry.py inventory --n-pet 3000000 --n-spect 3000000 --json OUT/inventory.json
```

Seeds: `SEEDS` in `validation/reports/b6_clean_geometry.py`. The per-chunk
outputs (347 MB in total) were kept in the session scratch area and are
not committed. Wall time on the shared 4 cores:

* PET cube: about 1.3 min per 1e6-decay chunk;
* PET Na-22: about 4 min per 0.5 s chunk;
* SPECT: about 5-10 min per chunk.

## Uncertainties and limitations

* **Same-seed comparisons need the overlap check held equal.** Clean mode
  turns opengate's overlap check on by default. On opengate 10.0.3 that check
  draws from the run's random stream, so a clean and an as-written run with
  the same seed follow different event sequences even where the geometry is
  identical (1MGP10: same hits, event numbers shifted). On 10.1.2 the outputs
  are byte-equal with the defaults. Set `geometry.opengate_overlap_check` to
  the same value in both runs for a bit-for-bit comparison; statistical
  comparisons with independent seeds are unaffected.

* **Statistical errors** are Poisson (counts); ratio errors are propagated.
  The mass and volume errors are Monte Carlo sampling errors.
* **The transport-effective material** in the precedence tables comes from
  geantinos, i.e. straight tracks from the source. Real photons scatter;
  for scattered tracks in overlaps the as-written material is history
  dependent and has no single value.
* **The toggles are approximate**: they rebuild the as-written parts inside
  the clean envelopes (see above).
* **The unattributed 1.4 % of the PET difference** has a spatial signature
  but was not isolated by a toggle.
* **Only one Geant4 version** was used (11.4.3, opengate 10.1.2). The
  as-written results in overlap regions may differ on other versions.
* **The precedence is a modelling choice, not a validated correction.**
  Neither mode is validated against legacy or measured data. Clean mode
  does not explain the PET discrepancy with the paper: it moves the port
  further above the published 9.1 / 6.6 % for the cube source; for the
  bare source, 5.94 % vs 6.6 % at 350-650 keV.
