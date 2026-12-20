#!/usr/bin/env python3
"""Extract the original legacy Inveon GATE archive into ``legacy/inveon/``.

The original archive ``siemens_inveon_gate_model_v1.1.zip`` is committed
unchanged in ``legacy/`` (owner approval, decision D-019; see
``legacy/README.md``). Nothing is downloaded. Run, from any directory::

    python -I tools/fetch_legacy.py            # the in-repository zip
    python -I tools/fetch_legacy.py OTHER.zip  # an explicit copy

The script

1. verifies the SHA-256 of the outer zip
   (``51ccae99...685dfa``, see ``project/INVENTORY.md``),
2. reads the nested ``gate.zip`` from it (ignoring ``__MACOSX`` resource
   forks and other members) and verifies its SHA-256 (``43c7bc57...cd38c0``),
3. extracts ``gate.zip`` into ``<repo>/legacy/`` (extracted files are
   git-ignored), rejecting absolute paths, drive letters, backslashes,
   ``..`` components, symbolic links, ``__MACOSX`` entries and archives
   larger than a size limit; member names (always ``/``-separated in a zip)
   are mapped to native paths, so the same code runs on Windows,
4. prints the resulting directory, ``<repo>/legacy/inveon``. The package
   finds it automatically when ``INVEON_LEGACY_DIR`` is not set
   (:func:`inveon.core.legacy.find_legacy_dir`).

Extracted files are made read-only (re-running the script replaces them).
Run with ``python -I`` (isolated mode) as for any tool handling archives.
Nothing from the archive is executed.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import stat
import sys
import zipfile
from pathlib import Path, PurePosixPath

OUTER_SHA256 = "51ccae9970eb59257cb6afe6f6b28a1edb91c5ab3b8a48777358fa707f685dfa"
INNER_SHA256 = "43c7bc57a65f30d76bd2760a8fd6c955455093df34811b1240380150b2cd38c0"
INNER_NAME = "gate.zip"
TOP_DIR = "inveon"
#: gate.zip is 633 MB uncompressed (INVENTORY.md section 1); allow some margin.
MAX_UNCOMPRESSED_BYTES = 1 << 30
MAX_ENTRIES = 10_000

REPO_ROOT = Path(__file__).resolve().parent.parent
#: The original archive committed in the repository.
DEFAULT_ARCHIVE = REPO_ROOT / "legacy" / "siemens_inveon_gate_model_v1.1.zip"


class ArchiveError(RuntimeError):
    """The archive is not the expected one or is unsafe to extract."""


def sha256_of_file(path: Path) -> str:
    """Streamed SHA-256 of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_member_path(name: str) -> PurePosixPath:
    """Validate a zip member name and return it as a relative POSIX path.

    Rejects absolute paths, Windows drive letters, backslashes and ``..``.
    """
    if not name or "\x00" in name:
        raise ArchiveError(f"invalid member name {name!r}")
    if "\\" in name:
        raise ArchiveError(f"backslash in member name {name!r}")
    p = PurePosixPath(name)
    if p.is_absolute() or (p.parts and ":" in p.parts[0]):
        raise ArchiveError(f"absolute member path {name!r}")
    if any(part == ".." for part in p.parts):
        raise ArchiveError(f"path traversal in member {name!r}")
    return p


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0xFFFF
    return stat.S_ISLNK(mode)


def read_inner_zip(outer: Path) -> bytes:
    """Return the bytes of the nested ``gate.zip`` from the outer archive."""
    with zipfile.ZipFile(outer) as zf:
        candidates = [
            i
            for i in zf.infolist()
            if PurePosixPath(i.filename).name == INNER_NAME
            and "__MACOSX" not in PurePosixPath(i.filename).parts
        ]
        if len(candidates) != 1:
            raise ArchiveError(
                f"expected exactly one {INNER_NAME} in {outer}, found {len(candidates)}"
            )
        info = candidates[0]
        safe_member_path(info.filename)
        if info.file_size > MAX_UNCOMPRESSED_BYTES:
            raise ArchiveError(f"{INNER_NAME} is too large ({info.file_size} B)")
        return zf.read(info)


def extract_safely(data: bytes, dest: Path) -> list[Path]:
    """Extract a zip (given as bytes) into ``dest`` with traversal checks."""
    dest = dest.resolve()
    written: list[Path] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ENTRIES:
            raise ArchiveError(f"too many entries ({len(infos)})")
        total = sum(i.file_size for i in infos)
        if total > MAX_UNCOMPRESSED_BYTES:
            raise ArchiveError(f"uncompressed size {total} B exceeds the limit")
        for info in infos:
            rel = safe_member_path(info.filename)
            if "__MACOSX" in rel.parts:  # macOS resource forks: not model files
                continue
            if _is_symlink(info):
                raise ArchiveError(f"symbolic link in archive: {info.filename!r}")
            if not rel.parts or rel.parts[0] != TOP_DIR:
                raise ArchiveError(f"unexpected top-level entry {info.filename!r}")
            target = (dest / Path(*rel.parts)).resolve()
            if dest not in target.parents and target != dest:
                raise ArchiveError(f"member escapes destination: {info.filename!r}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                target.chmod(0o644)
            with zf.open(info) as src, target.open("wb") as out:
                remaining = MAX_UNCOMPRESSED_BYTES
                for chunk in iter(lambda: src.read(1 << 20), b""):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ArchiveError("member larger than declared")
                    out.write(chunk)
            target.chmod(0o444)
            written.append(target)
    return written


def fetch_legacy(
    archive: Path,
    dest: Path,
    *,
    outer_sha256: str = OUTER_SHA256,
    inner_sha256: str = INNER_SHA256,
) -> Path:
    """Verify ``archive`` and extract it into ``dest``; return the legacy dir."""
    archive = Path(archive)
    if not archive.is_file():
        raise ArchiveError(f"archive not found: {archive}")
    digest = sha256_of_file(archive)
    if digest != outer_sha256:
        raise ArchiveError(
            f"SHA-256 mismatch for {archive}:\n  expected {outer_sha256}\n  found    {digest}"
        )
    inner = read_inner_zip(archive)
    inner_digest = hashlib.sha256(inner).hexdigest()
    if inner_digest != inner_sha256:
        raise ArchiveError(
            f"SHA-256 mismatch for nested {INNER_NAME}:\n"
            f"  expected {inner_sha256}\n  found    {inner_digest}"
        )
    dest.mkdir(parents=True, exist_ok=True)
    extract_safely(inner, dest)
    legacy_dir = (dest / TOP_DIR).resolve()
    if not legacy_dir.is_dir():
        raise ArchiveError(f"{TOP_DIR}/ not found after extraction")
    return legacy_dir


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "archive",
        type=Path,
        nargs="?",
        default=DEFAULT_ARCHIVE,
        help="siemens_inveon_gate_model_v1.1.zip (default: the copy committed in "
        "<repo>/legacy/)",
    )
    parser.add_argument(
        "--dest",
        type=Path,
        default=REPO_ROOT / "legacy",
        help="destination directory (default: <repo>/legacy; extracted files "
        "are git-ignored)",
    )
    args = parser.parse_args(argv)
    try:
        legacy_dir = fetch_legacy(args.archive, args.dest)
    except (ArchiveError, zipfile.BadZipFile, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Legacy archive extracted to {legacy_dir}")
    if legacy_dir == (REPO_ROOT / "legacy" / TOP_DIR).resolve():
        print("It is found automatically (INVEON_LEGACY_DIR not needed).")
    else:
        print("Point INVEON_LEGACY_DIR at it, e.g.")
        print(f"  POSIX shells:  export INVEON_LEGACY_DIR={legacy_dir}")
        print(f'  Windows cmd:   set "INVEON_LEGACY_DIR={legacy_dir}"')
        print(f'  PowerShell:    $env:INVEON_LEGACY_DIR = "{legacy_dir}"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
