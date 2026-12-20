"""Run manifest (specification OUT-2) and provenance helpers.

Every run writes ``run_manifest.json`` in its output directory with: package
version, git commit (if the package runs from a git checkout), opengate,
opengate-core and Geant4 versions (and whether this opengate release is one
of :data:`inveon.core.compat.TESTED_OPENGATE_VERSIONS`), the full resolved configuration, the seed
(requested and used), expected primaries, wall time, command line and the
SHA-256 of every input data file.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import logging
import platform
import subprocess
import sys
from collections.abc import Iterable, Mapping
from importlib import metadata
from pathlib import Path
from typing import Any

from .compat import TESTED_OPENGATE_VERSIONS

__all__ = [
    "MANIFEST_FILENAME",
    "MANIFEST_SCHEMA_VERSION",
    "environment_info",
    "file_sha256",
    "geant4_version",
    "git_info",
    "input_file_records",
    "utc_now_iso",
    "write_manifest",
]

log = logging.getLogger(__name__)

MANIFEST_FILENAME = "run_manifest.json"
MANIFEST_SCHEMA_VERSION = 1


def file_sha256(path: str | Path) -> str:
    """SHA-256 hex digest of a file (streamed, suitable for large images)."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def input_file_records(paths: Iterable[str | Path]) -> list[dict[str, Any]]:
    """``[{"path", "sha256", "size_bytes"}]`` for each existing input file.

    Missing files are recorded with ``sha256: null`` and ``exists: false`` so
    that the manifest never silently drops an input.
    """
    seen: set[Path] = set()
    out: list[dict[str, Any]] = []
    for p in paths:
        path = Path(p).resolve()
        if path in seen:
            continue
        seen.add(path)
        if path.is_file():
            out.append(
                {
                    "path": str(path),
                    "exists": True,
                    "sha256": file_sha256(path),
                    "size_bytes": path.stat().st_size,
                }
            )
        else:
            out.append({"path": str(path), "exists": False, "sha256": None})
    return out


def git_info(start: str | Path | None = None) -> dict[str, Any]:
    """Commit and dirty flag of the git checkout containing ``start``.

    ``start`` defaults to this package's source directory. Returns
    ``{"commit": None}`` if git or a repository is unavailable (e.g. when the
    package is installed from a wheel).
    """
    where = Path(start) if start is not None else Path(__file__).resolve().parent
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=where,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=where,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "dirty": None}
    return {"commit": commit or None, "dirty": bool(status.strip())}


def _dist_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def geant4_version() -> str | None:
    """Geant4 version string reported by opengate-core, e.g. ``geant4-11-04-patch-03 [MT]``."""
    try:
        import opengate_core

        v = str(opengate_core.GateInfo.get_G4Version())
    except Exception:  # pragma: no cover - opengate-core is a hard dependency
        return None
    return v.replace("$Name:", "").replace("$", "").strip()


def environment_info() -> dict[str, Any]:
    """Package, dependency, Python and platform versions."""
    return {
        "package": {
            "name": "inveon-opengate",
            "version": _dist_version("inveon-opengate"),
        },
        "git": git_info(),
        "opengate": _dist_version("opengate"),
        "opengate_core": _dist_version("opengate-core"),
        "opengate_tested_versions": list(TESTED_OPENGATE_VERSIONS),
        "opengate_is_tested_version": _dist_version("opengate")
        in TESTED_OPENGATE_VERSIONS,
        "geant4": geant4_version(),
        "numpy": _dist_version("numpy"),
        "itk": _dist_version("itk"),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
    }


def utc_now_iso() -> str:
    """Current UTC time, ISO 8601 with seconds."""
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, Path):
        return str(obj)
    if hasattr(obj, "tolist"):  # numpy scalars/arrays
        return obj.tolist()
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return repr(obj)


def write_manifest(path: str | Path, content: Mapping[str, Any]) -> Path:
    """Write ``content`` (plus schema version) as indented, sorted JSON."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {"manifest_schema_version": MANIFEST_SCHEMA_VERSION, **_jsonable(content)}
    p.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    log.info("wrote run manifest %s", p)
    return p
