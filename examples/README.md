# examples

Small end-to-end scripts; each runs one small configuration through the
Python API (equivalent to `inveon simulate <modality> --config ...`) and
prints what it produced. The configurations are located relative to the
repository (`configs/`), so run them from a checkout or an unpacked sdist:

| Script | Configuration | Legacy archive needed | Typical time (1 thread) |
|---|---|---|---|
| [`pet/run_smoke.py`](pet/run_smoke.py) | `configs/pet/smoke.yaml` (back-to-back point source, 2 runs) | no | seconds |
| [`spect/run_smoke.py`](spect/run_smoke.py) | `configs/spect/smoke.yaml` (1MGP10, ROR 30, 57Co point, 0.2 s) | no | seconds |
| [`ct/run_smoke.py`](ct/run_smoke.py) | `configs/ct/air_scan.yaml` by default; `--config configs/ct/smoke.yaml` for the voxel phantom | air scan: no; voxel phantom: `INVEON_LEGACY_DIR` | ≈ 5 s air scan, ≈ 30 s voxel smoke (script docstring) |

```bash
python examples/pet/run_smoke.py output/pet_smoke
python examples/spect/run_smoke.py output/spect_smoke
python examples/ct/run_smoke.py --output-dir output/ct_example
```

Outputs go to the directory given on the command line (default under
`output/`, git-ignored). These are smoke examples, not validated
protocols; see `docs/user_guide.md` for the full protocol configurations
and `validation/` for the comparison scripts.
