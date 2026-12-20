# CT model (Inveon 80 kVp cone-beam projection)

Port of the legacy GATE v6 CT macros (`CT/mac/*.mac` of the legacy archive)
to opengate 10.1.2. Specification: `project/SCIENTIFIC_SPECIFICATION.md`
§CT-1 to CT-7. Package: `inveon.ct`; analysis helpers:
`inveon.analysis.ct_*`; frame conventions: `inveon.multimodality`
(see `docs/multimodality.md`).

> **Read this first: the default deliberately deviates from the shipped
> macro in two parameters (owner decisions, 2026-12-20), and a third switch
> changes the result by orders of magnitude.**
>
> | Switch | Default | Shipped macro / alternative | Why it matters |
> |---|---|---|---|
> | `ct.detector.extent` (F-CT1, D-007, Q-CT1 closed) | **`full`**: the whole 3072 × 2048 (or 4096 × 4096) array is sensitive — the configuration of the published model (full-field projections, Lee et al. 2013 Fig. 11) | `as_written` (`configs/ct/as_shipped.yaml`): only the 10.1376 × 6.7584 mm `cluster` footprint (≈1 % of the 101.376 × 67.584 mm array) is sensitive | The macro gives the `cluster` its size in **mm** where the `module` uses **cm** (`125MMCTScanner.mac:36-38` vs `:24-26`). |
> | `ct.source.theta_deg` (D-017) | **`[0, 11.0123]`**: the value of the *commented* line `source_80v.mac:111`; the paper: "cone angle was set to 11° to cover the aforementioned active FOV" | `[0, 6.8]` (`as_shipped.yaml`): the active line `source_80v.mac:112` | At SDD 275 mm the 6.8° cone covers r ≤ 32.8 mm, i.e. not the 101.4 × 67.6 mm detector; 11.0123° (r ≤ 53.5 mm) covers it except the corners (73.8 % of the cone reaches the detector face). |
> | `ct.source.axis_sign` (F-CT2, D-008, Q-CT2 closed) | `+1`: cone opens toward the detector (+Z) | `-1`: the literal GPS reading, cone toward −Z, **no photon reaches the detector** | GPS `iso` emits along −(sinθcosφ, sinθsinφ, cosθ), so `mintheta 0 / maxtheta` (`source_80v.mac:110-112`) points away from the detector at z = +125 mm. |
>
> None of these is a "fix" chosen silently: every reading is configurable,
> the shipped-macro values are kept in `configs/ct/as_shipped.yaml`, and the
> alternatives were run (see Validation).

## Quick start

```bash
# air scan, no legacy files needed
inveon simulate ct --config configs/ct/air_scan.yaml --output-dir output/ct_air
# default model with the voxel phantom, scaled-down statistics (~25 s)
export INVEON_LEGACY_DIR=/path/to/extracted/inveon
inveon simulate ct --config configs/ct/smoke.yaml --output-dir output/ct_smoke
# python
python examples/ct/run_smoke.py --output-dir output/ct_example
```

Shipped configurations (`configs/ct/`), every legacy value with a
file:line citation that the legacy test suite checks against the macros
(the two owner-decided values with their decision IDs):

| File | Detector | Cone | Phantom | Photons | Notes |
|---|---|---|---|---|---|
| `default.yaml` | 125 mm, `full` | 11.0123° | voxel NEMA image (CT-3) | 9.25e8 (legacy 925 MBq × 1 s) | **the model default** (D-007, D-017); **do not run at full statistics on a workstation** |
| `165mm.yaml` | 165 mm (4096 × 4096), `full` | 11.0123° | voxel | 9.25e8 | `165MMCTScanner.mac`; the cone edge (r = 61.3 mm at SDD 315 mm) lies on this 135 mm detector |
| `air_scan.yaml` | 125 mm, `full` | 11.0123° | none | 9.25e8 | flat-field / validation base |
| `smoke.yaml` | 125 mm, `full` | 11.0123° | voxel | **1e5 (scaled down)** | also writes the `toRaw` outputs |
| `as_shipped.yaml` | 125 mm, **`as_written`** | **6.8°** | voxel | 9.25e8 | **the shipped macro's values** for the two parameters (F-CT1, active line `source_80v.mac:112`); not the model default |

`configs/ct/paper.yaml` of earlier versions was identical to the new
default and has been removed (use `default.yaml`).

The photon number is `activity_Bq × duration_s` (one static 1 s run,
CT-6); scale statistics with `ct.source.activity_Bq`.

## What is modelled

### Geometry (CT-1, CT-3)

```
world 1500 mm cube, Air (inveonCT.mac:28-31)
├── CTscanner  box 101.376 x 67.584 x 1 mm, Air, at z = +125 mm (+165 for 165 mm)
│   └── module  box 101.376 x 67.584 x 1 mm, Silicon  (insensitive)
│       └── cluster box 10.1376 x 6.7584 x 1 mm, Air   [as_written / as_shipped only]
│           └── pixel   one sensitive Silicon box = the pixel array (D-007)
└── Phantom_rotate box 100 mm, +90° about Y (Vacuum: material unset in the macro)
    └── Phantom    box 40 x 40 x 80 mm, +30° about Z (Vacuum)
        └── MOUSE  voxel image 330 x 330 x 768, 0.105771 mm, {0 Air, 1 Polyethylene}
```

The legacy pixel array (6.3 M or 16.8 M `cubicArray` copies) is replaced by
**one** sensitive Silicon volume; each hit is binned into the legacy pixel
grid (pixelID = ix + nx·iy, copy order and centres tested against the
`cubicArray` repeater for both arrays). What Geant4 transports in the
legacy tree, and the residual difference of this port, are documented in
the `inveon.ct.geometry` module docstring: inside the cluster footprint the
pixels tile the cluster; the outermost pixel ring protrudes 13.2 µm (x) /
19.8 µm (y) beyond the 125 mm cluster (6.6 µm for 165 mm) and is sensitive
only for tracks that enter it from inside the footprint. The port does not
reproduce these protrusions (a sub-pixel edge effect).

`extent: full` (the default, D-007) places the sensitive array directly in
`module` (no `cluster`); `extent: as_written` (`as_shipped.yaml`) builds the
`cluster` and the cluster-footprint pixel box as described above.

F-CT3: the voxel image is 81.22 mm long and its mother `Phantom` 80 mm, so
the image protrudes 0.616 mm through both z faces of `Phantom`; 581
non-zero (polyethylene) voxels lie outside. This is kept as written
(D-005) and asserted by the overlap test (the only overlap of the model).
opengate's own placement-time overlap check is disabled for this reason;
`run_overlap_check` reports it explicitly. Navigation inside the protruding
slab is navigator-dependent, as in the legacy model.

The legacy ASCII image is converted to MetaImage **on demand** into
`<output_dir>/cache/` (keyed on file size and mtime; never committed).

Analytic test objects (`phantom.type: test_object`, a box or cylinder in
the world) exist only for validation and are **not part of the legacy
model**.

### Source (CT-2)

* Photon gun `xraygun`, focal spot 50 × 50 µm (`halfx/halfy 0.025 mm`)
  centred at (0, 0, −150) mm, cone uniform in cosθ, θ ≤ 11.0123° (default,
  D-017: the commented line `source_80v.mac:111`) or θ ≤ 6.8° (the active
  line `:112`, `as_shipped.yaml`).
* Spectrum: the 84 `histpoint` rows of `source_80v.mac:13-96`, packaged
  verbatim as `inveon/data/spectra/inveon_ct_80kVp.csv` (SHA-256 checked on
  load), GPS `Arb` with `Lin` interpolation, `emin 9 keV` / `emax 82 keV`.
  The interpolated density is non-zero exactly on (9, 82) keV, so the
  emin/emax cut removes nothing (mass outside < 1e-15). Mean energy
  42.911 keV.
* Exactness: opengate 10.1.2 has no GPS `Arb` mode, and its
  `spectrum_histogram`/interpolated modes build a *different* density (bin
  midpoints, activity rescaled by the weight sum). The port therefore uses
  opengate's CDF energy mode with the exact piecewise-quadratic CDF of the
  GPS Lin density evaluated at 64 knots per keV (maximum CDF error 8.4e-8);
  sampled spectra pass χ² against the GPS density (Validation).
* The spec text "spectrum_type = interpolated" (CT-2) is not usable:
  opengate 10.1.2 lists the value but has no C++ implementation for it.

### Digitizer (CT-5), offline in numpy

Hits (`TotalEnergyDeposit`, `PostPosition`, `GlobalTime`) are recorded in
the sensitive volume and processed exactly as GATE v7.0 does (read from
the C++ source, D-002):

1. hit convertor drops zero-deposit hits;
2. **adder** per (event, pixel): energy sum, energy-weighted centroid,
   earliest time, first-appearance order;
3. **readout** depth 2 = the `cluster` level of the CTscanner system, i.e.
   the whole detector: one pulse per event. GATE rule: an incoming pulse
   *replaces* the stored one iff its energy exceeds the *running sum*; the
   stored energy becomes the sum. This is order-dependent and is **not**
   "the highest-energy pixel" (spec CT-5 simplification; e.g. pulses 3, 2,
   4 keV keep the 3 keV pixel with 9 keV);
4. **thresholder** 10 keV, inclusive.

### Outputs

| File | Content |
|---|---|
| `singles.root` (`Singles` tree) | runID, eventID, time (ns), energy (MeV), globalPosX/Y/Z (mm), gantryID/moduleID/clusterID (0), pixelID, pixelX, pixelY; units in `singles_units.json` |
| `ct_counts.mha` | **counts**: singles per pixel (photon counting above threshold). This is the legacy quantity (the legacy projection software histogrammed single positions). |
| `ct_energy_keV.mha` | **summed energy** of the singles per pixel (keV). A *new* quantity provided for energy-integrating studies; not produced by the legacy package. |
| `*_rebin<f>.mha` | block sums of the above (`output.rebin`, default 16 → 0.528 mm) |
| `projections.json` | layout, semantics, totals |
| `position.txt`, `output.raw` | optional `toRaw` adapter (`output.toraw: {binsize, maxsize}`): exact float32/truncation binning and the big-endian, x-major int32 write order of `UTILITY/CT_EXTRACTER/toRaw.cpp`; out-of-range entries (undefined behaviour in the C++) are dropped and counted |
| `hits.root` | opengate hits (if `output.write_hits`) |
| `run_manifest.json` | OUT-2 manifest plus digitizer counts, image-conversion summary and `model_notes` (extent, axis sign, dose, tomography) |

Images: array `[0][iy][ix]`, image x = world X, image y = world Y, origin
such that the image centre is the detector centre.

## Not modelled

* **Tomography**: one static projection; the legacy archive has no gantry
  rotation (the rotation lines in `inveonCT.mac` are commented out),
  CT-6. No reconstruction.
* **Dosimetry**: the legacy `DoseActor` block (`inveonCT.mac:75-85`) is
  malformed (`addActor DoseActor` without a name, then `/gate/actor/MyActor/…`;
  `attachTo phantom`, but the volume is `Phantom`), so it produced nothing
  in the shipped form (CT-7, D-013). See the optional dose actor below.
* **Filtration**: there is no filter volume in the macros; the source is
  only the tabulated spectrum. Whatever inherent/added filtration the
  spectrum generator assumed is not documented in the archive.
* No tube current or exposure model: the photon number is the configured
  activity × time. No detector blur, CCD/scintillator optics, noise or
  dark current: the "detector" is bare Silicon with photon counting.
* The legacy `imageCT` output (`output.mac`) is disabled in the macros and
  not ported; `AnalyzeCT` in the archive is a stub that never writes the
  `position.txt` that `toRaw` reads, so the port writes it directly.

### Optional dose actor (off by default, NOT validated)

`ct.dose: {enabled: true, attached_to: <volume>}` adds an opengate
`DoseActor` with the macro's intended settings (5 × 5 × 5 mm, resolution
1 × 1 × 3000, `hit_type random`). It runs (smoke test) and writes
`dose_dose.mhd` / `dose_edep.mhd`, but **it is not validated and not
part of the legacy model**; in particular no comparison with the paper's
≈0.02 mGy/s has been made (that would need the paper's photon flux, which
was tuned empirically and is not in the archive).

## Published paper vs. this archive

Lee et al. 2013 (the publication of the model) differs from the archived
macros. The port follows the **archive** (the macro wins) except for the two
values the model owner decided on 2026-12-20 to take from the published
configuration: `extent: full` (D-007) and the 11.0123° cone (D-017). The
shipped values remain available as `configs/ct/as_shipped.yaml`. The paper
also supports D-008 (Fig. 5A).

| Item | Paper | Archive (ported) |
|---|---|---|
| Detector | 125 mm, "3,702 × 2,048" CCD (typo for 3,072: 3072 × 33 µm = 101.4 mm), 33 µm pixels, full-field projections | 3072 × 2048 × 33 µm; only the cluster footprint sensitive as written (F-CT1); **default `full`** (D-007) |
| Focal spot | < 50 µm | 50 × 50 µm uniform |
| Spectrum | XOP, 80 kVp | 84-point table, 80 kVp (origin not documented) |
| Cone | "set to 11° to cover the active FOV of 8.4 cm × 5.5 cm" | `maxtheta 6.8 deg` active (`:112`); 11.0123° present only as a commented-out line (`source_80v.mac:111`); **default 11.0123°** (D-017) |
| Cone direction | Fig. 5A: cone opens from the source toward the detector | literal GPS reading points away (F-CT2); default `+1` follows Fig. 5A (D-008) |
| Phantom (projections) | voxelised NEMA IQ phantom | voxel image `NEMA-NU-4-8BIT_330_330_768_gate.raw` named `MOUSE`, uniform polyethylene (labels 0/1 only) |
| Phantom (dose) | 70 mm long, 25 mm Ø solid HDPE cylinder (0.96 g/cm³), dose actor at its centre, ≈0.02 mGy/s | `NEMA_NU_4_MOUSE.mac` (not included by `inveonCT.mac`) has `setRmax 5.5 mm` commented "25mm/2" and `setHeight 20 mm` commented "70mm height": values and comments disagree; malformed DoseActor |
| Acquisition | 16 s stationary | 1 s (`acquisition.mac:4-6`) at 925 MBq |
| Software | GATE v6.1 | macros for GATE v6.x; v7.0 used as source proxy (D-002) |

## Validation (opengate 10.1.2, 1 thread)

Fixed criteria from `project/VALIDATION_PLAN.md`, implemented in
`inveon.analysis.ct_validation`; tests in
`tests/integration/test_ct_validation_geant4.py`; runner
`validation/ct/run_validation.py`. Measured numbers, seeds and photon
counts are listed in `project/VALIDATION_RESULTS.md` (the default-model
re-runs of 2026-12-20) and `project/handoff/ct.md` (the original runs with
the shipped 6.8° cone). Summary:

* T-SRC-SPEC / T-SRC-DIR (1.1e6 photons, both axis signs): spectrum χ²,
  θ ≤ θmax exactly, uniform in cosθ and φ, focal spot uniform — pass;
  `axis_sign -1` gives zero detector singles (F-CT2 confirmed).
All checks run on `air_scan.yaml`, i.e. the default detector and cone
(`full`, 11.0123°), unless stated.

* V-CT-FLAT (4e6): default — counts within 0.001 % of the solid-angle
  (acceptance 0.738) × air transmission estimate, profile within 3.6 %, cone
  edge outside the detector (R = 53.5 mm); shipped 6.8° cone on the full
  detector — counts within 0.01 %, cos³ profile within 2.1 %, cone edge at
  SDD·tan 6.8° = 32.79 mm within 0.01 mm. Pass.
* V-CT-ATT (1e6, 20 mm polyethylene slab, vacuum world): primary
  transmission (normalised to the photons whose cone direction meets the
  scanner face) within 0.3 % of the spectrum-weighted NIST-XCOM
  Beer–Lambert value.
* V-CT-MAG (4e6, PE cylinder R = 10 mm): shadow edges within one binned
  pixel (0.528 mm) of R·SDD/SOD and of the exact tangent-ray edge.
* V-MM (CT side): see `docs/multimodality.md`.

## Performance

The voxel phantom is slow in Geant4 (≈3,700 photons/s on one core here,
dominated by voxel-boundary steps: ≈95 M steps per 2e5 photons); an air
scan runs at ≈1e5 photons/s. The legacy 9.25e8-photon run would take
≈3 days on one core with the voxel phantom; use scaled statistics or
multiple threads/jobs.
