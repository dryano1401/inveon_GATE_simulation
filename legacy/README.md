# Original legacy model archive (do not modify)

`siemens_inveon_gate_model_v1.1.zip` is the original Siemens Inveon
PET/SPECT/CT GATE v6 macro model, committed **unchanged, byte-identical** to
the archive the port was made from.

| Item | Value |
|---|---|
| File | `siemens_inveon_gate_model_v1.1.zip` (4 330 078 bytes) |
| SHA-256 | `51ccae9970eb59257cb6afe6f6b28a1edb91c5ab3b8a48777358fa707f685dfa` |
| Contents | `gate.zip` (the model, SHA-256 `43c7bc57a65f30d76bd2760a8fd6c955455093df34811b1240380150b2cd38c0`), `README.docx`, a macOS resource fork (`__MACOSX/`) |
| Authors | Sanghyeb Lee, Jens Gregor, Dustin Osborne |
| Reference | Lee S, Gregor J, Osborne D. *Mol Imaging* 2013;12(7):434–445, doi:10.2310/7290.2013.00058 |

## Licence and provenance

The model owner approved committing the original archive to this
repository (decision D-019, `project/DECISION_LOG.md`). Terms of use, as
stated by the owner: **free for use, but users must cite** the paper above
(see `CITATION.cff`). The archive is covered by the repository licence,
BSD 3-Clause (`LICENSE`), with that citation request.

## Rules

* Do **not** modify, re-compress or replace the zip: the extractor verifies
  its SHA-256 and the nested `gate.zip` checksum and refuses anything else.
* Do **not** commit extracted files. `python -I tools/fetch_legacy.py`
  extracts `gate.zip` to `legacy/inveon/` (about 600 MB, mostly voxel
  phantoms; git-ignored, files made read-only). The code, the CLI, the GUI
  and the tests find `legacy/inveon` automatically when `INVEON_LEGACY_DIR`
  is not set.
