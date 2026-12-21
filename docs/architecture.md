# Architecture

Binding source: `project/SCIENTIFIC_SPECIFICATION.md` §7. This page documents
what exists (M0/M1) and the API the PET, SPECT and CT modules must use.

## Layout

```
src/inveon/
  core/          shared core (M1, frozen after review; see CONTRIBUTING.md)
    units.py           unit constants equal to opengate.g4_units
    transforms.py      legacy placement / cubicArray / ring / orbit maths (numpy)
    materials.py       packaged InveonMaterials.db, parser, registration
    physics.py         SH-5 physics (D-003 lists, D-004 de-excitation, cuts)
    configuration.py   YAML schema, provenance, modality-schema registry
    geometry.py        legacy-style volume builders, trpd, overlap check
    simulation.py      BaseSimulation (world, RNG, timing, manifest), dispatch
    manifest.py        OUT-2 run manifest helpers
    g4inspect.py       hook reading back what Geant4 built (tests)
  phantoms/voxel_io.py GATE ASCII voxel images -> MetaImage
  pet/ spect/ ct/      modality packages (empty, M2-M7)
  analysis/            post-processing (empty)
  data/materials/InveonMaterials.db   package data (shipped in the wheel)
  cli.py               `inveon` command
configs/{pet,spect,ct,multimodality}/  one YAML per legacy protocol (to come)
tests/{unit,geometry,physics,integration,regression}/
tools/fetch_legacy.py  verify + extract the user's legacy archive into legacy/
```

Importing `inveon.core` does not import Geant4. opengate is imported when a
`BaseSimulation` is instantiated or an opengate volume is built.

## Units

YAML configs and the pure-numpy code use **mm, keV, s, Bq, degrees**, with
the unit in the key name (`size_mm`, `stop_s`). Conversion to Geant4 internal
units happens only where opengate objects are configured, with the constants
of `inveon.core.units` (`mm`, `cm`, `keV`, `MeV`, `s`, `ns`, `ps`, `Bq`,
`deg`, …; `becquerel_from_microcurie`, `becquerel_from_millicurie`).

## Core API for modality engineers

### Legacy placement and repeaters — `inveon.core.transforms`

All functions take mm and degrees and return numpy arrays or `Transform`s
(`p_parent = rotation @ p_local + translation`, active rotation, composable
with `@`).

| Function | Legacy semantics (SH-2/SH-3, [v7.0 proxy]) |
|---|---|
| `legacy_rotation(axis, angle_deg)` | `setRotationAxis/Angle`: daughter actively rotated by +angle; assign to `volume.rotation` |
| `placement(translation, rotation_axis=None, rotation_angle_deg=0)` | one placement as a `Transform` |
| `cubic_array_positions(n, pitch, centre=(0,0,0), auto_centre=True)` | positions in legacy copy order `i + nx*(j + ny*k)` |
| `cubic_array_copy_index(i, j, k, n)`, `cubic_array_ijk(copy, n)` | index helpers |
| `cubic_array_transforms(n, pitch, base=None, auto_centre=True)` | same as transforms (rotation kept) |
| `ring_transforms(n, translation, rotation=None, first_angle=0, angular_span=360, point1, point2, auto_rotation=True)` | copy *i* rotated by `+first + i*360/n` about the axis |
| `orbit_transform(angle_deg, translation, rotation=None, point1, point2, auto_rotation=True)` | orbiting move at angle `velocity * t_run_start` |
| `compose(outer, ..., inner)`, `chain_positions([level0_copies, level1_copies, ...])` | local→mother→world chains and ID-centre tables without Geant4 |

GATE repeaters update the *frame* matrix by left multiplication, which in
the active convention is `R' = R0 @ R(+φ)`. For volumes without their own
placement rotation (all ring/orbit volumes in the Inveon model) this equals a
rotation about the mother axis. `ring_transforms`/`orbit_transform`
reproduce the literal rule; see the module docstring.

### Geometry builders — `inveon.core.geometry`

| Function | Notes |
|---|---|
| `add_box(sim, name, size_mm, *, mother, translation_mm, rotation, material)` | full lengths |
| `add_tube(sim, name, rmin_mm, rmax_mm, height_mm, ...)` | GATE `cylinder`, full height |
| `add_cone(sim, name, rmin1, rmax1, rmin2, rmax2, height_mm, ...)` | GATE `cone` |
| `add_sphere(sim, name, rmin_mm, rmax_mm, ...)` | |
| `add_trpd(sim, name, x1, y1, x2, y2, z, *, box_size_mm, box_position_mm=(10,10,10), ...)` / `make_trpd(...)` | `G4Trd` (half lengths = full/2) minus a box, SP-2 |
| `set_placements(volume, transforms)` | repeated placements; copy number = list index |
| `apply_placement(volume, ...)`, `resolve_rotation(rotation)` | `rotation`: `None`, `(axis, angle_deg)` or 3×3 |
| `run_overlap_check(sim, *, resolution, tolerance_mm, max_errors, start_new_process=True)` → `OverlapReport` | init-only Geant4 run, `G4PVPlacement::CheckOverlaps` on every placement |
| `trd_contains(point, x1, y1, x2, y2, z)` | pure-numpy point-in-trd |

`material=None` means the legacy default **Vacuum** (SH-4); opengate's own
default would be `G4_AIR`.

The overlap check: `CheckOverlaps` returns a boolean per placement
(`OverlapReport.checked`, keyed `name:copy`); the details exist only as the
text of Geant4 warning `GeomVol1002`. The hook captures those messages from
opengate's logger and parses them into `OverlapRecord(volume, copy_number,
kind="mother"|"sibling"|"unparsed", other, depth_mm, message)`.
`OverlapReport.pairs()` gives `{(volume, other, kind)}` for the T-OVERLAP
set comparison. Parametrised/image volumes are listed in `skipped`.

### Materials and physics

* `register_materials(sim, path=None) -> Path` adds the packaged
  `InveonMaterials.db` (SH-4 materials + `worldDefaultAir`).
  `read_material_db(path) -> MaterialDB` parses any GATE DB without Geant4.
* `configure_physics(sim, modality, atomic_deexcitation="legacy_off",
  production_cut_mm=1.0, region_cuts=None, physics_list=None) ->
  PhysicsSettings`. PET → `G4EmStandardPhysics_option4`, SPECT/CT →
  `G4EmPenelopePhysics` (D-003); `legacy_off` = fluo/Auger/PIXE off, `on` =
  all three on (D-004); `region_cuts={"SPECThead": {"gamma": 1.0,
  "electron": 10.0}}`.

### Configuration — `inveon.core.configuration`

`load_config(path)` / `config_from_dict(d)` → frozen `SimulationConfig` with
`name, modality, description, seed (int | "auto"), number_of_threads,
output_dir, world (size_mm, material), physics, timing (intervals_s),
geometry (mode), provenance, modality_config`. Unknown keys raise
`ConfigError`; `geometry.mode: clean` is opt-in (D-022; PET `v1_1`, SPECT 1MGP10/5MWB10) and raises wherever it is not implemented. The section named after
the modality is validated by a function registered with
`register_modality_schema("pet", validator)` in `inveon/pet/config.py`
(imported automatically). `verify_provenance(cfg, legacy_dir)` checks each
`<file>:<line>` citation (and optional `text`) against the legacy archive.

### Simulation base class — `inveon.core.simulation`

```python
class PetSimulation(BaseSimulation):
    modality = "pet"

    def build_geometry(self): ...  # self.sim is the opengate.Simulation
    def build_sources(self): ...
    def build_digitizer(self): ...
    def expected_primaries(self): ...  # optional: list per run, for the manifest
    def input_files(self): ...  # optional: extend with voxel images etc.


SIMULATION_CLASS = PetSimulation  # in inveon/pet/simulation.py, used by the CLI
```

`BaseSimulation(config, *, output_dir=None, seed=None, verbose_level="INFO")`
applies world, materials, MersenneTwister + explicit seed (`auto` is drawn
with `secrets` before the run and recorded), run timing intervals, threads
and output directory; `build()` calls the hooks (physics is applied after the
geometry); `run(start_new_process=False, dry_run=False) -> RunResult`
writes `run_manifest.json` (OUT-2: versions, git commit, resolved config,
seed requested/used, expected primaries, opengate's expected events, wall
time, command line, SHA-256 of input files).

**Geant4 runs once per process.** Use `run(start_new_process=True)` when more
than one simulation runs in a Python process (tests do this); opengate then
uses a spawned subprocess, so scripts need an `if __name__ == "__main__":`
guard and hooks must be module-level functions.

### Reading back Geant4 — `inveon.core.g4inspect`

`sim.user_hook_after_init = record_state_hook`; after `run`,
`sim.user_hook_log["inveon_g4_state"]` holds EM switches, region cuts,
per-volume placements (copy number, mother, translation, object rotation)
and built material densities. Intended for T-IDS (analytic vs Geant4 centres)
and physics checks.

### Scene read-back for rendering — `inveon.core.g4scene`

Added after M1 (pure addition; no existing API changed) so that geometry
figures can be drawn from the geometry Geant4 actually holds rather than from
constants. `sim.user_hook_after_init = record_scene_hook` (optionally with
`sim.user_hook_after_init_arg = {"sections": [section_spec(...), ...]}`)
stores, under `sim.user_hook_log["inveon_g4_scene"]`, every touchable of the
physical-volume tree with its global 4x4 transform, material and logical
volume, the parameters of each logical volume's solid as printed by
`G4VSolid::DumpInfo` (box, trd, tubs, cons, sphere, subtraction/displaced),
and optional planar cross-sections in which every sample point is located with
`G4Navigator::LocateGlobalPointAndSetup`. `Scene` wraps the stored dictionary;
`tessellate` turns a parsed solid into a closed triangle mesh (no VTK
dependency). Image (voxel) volumes are not handed to the navigator, which
crashes inside opengate's nested parameterisation; the section records them
as `(name, "", "image")` for the caller to resolve from the label image.
Used by `tools/render_geometry.py` (see [geometry_gallery.md](geometry_gallery.md)).
