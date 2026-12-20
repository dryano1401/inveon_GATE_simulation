# Validation results

Only executed tests are recorded here. Each entry: date, commit, command,
environment, seed(s), result, verdict.

Legacy equivalence: **not assessed**. Experimental equivalence: **not assessed**.

## Phase 1 checks (analysis)

| Date | Check | Result |
|---|---|---|
| 2026-12-20 | SHA-256 of the three uploaded archives | identical (`51ccae99…685dfa`) |
| 2026-12-20 | `cmp` of the three `GateMaterials.db` copies | identical |
| 2026-12-20 | `pip install opengate==10.1.2`, import, Geant4 data download | OK; reports `geant4-11-04-patch-03 [MT]` |
| 2026-12-20 | Voxel source corner = −½ extent (eppen, NEMA emission) | arithmetic confirmed |
| 2026-12-20 | `tools/build_migration_matrix.py` | 3398 rows, 0 unclassified |

No project code has been tested yet.
