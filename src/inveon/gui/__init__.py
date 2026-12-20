"""Local web GUI for starting PET, SPECT and CT simulations.

``inveon gui`` (or ``python run_gui.py`` from a source checkout, without
installing the package) starts a small HTTP server on ``127.0.0.1`` and
opens the browser. The server is built on the standard library only
(:mod:`http.server`); the page is static HTML/CSS/JavaScript shipped in
``inveon/gui/static`` and makes no external network requests.

Modules
-------
security
    Session token, ``Host``/``Origin`` checks, path containment.
configs
    Protocol discovery, parameter forms, composition and validation.
jobs
    Subprocess job queue with cross-platform cancellation and history.
previews
    PNG/SVG result previews (numpy + zlib, uproot).
server
    HTTP routes and the ``inveon gui`` entry point.

This module itself imports only the standard library, so that
:func:`check_dependencies` can report missing packages before anything else
is imported.
"""

from __future__ import annotations

import argparse
import importlib.util
from importlib import metadata
from pathlib import Path
from typing import Any

# opengate versions this package has been run with (others: "untested"): the
# single shared constant (stdlib-only module, see inveon/_versions.py)
from .._versions import TESTED_OPENGATE_VERSIONS

__all__ = [
    "REQUIRED_PACKAGES",
    "TESTED_OPENGATE_VERSIONS",
    "add_arguments",
    "check_dependencies",
    "main",
]

#: Import name -> distribution name of the runtime dependencies.
REQUIRED_PACKAGES: dict[str, str] = {
    "opengate": "opengate",
    "numpy": "numpy",
    "scipy": "scipy",
    "yaml": "pyyaml",
    "itk": "itk",
    "uproot": "uproot",
}


def _dist_version(dist: str) -> str | None:
    try:
        return metadata.version(dist)
    except metadata.PackageNotFoundError:
        return None


def check_dependencies(
    find_spec: Any = importlib.util.find_spec, version_of: Any = _dist_version
) -> tuple[list[str], list[str]]:
    """Return ``(missing distributions, warnings)`` without importing them.

    A missing package is reported by its pip name. The opengate version is
    read with :mod:`importlib.metadata` (opengate has no ``__version__``);
    a version not in :data:`TESTED_OPENGATE_VERSIONS` gives a warning, not
    an error.
    """
    missing: list[str] = []
    warnings: list[str] = []
    for mod, dist in REQUIRED_PACKAGES.items():
        try:
            spec = find_spec(mod)
        except (ImportError, ValueError):
            spec = None
        if spec is None:
            missing.append(dist)
    if "opengate" not in missing:
        v = version_of("opengate")
        if v is None:
            warnings.append(
                "opengate is importable but its version is unknown (no package "
                "metadata); this package was tested with opengate "
                + ", ".join(TESTED_OPENGATE_VERSIONS)
            )
        elif v not in TESTED_OPENGATE_VERSIONS:
            warnings.append(
                f"opengate {v} is untested with this package (tested: "
                + ", ".join(TESTED_OPENGATE_VERSIONS)
                + "); simulations may fail or differ"
            )
    return missing, warnings


def add_arguments(p: argparse.ArgumentParser) -> None:
    """Options of ``inveon gui`` / ``run_gui.py``."""
    p.add_argument(
        "--host", default="127.0.0.1", help="bind address (default 127.0.0.1)"
    )
    p.add_argument(
        "--port", type=int, default=0, help="port (default 0 = any free port)"
    )
    p.add_argument("--no-browser", action="store_true", help="do not open a browser")
    p.add_argument(
        "--work-dir",
        type=Path,
        default=Path("inveon_runs"),
        help="run directories and history (default ./inveon_runs)",
    )
    p.add_argument(
        "--config-dir",
        type=Path,
        action="append",
        default=[],
        help="configuration root (repeatable; also $INVEON_CONFIG_DIR)",
    )
    p.add_argument(
        "--max-jobs",
        type=int,
        default=1,
        help="simulations running at once (default 1)",
    )


def main(argv: list[str] | None = None) -> int:
    """Entry point of ``python -m inveon.gui`` / ``run_gui.py``."""
    from .server import main as _main

    return _main(argv)
