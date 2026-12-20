# Known limitations

1. **No legacy-equivalence or experimental validation.** The archive contains no
   usable legacy outputs and no measured data; legacy GATE cannot be run here.
2. **Physics is not identical to legacy**: Geant4 11.4 reference EM lists replace
   the per-process Geant4 9.4 model selection (specification SH-5).
3. **Legacy geometry anomalies are reproduced, not fixed** (findings F-*): PET
   lead backing outside its mother, light-guide overlaps, SPECT 5MWB10 vacuum
   carriers, overlapping analytic IQ phantoms, CT detector cluster mm/cm
   mismatch, CT phantom vacuum boxes. Results in overlap regions are
   navigator-dependent and may differ between Geant4 versions.
4. **CT**: single static projection only; photon-counting silicon detector; no
   filtration, gantry rotation, reconstruction or dosimetry (none exists in the
   legacy model). Cone direction default deviates from the literal macro (D-008).
5. **SPECT**: protocols depending on files missing from the archive
   (`T99M_sphere`, `T99M_digitizer`, `voxelized_calibration*`) cannot run;
   `spblurring` follows GATE v7.0 semantics, not the buggy v6.1 behaviour.
6. **PET**: coincidence sorting is an offline re-implementation from GATE v7.0
   source; the default source has no positron range or acollinearity (as legacy).
7. **Multimodality**: no physical inter-modality registration exists in the
   legacy model; none is introduced.
8. Linux only; Windows/WSL2 untested. No LICENSE (redistribution rights of the
   original model unresolved).
