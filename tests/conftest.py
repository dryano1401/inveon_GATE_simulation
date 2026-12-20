"""Shared pytest configuration.

* ``legacy`` tests are skipped unless an extracted legacy ``inveon/``
  directory is found (``INVEON_LEGACY_DIR``, else ``<repo>/legacy/inveon``
  after ``python -I tools/fetch_legacy.py``; see
  :func:`inveon.core.legacy.find_legacy_dir`) whose ``GateMaterials.db`` has
  the expected SHA-256 (all three copies are byte-identical, INVENTORY.md §3).
* ``geant4`` tests run opengate/Geant4 (always in a subprocess, because
  Geant4 can be initialised only once per process).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

#: SHA-256 of the legacy GateMaterials.db (PET, SPECT and CT copies).
LEGACY_MATERIALS_DB_SHA256 = (
    "a9f2e0e00fa56a684ec751c5503031f16acb54b550c148eb455bf9f9336cda89"
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _legacy_dir_or_reason() -> tuple[Path | None, str]:
    from inveon.core.legacy import find_legacy_dir

    root, _source = find_legacy_dir()
    if root is None:
        return None, (
            "INVEON_LEGACY_DIR is not set and legacy/inveon is not extracted "
            "(python -I tools/fetch_legacy.py)"
        )
    value = str(root)
    db = root / "PET" / "data" / "GateMaterials.db"
    if not db.is_file():
        return None, f"INVEON_LEGACY_DIR={value} has no PET/data/GateMaterials.db"
    digest = hashlib.sha256(db.read_bytes()).hexdigest()
    if digest != LEGACY_MATERIALS_DB_SHA256:
        return None, f"GateMaterials.db checksum mismatch under {value}"
    return root, ""


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    root, reason = _legacy_dir_or_reason()
    if root is not None:
        return
    skip = pytest.mark.skip(reason=f"legacy test: {reason}")
    for item in items:
        if "legacy" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def legacy_dir() -> Path:
    """The extracted legacy ``inveon/`` directory (read-only)."""
    root, reason = _legacy_dir_or_reason()
    if root is None:
        pytest.skip(reason)
    return root


@pytest.fixture
def minimal_config_dict() -> dict:
    """A valid configuration mapping (PET modality, no modality section)."""
    return {
        "name": "unit_test",
        "modality": "pet",
        "description": "unit-test configuration",
        "seed": 1234,
        "number_of_threads": 1,
        "output_dir": "output/unit_test",
        "world": {"size_mm": [500, 500, 500], "material": "worldDefaultAir"},
        "physics": {"atomic_deexcitation": "legacy_off", "production_cut_mm": 1.0},
        "timing": {"start_s": 0, "stop_s": 10, "slice_s": 1},
        "geometry": {"mode": "as_written"},
        "provenance": [
            {
                "key": "world.size_mm",
                "source": "PET/mac/inveonPET.mac:29-31",
                "text": "/gate/world/geometry/setXLength 50. cm",
            },
            {"key": "timing.slice_s", "source": "PET/mac/inveonPET.mac:269"},
        ],
    }
