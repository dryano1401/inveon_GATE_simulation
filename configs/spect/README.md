# configs/spect

Configurations of the Inveon SPECT port (`inveon simulate spect --config <file>`).
Every `spect.macros` entry names a legacy macro (`SPECT/mac/<file>.mac`, optionally
`:a-b` for a line range); the commands come from the transcription in
`src/inveon/spect/constants.py`, so no legacy file is needed at run time.
See `docs/spect.md` for the details.

| File | What it is |
|------|------------|
| `smoke.yaml` | V-SMOKE-SPECT: 1MGP10 pair, ROR 30, 57Co point, 0.2 s |
| `template_1MGP10.yaml`, `template_5MWB10.yaml` | legacy templates as written (ROR 30, F-SP4 translation, both sources F-SP8, 60 s) |
| `gatelab_cobalt57_1MGP10_ror25.yaml` | legacy GateLab 60-view orbit (45 s/view, 2700 s) |
| `inveonSPECT_ror360.yaml` | legacy `inveonSPECT.mac`; **fails at run**: `T99M_sphere.mac`, `T99M_digitizer.mac` missing (Q-FILES) |
| `calibration_{1MGP10,5MWB10}_ror30_co57.yaml` | legacy calibration (phantom orbits); **fails at run**: voxelised source macro missing (Q-FILES) |
| `combos/<collimator>_<source>_<digitizer>.yaml` | every collimator x shipped source/phantom + digitizer, ROR 30, static, 1 s |
| `paper/paper_*.yaml` | **reconstructed from Lee et al., Mol Imaging 2013;12(7):434-445, not legacy macros** |
| `paper/uniform_cylinder_{1MGP10,5MWB10}_ror30.yaml` | **reconstructed from the development archive** (`T99M_UNIFORM_CYLINDER_SPECIFICATION.DOC` source block), not a shipped legacy macro: 99mTc 7.4 MBq cylinder r 12.8 mm, half-z 25.4 mm, in air (assumption), 60 views x 45 s, ROR 30, 126-154 keV |

Missing inputs can be supplied with `spect.user_files: {"SPECT/mac/<name>.mac": <path>}`.
`spect.ror_mm` sets the head translation T = ROR - 2.5 + 100 mm
(`template_1MGP10.mac:49-57`); set it to `null` to keep the translation as written.

Atomic de-excitation: `legacy_off` everywhere except the 15 low-energy combos
(`*_i125*_i125dig.yaml`, `*_i123hist_i123lo.yaml`), which use `"on"` (decision D-020).
