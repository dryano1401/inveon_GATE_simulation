# Scientific specification — Inveon PET/SPECT/CT port to OpenGATE 10

Phase 1 deliverable, written by the scientific architect before any
implementation. It is the contract the implementation is audited against.

* Legacy source: `legacy/inveon/` (see `INVENTORY.md`). References are `file:line`.
* Legacy defaults not written in the macros were read from GATE **v7.0** source
  (closest public tag to the 6.1/6.2 release actually used); such items are
  marked **[v7.0 proxy]**.
* Target: **opengate 10.1.2 / opengate-core 10.1.2**, Geant4 **11.4.3**
  (`geant4-11-04-patch-03 [MT]`), ITK 5.4, Python 3.13, Linux x86-64.
  Every API named below was located in the installed package; the implementer
  must still confirm behaviour with a test before relying on it.
* Requirement IDs: `SH-` shared, `PET-`, `SP-` SPECT, `CT-`, `OUT-` outputs.
  Legacy anomalies are `F-` findings. Decisions are in `DECISION_LOG.md` (`D-`).

Units below are mm, keV, s, Bq, degrees unless stated.

---------------------------------------------------------------------------

## 0. Governing principles

1. **As-written first.** The default build of every modality reproduces what the
   legacy macros *say*, including their inconsistencies, because that is the
   model that was validated and published. Where the legacy text is
   self-contradictory or navigator-dependent, the port reproduces the same
   Geant4 volume tree and records the anomaly; it does not silently "fix" it.
   **Owner-approved exceptions** (model owner, 2026-12-20): for exactly three
   parameters the default is the configuration of the published model (Lee et
   al. 2013), not the shipped macro — CT `detector.extent: full` (D-007, CT-1),
   CT cone half-angle 11.0123° from the commented line
   `CT/mac/source_80v.mac:111` (D-017, CT-2), and the PET multiples policy
   `takeWinnerOfGoods` (D-018, PET-4). The shipped-macro values stay available
   as explicit, labelled variants (`configs/ct/as_shipped.yaml`,
   `configs/pet/as_shipped.yaml`).
2. **Corrections are opt-in and named.** Any deviation from the as-written model
   is a separately named configuration variant, off by default, with a
   `DECISION_LOG.md` entry — except the owner-approved defaults listed under
   principle 1, whose as-shipped counterparts are the named variants.
3. **No legacy numbers exist to compare against** (`INVENTORY.md` §7). No claim
   of legacy-equivalence or experimental equivalence may be made by this
   project until such data are supplied.
4. Three independent simulations. The archive defines **no** common frame,
   bed or registration between PET, SPECT and CT; the port must not invent one
   (see §6).

---------------------------------------------------------------------------

## 1. Shared conventions

### SH-1 Coordinate system
Right-handed world frame, origin at the scanner isocentre.
PET and SPECT: **Z is the scanner axis**; X/Y transaxial. CT: the X-ray beam
axis is **Z**; the object's long axis is rotated onto X (§5).

### SH-2 Placement semantics [v7.0 proxy]
`GateVolumePlacement` builds `R.rotate(-angle, axis)` and passes it to
`G4PVPlacement` as a frame rotation. The daughter is therefore **actively
rotated by +angle about `axis`**, then translated; the translation is expressed
in the mother frame and is *not* rotated. Order of GATE operations for one
volume: placement → moves → repeaters.

OpenGATE `volume.rotation` must be set to the active matrix
`Rotation.from_rotvec(+angle * axis)`. A unit test must map three non-collinear
local points through both conventions for at least one rotated legacy volume
(`Housing`, `collimatorhole1r1`, `Phantom_rotate`).

### SH-3 Repeaters [v7.0 proxy]
* `cubicArray` (auto-centre on by default): copy index `n = i + nx*(j + ny*k)`,
  **x fastest, then y, then z**; position
  `p0 + (i - (nx-1)/2, j - (ny-1)/2, k - (nz-1)/2) * pitch`.
* `ring`: copy `i` is the original rotated about the axis `(0,0,0)→(0,0,1)` by
  `+i * 360°/N` (first angle 0), with auto-rotation of the volume itself.
  Counter-clockwise seen from +Z.
* `orbiting` move: rotation of position by `velocity * t` about `point1→point2`
  (default `(0,0,0)→(0,0,1)`), auto-rotation on, **default velocity 0**.
  The angle is evaluated once per run at the run start time.

### SH-4 Materials
Use the legacy `GateMaterials.db` unchanged (loaded with
`sim.volume_manager.add_material_database`). Materials used and their legacy
definitions:

| Name | Density | Composition (as in DB) | Used for |
|---|---|---|---|
| Air | 1.29 mg/cm³ | N .755268, O .231781, Ar .012827, C .000124 (mass) | fillers, CT world |
| Vacuum | 1e-6 mg/cm³ | H | **default of any volume with no `setMaterial`** |
| worldDefaultAir | 1.290 mg/cm³ | N 0.7, O 0.3 (mass) | **world when no material is set** (PET, SPECT) |
| LSO | 7.4 g/cm³ | Lu2 Si1 O5 | PET crystal |
| Lead | 11.4 g/cm³ | Pb | PET `BACK`, SPECT housing, shielding |
| Tungsten | 19.3 g/cm³ | W | PET end shields, **SPECT collimators** (macro comment says alloy 95W/3.5Ni/1.5Cu at unknown density; pure W is what is simulated) |
| Plastic | 1.18 g/cm³ | C5 H8 O2 | PET light guides, SPECT crystal matrix |
| NaI | 3.67 g/cm³ | Na1 I1 | SPECT crystal |
| Glass | 2.5 g/cm³ | Na .102 Ca .051 Si .248 O .599 | SPECT back compartment |
| Polyethylene | 0.96 g/cm³ | H2 C1 | phantoms, bed |
| Water | 1.00 g/cm³ | H2 O1 | phantoms |
| Silicon | 2.33 g/cm³ | Si | CT detector |
| PMMA | 1.195 g/cm³ | H .080541 C .599846 **S .319613** | `SPECTIQ_part1` base — DB entry lists sulphur where oxygen is expected (F-MAT1); reproduce as written |

`worldDefaultAir` is created by GATE in C++ and is not in the DB; the port must
define it explicitly (two elements, mass fractions 0.7/0.3, A 14.01 and 16.00).
A test must assert density and composition of every material above against the
DB text.

### SH-5 Physics
Legacy lists (per-process `addProcess`/`setModel`):

| | PET (`PET/mac/physics.mac`) | SPECT (templates) and CT (`CT/mac/physics.mac`) |
|---|---|---|
| Photoelectric | Standard | Standard |
| Compton | **Standard** | **Penelope** |
| Rayleigh | Penelope | Penelope |
| e- ionisation, bremsstrahlung, msc | Standard | Standard |
| e+ ionisation, bremsstrahlung, msc, annihilation | Standard | not registered |
| Radioactive decay | registered, unused (no ion source) | — |
| Production cuts | default 1.0 mm world [v7.0 proxy] | default 1.0 mm; `inveonSPECT.mac:202-203` sets gamma 1 mm / e- 10 mm in `SPECThead` |
| Atomic de-excitation | not requested | not requested |

OpenGATE 10 exposes Geant4 reference EM constructors, not per-process model
selection, so the legacy mixtures **cannot be reproduced exactly** (and Geant4
9.4→11.4 changed cross-section data regardless). Mapping (D-003):

| Modality | Physics list | Rationale |
|---|---|---|
| PET | `G4EmStandardPhysics_option4` | Klein–Nishina-class Compton, modern msc/ionisation; positron transport needed for the e+ sources |
| SPECT, CT | `G4EmPenelopePhysics` | Penelope Compton and Rayleigh as in legacy |

Global production cut 1 mm for gamma/e-/e+ in all modalities; the
`SPECThead` region cuts of `inveonSPECT.mac` are applied only in that protocol.

**Atomic de-excitation** is the one physics switch with a first-order effect on
results: with fluorescence on, photo-absorption in W/Pb emits K X-rays
(59/75 keV) and NaI/LSO show escape peaks. In Geant4 9.4 the Standard
photoelectric model emitted no fluorescence. The port exposes
`physics.atomic_deexcitation` with values `legacy_off` (fluo, Auger, PIXE all
off) and `on`. **Default `legacy_off`** to match the published model; this
trades physical completeness for legacy consistency (decision D-004). By
owner decision D-020 the shipped low-energy SPECT configurations (I-125, and
I-123 with the 25-45 keV window) use `on`, a documented deviation from the
legacy physics for those protocols only.

SH-5 is classified *semantic change*. Its quantitative effect must be bounded
by the sensitivity runs in `VALIDATION_PLAN.md` (V-PHY-*).

### SH-6 Random numbers and time
Legacy: MersenneTwister (PET, CT, calibration) or Ranlux64 (SPECT templates),
seed `auto`. Port: MersenneTwister, **explicit integer seed recorded per run**;
`auto` allowed only when the drawn seed is written to the run manifest. Bit
identity with legacy is not expected and not a goal.

Acquisition time is expressed as `sim.run_timing_intervals`, one interval per
legacy time slice.

### SH-7 Overlapping legacy geometry
Many legacy volumes protrude from or overlap their mother/siblings
(F-PET1..3, F-SP1..3, F-CT1, F-CT3, F-PH1). Geant4 does not define behaviour in
that case. The as-written build reproduces the same volume tree with the same
daughter insertion order; `check_volumes_overlap` is run once and its output
stored as an artefact, and the known findings are asserted as the *expected*
overlap list so that any new overlap fails the test.

---------------------------------------------------------------------------

## 2. PET (`PET/mac/inveonPET.mac`)

### PET-1 Volume tree

| Volume | Mother | Solid | Dimensions | Translation | Material | Repeater |
|---|---|---|---|---|---|---|
| world | — | box | 500³ | — | worldDefaultAir | — |
| cylindricalPET | world | tube | Rmin 80.5, Rmax 90.5, height 127.2 | 0 | Air | — |
| carter | world | tube | Rmin 50, Rmax 120, height 10 | z −63.6 | Tungsten | — |
| carter2 | world | tube | same | z +63.6 | Tungsten | — |
| head | cylindricalPET | box | 20 × 31.8 × 127.8 | x 85.5 | Air | ring ×16 |
| block | head | box | 20 × 32 × 32 | 0 | Air | cubicArray 1×1×4, pitch z 32 |
| lightguide1 | block | box | 10 × **0.1** × 32 | (−5, +15.9, 0) | Plastic | — |
| lightguide2 | block | box | 10 × 1 × 32 | (−5, −15.9, 0) | Plastic | — |
| lightguide3 | block | box | 10 × 32 × 1 | (−5, 0, +15.9) | Plastic | — |
| lightguide4 | block | box | 10 × 32 × 1 | (−5, 0, −15.9) | Plastic | — |
| crystal | block | box | 10 × 1.59 × 1.59 | 0 | Air | cubicArray 1×20×20, pitch 1.6 |
| LSO | crystal | box | 10 × 1.59 × 1.59 | 0 | LSO | — |
| BACK | crystal | box | 10 × 1.59 × 1.59 | x +10 | Lead | — |
| BED | world | box | 25 × 2.5 × 80 | y −12.5 | Polyethylene | — |

Counts: 16 heads × 4 blocks × 400 crystals = **25 600** LSO elements; LSO
radial extent 80.5–90.5; crystal pitch 1.6 (0.01 gap); axial block pitch 32;
ring inner diameter 161.

System `cylindricalPET`: rsector=`head`, module=`block`, crystal=`crystal`,
layer0=`LSO`. Sensitive detector: `LSO` only.

Findings (reproduce as written, list as expected overlaps):

* **F-PET1** `head` (r 75.5–95.5, length 127.8) protrudes from `cylindricalPET`
  (r 80.5–90.5, length 127.2); `block` (32 wide, 4 × 32 = 128 long) protrudes
  from `head` (31.8 × 127.8).
* **F-PET2** `BACK` (lead, x 5–15 in the crystal frame) lies wholly outside its
  mother `crystal` (x ±5). It is very probably never entered by any track, i.e.
  the lead backing is likely absent from the transported geometry.
* **F-PET3** Light guides: `lightguide1` is 0.1 thick while 2–4 are 1 thick;
  2–4 protrude 0.4 beyond the block; all four overlap the outer crystal rows
  and occupy only the front half (x −10…0) while crystals span x −5…+5.
* **F-PET4** `carter`/`carter2` (z ±58.6…±68.6) intersect the ends of
  `cylindricalPET` (z ±63.6) and of the heads (z ±63.9).
* **F-PET5** The bed is polyethylene although the comment says carbon fibre and
  "for visualisation purpose only"; it is nevertheless transported.

### PET-2 Identifier mapping (must be a tested bijection)
`rsectorID` 0–15 = ring index (SH-3); `moduleID` 0–3 = axial block index,
increasing z; `crystalID` 0–399 = `iy + 20*iz` within the block (SH-3);
`layerID` 0. The port must provide `legacy_ids(volume copy numbers) →
(rsectorID, moduleID, submoduleID=0, crystalID, layerID=0)` and the inverse, and
a table of all 25 600 crystal centres in world coordinates with a test that
(a) the map is bijective, (b) centres computed analytically from this section
equal the centres queried from the built Geant4 geometry within 1e-6 mm.

### PET-3 Singles chain (`inveonDigitizer250750_simple.mac`)

| # | Legacy module | Parameters | Semantics [v7.0 proxy] | OpenGATE 10.1.2 candidate |
|---|---|---|---|---|
| 1 | adder | — | per event, per `LSO` volume: energy sum, energy-weighted centroid, earliest time | `DigitizerAdderActor`, `policy="EnergyWeightedCentroidPosition"`, `group_volume`=crystal |
| 2 | readout | depth 1 | regroup at **rsector (head) level**: one pulse per head per event, energy sum; position/IDs are replaced by an incoming pulse when its energy exceeds the **running sum so far** (`GateReadout.cc:54-58`), which is not always the highest-energy pulse (corrected after implementation review) | `DigitizerReadoutActor` / `DigitizerAdderActor` `policy="EnergyWinnerPosition"`, `group_volume`=head. Must keep the winner's crystal ID. |
| 3 | blurring | 0.146 FWHM at 511 | Gaussian, `sigma = R0*sqrt(E0/E)*E/2.35482` | `DigitizerBlurringActor`, `blur_method="InverseSquare"`, `blur_resolution=0.146`, `blur_reference_value=511 keV` |
| 4 | thresholder | 250 | keep E ≥ 250 | `DigitizerEnergyWindowsActor` one channel 250–750 |
| 5 | upholder | 750 | keep E ≤ 750 | (same) |
| 6 | deadtime | 7 000 000 ps = 7 µs, paralysable, volume `block` | per block, time-ordered; a pulse is kept if `t ≥ rebirth`; **every** pulse (kept or not) sets `rebirth = t + τ` | `DigitizerDeadTimeActor`, `policy="Paralyzable"`, `dead_time=7 µs`, `group_volume`=block |

Notes: the dead time module is fed head-level pulses but groups on `block`
using the winner's volume ID. Inclusive/exclusive bounds of threshold and
uphold, and the paralysable update rule, must be confirmed against v7.0 source
and covered by a deterministic unit test on a synthetic singles list. If the
native actor differs from legacy in any tested case, implement the stage
offline in Python instead (classification *emulation*) and say so in the matrix.

### PET-4 Coincidence processing

| Legacy object | Window | Offset | Other |
|---|---|---|---|
| `Coincidences` (default sorter) | 3.432 ns | 0 | defaults |
| `delay` (second sorter) | **37 ns** | 535 ns | defaults |
| `finalCoinc` (coincidenceChain) | inputs `delay`, `Coincidences`; `usePriority true` | | no processing modules inserted |

Legacy sorter defaults [v7.0 proxy]: `minSectorDifference = 2` (rsector index
difference, cyclic over 16), `allPulseOpenCoincGate = false` (single window,
opened by the first single not inside a window), sector depth 1, multiples
policy `keepIfAllAreGoods` (the shipped digitizer macro sets none, so the
archive ran with it). With that policy a window holding more than two
singles is kept as a multi-pulse and then **discarded by
`GateCoincidenceDigiMaker`** (it writes only 2-pulse coincidences). Net effect:
a coincidence is written iff the window contains exactly two singles and their
head indices differ by at least 2 (cyclically).

**Default multiples policy (owner decision D-018, 2026-12-20):**
`takeWinnerOfGoods`, the policy of the published model — of a window with more
than two singles, the valid pair (sector difference ≥ 2) with the largest
summed energy is written. `keepIfAllAreGoods` remains selectable
(`pet.coincidence.multiples_policy`; `configs/pet/as_shipped.yaml`). Measured
effect on the paper sensitivity protocol (1e6 decays): 10.604 % vs 10.533 %
at 250–750 keV, 8.936 % for both at 350–650 keV
(`validation/reports/B1_pet_sensitivity.md`).

OpenGATE's `CoincidenceSorterActor`/`coincidences_sorter` offer
`RemoveMultiples`, a `multi_window=False` mode and a window `offset`, but
validity is a transaxial *distance*, not a sector difference, and there is no
coincidence chain. **Requirement:** implement a deterministic offline sorter in
Python (`inveon.pet.coincidence`) that ports the v7.0 algorithm (window
opening, waiting list, offset window, validity by sector difference, multiples
handling) and reads the singles produced by PET-3. The native actor may be
offered as an alternative but is not the reference path. Classification:
*emulation*.

The delayed window is 37 ns wide versus 3.432 ns prompt (F-PET6). Reproduce as
written; any randoms estimate derived from `delay` must be scaled by
3.432/37 and that scaling documented — the legacy package does not do so.

`finalCoinc` (v7.0 `GateCoincidencePulseProcessorChain::MakeInputList`):
a time-ordered merge of the input coincidence streams; with `usePriority true`
equal-time entries keep input order (`delay` before `Coincidences`), otherwise
the order is random. No processing module is inserted, so the output is simply
the union of prompts and delayeds sorted by time. Its tree is not enabled in the
legacy ROOT settings. Port as a trivial, tested merge function.

### PET-5 Sources and phantoms

| Macro | Particle (as finally configured) | Activity | Geometry | Notes |
|---|---|---|---|---|
| `voxelized_eppen_200micro_F18.mac` (default) | back-to-back 511 keV photons, collinear | `5.7382 Bq × voxel value` | 412×412×468 voxels, 0.105771; corner at (−21.788826, −21.788826, −24.750414) mm → centred | The earlier `e+`/`Fluor18` lines are overridden by the later `gamma`/`Mono`/`backtoback` lines. No positron range, no acollinearity. Half-life 6586 s forced. |
| `NEMA_NU_4_MOUSE_F18_250m.mac` | back-to-back 511 | 25 µCi = 925 kBq (file name says 250 µCi; **value in macro is 25 µCi**) | cylinder r 1.6, half-length 30, centre (0,−10,0) | F-PET7 |
| `NEMA_NU_4_RAT_F18_500m.mac` | back-to-back 511 | 500 µCi = 18.5 MBq | cylinder r 1.6, half-length 70, centre (0,**−17.5**,0) while the hole is at (0,**+17.5**,0) | F-PET8: source lies in solid polyethylene, 35 mm from the water line |
| `voxelized_NEMA_emission.mac` | **e+**, `Fluor18` spectrum, iso | `4 Bq × voxel value` | 307×307×768, **0.211542** (header), corner (−32.471697, −32.471697, −81.232128) | true positrons; comment block is stale |
| `NEMAIQ_part2.mac` | e+, `Fluor18`, iso | maincylinder 465 400; rods 210.7895 / 374.7394 / 843.1581 / 45.9074 / 93.6867; bottom 3384 Bq | analytic cylinders; `Forbid water_cylinder`, `Forbid air_cylinder` | |

OpenGATE mapping: `GenericSource` with `particle="back_to_back"` (energy forced
to 511 keV mono, `accolinearity_flag=False`) or `particle="e+"` with
`energy.type="F18_analytic"` (to be confirmed as the same parametrisation as
GATE `Fluor18`; if it is not, port the GATE formula — do not substitute a
tabulated spectrum silently); `half_life=6586 s`; `VoxelSource` for images.
Decay must reduce the emitted number exactly as `A0·exp(−ln2·t/T½)` integrated
over each run.

Voxel images are GATE ASCII (`nx ny nz`, `dx dy dz` in mm, then integers, **x
fastest, then y, then z**). Convert losslessly to MetaImage with an explicit
origin so that the image centre is at the legacy position; assert voxel count,
value histogram and total activity against the ASCII file. Activity = value ×
scale for value > 0.

`gps/Forbid` has no OpenGATE equivalent. Emulate by confining the source to a
volume whose solid is the emission cylinder minus the forbidden cylinders
(boolean solid), or by an equivalent voxelised activity map; either way the
emitted activity must be the legacy activity, uniformly distributed over the
non-forbidden region, and the test must show zero emissions inside the
forbidden solids.

Phantoms: `voxelized_eppen_phantom.mac` (labels 0 Air, 1 Water, 2 Plastic,
3 Polyethylene; `regularMatrix` centred at origin), `NEMA_NU_4_MOUSE.mac`
(polyethylene r 12.5 × 70; air hole r 1.6 at y −10; water line r 1.6 × 60),
`NEMA_NU_4_RAT.mac` (r 25 × 150; hole at x +17.5 — differs from the `_F18_500m`
variant where it is at y +17.5), `NEMAIQ_part1.mac`.

* **F-PH1** The analytic IQ phantoms (`NEMAIQ_part1`, SPECT `NEMA_NU_4_IQ*`,
  `SPECTIQ_part1`) are built from overlapping world-level siblings and from a
  daughter (`lower`) placed in the bore of a hollow tube mother, and two
  volumes carry swapped names/materials (`water_cylinder` is Air,
  `air_cylinder` is Water). What Geant4 transports is navigator-dependent and
  very likely not what the comments describe. As-written reproduction is
  required for traceability, but these phantoms must be labelled
  **not validated** until a clean variant is approved (D-006).
* The voxelised eppen phantom (43.6 × 43.6 × 49.5 mm) overlaps `BED`
  (y −13.75…−11.25) (F-PET9).

### PET-6 Acquisition
`setTimeSlice 1 s`, start 0, stop 10 s → ten 1 s runs. No motion.

### PET-7 Output (legacy)
ROOT file `inveonPET`: Hits off, Singles on, Coincidences on, `delay` on.
The port writes `Singles`, `Coincidences`, `delay` with the legacy branch
meanings (see OUT-1).

---------------------------------------------------------------------------

## 3. SPECT

### SP-1 Head and repeaters
`SPECThead`: box 200 × 203 × 237, Air, child of world (worldDefaultAir),
translation `(T, 0, 0)`.

| Protocol | T | Stated meaning |
|---|---|---|
| ROR 25 | 123.5 | ROR − d(2.5) + 100 |
| ROR 30 | 127.5 | |
| ROR 35 | 132.5 | |
| flood | 457.5 | ROR 360 |

General rule in the macros: `T = ROR − 2.5 + 100`; the collimator front face is
at world radius `T − 100`. `/control/alias ROR` is defined but **never used**
(F-SP4), so ROR is whatever translation line is uncommented; in both shipped
templates that is 127.5 although the alias says 25. The port takes ROR as a
config value and derives T, with the legacy T values as tested fixtures.

Ring repeater ×2 (heads at 0° and 180°; `inveonSPECT.mac` uses 1). Orbiting
move about Z; speed per protocol (0 if unset).

### SP-2 Housing (per collimator; rotation +90° about Y, see SH-2)
`Housing`: Lead `trpd` X1 114, Y1 75, X2 237, Y2 203, Z 66, at x −52
(−57 for 5MWB10). `HousingInterior`: Air `trpd` 104/65/227/193, Z 56, at local
z +5. `HousingHole`: Air box 46 × 46 × 10 at local z −28.

`trpd` = `G4Trd` minus a box. The box is 0.1 mm³ and, because its position is
never set, sits at the **default (10, 10, 10) mm** [v7.0 proxy]. Build with
`TrdVolume` and `subtract_volumes` at that position. In the collimator plates
the box lies outside the solid (no effect); in the housing it removes a 0.1 mm
cube (negligible, but reproduce) (F-SP5).

### SP-3 Collimators
All: Tungsten `trpd` X1 = X2 = 96.93, Y1 46, Y2 71.92, rotated +90° about Y.
Aperture = front cone (Air) + keel cylinder (Air) + back cone (Air).

| Collimator | Plate thickness | Plate translation | Front cone Rmax1→Rmax2, h | Keel r, h | Back cone Rmax1→Rmax2, h | Local z of cone / keel / cone | Crystal macro (FL) |
|---|---|---|---|---|---|---|---|
| 1MGP10 | 15 | (−92.5, 0, −6.035) | 2.8→0.5, 2.3 | 0.5, 0.4 | 0.5→12.8, 12.3 | −6.35 / −5 / +1.35 | 95 |
| 1MHR05 | 15 | same | 2.65→0.25, 2.4 | 0.25, 0.2 | 0.25→12.65, 12.4 | −6.3 / −5 / +1.3 | 95 |
| 1MHR05_30 | 15 | same | 2.65→1.5, 2.4 | 1.5, 0.2 | 1.5→12.65, 12.4 | −6.3 / −5 / +1.3 | 95 |
| 1MME30 | 15 | same | 8.4→1.5, 6.9 | 1.5, 1.2 | 1.5→8.4, 6.9 | −4.05 / 0 / +4.05 | **90** |
| 5MWB10 | 10 | (−95, 0, −6.035) | see below | | | | 90 |

Single-pinhole apertures are daughters of the plate at local (−6.035, 0, z).
The header of `1MME30.mac` says FL 30 while it includes the FL 90 crystal
(F-SP6).

**5MWB10** (`5MWB10.mac`): five apertures, each made of a Tungsten box
11.23 × 11.23 × 10 containing a front cone 4.0297→0.5 (h 4.6, z −5), keel
r 0.5 h 0.4 (z −2.5) and back cone 0.5→9.1708 (h 11.3, z +3.35).

| Hole | Carrier `…r1` (box 11.23 × 11.23 × 15, **material unset → Vacuum**) translation | Carrier rotation | Inner box translation / rotation |
|---|---|---|---|
| 0 | none — inner box directly in plate at (−6.035, 0, 0) | — | — |
| 1 | (−14.035, −12, −2.5) | +21.8014° about X | (0,0,2.5) / −7.5946° about Y |
| 2 | (−21.035, +7, −2.5) | −13.1340° about X | (0,0,2.5) / −14.9314° about Y |
| 3 | (+1.965, +12, −2.5) | −21.8014° about X | (0,0,2.5) / +7.5946° about Y |
| 4 | (+8.965, −7, −2.5) | +13.1340° about X | (0,0,2.5) / +14.9314° about Y |

Findings:

* **F-SP1** In 5MWB10 the cones extend beyond their 10 mm Tungsten box in z
  (front cone z −7.3…−2.7, back cone z −2.3…+9.0) and the back cone exceeds the
  box half-width (9.17 > 5.615) for z > 4.37.
* **F-SP2** The carrier boxes are Vacuum, 15 mm long in a 10 mm plate, tilted,
  and extend through the plate front face out of `SPECThead` into the world.
  Where carrier vacuum intersects the plate it replaces tungsten around the
  tilted apertures. This affects penetration near holes 1–4.
* **F-SP3** The plate front face coincides with the `SPECThead` boundary
  (x = −100), so every protrusion on that side leaves the head volume.

These are the as-written model and must be built exactly (same mothers, same
insertion order). They are the most consequential geometry anomalies in the
package; a clean multi-pinhole variant is a candidate correction (D-006).

### SP-4 Detector (`*_pixelatedcrystal.mac`)

| Volume | Solid | FL 95 (1MGP10, 1MHR05) | FL 90 (1MME30, 5MWB10) | Material |
|---|---|---|---|---|
| crystal | box 10 × 158.4 × 158.4 | x −7.5 | x −12.5 | Plastic |
| module | box 10 × 52.8 × 52.8, cubicArray 1×3×3 pitch 52.8 | in crystal | | Plastic |
| pixel | box 10 × 2 × 2, cubicArray 1×24×24 pitch 2.2 | in module | | NaI |
| compartment | box 15 × 158.4 × 158.4 | x +5 | x 0 | Glass |
| shielding | box 15 × 158.4 × 158.4 | x +20 | x +15 | Lead |

72 × 72 = 5184 NaI pixels per head, 2.0 mm on a 2.2 mm pitch, 10 mm thick.
Pinhole plane to crystal front face: plate front at x −100, pinhole centre
2.5 behind it (x −97.5); crystal front at x −12.5 (FL 95: 85 mm to the front
face, 90 to the crystal centre) — the "FL" label refers to the crystal
mid-plane ± 5. Record, do not adjust.

System `SPECThead`: `crystal` level ← `module`, `pixel` level ← `pixel`.
Sensitive detector: `pixel`. Phantom SD (scatter bookkeeping only):
`compartment`, `shielding`, `SPECThead`, `collimator`, `Housing`
(+ `HousingInterior` in the calibration macros) and the phantom volumes.

IDs: `headID` 0/1 (ring copy), `crystalID` 0–8 = `my + 3*mz` (module index),
`pixelID` 0–575 = `py + 24*pz`. In the head frame after SH-2 the module/pixel
y index runs along world Y and the z index along world Z for head 0; for head 1
(rotated 180° about Z) world Y is reversed and Z unchanged. Tested bijection
and centre table as for PET-2.

### SP-5 Digitizer chains

Common: adder → readout depth 2 (**pixel level**, i.e. no regrouping beyond the
adder) → energy blurring (inverse-square law) → `spblurring` → thresholder →
upholder.

| Macro | Resolution @ E ref | spblurring | Window |
|---|---|---|---|
| COBALT57_digitizer | 0.14 @ 122 | 2 mm | 110–134 |
| COBALT57_digitizer15 | 0.15 @ 122 | 2 mm | 110–134 |
| COBALT57_digitizer16 | 0.16 @ 122 | 2 mm | 110–134 |
| T99M_digitizersp20 | 0.14 @ 140 | 2.0 mm | 126–154 |
| I123_digitizer_HI | 0.079 @ 159 | 0.8 mm | 147.87–170.13 |
| I123_digitizer_LO | 0.14 @ 159 | 0.8 mm | 25–45 |
| I125_digitizer | 0.44 @ 27 | 0.8 mm | 25–45 |

`spblurring` [v7.0 proxy] adds a Gaussian (σ = value/2.35) to the **position**
of the pulse in the pixel frame on all three axes; it does **not** change
`headID/crystalID/pixelID`. The README states that the v6.1 version was
buggy and that the authors therefore built projections from the IDs. Hence:

* the **reference projection** (SP-7a) is independent of `spblurring`;
* `spblurring` affects only the position-binned Interfile projection (SP-7b),
  which is ported with v7.0 semantics using `DigitizerSpatialBlurringActor`
  and labelled *semantic change — legacy v6.1 behaviour was a known bug and is
  not reproduced*.

### SP-6 Sources

| Macro | Emission | Activity | Geometry |
|---|---|---|---|
| COBALT57_point | 122 keV mono | 20 µCi = 740 kBq | point at origin |
| COBALT57_WATER_PHANTOM | 122 keV mono | 20 µCi | point at origin + PE/water vial phantom |
| NEMA_NU_4_MOUSE | 140 keV mono | 200 µCi = 7.4 MBq | cylinder r 1.6, half-length 30 at (0,−10,0) |
| NEMA_NU_4_MOUSE_2mCi | 140 keV mono | 2 mCi = 74 MBq | same |
| I125_sphere | 27 keV mono | 20 µCi | sphere r 3.91 in a water sphere r 3.91 |
| I125_hist | lines 27.38 (1.137), 31.1 (0.258), 35.49 (0.068) keV | 30 µCi | sphere r 10 |
| I123_hist / _2 | 27.202, 27.472, 30.944, 30.995, 158.97, 346.35, 440.02, 505.33, 528.96, 538.54 keV with the listed weights | 3 µCi | sphere r 3.91 in water sphere |
| I123_sphere | 8 mono sources, **each 30 µCi**, `setIntensity` = line yield | 8 × 30 µCi | sphere r 10 |
| NEMA_NU_4_IQ_SOURCE_part2 | 122 keV | main 500 kBq, rods and bottom 100 kBq each | analytic, `Forbid` |
| SPECTIQ_part2 | 140 keV | main 78.252 MBq; rods 34 756 / 61 788 / 139 020 / 7 569.3 / 15 447; bottom 5.5894 MBq | analytic, `Forbid` |

All isotropic photons; no decay, no half-life. Points to settle from source
before implementing (each needs a test):

* `energytype User` with `histpoint` triplets `(E,0),(E,w),(E,0)`: GPS builds a
  cumulative histogram over bins between successive points; the triplets
  produce zero-width bins carrying the weight. The emitted spectrum is intended
  to be discrete lines with relative weights `w`. Port as
  `spectrum_type="discrete"` with the listed energies and weights, and verify
  the legacy GPS interpretation of zero-width bins from Geant4 source; if GPS
  would actually smear the lines over neighbouring bins, document that as a
  legacy defect (F-SP7) rather than reproduce it. Note two irregular triplets
  in `I123_hist.mac` (lines 63-64 and 77-79 have only two points).
* `I123_sphere`: resolved from v7.0 `GateSourceMgr::GetNextSource` — outside
  `setTotalNumberOfPrimaries` mode each source fires at its own activity and
  `setIntensity` is **ignored**. As written, all eight lines are therefore
  emitted at 30 µCi each (equal line ratios, 240 µCi total), not in proportion
  to their yields (F-SP10). Reproduce as written; a yield-weighted variant is
  opt-in.
* Total photons emitted per second must equal the legacy value in every case;
  yields are **not** to be renormalised to physical branching ratios.

The template macros include **both** the NEMA mouse 99mTc source (inside the
phantom macro) and the 57Co point source, with the 57Co digitizer window
(110–134 keV), which also accepts part of the blurred 140 keV peak. Reproduce:
both sources active (F-SP8).

### SP-7 Projections and acquisition

| Protocol | Views | Step | Time/view | Moving object |
|---|---|---|---|---|
| templates, `inveonSPECT.mac` | 1 | — | 60 s (600 s) | none (orbit speed 0) |
| `gatelab_run_…` | 60 | 6° (0.133333333 deg/s × 45 s) | 45 s | both heads orbit +Z |
| `run_calibration_…` | 30 | 12° (0.266667 deg/s × 45 s) | 45 s | **phantom** orbits +Z, heads fixed |
| README text | 60 | 6° | 45 s | heads |

`setTotalNumberOfPrimaries 1998000000` in the GateLab macro, together with time
slices, fixes the total primaries (= 2700 s × 740 kBq) — equivalent to the
activity × time normalisation. Rotation is implemented with
`get_transform_orbiting` / dynamic parametrisation, one transform per run.
Direction: positive angle about +Z (SH-3); the Interfile header written by
legacy GATE says "CW" — record both, test with an off-axis point source that
the projected position moves as predicted.

**SP-7a Reference projection (ID-binned; GateMonitor `convert`)** — per run,
for each head an image of 72 × 72 unsigned 16-bit little-endian counts:

```
row = 24*(crystalID // 3) + (pixelID // 24)      # 0..71, world Z index
col = 24*(crystalID %  3) + (pixelID %  24)      # 0..71, head-frame Y index
file order: head 0 rows 0..71 (each row cols 0..71), then head 1
```

Counts are singles after the full digitizer chain (blurring flag on in the
ASCII output, i.e. *after energy blurring and before the threshold* for the
`ascii` output of the calibration macros: `setOutFileSinglesBlurringFlag 1`
with thresholder/upholder flags 0 and `setOutFileSinglesFlag 1`; the final
`Singles` file is post-window). The port must expose both the post-blurring and
the final singles collections. Compton filtering in `convert` is commented out
in the legacy code: all singles are counted.

**Merge (GateMonitor `mergeProjectionToInveon`)**: crop rows/cols 2…69 → 68 × 68,
uint32 LE, all views of head 0 followed by all views of head 1, plus a text
statistics file with per-view sums.

**SP-7b Interfile projection (GATE `/gate/output/projection`)**: plane YZ,
72 × 72 × 2 mm (128 × 128 × 0.904 in `inveonSPECT.mac`, 64 × 64 × 2 in the
GateLab macro), uint16, one image per head per run. Ported with
`DigitizerProjectionActor`; orientation must be tested against SP-7a with an
off-centre source. Note 72 × 2.0 mm = 144 mm does not match the physical
72 × 2.2 mm = 158.4 mm pitch (F-SP9); reproduce the legacy binning.

### SP-8 Protocols that cannot be ported as shipped
`inveonSPECT.mac` (missing source and digitizer) and both `run_calibration_*`
macros (missing voxelised calibration phantom) — **blocked on missing files**
(Q-FILES). Everything else in them (geometry, timing, output selection) is
ported so that the protocol runs once the phantom is supplied.

---------------------------------------------------------------------------

## 4. CT (`CT/mac/inveonCT.mac`)

### CT-1 Geometry

| Volume | Mother | Solid | 125 mm detector | 165 mm detector | Material |
|---|---|---|---|---|---|
| world | — | box 1500³ | | | Air |
| CTscanner | world | box | 101.376 × 67.584 × 1, at z +125 | 135.168 × 135.168 × 1, at z +165 | Air |
| module | CTscanner | box | same size | same size | Silicon |
| cluster | module | box | **10.1376 × 6.7584** × 1 | **13.5168 × 13.5168** × 1 | Air |
| pixel | cluster | box 0.033 × 0.033 × 1, cubicArray | 3072 × 2048 | 4096 × 4096 | Silicon |

* **F-CT1 (major)** `cluster` is dimensioned in **mm** where `module` is in
  **cm**. The pixel array (101.376 × 67.584) is ten times wider than its mother
  `cluster` (10.1376 × 6.7584). Only tracks entering through the cluster
  footprint can reach pixels, so the transported sensitive area is at most the
  central ≈ 10.1 × 6.8 mm (≈ 307 × 205 pixels); the rest of the detector is an
  insensitive 1 mm silicon slab. Whether this was a typo or a deliberate
  speed-up is unknown; the published runs had a fully sensitive detector
  (paper Fig. 11), and the owner decided the default accordingly (Q-CT1
  closed, D-007).
* The detector is 1 mm of silicon, not a model of the real scintillator/CCD.
  No housing, no filtration volume, no bed.

Implementation: instantiating 6.3 M (or 16.8 M) placements is not viable.
Model the pixel array as a single sensitive Silicon volume whose hits are
binned to `(ix, iy)` by position (pitch 0.033, auto-centred, index
`ix + nx*iy`). Config `ct.detector.extent`: `full` (whole array sensitive —
**default** by owner decision D-007, 2026-12-20, a deliberate deviation from
the shipped macro) or `as_written` (sensitive region = cluster footprint,
remainder insensitive Silicon — the shipped macro, `configs/ct/as_shipped.yaml`). Classification: *emulation*; a test
must show that the binning reproduces the legacy pixel centres and IDs.

### CT-2 Source (`source_80v.mac`)

* Photons; activity 925 MBq (9.25e8 photons per 1 s run).
* Energy: `Arb` point-wise spectrum, 84 points from 0 to 83 keV in 1 keV steps
  (non-zero 10–81 keV, peak ≈ 35 keV, characteristic features at 57–60 and
  67–69 keV consistent with a tungsten anode at 80 kVp), linear interpolation,
  `emin 9 keV`, `emax 82 keV`. Port with exact GPS `Arb`/`Lin` semantics (opengate 10.1.2 has no working
  `interpolated` mode; the implementation samples the analytic piecewise-linear
  CDF, max CDF error 8.4e-8); the spectrum table is stored
  as a data file with a checksum. A test compares the sampled spectrum
  (≥ 1e6 samples) bin-by-bin with the analytic piecewise-linear PDF.
  Whether the tabulated spectrum is already filtered is not stated; no
  additional filtration is applied.
* Position: `Plane`/`Rectangle`, half-widths 0.025 × 0.025 (50 µm focal spot),
  centre (0, 0, −150), in the XY plane.
* Direction: `iso`, θ ∈ [0°, 6.8°] as shipped (active line
  `source_80v.mac:112`), φ ∈ [0°, 360°] (cone, isotropic within it — uniform
  in cos θ). **Default θmax = 11.0123°** (owner decision D-017, 2026-12-20):
  the commented line `source_80v.mac:111`, matching the paper's "cone angle
  was set to 11° to cover the aforementioned active FOV"; 6.8° is
  `configs/ct/as_shipped.yaml`. θmax has no schema default (a legacy number,
  written in every YAML file).
* **F-CT2 (major)** In Geant4 GPS (`G4SPSAngDistribution::GenerateIsotropicFlux`, verified in
  Geant4 source) the `iso` generator returns momentum
  `−(sinθ cosφ, sinθ sinφ, cosθ)`: θ = 0 is the **−Z** direction. As written,
  the cone is emitted from z = −150 towards −Z, i.e. **away** from the detector
  at z = +125. Either the legacy binary differed, or the shipped macro is not
  the one that produced the published CT results (Q-CT2). The port exposes
  `ct.source.axis_sign`; default **+Z (towards the detector)** because the
  as-written reading yields no signal at all. Decision D-008, confirmed by
  the paper (Fig. 5A; Q-CT2 closed).

Geometry numbers that follow: source–isocentre 150, source–detector 275
(125 mm detector) or 315 (165 mm), magnification 1.833 / 2.10. At the 125 mm
detector the shipped 6.8° half-angle illuminates r ≤ 32.8 mm and the default
11.0123° r ≤ 53.5 mm (whole detector except the corners; 73.8 % of the cone
meets the 101.376 × 67.584 mm face); at the 165 mm detector r ≤ 37.6 / 61.3 mm.

### CT-3 Phantom

| Volume | Mother | Solid | Rotation | Material |
|---|---|---|---|---|
| Phantom_rotate | world | box 100³ | +90° about Y | **unset → Vacuum** |
| Phantom | Phantom_rotate | box 40 × 40 × 80 | +30° about Z | **unset → Vacuum** |
| MOUSE | Phantom | `regularMatrix` 330 × 330 × 768 @ 0.105771 = 34.90 × 34.90 × 81.23 | — | labels: 0 Air, 1 Polyethylene |

* **F-CT3** The image is 81.23 long in an 80 mm box (0.62 protrusion each end)
  and the enclosing boxes are vacuum, so the beam crosses 100 mm of vacuum
  instead of air.

### CT-4 Physics
See SH-5 (Penelope list, de-excitation `legacy_off` by default).

### CT-5 Digitizer (`digitizer.mac`)
adder → readout depth 2 (**cluster** level in the `CTscanner` system: one pulse
per event for the whole detector, energy = sum, position/pixel replaced when an
incoming pulse exceeds the running sum, `GateReadout.cc:54-58` — corrected after
implementation review) → thresholder 10 keV. No blurring, no upholder, no
efficiency. The detector response is therefore **photon counting above
10 keV on summed deposited energy per event**, not energy integrating; the
legacy post-processing (`CT_EXTRACTER/toRaw.cpp`) also counts events. The port
must output both per-pixel **counts** (legacy semantics, reference) and
per-pixel **summed energy** (new, clearly labelled) and must never mix them.

### CT-6 Acquisition
One 1 s run, no motion. The "360 projections" block only lengthens the run
list; no rotation of source, detector or object is active in any shipped CT
macro (`/gate/Body/moves/insert rotation` lines are commented and refer to a
volume that is not built). **CT tomographic acquisition is absent from the
legacy model**; the port provides the single static projection only. A rotating
acquisition would be a new feature and is out of scope unless approved.

### CT-7 Dose actor
`inveonCT.mac:75-85`: `addActor DoseActor` has no actor name while the following
lines address `MyActor`, and it attaches to `phantom` (the volume is `Phantom`).
The block cannot have worked as written. **CT dosimetry is not part of the
validated legacy model and is not claimed by the port.** The intended settings
(dose only, 1 × 1 × 3000 bins, no normalisation) are recorded in the matrix as
*unsupported — non-functional in legacy*.

### CT-8 Output (legacy)
ROOT `benchmarkCT`: Hits off, Singles on. `imageCT` output disabled.
Post-processing chain per README: root → `position.txt` (the shipped converter
is a stub, INVENTORY §6) → `toRaw` 2-D histogram of `(x, y)` with
`bin = int(pos*binsize + half)`. The port writes the Singles table and a
projection image in detector pixel indices, plus a `toRaw`-compatible
histogram adapter.

---------------------------------------------------------------------------

## 5. Outputs

### OUT-1 Singles / coincidences schema
Written as ROOT (uproot-readable) with at least: `runID`, `eventID`, `time`,
`energy`, `globalPosX/Y/Z`, and the modality's legacy IDs (`rsectorID`,
`moduleID`, `crystalID` for PET; `headID`, `crystalID`, `pixelID` for SPECT;
`pixelID` for CT). OpenGATE's own volume copy numbers are kept as separate
columns; the legacy IDs are derived columns produced by the tested mapping.
Units follow OpenGATE (MeV, ns, mm) and are stated in the file metadata; an
adapter produces the legacy text layout of `root2ascii`
(`energy_keV 1 1 1 1 1 headID crystalID pixelID`).

Scatter flags (`comptonPhantom`, `comptonCrystal`) of the legacy ASCII output
are needed only by the GateMonitor scatter-fraction tool. Port if
`DigiAttributeProcessDefinedStepInVolumeActor` (or an equivalent tested
mechanism) can count Compton interactions per event in the phantom-SD volume
set; otherwise mark *unsupported* with the reason.

### OUT-2 Run manifest
Every run writes a JSON manifest: package version, git commit, opengate /
Geant4 versions, full resolved configuration, seed, source activities and
expected emitted primaries per run, wall time, command line, and SHA-256 of
every input data file.

---------------------------------------------------------------------------

## 6. Multimodality

The legacy package contains no shared world, bed model, gantry offsets or
registration transform; PET, SPECT and CT are separate macros with separate
worlds, and the CT simulation uses a different axis convention. Therefore:

* MM-1 The port documents the three native frames and provides an explicit,
  tested transform between the CT object frame and the PET/SPECT frame
  (the CT phantom rotations of CT-3).
* MM-2 A common-phantom consistency test places the same analytic object at the
  isocentre of each modality and checks that its projected/back-projected
  position is consistent with each modality's own geometry.
* MM-3 Inter-modality *registration* (physical offsets between the PET, SPECT
  and CT fields of view of the real Inveon) is **not modelled in the legacy
  package and is not introduced**. Reported as a limitation, not as a feature.

---------------------------------------------------------------------------

## 7. Software architecture (binding for the implementation)

```
src/inveon/
  core/        units, config schema + loader, legacy placement/repeater maths,
               materials, physics, run manifest, simulation base class
  pet/         geometry, ids, sources, digitizer, coincidence (offline), simulation
  spect/       geometry (head, housing, detector), collimators, ids, sources,
               digitizer, projections (ID-binned, merge, interfile), simulation
  ct/          geometry, spectrum, detector (pixel binning), acquisition,
               projections, simulation
  phantoms/    analytic NEMA/IQ phantoms, voxel image conversion (GATE ASCII ↔ ITK)
  analysis/    spectra, scatter fraction, text adapters (root2ascii, thresholder, toRaw)
  cli.py       `inveon simulate {pet,spect,ct} --config …`, `inveon convert …`, `inveon info`
configs/       one YAML per legacy protocol; every value carries its legacy file:line
data/          legacy-derived small tables only (spectrum, material DB if licence permits)
```

Rules:

* All numbers come from YAML configs or from one constants module per modality;
  each constant cites `file:line`. No number is duplicated.
* Geometry builders are pure functions of a validated config and return the
  objects they create; ID maps and analytic centre tables live beside them and
  do not need Geant4, so they are testable in CI without a run.
* The legacy placement and repeater maths of SH-2/SH-3 is implemented once in
  `core` and used by all modalities.
* Offline digitizer stages (PET coincidences, CT pixel binning, SPECT
  projections) operate on arrays and are unit-tested on synthetic inputs.
* `geometry.mode: as_written | clean` and the other deviation switches are
  config values whose defaults are the as-written model.
* The legacy archive is **not** committed (licence unresolved, 600 MB). Tests
  that need it are skipped unless `INVEON_LEGACY_DIR` points at an extracted
  copy whose checksums match `INVENTORY.md`.

---------------------------------------------------------------------------

## 8. Open questions for the model owners

| ID | Question | Blocks |
|---|---|---|
| Q-VER | **Closed** — GATE 6.1 per the paper (`PAPER_CROSSCHECK.md`). | — |
| Q-REF | Can any legacy outputs (ROOT/ASCII singles, projections, sinograms, count rates, the Molecular Imaging 2013 numbers) be supplied? | all legacy-equivalence validation |
| Q-FILES | Are `voxelized_calibration*.mac`, `T99M_sphere.mac`, `T99M_digitizer.mac` and the mouse voxel phantom available? | SP-8 |
| Q-LIC | **Answered** (2026-12-20, D-019) — BSD 3-Clause (`LICENSE`) with the citation request "free for use but must cite"; the original archive is committed unchanged in `legacy/` (owner approval; D-010 superseded). | — |
| Q-CT1 | **Closed** — default `full` (owner decision D-007, 2026-12-20); `as_written` in `configs/ct/as_shipped.yaml`. | — |
| Q-CT2 | **Closed** — towards the detector (paper Fig. 5A, D-008); cone 11.0123° by default (owner decision D-017, 2026-12-20), 6.8° in `configs/ct/as_shipped.yaml`. | — |
| Q-GEO | For the overlapping geometry (PET light guides/BACK, 5MWB10 carriers, analytic IQ phantoms): keep as-written as the default, or adopt clean variants? | D-006 |
| Q-DEX | **Answered** (2026-12-20, D-020) — `legacy_off` stays the general default; the shipped I-125 and I-123 low-window (25-45 keV) SPECT configurations use `on`. | D-004, D-020 |
