# configs/ct

| File | Detector, extent | Cone half-angle | Phantom | Purpose |
|---|---|---|---|---|
| `default.yaml` | 125 mm, `full` | 11.0123° | voxel | **model default** (owner decisions D-007, D-017; paper configuration) |
| `165mm.yaml` | 165 mm, `full` | 11.0123° | voxel | default with the alternative 165 mm detector |
| `air_scan.yaml` | 125 mm, `full` | 11.0123° | none | default without phantom (flat field, validation) |
| `smoke.yaml` | 125 mm, `full` | 11.0123° | voxel | default, 1e5 photons (smoke test) |
| `as_shipped.yaml` | 125 mm, `as_written` | 6.8° | voxel | **shipped-macro values**: `extent as_written` (F-CT1) and the active `maxtheta 6.8 deg` line (`CT/mac/source_80v.mac:112`) |

The default deliberately deviates from the shipped macro for exactly two
parameters, by owner decision (2026-12-20): the whole pixel array is sensitive
(D-007) and the cone half-angle is the value of the commented line
`CT/mac/source_80v.mac:111` (D-017). `axis_sign: +1` (D-008) in all files.
Every other value is cited to its macro line in the file's `provenance` list.
See `docs/ct.md`.
