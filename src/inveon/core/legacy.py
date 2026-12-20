"""Locate the extracted legacy Inveon GATE archive (``inveon/`` directory).

The original archive ``siemens_inveon_gate_model_v1.1.zip`` is committed
unchanged under ``legacy/`` in the source repository; ``tools/fetch_legacy.py``
extracts it to ``legacy/inveon/`` (git-ignored). :func:`find_legacy_dir` is
the single place where the code, the CLI, the GUI and the tests decide which
directory to use, in this order:

1. an explicit path (configuration key, ``--legacy-dir`` option, GUI session),
2. the ``INVEON_LEGACY_DIR`` environment variable,
3. ``<repository>/legacy/inveon`` next to this source checkout, if it holds
   ``PET/data/GateMaterials.db`` (i.e. the extractor has been run).

Only the standard library is used.
"""

from __future__ import annotations

import os
from pathlib import Path

__all__ = [
    "ENV_VAR",
    "LEGACY_ZIP_NAME",
    "find_legacy_dir",
    "repository_legacy_dir",
]

ENV_VAR = "INVEON_LEGACY_DIR"
LEGACY_ZIP_NAME = "siemens_inveon_gate_model_v1.1.zip"
#: File whose presence marks a usable extracted archive.
_MARKER = Path("PET") / "data" / "GateMaterials.db"


def repository_legacy_dir() -> Path | None:
    """``<repo>/legacy/inveon`` of the source checkout containing this module,
    if extracted; ``None`` otherwise (e.g. installed from a wheel)."""
    here = Path(__file__).resolve()
    # src/inveon/core/legacy.py -> repository root is three levels above src/
    if len(here.parents) < 4:
        return None
    candidate = here.parents[3] / "legacy" / "inveon"
    return candidate if (candidate / _MARKER).is_file() else None


def find_legacy_dir(
    explicit: str | os.PathLike[str] | None = None,
) -> tuple[Path | None, str | None]:
    """``(directory, source)`` of the legacy archive to use.

    ``source`` is ``"explicit"``, ``"environment"``, ``"repository"`` or
    ``None`` (nothing found). An explicit path or the environment variable
    is returned as given (not checked), so that errors name the path the
    user chose.
    """
    if explicit:
        return Path(explicit), "explicit"
    env = os.environ.get(ENV_VAR)
    if env:
        return Path(env), "environment"
    repo = repository_legacy_dir()
    if repo is not None:
        return repo, "repository"
    return None, None
