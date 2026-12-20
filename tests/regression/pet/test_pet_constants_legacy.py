"""T-CFG (constants): every legacy-cited PET constant matches its macro line.

Also checks the ``kind="archive"`` citations (opt-in geometry variant
``archive_2012_07``) against the older model package when
``INVEON_ARCHIVE_2012_DIR`` points to its extracted ``inveon/`` directory
(read only; the package is not part of the repository). The cited macro is
pinned by its SHA-256.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

import pytest

import inveon.phantoms.pet_phantoms  # noqa: F401  (registers phantom citations)
from inveon.pet import constants as pc
from inveon.pet.constants import CITATIONS

_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_UNITS = {
    "MM": {"mm": 1.0, "cm": 10.0},
    "KEV": {"keV": 1.0, "MeV": 1000.0},
    "NS": {"ns": 1.0},
    "PS": {"ps": 1.0},
    "S": {"s": 1.0},
}
LEGACY = sorted(k for k, c in CITATIONS.items() if c.kind == "legacy")
ARCHIVE = sorted(k for k, c in CITATIONS.items() if c.kind == "archive")
#: SHA-256 of PET/mac/.Gate/run_NA22_sensitivity/run_NA22_sensitivity1.mac of
#: the older package (project/DEVELOPMENT_ARCHIVE_CROSSCHECK.md section 10).
ARCHIVE_NA22_MAC_SHA256 = (
    "2594ff28f72bef42ef7ac4dedf56fac986006d2cc7f6544c41312e4427be9b6f"
)


def _lines(root: Path, source: str) -> str:
    file, _, rng = source.rpartition(":")
    a, _, b = rng.partition("-")
    lines = (root / file).read_text(encoding="latin-1").splitlines()
    assert 1 <= int(a) <= int(b or a) <= len(lines), source
    return " ".join(line.split("#", 1)[0] for line in lines[int(a) - 1 : int(b or a)])


def _numbers(text: str, unit: str | None) -> list[float]:
    toks = text.split()
    out: list[float] = []
    pending: list[float] = []
    for tok in toks:
        if re.fullmatch(_NUM, tok):
            pending.append(float(tok))
            if unit is None:
                out.append(float(tok))
        elif unit is not None and tok in _UNITS[unit]:
            out += [v * _UNITS[unit][tok] for v in pending]
            pending = []
        else:
            pending = []
    if unit is not None and not out:  # no unit word: bare numbers (e.g. "setHeight 5")
        out = [float(t) for t in toks if re.fullmatch(_NUM, t)]
    return out


@pytest.mark.legacy
def test_there_are_legacy_citations() -> None:
    assert len(LEGACY) > 150


def test_there_are_archive_citations() -> None:
    assert len(ARCHIVE) == 24
    assert all(CITATIONS[k].source.startswith(pc.ARCHIVE_NA22_MAC) for k in ARCHIVE)


@pytest.fixture(scope="module")
def archive_2012_dir() -> Path:
    value = os.environ.get("INVEON_ARCHIVE_2012_DIR")
    if not value:
        pytest.skip("INVEON_ARCHIVE_2012_DIR is not set (older model package)")
    root = Path(value)
    mac = root / pc.ARCHIVE_NA22_MAC
    if not mac.is_file():
        pytest.skip(f"{mac} not found")
    assert hashlib.sha256(mac.read_bytes()).hexdigest() == ARCHIVE_NA22_MAC_SHA256
    return root


@pytest.mark.legacy
@pytest.mark.parametrize("name", LEGACY)
def test_cited_constant_matches_legacy(name: str, legacy_dir: Path) -> None:
    _check(name, legacy_dir)


@pytest.mark.parametrize("name", ARCHIVE)
def test_cited_constant_matches_archive(name: str, archive_2012_dir: Path) -> None:
    _check(name, archive_2012_dir)


def _check(name: str, root: Path) -> None:
    c = CITATIONS[name]
    cited = _lines(root, c.source)
    if c.text is not None:
        assert " ".join(c.text.split()) in " ".join(cited.split()), (
            name,
            c.source,
            cited,
        )
    v = c.value
    if isinstance(v, str):
        assert v in cited, (name, cited)
        return
    if isinstance(v, bool):
        assert str(v).lower() in cited.lower()
        return
    suffix = name.rsplit("_", 1)[-1].upper()
    unit = suffix if suffix in _UNITS else None
    nums = _numbers(cited, unit)
    vals = [float(x) for x in (v if isinstance(v, (tuple, list)) else [v])]
    if isinstance(v, (tuple, list)):
        assert nums == pytest.approx(vals, rel=1e-12, abs=1e-12), (name, cited)
    else:
        assert any(n == pytest.approx(vals[0], rel=1e-12, abs=1e-12) for n in nums), (
            name,
            cited,
        )
