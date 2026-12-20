# configs/pet

PET protocols (see `docs/pet.md`). Legacy protocols, each value cited with
`provenance` (`file:line` in the extracted legacy archive):

* `default.yaml` - `inveonPET.mac` as written (eppen voxel phantom and source)
* `nema_mouse_line.yaml`, `nema_rat_line.yaml` - NEMA NU-4 line sources
* `voxel_nema_emission.yaml` - voxelised NEMA emission source
* `nemaiq.yaml` - NEMA NU-4 image-quality phantom (not validated, F-PH1)
* `smoke.yaml` - small test configuration (not legacy)

`paper/` - protocols **reconstructed from the paper text** (Lee et al. 2013),
not legacy macros.

Validate with `inveon validate-config <file> --legacy-dir $INVEON_LEGACY_DIR`.
