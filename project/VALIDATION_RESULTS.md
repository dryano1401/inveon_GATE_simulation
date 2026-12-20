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

## M0/M1 shared core (2026-12-20)

Environment: Linux x86-64, Python 3.13.18, opengate 10.1.2 / opengate-core
10.1.2, Geant4 `geant4-11-04-patch-03 [MT]`, ITK 5.4.8, numpy 2.5.5,
pytest 9.2.0, ruff 0.17.8. Commit `0bb2f66` (clean tree), package installed
with `pip install -e ".[dev]"`. Legacy directory: extracted archive
(`GateMaterials.db` SHA-256 `a9f2e0e0…6cda89`), used read-only.
Seeds: Geant4 smoke runs use seed 987654 (1 run, 100 primaries each).

| Command | Result |
|---|---|
| `ruff check .` | All checks passed |
| `ruff format --check .` | 64 files already formatted |
| `pytest -m "not geant4 and not legacy and not slow"` | 146 passed, 7 deselected |
| `pytest -m "geant4 and not slow"` | 3 passed, 150 deselected |
| `INVEON_LEGACY_DIR=… pytest -m legacy` | 4 passed, 149 deselected |
| `INVEON_LEGACY_DIR=… pytest` | 153 passed |
| `pytest` (no legacy dir) | 149 passed, 4 skipped |
| `python -m build` + `twine check dist/*` | sdist and wheel built, both PASSED; wheel contains `inveon/data/materials/InveonMaterials.db` |
| `inveon --help`, `inveon info` | OK |

Covered: T-GEO-ROT, T-GEO-REP (L1, 1e-9 mm), T-MAT (L0, exact equality with
the legacy DB for all 12 legacy materials and their elements, in all three
copies), T-VOX (L1, synthetic + real 412×412×468 eppen phantom), T-PHY-CUT,
T-RNG, configuration/manifest/CLI. L2 smoke (core only): a 100-primary
gamma run through `BaseSimulation` writes a complete manifest; Geant4
read-back confirms material densities, active +90° rotation (SH-2),
cubicArray copy numbers/positions, `G4EmParameters` fluo/Auger/PIXE off
(`legacy_off`) or on (`on`, Penelope) after construction, 1 mm world cuts and
a 1/10 mm region cut; the overlap check reports mother protrusion and
sibling overlaps with correct depths.

Not covered: anything modality-specific. Legacy equivalence: **not
assessed**. Experimental equivalence: **not assessed**. CI: **not run**.
