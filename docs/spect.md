# Inveon SPECT port (milestones M4–M5)

The SPECT part of the legacy GATE v6.1 Inveon model, ported to OpenGATE 10.1.2.
This page explains how the port works. The binding requirements are in
`project/SCIENTIFIC_SPECIFICATION.md` §3 (SP-1 … SP-8); requirement IDs are cited
in the code.

```bash
inveon simulate spect --config configs/spect/smoke.yaml --output-dir out/smoke
PYTHONPATH=src python examples/spect/run_smoke.py out/smoke
```

## 1. How the legacy macros enter the port

* `inveon.spect.constants.MACRO_COMMANDS` stores the *commands* of all 42 shipped
  SPECT macros as `(line, text)` pairs. Comments are dropped and whitespace is
  collapsed. The following are omitted:
  * visualisation, verbosity, `describe`/`dump` and `setFileName` lines (output
    file names contain personal paths);
  * `attach*SD` lines of the component macros;
  * the `/gate/physics/` lines of the protocols, except `SetCutInRegion`.

  `tests/unit/test_spect_constants.py` (`legacy` marker) re-derives every pair
  from the archive.
* `inveon.spect.legacy.interpret(*roots)` replays these commands the way GATE
  does:
  * it follows `/control/execute`;
  * a later setter overrides an earlier one;
  * a volume with no material is built as `Vacuum`;
  * every value is a `Cited(value, "file:line")`.

  A root is a macro key (`SPECT/mac/x.mac`) or a line range
  (`SPECT/mac/template_1MGP10.mac:44-62`). A macro that is not in the archive
  (Q-FILES) goes into `MacroModel.missing`. A user can supply a replacement with
  `spect.user_files`, and it is interpreted with the same rules.
* A config's `spect.macros` lists the roots. The protocol configs list the
  protocol macro itself. The combination configs replay the template's head lines
  (44-62), then the housing, collimator, source/phantom and digitizer macros, then
  the template's sensitive-detector lines (110-144).

## 2. Geometry (SP-1 … SP-4)

* `geometry.build_volumes` creates every volume in macro insertion order, with the
  same mothers and solids:
  * `trpd` is a `G4Trd` minus a box at GATE's default (10, 10, 10) mm;
  * spheres must be full (GATE's `setDeltaTheta 360 deg` is clipped to a full
    sphere).

  Geant4 tests daughters from the last inserted to the first
  (`G4NormalNavigation.icc:62`, `G4VoxelNavigation.icc:128`), so where siblings
  overlap, the one inserted last wins, exactly as in GATE. Nothing is "fixed".
* **ROR**: `spect.ror_mm` gives the head translation `T = ROR − 2.5 + 100` mm.
  `null` keeps the translation as written. The legacy translations are tested
  fixtures (`LEGACY_ROR_FIXTURES`).
* **Overlaps (SH-7)**:
  * opengate's init-time overlap check is fatal, so runs switch it off.
  * `core.geometry.run_overlap_check` is run in the tests instead. The four
    single-pinhole collimators are clean. 5MWB10 gives exactly 22 overlap pairs
    (`tests/geometry/test_spect_geometry_geant4.py::EXPECTED_5MWB10`):
    * cones protruding from their tungsten boxes (F-SP1);
    * Vacuum carriers protruding from the plate (F-SP2);
    * the inner tungsten boxes protruding from their tilted carriers;
    * hole 0 overlapping carriers 1 and 3.
* **Pinhole geometry**: `collimators.apertures()` gives every aperture's world
  centre and axis analytically, and `project_point()` gives the central-ray
  projection. 5MWB10 at ROR 30 (head 0):

  | hole | keel centre (mm) | axis |
  |---|---|---|
  | 0 | (30, 0, 0) | (1, 0, 0) |
  | 1 | (30.02, −12.01, 7.67) | (0.920, −0.368, 0.132) |
  | 2 | (30.08, 7.02, 14.36) | (0.941, 0.220, 0.258) |
  | 3 | (30.02, 12.01, −7.67) | (0.920, 0.368, −0.132) |
  | 4 | (30.08, −7.02, −14.36) | (0.941, −0.220, −0.258) |

  The oblique axes pass the rotation axis at four different z values (about ±3.4
  and ±6.1 mm), not at one focal point.
* **IDs (SP-4)**:
  * `headID` is the ring copy, `crystalID` the module copy and `pixelID` the
    pixel copy, parsed from `PreStepUniqueVolumeID`.
  * `ids.pixel_centre_table()` is the analytic table of the 2 × 5184 pixel
    centres. It equals the centres composed from Geant4's placements to 1e-6 mm.

## 3. Digitizer (SP-5): native and offline stages

| stage | where | semantics (GATE v7.0 proxy) |
|---|---|---|
| pixel hits | **native** (`DigitizerHitsCollectionActor` on `pixel`) | energy deposits > 0 in NaI |
| adder | offline | per event and pixel: sum E, energy-weighted centroid, earliest time |
| readout depth 2 | offline | pixel level = no-op after the adder |
| blurring | offline | `E' = Gauss(E, R0·sqrt(Eref/E)·E/2.35482)` |
| spblurring | offline | σ = res/**2.35** on the pixel-frame x, y, z; IDs unchanged |
| thresholder / upholder | offline | `E ≥ thr` / `E ≤ uphold`; E = 0 is dropped |

* `singles.root` contains `Singles_<stage>` for every stage and the final
  `Singles`. `Singles_spblurring` is the collection after blurring and before the
  window; this is the calibration macros' `setOutFileSinglesBlurringFlag` output.
* The random generator is `numpy PCG64(seed)`, with the seed recorded in the
  manifest.

## 4. Sources (SP-6)

* Mono and `spectrum_discrete` sources are supported. Weights are normalised
  because opengate multiplies the activity by their sum.
* **GPS `User` histograms (F-SP7)**:
  * The default, `histogram_semantics: discrete`, emits the intended discrete
    lines.
  * `geant4_9.4` reproduces GATE v6.1/Geant4 9.4 as it would have sampled. The
    weight of node *i* is spread over `[E_{i−1}, E_i]`, so the two-point pair at
    `I123_hist.mac:63-64` smears 30.995 keV over [30.944, 30.995]. Under Geant4
    11 storage order it would instead smear 528.96 keV over [505.33, 528.96].
* **`Forbid`**:
  * Emulated by one sub-source per allowed located volume. Each sub-source has the
    same shape and `confine = <volume>`, and its activity is proportional to the
    exact analytic volume of its region (`phantoms/spect_phantoms.forbid_partition`).
  * Forbidden solids emit nothing and the total activity is preserved; the
    `T-SRC-FORBID` test checks both against a navigator emulation.
  * For `SPECTIQ`, 51.7 % of the main-cylinder emission lies outside every
    phantom volume (in the world). The half-cylinder phantom is smaller than the
    source cylinder; this is reproduced as written.
* `I123_sphere`: 8 sources at 30 µCi each, with `setIntensity` ignored (F-SP10).
* Activity × run time sets the number of primaries (Poisson). The GateLab macro's
  `setTotalNumberOfPrimaries 1998000000` (line 228) is not used; it equals
  2700 s × 740 kBq.

## 5. Projections (SP-7) and motion

* **SP-7a**: `projection_run<k>.bin` is 2 × 72 × 72 `<u2` (GateMonitor `convert`,
  quint16 wrap) built from the final `Singles` IDs.
* **SP-7 merge**: `projection_merged.bin` is the 2..69 crop, 68 × 68 `<u4`, all
  views of head 0 then of head 1. The `.stat` file follows
  `mainwindow.cpp:834-842`.
* `projections.decode_projection_file(path, ">u4")` decodes the archive's stray
  `UTILITY/GATEMONITOR/%1.projection` (INVENTORY §7).
* **SP-7b**: Interfile output (`projection_interfile.hdr/.sin`) uses the macro's
  `/gate/output/projection` settings, or `spect.outputs.interfile`.
  * `GateProjectionSet::Fill` binning is applied to the spblurred positions in
    the head frame (`frame: head`, the default).
  * Legacy GATE binned `GetLocalPos()` in the *pixel* frame, which gives a
    degenerate image. That is available as `frame: pixel_local` and is labelled
    a semantic change.
  * Orientation against SP-7a is tested with an off-axis source.
* **Motion**: a volume with an `orbiting` move is placed at
  `speed × t_run_start` in each run, through dynamic parametrisation. This moves
  the heads for GateLab and the phantom (`Phantom`) for the calibration macros.
  * opengate 10.1.2 workaround: translation and rotation are added as
    *separate* dynamic parametrisations. `Volume.create_changers` pops
    `repetition_index` for the translation changer, so a joint entry would
    rotate copy 0 with copy *i*'s rotations (`opengate/geometry/volumes.py:498-514`).

## 6. Protocols

| config | status |
|---|---|
| `template_1MGP10.yaml`, `template_5MWB10.yaml` | as written: ROR 30, both sources (F-SP8), 60 s |
| `gatelab_cobalt57_1MGP10_ror25.yaml` | as written: 60 views × 45 s, 6°; `ror_mm: null` keeps T = 123.5 (see §8) |
| `inveonSPECT_ror360.yaml` | **blocked**: `T99M_sphere.mac`, `T99M_digitizer.mac` missing (Q-FILES); also no `attachCrystalSD` (`inveonSPECT.mac:155` commented) |
| `calibration_{1MGP10,5MWB10}_ror30_co57.yaml` | **blocked**: voxelised calibration macro missing (Q-FILES); the phantom orbits, heads fixed |
| `combos/*.yaml` | 5 collimators × 14 source/phantom + digitizer combinations |
| `paper/paper_*.yaml` | **reconstructed from the paper, not legacy macros** |
| `paper/uniform_cylinder_{1MGP10,5MWB10}_ror30.yaml` | **reconstructed from the development archive, not a shipped legacy macro** (§7a) |

Blocked protocols load and validate. When run, they fail with
`missing legacy input (Q-FILES): …`.

**Atomic de-excitation (D-004, D-020).** The general default is
`physics.atomic_deexcitation: legacy_off` (fluorescence, Auger and PIXE off,
the GATE 6.1 / Geant4 9.4 behaviour). By owner decision D-020 the shipped
low-energy SPECT configurations use `"on"` (quoted: unquoted `on` is a YAML
boolean): every I-125 combination (`*_i125hist_i125dig`,
`*_i125sphere_i125dig`) and every I-123 combination with the 25-45 keV window
(`*_i123hist_i123lo`), 15 files in `combos/`. At 27-35 keV, I K-escape in
NaI (K edge 33.2 keV) and W/Pb X-rays from the collimator and shielding
change what the window records, so `on` is the physically complete choice
there. This is a documented deviation from the as-written legacy physics for
those protocols only; set `legacy_off` to reproduce the legacy run. Tc-99m,
Co-57 and I-123 high-window configurations, and all `paper/` configs, stay
`legacy_off`. `tests/unit/test_spect_deexcitation_configs.py` asserts the
split; the measured effect is in `project/VALIDATION_RESULTS.md`.

## 7. Paper (Lee, Gregor, Osborne, Mol Imaging 2013;12(7):434-445)

* `paper_sources: [tc99m_sphere]` is the 99mTc sphere the paper describes:
  200 µCi = 7.4 MBq, 140 keV, a uniform sphere of r = 3.91 mm (250 µL) in the
  water sphere of `I125_sphere.mac:15-23`. `T99M_sphere.mac` itself is missing;
  this is a paper reconstruction, not that macro.
* The paper puts detector 1 at 90° and detector 2 at 270°. The macros put the
  heads at 0°/180° (ring copies along ±X), and the as-written orientation stays
  the default.
* The paper's collimator names are inconsistent (5MBR05 vs 5MWB10). The archive
  names are used.
* The paper confirms GATE v6.1, 60 views × 6°, and 68 × 68 ID-based projections,
  which were used because of the v6.1 spblurring/Interfile bug.
* The scatter-fraction config reads "~2 cm water sphere" as a diameter of 20 mm
  (assumption). The scatter fraction needs the GATE Compton flags, which are not
  produced (§9).

## 7a. Development archive: uniform cylinder

* `paper_sources: [tc99m_uniform_cylinder]` is the GPS source block quoted in
  the development archive (`Result.zip`,
  `SPECT/T99M_UNIFORM_CYLINDER_SPECIFICATION.DOC`): 99mTc 200 µCi = 7.4 MBq,
  140 keV mono, isotropic, `Volume`/`Cylinder` r = 12.8 mm, half-z = 25.4 mm,
  centred at the origin (axis along z, as GPS). It is built by the same GPS
  code path as the legacy sources (`sources._set_position`; a unit test
  compares it with the interpreted block). The block's inline comments say
  "radius 2.56cm"; the command value is used.
* The block attaches the source to no phantom, so the configs put it in air
  (assumption). Acquisition: 60 views × 45 s over 360° (heads orbit 6°/45 s),
  ROR 30, `T99M_digitizersp20.mac`.
* Comparison with the legacy per-head totals:
  `project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md` "Uniform cylinder".

## 8. Findings (legacy model, recorded and not changed)

* The GateLab ROR 25 line has an arithmetic slip:
  * the comment reads "25 − 2.5 = 23.5" (`gatelab_run_COBALT57_1MGP10_25.mac:50`),
    so T = 123.5 puts the pinhole at 26 mm;
  * the rule gives 122.5, and the specification's SP-1 table copies 123.5 for ROR 25.
* 1MME30's keel sits at head x −92.5 (local z 0), not −97.5. At "ROR 30"
  (T = 127.5) the pinhole is therefore 35 mm from the axis, with an effective
  focal length of 80 mm. `1MME30.mac:14` says FL 30, and lines 23-24 say 95
  (F-SP6).
* `inveonSPECT.mac` has two active translations (lines 54 and 57); 457.5 wins.
* The templates' `/control/alias ROR` (line 11) is unused (F-SP4).
* The templates' orbit speed is commented out (`template_1MGP10.mac:63`), so the
  heads are static.
* spblurring uses 2.35, not 2.35482 (`GateSpblurring.cc:49-51`).
* I123_sphere's X-ray lines are 27.38/31.1 keV.

## 9. Not ported / known limits

* GATE's Compton bookkeeping (`comptonPhantom`/`comptonCrystal`), the phantom
  SD and the ROOT/ASCII "Hits" trees are not ported. The scatter fraction cannot
  be computed yet.
* The `/gate/source/voxel` commands of the missing calibration phantom are not
  interpreted. A replacement file would need them.
* The yield-weighted I123_sphere variant is not implemented.
* There is no GateMonitor root2ascii/text adapter: the projections come straight
  from the singles IDs.
