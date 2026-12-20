"""T-VOX: GATE ASCII voxel images -> MetaImage (shape, spacing, origin, order, histogram)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from inveon.phantoms.voxel_io import (
    ascii_to_metaimage,
    image_origin_for_centre,
    label_to_material_list,
    read_gate_ascii_image,
    read_label_material_table,
    write_gate_ascii_image,
)


def _ordered(nx: int, ny: int, nz: int) -> np.ndarray:
    k, j, i = np.meshgrid(np.arange(nz), np.arange(ny), np.arange(nx), indexing="ij")
    return (i + 10 * j + 100 * k).astype(np.int32)  # value encodes (i, j, k)


def test_read_x_fastest_then_y_then_z(tmp_path: Path) -> None:
    p = tmp_path / "img.gate"
    # hand-written: nx=3, ny=2, nz=2, values in file order
    p.write_text(
        "3 2 2\n0.5 0.25 2.0\n0 1 2 10 11 12 100 101 102 110 111 112\n",
        encoding="utf-8",
    )
    img = read_gate_ascii_image(p)
    assert img.shape_xyz == (3, 2, 2)
    assert img.data.shape == (2, 2, 3)  # (nz, ny, nx)
    assert img.spacing_mm == (0.5, 0.25, 2.0)
    assert img.data[1, 0, 2] == 102  # voxel (i=2, j=0, k=1)
    assert img.data[0, 1, 0] == 10
    assert img.data.dtype == np.uint8
    assert img.extent_mm == (1.5, 0.5, 4.0)


def test_round_trip_and_line_wrapping(tmp_path: Path) -> None:
    data = _ordered(5, 4, 3)
    for vpl in (0, 7):
        p = write_gate_ascii_image(
            tmp_path / f"a{vpl}.gate", data, (1.0, 2.0, 3.0), vpl
        )
        img = read_gate_ascii_image(p)
        np.testing.assert_array_equal(img.data, data)


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("2 2 1\n1 1 1\n0 1 2\n", "expected 4 values"),
        ("2 2 1\n1 1 1\n0 1 2 3 4\n", "expected 4 values"),
        ("2 2 1\n1 1 1\n0 1.5 2 3\n", "integers"),
        ("2 2\n1 1 1\n0 1 2 3\n", "malformed"),
        ("2 2 1\n1 1 0\n0 1 2 3\n", "malformed"),
        ("2 2 1\n1 1 1\n0 1 x 3\n", "parse"),
    ],
)
def test_malformed_files(tmp_path: Path, text: str, match: str) -> None:
    p = tmp_path / "bad.gate"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=match):
        read_gate_ascii_image(p)


def test_dtype_selection(tmp_path: Path) -> None:
    p = tmp_path / "big.gate"
    p.write_text("2 1 1\n1 1 1\n0 70000\n", encoding="utf-8")
    assert read_gate_ascii_image(p).data.dtype == np.int32
    p.write_text("2 1 1\n1 1 1\n-3 7\n", encoding="utf-8")
    assert read_gate_ascii_image(p).data.dtype == np.int16


def test_origin_for_centre() -> None:
    # eppen phantom: 412 voxels of 0.105771 mm; legacy corner -21.788826 (PET-5)
    o = image_origin_for_centre((412, 412, 468), (0.105771,) * 3)
    assert o[0] == pytest.approx(-21.788826 + 0.105771 / 2, abs=1e-6)
    assert o[2] == pytest.approx(-24.750414 + 0.105771 / 2, abs=1e-6)
    o2 = image_origin_for_centre((2, 2, 2), (1.0, 1.0, 1.0), (10.0, 0.0, -5.0))
    assert o2 == (9.5, -0.5, -5.5)


def test_ascii_to_metaimage_lossless(tmp_path: Path) -> None:
    import itk

    data = _ordered(6, 5, 4).astype(np.uint16) * 3
    src = write_gate_ascii_image(tmp_path / "x.gate", data, (0.2, 0.3, 0.4))
    out = tmp_path / "x.mhd"
    summary = ascii_to_metaimage(src, out, centre_mm=(1.0, 2.0, 3.0))
    assert out.is_file() and (tmp_path / "x.raw").is_file()
    img = itk.imread(str(out))
    arr = itk.array_from_image(img)
    np.testing.assert_array_equal(arr, data)
    np.testing.assert_allclose(tuple(img.GetSpacing()), (0.2, 0.3, 0.4), rtol=1e-12)
    expected_origin = image_origin_for_centre(
        (6, 5, 4), (0.2, 0.3, 0.4), (1.0, 2.0, 3.0)
    )
    np.testing.assert_allclose(tuple(img.GetOrigin()), expected_origin, atol=1e-9)
    # image centre = origin + (n-1)/2 * spacing
    centre = np.asarray(img.GetOrigin()) + 0.5 * (np.array([6, 5, 4]) - 1) * np.array(
        [0.2, 0.3, 0.4]
    )
    np.testing.assert_allclose(centre, (1.0, 2.0, 3.0), atol=1e-9)
    hist = summary["histogram"]
    assert sum(hist.values()) == data.size
    assert summary["sum"] == int(data.sum())
    assert summary["shape_xyz"] == [6, 5, 4]


def test_label_table(tmp_path: Path) -> None:
    p = tmp_path / "eppen.map"
    # same layout as PET/data/eppen.map (number of entries, then label material ...)
    p.write_text(
        "2\n0 Air true 1.0 0.0 0.0 1.0\n1 Water true 0.0 1.0 0.0 0.2\n",
        encoding="utf-8",
    )
    table = read_label_material_table(p)
    assert table == {0: "Air", 1: "Water"}
    assert label_to_material_list(table) == [[0, 1, "Air"], [1, 2, "Water"]]
    p.write_text("3\n0 Air\n", encoding="utf-8")
    with pytest.raises(ValueError, match="header says 3"):
        read_label_material_table(p)


@pytest.mark.legacy
def test_legacy_eppen_phantom_image(legacy_dir: Path, tmp_path: Path) -> None:
    """Real 412x412x468 image (PET/data): header, labels vs eppen.map, conversion."""
    src = legacy_dir / "PET" / "data" / "eppen_8bit_412_412_468_phantom.raw.gate"
    labels = read_label_material_table(legacy_dir / "PET" / "data" / "eppen.map")
    assert labels == {0: "Air", 1: "Water", 2: "Plastic", 3: "Polyethylene"}
    summary = ascii_to_metaimage(src, tmp_path / "eppen_phantom.mhd")
    assert summary["shape_xyz"] == [412, 412, 468]
    assert summary["spacing_mm"] == [0.105771] * 3
    assert set(summary["histogram"]) <= set(labels)
    assert sum(summary["histogram"].values()) == 412 * 412 * 468
    assert summary["origin_mm"][0] == pytest.approx(-21.788826 + 0.105771 / 2, abs=1e-6)
