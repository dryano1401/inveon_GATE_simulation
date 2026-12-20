# Multimodality: frames, not registration

Specification §6 (MM-1 to MM-3). Package: `inveon.multimodality.frames`
(pure numpy, no Geant4).

## There is no inter-modality registration (MM-3)

The legacy package has three **separate** macro sets (PET, SPECT, CT) with
three separate worlds. It contains no shared world, no bed model, no gantry
offsets and no registration transform between the PET, SPECT and CT fields
of view of the real Inveon. **None is introduced by this port.** Results of
the three models can be compared only through the object convention below;
this is a limitation, not a feature. Physical registration would need
system data (the gantry-to-gantry offsets of a real scanner) that the
archive does not contain.

## Native frames (MM-1)

| Frame | Origin | Axes | Source |
|---|---|---|---|
| `pet_world` | scanner isocentre | **Z = scanner axis**, X/Y transaxial | SH-1, PET macros |
| `spect_world` | scanner isocentre (centre of rotation) | **Z = scanner axis** | SH-1, SPECT macros |
| `ct_world` | CT centre of rotation (centre of `Phantom_rotate`) | **Z = X-ray beam axis**; source focal spot at z = −150 mm, detector centre at z = +125 mm (+165 mm for the 165 mm detector) | CT-1, CT-2 |
| `ct_object` | centre of the CT phantom image `MOUSE` | the image axes, long axis = z | CT-3 |

The CT phantom placement chain (`inveonCT.mac:49-66`, active rotations
SH-2, no translations):

```
ct_world  <-  Phantom_rotate (+90° about Y)  <-  Phantom (+30° about Z)  <-  MOUSE (identity)
p_ct_world = R_y(+90°) · R_z(+30°) · p_ct_object
```

so the object's long axis lies along world **X** (perpendicular to the
beam), and its transaxial axes are rotated by 30°. `frames.py` builds this
transform with `inveon.core.transforms.legacy_rotation` and the tests
check it against (a) the explicit matrices, (b) the literal Geant4
`G4PVPlacement` frame convention (`p_mother = F⁻¹ p_local`,
`F = R(−angle)`) and (c) the rotations of the ported CT volume tree.

### Object convention

An object described in `ct_object` coordinates is taken to be the same
object that the PET and SPECT models place **unrotated at their
isocentre**, i.e. `p_pet_world = p_spect_world = p_ct_object`. Hence

```
p_pet_world = R_z(+30°)ᵀ · R_y(+90°)ᵀ · p_ct_world
```

This is a convention for comparing results (MM-1), not a physical
registration.

## API

```python
from inveon.multimodality import frames

T = frames.ct_object_to_ct_world()  # inveon.core.transforms.Transform
T.apply([3.0, -2.0, 8.0])  # -> [8.0, -0.232, -3.598] (mm)
frames.transform_between("pet_world", "ct_world")
frames.CTProjectionGeometry().project(points_ct_world)  # detector-plane (x, y)
frames.CTProjectionGeometry().magnification  # SDD/SOD = 275/150
```

`CTProjectionGeometry` is the central projection from the focal-spot
centre onto the plane z = detector centre (no detector rotation in the
legacy model).

## Common-object check (MM-2), CT side

`inveon.analysis.ct_validation.check_common_object`: a 2 mm Lead cube (a
validation object, not part of the legacy model) is placed at the CT-world
image of `p_ct_object = (3, −2, 8) mm`; the deficit-weighted centroid of
its shadow on the detector (air scan, `extent: full`, 4e6 photons, seed
404, 0.528 mm binned pixels) is compared with
`CTProjectionGeometry.project(T · p_ct_object)`. Criterion (V-MM): 1 mm.
Measured with the default 11.0123° cone (D-017, 2026-12-20): expected
(15.027, −0.436) mm, measured (14.971, −0.399) mm, deviation 0.067 mm
(pass); with the shipped 6.8° cone (original run): measured (15.064, −0.454)
mm, deviation 0.042 mm. With the CT rotations omitted the expected
position would be (5.22, −3.48) mm, 10.3 mm away, so the check is
sensitive to the frame transform.

The PET and SPECT sides of MM-2 (the same object at their isocentres,
checked against their own geometry) belong to those modules and are not
part of this CT module.
