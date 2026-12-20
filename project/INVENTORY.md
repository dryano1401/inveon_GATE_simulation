# Legacy archive inventory — Siemens Inveon GATE model v1.1

Phase 1 deliverable. Everything here was read from the archive itself; nothing
is assumed. Line references are `path:line` relative to `legacy/inveon/`.

## 1. Provenance

| Item | Value |
|---|---|
| Supplied file | `siemens_inveon_gate_model_v1.1.zip` |
| SHA-256 (outer zip) | `51ccae9970eb59257cb6afe6f6b28a1edb91c5ab3b8a48777358fa707f685dfa` |
| Contents | `gate.zip` (SHA-256 `43c7bc57…cd38c0`), `README.docx` (SHA-256 `fdff6a99…f40f6ec`), `__MACOSX/` resource fork |
| `gate.zip` | 166 entries, 633 MB uncompressed, top directory `inveon/` |
| Authors | Sanghyeb Lee, Jens Gregor, Dustin Osborne (University of Tennessee) |
| README date | 6 July 2013 (archive repacked 11 Sept 2013) |
| Requested citation | Lee, Gregor, Osborne, "Development and Validation of a Complete GATE Model of the Siemens Inveon Trimodal Imaging Platform", *Molecular Imaging* 2013 |
| Licence | **None stated anywhere in the archive.** `Verbose.mac` and `vis.mac` carry the OpenGATE-collaboration disclaimer header; `GateMaterials.db` is the GATE distribution file. See `KNOWN_LIMITATIONS.md` L-LIC. |

The three uploads of the zip in this session are byte-identical.

## 2. Legacy software versions (evidence, not assumption)

| Evidence | Implication |
|---|---|
| README: "There is a bug in GATE v6.1 spatial blurring module" | Model was developed against **GATE v6.1** (Geant4 9.4) |
| `SPECT/mac/test_5MWB10.root`: ROOT file version 53405 | ROOT 5.34/05 (Feb 2013) in use July 2013 |
| Macro syntax (`/gate/physics/addProcess`, `/gate/actor/addActor`, `regularMatrix`, `coincidenceChain`) | Consistent with GATE 6.1 and 6.2 |
| `.Gate/inveon/inveon.split`, `/gate/timing/setTime` | GATE cluster job splitter (`gjs`) was used at one point |
| `gatelab_run_*.mac` | A run on the GateLab web platform was prepared |

The exact release (6.1 vs 6.2, Geant4 9.4 vs 9.5) **cannot be proven from the
archive**. Neither release is tagged in the public GATE git repository (the
earliest tag is v7.0). Legacy defaults in this project were therefore read from
GATE **v7.0** source (`github.com/OpenGATE/Gate`, tag `v7.0`) as the closest
available proxy, and each such default is marked "v7.0 proxy" in the
specification. Open question Q-VER for the model authors.

No legacy GATE binary can be run in this environment, and **the archive
contains no legacy simulation output** (see section 7).

## 3. Directory tree

```
inveon/
├── PET/
│   ├── mac/      12 macros
│   ├── data/     GateMaterials.db, eppen.map, 3 ASCII voxel images (145–159 MB each)
│   └── output/   empty
├── SPECT/
│   ├── mac/      49 macros, 1 vim swap file, 1 backup (~), .Gate/ splitter residue,
│   │             YourProjection.hdr/.sin (empty run), test_5MWB10.root (empty, 278 B)
│   ├── data/     GateMaterials.db, 2 stale *.map~ backups
│   ├── output/   empty
│   └── .~lock.README.odt#   LibreOffice lock file
├── CT/
│   ├── mac/      10 macros
│   ├── data/     GateMaterials.db, NEMA_translate.map (+ ~ backup), 1 ASCII voxel image (167 MB)
│   └── output/   empty
└── UTILITY/
    ├── GATEMONITOR/                 Qt4 GUI: job splitting, cluster launch, SPECT post-processing
    ├── CT_CONVERTER/                AnalyzeCT.cpp (stub)
    ├── CT_EXTRACTER/                toRaw.cpp (+ binary, object file)
    ├── root2text/                   root2ascii.cpp, AnalyzeCT.cpp (GATE benchmarkCT analyser)
    ├── digitizer/                   thresholder.cpp
    └── Voxelized_phantom_generator/ int8toASCII, int16toASCII_spleen, validate, countNonZero
```

The three `GateMaterials.db` files are byte-identical (14 400 B).

## 4. Entry points and macro execution order

Macros are run from inside `<modality>/mac/` (relative paths `../data`, `../mac`).

### 4.1 PET — `PET/mac/inveonPET.mac` (the only entry point)

1. `vis.mac` (**missing** from `PET/mac`), `Verbose.mac` (**missing** from `PET/mac`)
2. material DB → world → `cylindricalPET` → `carter`, `carter2` → `head` → `block` →
   `lightguide1..4` → `crystal` → `LSO`, `BACK` → repeaters → system attach → crystal SD
3. phantom: `voxelized_eppen_phantom.mac` (alternative, commented: `NEMA_NU_4_MOUSE.mac`)
4. `BED`
5. `physics.mac`
6. `/gate/run/initialize`
7. digitizer: `inveonDigitizer250750_simple.mac`
8. source: `voxelized_eppen_200micro_F18.mac` (alternative, commented: `NEMA_NU_4_RAT_F18_500m.mac`)
9. ROOT output, random engine, time slices 0–10 s step 1 s, `startDAQ`

Not referenced by the entry point but shipped: `NEMA_NU_4_MOUSE_F18_250m.mac`,
`NEMA_NU_4_RAT.mac`, `NEMAIQ_part1.mac` + `NEMAIQ_part2.mac`,
`voxelized_NEMA_emission.mac`.

### 4.2 SPECT — five entry points

| Entry point | Collimator | Head translation x | Heads | Motion | Source | Notes |
|---|---|---|---|---|---|---|
| `template_1MGP10.mac` | 1MGP10 | 127.5 mm | 2 | orbit inserted, speed unset (=0) | NEMA mouse 99mTc line **and** 57Co point | one 60 s run; comment says ROR 25 but 127.5 (ROR 30) is active |
| `template_5MWB10.mac` | 5MWB10 | 127.5 mm | 2 | same | same | identical to the above except housing/collimator include |
| `inveonSPECT.mac` | 5MWB10 | 457.5 mm (flood) | 1 | orbit inserted, speed unset | `T99M_sphere.mac` (**missing**) | also needs `MoveVisu.mac`, `T99M_digitizer.mac` (**missing**) — not runnable as shipped |
| `run_calibration_1MGP10_ROR30_CO57.mac` | 1MGP10 | 127.5 mm | 2 | phantom box orbits 0.266667 deg/s, 30 × 45 s | `voxelized_calibration.mac` (**missing**) | not runnable as shipped |
| `run_calibration_5MWB10_ROR30_CO57.mac` | 5MWB10 | 127.5 mm | 2 | same | `voxelized_calibration_5MWB10.mac` (**missing**) | not runnable as shipped |
| `gatelab_run_COBALT57_1MGP10_25.mac` | 1MGP10 | 123.5 mm | 2 | heads orbit 0.133333333 deg/s, 60 × 45 s | 57Co point | paths rewritten for GateLab; needs `MoveVisu.mac` (**missing**) |

Template order: alias → vis → material DB → world → `SPECThead` (+ ring repeater,
orbiting move) → housing macro → collimator macro (which executes the matching
`*_pixelatedcrystal.mac`) → phantom macro → system attach → SDs → physics →
`initialize` → source → digitizer → ROOT/projection output → RNG → timing →
`Verbose.mac` → `startDAQ`.

Collimator macros: `1MGP10.mac`, `1MHR05.mac`, `1MHR05_30.mac`, `1MME30.mac`,
`5MWB10.mac`. Housing macros: one per collimator (only the 5MWB10 one differs).
Crystal macros: `1MGP10_`, `1MHR05_` (FL 95 mm) and `1MME30_`, `5MWB10_`
(FL 90 mm) `pixelatedcrystal.mac`; `pixelatedcrystal.mac` is the debugging/flood copy.

Digitizers: `COBALT57_digitizer{,15,16}.mac`, `T99M_digitizersp20.mac`,
`I123_digitizer_{LO,HI}.mac`, `I125_digitizer.mac`.
Sources/phantoms: `COBALT57_point.mac`, `COBALT57_WATER_PHANTOM.mac`,
`I123_hist.mac`, `I123_hist_2.mac`, `I123_sphere.mac`, `I125_hist.mac`,
`I125_sphere.mac`, `NEMA_NU_4_MOUSE.mac`, `NEMA_NU_4_MOUSE_2mCi.mac`,
`NEMA_NU_4_RAT.mac`, `NEMA-NU4.mac`, `NEMA_NU_4_IQ.mac`,
`NEMA_NU_4_IQ_SOURCE_part{1,2}.mac`, `SPECTIQ_part{1,2}.mac`.

### 4.3 CT — `CT/mac/inveonCT.mac`

1. material DB → world (Air) → `125MMCTScanner.mac` (alternative: `165MMCTScanner.mac`)
2. `Phantom_rotate` box → `Phantom` box → `voxelized_NEMA.mac`
3. `DoseActor` block (malformed, see spec CT-7)
4. `physics.mac` → `digitizer.mac` → `source_80v.mac` → `output.mac` →
   `verbose.mac` (**missing**; note lower-case name) → `initialize` → `acquisition.mac`

Not referenced: `NEMA_NU_4_MOUSE.mac` (a reduced cylinder plus a marker sphere).
References to `SPECTIQ_part1.mac`, `NEMAIQ_part1.mac`, `NEMA_NU_4_IQ.mac` are commented out.

## 5. Missing files referenced by shipped macros

| Referenced from | Missing file | Consequence |
|---|---|---|
| `PET/mac/inveonPET.mac:13,17` | `vis.mac`, `Verbose.mac` | Not scientific; copies exist in `SPECT/mac` |
| `CT/mac/inveonCT.mac:111` | `../mac/verbose.mac` | Not scientific |
| `SPECT/mac/inveonSPECT.mac:216,222,227` | `MoveVisu.mac`, `T99M_sphere.mac`, `T99M_digitizer.mac` | 99mTc sphere source and its digitizer are **lost**; `T99M_digitizersp20.mac` survives |
| `SPECT/mac/gatelab_run_*.mac:176` | `mac/MoveVisu.mac` | Not scientific |
| `SPECT/mac/run_calibration_*.mac:114` | `voxelized_calibration.mac`, `voxelized_calibration_5MWB10.mac` | Calibration phantom/source definition is **lost** (blocking for those two protocols) |
| README file table | `run_COBALT57_1MGP10_25.mac`, `NEMA-NU-4-8BIT_330_330_768_gate.map` | Named in README, not in archive under those names |
| `SPECT/data/*.map~` | materials `Body`, `SpineBone` | A mouse voxel phantom existed; image not shipped |

## 6. Utilities

| Utility | Language | Function | Port status |
|---|---|---|---|
| GateMonitor `gateutility.cpp` | C++/Qt4 | Split a macro into one macro per time slice, generate shell scripts, launch over ssh on the `hydra`/`arc` clusters | Site-specific; replaced by native multithreading and per-run jobs. Not ported. |
| GateMonitor `mainwindow.cpp::convert` | C++/Qt4 | ASCII singles → 2 × 72 × 72 uint16 LE projection, binned by `headID`/`crystalID`/`pixelID` | **Ported** (defines the SPECT projection semantics) |
| GateMonitor `mergeProjectionToInveon` | C++/Qt4 | Crop 72→68 pixels, uint32 LE, all views of head 1 then all views of head 2 | **Ported** |
| GateMonitor `generateEnergySpectrum` | C++/Qt4 | 1 keV histogram 0–1024 keV with ceil/floor/"round" binning, optional detector-scatter rejection | **Ported** |
| GateMonitor `processScatterFraction` | C++/Qt4 | Counts singles with phantom/detector Compton flags | **Ported** |
| `root2text/root2ascii.cpp` | C++/ROOT | Singles tree → text (`energy keV, headID, crystalID, pixelID`) | Ported as a Python adapter |
| `digitizer/thresholder.cpp` | C++ | Offline integer-keV energy window on the text file | Ported |
| `CT_CONVERTER/AnalyzeCT.cpp` | C++/ROOT | **Stub**: opens the file and writes nothing | Nothing to port; documented |
| `root2text/AnalyzeCT.cpp` | C++/ROOT | GATE `benchmarkCT` analysis example, unmodified | Out of scope (third-party example) |
| `CT_EXTRACTER/toRaw.cpp` | C++/Qt | `x y` text → 2-D count histogram (int32, big-endian Qt default) | Ported; **counts photons, not energy** |
| `Voxelized_phantom_generator/*` | C++ | Raw 8/16-bit → GATE ASCII image; validation; non-zero count | Replaced by a Python ASCII↔ITK converter |

## 7. Legacy reference results available for validation

**No usable quantitative reference.** `PET/output`, `SPECT/output`, `CT/output`
are empty; `test_5MWB10.root` is an empty 278-byte file; `YourProjection.sin`
is 0 bytes.

One stray legacy output exists: `UTILITY/GATEMONITOR/%1.projection`
(41 472 B, dated 30 July 2012). It decodes as 2 heads × 72 × 72 **big-endian**
uint32 with 9 019 counts (head 0, centroid row 41.9 / col 44.6, max 103) and
9 858 counts (head 1, centroid row 39.2 / col 27.5, max 143). The generating
macro, collimator, source, activity and duration are unknown, and it predates
the shipped little-endian uint16 writer. It is usable only as a qualitative
check of image format and head mirroring, not as a quantitative reference.

Legacy-to-OpenGATE numerical equivalence (validation level 2) therefore cannot
be established from the archive alone. See `VALIDATION_PLAN.md` section 2.

## 8. Shared items across modalities

| Item | PET | SPECT | CT |
|---|---|---|---|
| Material database | identical file | identical file | identical file |
| World | 50 cm cube, material unset | 150 / 70 / 50 cm cube, material unset | 150 cm cube, `Air` |
| Axial direction | Z (ring axis) | Z (orbit axis) | **beam along Z**, phantom rotated to lie along X |
| Bed | `BED` polyethylene slab | none | none |
| NEMA NU-4 mouse line phantom | yes | yes (different source) | reduced variant, unused |
| Voxel grid 0.105771 mm | eppen 412×412×468, NEMA 307×307×768 (declared 0.211542 mm) | — | NEMA 330×330×768 |
| Common coordinate registration | **No inter-modality transform is defined anywhere in the archive.** Each modality is an independent simulation with its own world. |

## 9. Hard-coded machine-specific content

`/home/slee91/...`, `/local_scratch/slee91/...`, `/research/jgregor/...`,
cluster host lists (`network.txt`), `OUTPUT_DIRECTORY` in `Configuration.h`.
None of it is carried into the port.
