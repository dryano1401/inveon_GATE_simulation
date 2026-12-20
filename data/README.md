# data/

Small, legacy-derived tables only (specification §7, decision D-010).

Files that the installed package needs at run time live under
`src/inveon/data/` so that `pip install` ships them:

* `src/inveon/data/materials/InveonMaterials.db` — materials of SH-4,
  transcribed from the legacy `GateMaterials.db` with `file:line` citations.

`data/materials/` and `data/spectra/` are kept for source-only tables (e.g. the
CT spectrum, milestone M6) and documentation; anything used at run time must
be placed under `src/inveon/data/` and listed in `[tool.setuptools.package-data]`.
