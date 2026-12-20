"""T-CFG (constants): every legacy-cited PET constant matches its macro line."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import inveon.phantoms.pet_phantoms  # noqa: F401  (registers phantom citations)
from inveon.pet.constants import CITATIONS

pytestmark = pytest.mark.legacy

_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_UNITS = {
    "MM": {"mm": 1.0, "cm": 10.0},
    "KEV": {"keV": 1.0, "MeV": 1000.0},
    "NS": {"ns": 1.0},
    "PS": {"ps": 1.0},
    "S": {"s": 1.0},
}
LEGACY = sorted(k for k, c in CITATIONS.items() if c.kind == "legacy")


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


def test_there_are_legacy_citations() -> None:
    assert len(LEGACY) > 150


@pytest.mark.parametrize("name", LEGACY)
def test_cited_constant_matches_legacy(name: str, legacy_dir: Path) -> None:
    c = CITATIONS[name]
    cited = _lines(legacy_dir, c.source)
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
