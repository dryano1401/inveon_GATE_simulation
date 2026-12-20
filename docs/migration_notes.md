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
