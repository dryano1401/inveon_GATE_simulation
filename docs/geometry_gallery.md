# Geometry gallery — the scanner models as built in Geant4

These images show the geometry the port actually constructs. Nothing in them
is redrawn from constants. `tools/render_geometry.py` builds each shipped
configuration, initialises Geant4 once (no events) and reads the result back:

* **Volumes**: an after-init hook (`inveon.core.g4scene.record_scene_hook`)
  walks the `G4PVPlacement` tree. For every touchable it records the global
  rotation and translation, the material of the `G4LogicalVolume`, and the
  solid parameters, which come from Geant4's own `G4VSolid::DumpInfo` text.
  The 3D views are meshes of those solids placed with those transforms.
* **Sections**: every pixel of a cross-section is located with
  `G4Navigator::LocateGlobalPointAndSetup`. The colour is the material Geant4
  assigns to that point, so the documented as-written overlaps appear as
  Geant4 resolves them. The one exception is points inside an opengate voxel
  image. The navigator crashes inside opengate's nested voxel
  parameterisation, so those points take the material of their voxel. That
  material is read from the label image and `voxel_materials` that opengate
  loaded, indexed in the image container's Geant4 global frame.
* Section planes and cut-aways are placed from the recorded geometry (for
  example the centre of a crystal row). The only choices the script makes are
  camera directions and colours. Colours are per Geant4 material and are the
  same in every figure. Air and Vacuum envelopes appear as faint wireframes.

The tool also writes a per-configuration report: touchable counts per
logical volume, solids it could not draw, and how each subtraction solid was
handled. No solid was left undrawn in any configuration below.

## Regenerating

```bash
pip install -e ".[render]"          # pyvista, vtk, matplotlib, pillow (optional extra)
sudo apt-get install libosmesa6     # headless only: OSMesa OpenGL for VTK
VTK_DEFAULT_OPENGL_WINDOW=vtkOSOpenGLRenderWindow \
    python tools/render_geometry.py --out docs/images/geometry
python tools/render_geometry.py --list                 # configuration keys
python tools/render_geometry.py --configs ct --out /tmp/geo   # a subset
python tools/render_geometry.py --cache DIR --reuse-cache     # re-render without Geant4
```

Most of the run time goes to the Geant4 extraction and to the navigator
sampling of the sections. With `--reuse-cache`, the tool only re-renders
from the cached scenes.

![overview](images/geometry/overview.png)

`overview.png` is a contact sheet of the six 3D views.

## PET v1.1 — `configs/pet/default.yaml`

77 142 touchables in total.

* **Ring**: 16 `head` (Air, 20 × 31.8 × 127.8 mm, centred at r = 85.5 mm)
  inside `cylindricalPET` (Air tube, r 80.5–90.5 mm, half-length 63.6 mm).
* **Blocks**: 4 `block` per head (20 × 32 × 32 mm).
* **Crystals**: 20 × 20 `crystal`/`LSO` per block, 25 600 in total.
  Each is 10 × 1.59 × 1.59 mm at r = 85.5 mm.
* **Lead backing**: 25 600 `BACK` (Lead, 10 × 1.59 × 1.59 mm, centred at
  r = 95.5 mm).
* **Light guides**: 4 × 64 Plastic plates (`lightguide1` 10 × 0.1 × 32,
  `lightguide2` 10 × 1 × 32, `lightguide3`/`4` 10 × 32 × 1 mm).
* **End shields**: Tungsten `carter`/`carter2` (r 50–120 mm, 10 mm thick,
  at z = ±63.6 mm).
* **Bed and phantom**: `BED` (Polyethylene 25 × 2.5 × 80 mm at y = −12.5 mm)
  and the `eppen` voxel image (43.58 × 43.58 × 49.50 mm container; labels
  Air/Water/Plastic/Polyethylene).

| file | content |
|---|---|
| `pet_v1_1_3d.png` | Cut-away of the ring: shields, heads with light guides, LSO, BACK, and the bed. The eppen voxels are not drawn in 3D; only the image container appears, as a wireframe. |
| `pet_v1_1_block_3d.png` | One block: every LSO, BACK and light-guide touchable, with edges, so the individual crystals are visible. |
| `pet_v1_1_sections.png` | Transaxial section at z = 15.2 mm (crystal-row centre) and axial section at y = −0.8 mm (crystal-column centre). |
| `pet_v1_1_block_sections.png` | Close-up sections through one block, including a plane behind the crystals. |
| `pet_v1_1_vs_archive_2012_07.png` | v1.1 and archive_2012_07 sections side by side, with the same axis limits. |

The following as-written overlaps (see [pet.md](pet.md)) are visible:

* **F-PET1**: heads (radial extent 75.5–95.5 mm) protrude from
  `cylindricalPET` (80.5–90.5 mm). Points beyond r = 90.5 mm inside a head are
  located in the world, which is why the "behind the crystals" block section
  is worldDefaultAir.
* **F-PET2**: `BACK` lies outside its mother `crystal`. The navigator never
  locates it, so it appears in the 3D views but in no section.
* **F-PET3**: the light guides overlap one another and protrude from the
  block.
* **F-PET4**: the Tungsten shields (r 50–120 mm) overlap `cylindricalPET`.
* **F-PET9**: `BED` overlaps the eppen image box. In the overlap region the
  sections show the image, because the image bypass described above takes
  precedence there; the 3D view shows `BED`.

## PET archive_2012_07 — `configs/pet/paper/archive_na22_sensitivity_350_650.yaml`

51 282 touchables in total.

* **Heads and blocks**: 16 heads (10 × 31.8 × 127.8 mm, at r = 85.5 mm),
  each with 4 blocks (10 × 31.8 × 31.8 mm).
* **Crystals**: 25 600 LSO (10 × 1.59 × 1.59 mm).
* **Not built**: no end shields, light guides, `BACK` or bed.
* **Section planes**: z = 15.105 mm and y = −0.795 mm.

| file | content |
|---|---|
| `pet_archive_2012_07_3d.png` | Cut-away of the ring. |
| `pet_archive_2012_07_block_3d.png` | One block: 20 × 20 LSO touchables with edges. |
| `pet_archive_2012_07_sections.png` | Transaxial and axial sections. |
| `pet_archive_2012_07_block_sections.png` | Block close-up sections. |

## SPECT 1MGP10, ROR 30 mm — `configs/spect/template_1MGP10.yaml`

10 412 touchables in total.

* **Heads**: two `SPECThead` (Air, 200 × 203 × 237 mm, centred at
  x = ±127.5 mm).
* **Housing**: Lead `Housing` at x = ±75.5 mm, a GateTrpd (a trapezoid minus
  a box), with Air `HousingInterior` and `HousingHole` (46 × 46 × 10 mm).
* **Collimator**: Tungsten plate (15 mm thick, at x = ±35 mm). Its single
  pinhole has a keel of r = 0.5 mm (1 mm aperture) at x = ±30 mm, with
  entrance cone r 2.8 → 0.5 mm and exit cone 0.5 → 12.8 mm.
* **Detector**: `crystal` (Plastic, 10 × 158.4 × 158.4 mm, at x = ±120 mm)
  with 9 modules per head and 576 NaI pixels per module (10 × 2 × 2 mm,
  pitch 2.2 mm, 10 368 in total).
* **Behind the detector**: Glass `compartment` (15 mm, at x = ±132.5 mm) and
  Lead `shielding` (15 mm, at x = ±147.5 mm).
* **Phantom**: Polyethylene cylinder (r 12.5 mm, 70 mm long) with an Air hole
  and a Water line (both r 1.6 mm; the line is 60 mm long, at r = 10 mm).

| file | content |
|---|---|
| `spect_1mgp10_ror30_3d.png` | Both heads cut at y = 0: housing, collimator with the pinhole cones, crystal stack, compartment, shielding and phantom. |
| `spect_1mgp10_ror30_sections.png` | Transaxial (z) and sagittal (y) sections through the whole system. |
| `spect_1mgp10_ror30_pinhole.png` | Close-up sections through the pinhole. |
| `spect_1mgp10_ror30_crystal.png` | A plane through the NaI pixels of one module. The z = 0 and y = 0 planes fall in the 0.2 mm Plastic gap between pixels, so in the full sections the crystal reads as Plastic. |

The Housing GateTrpd subtracts a 0.1 mm box displaced to (10, 10, 10) mm
(F-SP5). It is drawn exactly, as the trapezoid with an internal cavity. The
collimator's subtracted box does not intersect the trapezoid, so the solid is
drawn as the trapezoid alone, which is exact.

## SPECT 5MWB10, ROR 30 mm — `configs/spect/template_5MWB10.yaml`

10 454 touchables in total.

* **Collimator**: plate 10 mm thick, at x = ±32.5 mm.
* **Pinholes**: five per head (keel r = 0.5 mm). Each sits in a rotated
  tungsten insert (11.23 × 11.23 × 10 mm) inside a Vacuum carrier
  `collimatorhole{1-4}r1`.
* **Positions**: crystal at x = ±115 mm, compartment at ±127.5 mm, shielding
  at ±142.5 mm, Housing at ±70.5 mm.

| file | content |
|---|---|
| `spect_5mwb10_ror30_3d.png` | Both heads, cut away, with the five-pinhole plates and the Vacuum carriers. |
| `spect_5mwb10_ror30_sections.png` | Transaxial and sagittal sections. |
| `spect_5mwb10_ror30_pinhole.png` | Close-up through the pinholes. The near-white slivers beside the rotated inserts are Vacuum in the carriers (F-SP2). |
| `spect_5mwb10_ror30_crystal.png` | NaI pixel plane of one module. |

The as-written overlaps are visible as drawn: cones protruding from their
boxes (F-SP1), and carriers protruding from the plate (F-SP2) — see
[spect.md](spect.md).

## SPECT flood, ROR 360 mm — `configs/spect/paper/paper_flood_uniformity_ror360.yaml`

5 199 touchables in total.

* **Head**: one head at x = 457.5 mm, with crystal at x = 445 mm,
  compartment at 457.5 mm and shielding at 472.5 mm.
* **Pixels**: 5 184 NaI pixels.
* **No collimator volumes are built.**
* **Source**: `movsource`, a Water sphere (r = 3.91 mm) at the origin.

| file | content |
|---|---|
| `spect_flood_ror360_3d.png` | The source sphere and the distant head. |
| `spect_flood_ror360_sections.png` | Sections through the head. |
| `spect_flood_ror360_crystal.png` | NaI pixel plane of one module. |

## CT default — `configs/ct/default.yaml`

7 touchables in total.

* **World**: Air, 1500 mm cube.
* **Detector**: `CTscanner`/`module`/`pixel` (Silicon,
  101.376 × 67.584 × 1 mm) at z = 125 mm.
* **Phantom**:
  * `Phantom_rotate` (Vacuum, 100 mm cube, rotated);
  * `Phantom` (Vacuum, 40 × 40 × 80 mm);
  * the MOUSE image (34.90 × 34.90 × 81.23 mm; 330 × 330 × 768 8-bit labels,
    Air/Polyethylene).
* **Source**: `xraygun` at z = −150 mm (spot 0.05 × 0.05 mm, iso,
  θ 168.9877–180°). This is a cone of half-angle 11.0123° drawn as a
  translucent cone. It is a source, not a volume.

| file | content |
|---|---|
| `ct_3d.png` | Source, X-ray cone, phantom and detector. The phantom is shown as the surface of the Polyethylene label (see below). |
| `ct_sections.png` | Sections through source, phantom and detector. |
| `ct_phantom_sections.png` | Voxel phantom as placed in Geant4, with the outlines of `Phantom_rotate`, `Phantom` and the image box. |

Two features of the as-written model are visible:

* **F-CT3**: the image half-length exceeds `Phantom` by 0.616 mm at each end.
* **SH-4**: the phantom boxes are Vacuum.

## What is not drawn, or is approximated

* **Voxel images in 3D**: the PET eppen image is shown only as its
  container wireframe. The CT MOUSE phantom is a smoothed iso-surface of the
  Polyethylene label mask, which is downsampled to about 200 voxels along its
  longest axis. This is a visual approximation; the sections show the exact
  voxels.
* **Image regions in sections**: these are resolved from the label image, not
  by the navigator, which crashes inside opengate's voxel parameterisation.
  The pixels still use the global frame of the Geant4 container. Where `BED`
  overlaps the PET image (F-PET9), the sections show the image.
* **Cut-aways**: tubes and boxes are clipped by the cut plane, not capped.
  Hollow interiors therefore show through the cut.
* **Unsupported solids**: `UnsupportedSolidError` is raised for any solid
  that cannot be represented exactly, for example a rotated subtracted solid
  or a partial sphere. No such solid occurs in the configurations above.
