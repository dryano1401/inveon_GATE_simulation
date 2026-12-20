# Migration notes (GATE v6 macros → OpenGATE 10)

> To be completed with the modality milestones (M2–M7). The line-by-line
> classification of every legacy macro command is
> `project/MIGRATION_MATRIX.csv`.

Notes established while implementing the core (M1), verified in the
installed opengate 10.1.2 source or by tests:

| Legacy GATE | OpenGATE 10.1.2 | Where handled |
|---|---|---|
| `setRotationAxis a` + `setRotationAngle θ` (frame rotation `R(-θ)`) | `volume.rotation = R(+θ, a)` (active); confirmed by reading back `G4PVPlacement::GetObjectRotationValue` | `core.transforms.legacy_rotation`, `tests/integration/test_smoke_geant4.py` |
| volume without `setMaterial` → `Vacuum` | opengate default is `G4_AIR` | `core.geometry` builders default to `Vacuum` |
| world without material → `worldDefaultAir` (C++) | must be defined explicitly | `InveonMaterials.db` |
| `box setXLength` (full) | `BoxVolume.size` (full) | `add_box` |
| `cylinder setHeight` (full) | `TubsVolume.dz` (half) | `add_tube` |
| `trpd` lengths (full) | `TrdVolume.dx1/dx2/dy1/dy2/dz` (half) + `subtract_volumes` | `add_trpd` |
| `cubicArray`, `ring` repeaters | list of translations/rotations on one volume; copy number = index | `set_placements` + `core.transforms` |
| `/gate/random/setEngineName MersenneTwister`, `setEngineSeed auto` | `sim.random_engine = "MersenneTwister"`, integer `sim.random_seed` | `BaseSimulation` (seed drawn and recorded) |
| `setTimeSlice/Start/Stop` | `sim.run_timing_intervals` | `configuration.TimingConfig` |
| per-process `addProcess`/`setModel` | one EM constructor (`physics_list_name`) | `core.physics` (D-003) |
| de-excitation not requested | constructors enable fluo by default; opengate's `em_parameters` override is applied after construction (confirmed by `G4EmParameters` read-back) | `core.physics` (D-004) |
| `GeomVol1002` overlap warnings | only a boolean from `CheckOverlaps`; details parsed from the warning text | `core.geometry.run_overlap_check` |
| GPS `n` source primaries | `number_of_primaries` (`n` is deprecated in 10.1.2) | used in tests |

## Notes from the modality implementations (M2–M8)

| Legacy GATE | OpenGATE 10.1.2 | Where handled |
|---|---|---|
| GATE digitizer chains (adder, readout, blurring, thresholder, upholder, dead time, spblurring) | native digitizer actors differ in details (readout keeps the earliest time and uses "max edep", energy window upper bound exclusive, dead time strict `t > end` in double precision) | offline numpy ports of the GATE v7.0 modules: `inveon.pet.digitizer`, `inveon.spect.digitizer`, `inveon.ct.digitizer` (D-002) |
| `readout` winner | GATE v7.0 `GateReadout.cc:39-59` compares each new pulse with the **running sum**; for ≥ 3 pulses the winner is not necessarily the largest pulse | ported exactly (PET, SPECT, CT) |
| PET coincidence sorter with sector difference and multiples policies | native sorter lacks the legacy semantics | offline `inveon.pet.coincidence` (D-009) |
| GPS `Arb` energy spectrum with linear interpolation (`source_80v.mac`) | no Arb mode; `spectrum_type: interpolated` is accepted by the Python validation but has no C++ implementation; `histogram` linear mode builds a different density | exact Lin-interpolated CDF sampling (`inveon.ct.spectrum`, `energy.type = "cdf"`-style knots) |
| `Forbid` (PET IQ phantom) | `confine` uses `G4Navigator` relative search with a single volume name; measured leakage with overlapping siblings | pre-sampled positions + `PhaseSpaceSource` (`inveon.pet.sources`) |
| orbiting heads (`/moves/insert orbiting`) | dynamic parametrisation per run; see the `repetition_index` bug below | per-copy dynamic placement (`inveon.spect.geometry`) |
| ASCII / ROOT output files of GATE | opengate ROOT actors with other branch names | port writes legacy-named trees (`Singles`, `Coincidences`, `delay`, `Singles_<stage>`) with uproot |
| `/gate/output/projection` (SPECT Interfile) | no equivalent | `inveon.spect.projections` (ID-binned GateMonitor layout, D-012; Interfile secondary) |

### opengate 10.0.3 vs 10.1.2 (both supported)

Read in the installed sources of both releases and verified by the test
suite on both. Every difference is handled in `src/inveon/core/compat.py`
(feature probes, not version compares) or `src/inveon/core/run_events.py`:

| Topic | 10.0.3 | 10.1.2 | Handling |
|---|---|---|---|
| Bundled Geant4 | 11.3.2 | 11.4.3 | recorded (`BUNDLED_GEANT4`); physics may differ slightly |
| `user_hook_log` | `list` | dict-like `UserHookLog` | `hook_log_set` / `hook_log_get` |
| Python source vs C++ source | the Python `GenericSource` *is* the `GateGenericSource`; configured in `initialize()` | separate C++ source per thread, configured in `initialize_g4_source()` | CT `XRaySource` sets its energy CDF in the hook that exists; before this fix the CT source emitted **mono-energetic 82 keV photons on 10.0.3** |
| Activity in multi-threaded runs | every thread gets the full activity (N threads → N × the decays) | divided among threads | `normalise_source_intensity_per_thread` (called by `BaseSimulation.run`) |
| Per-run statistics files `stats-run<i>.txt` | not written | written | `events_per_run.json` from a run-level actor on both |
| `expected_number_of_events` | always 0 | computed | recorded as reported |
| Fixed number of primaries | `n` | `number_of_primaries` (`n` deprecated) | `set_number_of_primaries` |
| `PhysicsManager.find_region` | absent | present | `find_region` (both maintain `volumes_regions_lut`) |
| Image volume + `init_only` + subprocess | output not picklable (`GateImageBox` kept in `solid_with_texture_init`) | works | `release_unstarted_image_solids` in the overlap-check hook |
| `opengate_download_data` command | absent | present | CI downloads with `python -c "import opengate_core"` |

The 10.1.2 issues below (`repetition_index`, fatal init-time overlap check,
`interpolated` spectrum type, de-excitation applied after the constructors)
are present in 10.0.3 as well (same code); the workarounds and the tests that
prove them pass on both releases.

### opengate 10.1.2 issues found (candidate upstream reports)

None of these has been reported upstream from this project yet.

1. **`repetition_index` lost for joint translation + rotation dynamic
   parametrisations.** `opengate/geometry/volumes.py:494-516`
   (`VolumeBase.create_changers`): the translation
   branch calls `dp["extra_params"].pop("repetition_index", 0)` (line 504), so
   the rotation branch's `pop` (line 512) returns the default `0` and the
   rotation changer is applied to copy 0 instead of copy *i*. Found by the
   SPECT Geant4 T-MOTION test; worked around in `inveon.spect.geometry`
   (separate per-copy placement). PET and CT do not use orbits.
2. **Init-time overlap check is fatal.** `Simulation.check_volumes_overlap`
   (default on) aborts on any overlap, so the as-written legacy geometries
   (F-PET*, F-SP*, F-CT3) cannot run with it. The port disables it through
   `BaseSimulation.OPENGATE_OVERLAP_CHECK` (overridable with
   `geometry.opengate_overlap_check`) and asserts the overlaps with
   `inveon.core.geometry.run_overlap_check`. A non-fatal (report-only) mode
   would be useful upstream.
3. **`spectrum_type: interpolated` accepted but not implemented**
   (`opengate/sources/generic.py:219` lists it as valid; no C++ branch in
   `GateSPSEneDistribution.cpp` at tag 10.1.2). The `histogram` linear mode
   uses bin mid-points, rescales the activity by the weight sum and reads
   `weights[i+1]` past the end (CT handoff; read in the C++ source at tag
   10.1.2, not re-verified here).
4. **Default material `G4_AIR`.** A volume without an explicit material is
   `G4_AIR` (`opengate/geometry/volumes.py:149`), whereas GATE uses `Vacuum`
   for volumes without `setMaterial`. Not a bug, but a silent semantic
   difference for ports; the port's builders always set the material.
5. **Overlap messages.** `G4PVPlacement::CheckOverlaps` returns only a
   boolean; details (including the "apparently fully encapsulating volume"
   form) must be parsed from the Geant4 warning text
   (`inveon.core.geometry.parse_overlap_message`).
6. **Geant4 data download on import.** `import opengate_core` downloads the
   ≈ 1.9 GB Geant4 data when the folder is missing
   (`opengate_core/__init__.py:27`, `g4DataSetup.check_g4_data`), including
   for commands that never run Geant4 (`inveon info`). CI must restore its
   cache before anything imports opengate.
7. **Radioactive-decay timing of long-lived ions.** An `ion 11 22` source
   decays at `t_event + τ` (τ = 3.75 y) unless `user_particle_life_time = 0`
   is set; for coincidence timing this must be set explicitly (used in
   `validation/reports/pet_sensitivity_diagnostics.py`). Documented opengate
   behaviour, listed here because it is easy to miss.
