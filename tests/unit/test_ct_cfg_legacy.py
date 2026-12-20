"""T-CFG (CT): every legacy-cited YAML value equals the cited macro line(s).

Needs ``INVEON_LEGACY_DIR``. The legacy files are only read.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from inveon.core.configuration import load_config, verify_provenance
from inveon.ct.spectrum import spectrum_path

pytestmark = pytest.mark.legacy

CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs" / "ct"
CONFIGS = ["default", "165mm", "air_scan", "smoke", "paper"]
SOURCE_RE = re.compile(r"^(?P<file>CT/[^:]+):(?P<a>\d+)(?:-(?P<b>\d+))?$")
UNITS = {
    "mm": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "um": 1e-3,
    "keV": 1.0,
    "MeV": 1000.0,
    "eV": 1e-3,
    "becquerel": 1.0,
    "Bq": 1.0,
    "kBq": 1e3,
    "MBq": 1e6,
    "deg": 1.0,
    "s": 1.0,
}
NUM = re.compile(r"(?<![\w.])[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?(?![\w.])")
#: provenance keys checked by other means (reason)
NOT_NUMERIC = {
    "physics": "process/model list mapped to a physics list (D-003); text check only",
    "ct.source.spectrum": "checked row by row in test_spectrum_csv_equals_macro",
}


def _cited_lines(legacy_dir: Path, source: str) -> list[str]:
    m = SOURCE_RE.match(source)
    assert m, source
    a, b = int(m["a"]), int(m["b"] or m["a"])
    lines = (legacy_dir / m["file"]).read_text(encoding="latin-1").splitlines()
    return lines[a - 1 : b]


def _numbers(lines: list[str]) -> list[float]:
    out = []
    for raw in lines:
        line = raw.strip()
        if line.startswith("#"):  # a cited commented-out command (paper.yaml)
            line = line.lstrip("#")
        line = line.split("#", 1)[0]  # drop trailing comments
        toks = line.split()
        if not toks or not toks[0].startswith("/"):
            continue
        unit = next((UNITS[t] for t in reversed(toks) if t in UNITS), 1.0)
        out += [float(t) * unit for t in NUM.findall(" ".join(toks[1:]))]
    return out


def _words(lines: list[str]) -> set[str]:
    return {
        w for line in lines for w in re.split(r"[\s/]+", line.split("#", 1)[0]) if w
    }


def _value(raw: dict, dotted: str) -> Any:
    node: Any = raw
    for k in dotted.split("."):
        node = node[int(k)] if isinstance(node, list) else node[k]
    return node


def _flatten(v: Any) -> list[Any]:
    if isinstance(v, dict):
        return [x for k in sorted(v) for x in _flatten(v[k])]
    if isinstance(v, (list, tuple)):
        return [x for y in v for x in _flatten(y)]
    return [v]


@pytest.mark.parametrize("name", CONFIGS)
def test_provenance_text_matches(legacy_dir: Path, name: str) -> None:
    cfg = load_config(CONFIG_DIR / f"{name}.yaml", strict_modality=True)
    assert verify_provenance(cfg, legacy_dir) == []
    assert any(p.kind == "legacy" for p in cfg.provenance)


@pytest.mark.parametrize("name", CONFIGS)
def test_values_equal_macro_lines(legacy_dir: Path, name: str) -> None:
    raw = yaml.safe_load((CONFIG_DIR / f"{name}.yaml").read_text())
    cfg = load_config(CONFIG_DIR / f"{name}.yaml", strict_modality=True)
    checked = 0
    for p in cfg.provenance:
        if p.kind != "legacy" or p.key in NOT_NUMERIC:
            continue
        lines = _cited_lines(legacy_dir, p.source)
        nums, words = _numbers(lines), _words(lines)
        for v in _flatten(_value(raw, p.key)):
            if isinstance(v, bool):
                assert str(v).lower() in words, (p.key, v, lines)
            elif isinstance(v, (int, float)):
                assert any(
                    abs(float(v) - n) <= 1e-9 * max(1.0, abs(n)) for n in nums
                ), (p.key, v, nums)
            else:
                assert (
                    Path(str(v)).name in words
                    or str(v) in words
                    or any(Path(w).name == Path(str(v)).name for w in words)
                ), (p.key, v, words)
            checked += 1
    assert checked >= (10 if name in ("air_scan", "smoke", "paper") else 30)


def test_theta_cites_commented_line_only_in_paper(legacy_dir: Path) -> None:
    lines = _cited_lines(legacy_dir, "CT/mac/source_80v.mac:110-112")
    assert lines[1].lstrip().startswith("#") and "11.0123" in lines[1]
    assert not lines[2].lstrip().startswith("#") and "6.8" in lines[2]
    paper = load_config(CONFIG_DIR / "paper.yaml").modality_config.source
    assert paper.theta_deg == (0.0, 11.0123)


def test_spectrum_csv_equals_macro(legacy_dir: Path) -> None:
    lines = (
        (legacy_dir / "CT/mac/source_80v.mac")
        .read_text(encoding="latin-1")
        .splitlines()
    )
    rows = [
        r
        for r in csv.reader(
            line
            for line in spectrum_path().read_text().splitlines()
            if not line.startswith("#")
        )
    ]
    assert rows[0] == ["energy_MeV", "weight", "source_line"]
    rows = rows[1:]
    assert len(rows) == 84
    for n, (e, w, src) in zip(range(13, 97), rows, strict=True):
        assert src == f"CT/mac/source_80v.mac:{n}"
        toks = lines[n - 1].split()
        assert toks[0] == "/gate/source/xraygun/gps/histpoint"
        assert toks[1:] == [e, w], (n, toks, e, w)
    # nothing else in the macro is a histpoint
    hp = [
        i
        for i, line in enumerate(lines, 1)
        if line.strip().startswith("/gate/source/xraygun/gps/histpoint")
    ]
    assert hp == list(range(13, 97))


def test_voxel_image_and_labels(legacy_dir: Path, tmp_path: Path) -> None:
    """The phantom image: 330x330x768 at 0.105771 mm, labels {0 Air, 1 Polyethylene},
    and 581 non-zero voxels outside the 40x40x80 mm ``Phantom`` box (F-CT3)."""
    from inveon.ct.geometry import prepare_voxel_image

    ph = load_config(CONFIG_DIR / "default.yaml").modality_config.phantom
    prep = prepare_voxel_image(
        ph.voxel,
        legacy_dir=legacy_dir,
        cache_dir=tmp_path,
        protrusion_box_mm=ph.box_size_mm,
    )
    s = prep.summary
    assert s["shape_xyz"] == [330, 330, 768]
    assert s["spacing_mm"] == pytest.approx([0.105771] * 3)
    assert s["histogram"] == {"0": 52_287_005, "1": 31_348_195}
    assert s["labels"] == {"0": "Air", "1": "Polyethylene"}
    assert s["protrusion"]["outside_nonzero_voxels"] == 581
    assert s["protrusion"]["outside_slices_z"] == [
        0,
        1,
        2,
        3,
        4,
        5,
        762,
        763,
        764,
        765,
        766,
        767,
    ]
    assert prep.mhd_path.is_file() and prep.mhd_path.parent == tmp_path.resolve()
