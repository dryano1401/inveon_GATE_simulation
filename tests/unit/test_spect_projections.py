"""T-PROJ: SPECT ID-binned projection, merge and Interfile layout (SP-7)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from inveon.spect.ids import ids_from_row_col
from inveon.spect.projections import (
    decode_projection_file,
    id_projection,
    interfile_projection,
    merge_projections,
    read_id_projection,
    write_id_projection,
    write_interfile,
)


def _singles_at(head, row, col):
    c, p = ids_from_row_col(row, col)
    return np.asarray(head), c, p


def test_id_projection_layout_and_file_order(tmp_path: Path) -> None:
    h, c, p = _singles_at([0, 0, 0, 1], [0, 5, 71, 2], [0, 7, 71, 3])
    img, wrapped = id_projection(h, c, p)
    assert img.dtype == np.uint16 and img.shape == (2, 72, 72) and not wrapped
    assert img[0, 0, 0] == 1 and img[0, 5, 7] == 1 and img[0, 71, 71] == 1
    assert img[1, 2, 3] == 1 and img.sum() == 4
    f = write_id_projection(tmp_path / "v.bin", img)
    raw = f.read_bytes()
    assert len(raw) == 2 * 72 * 72 * 2
    # little-endian u2, head 0 rows 0..71 (cols 0..71 each), then head 1
    vals = np.frombuffer(raw, dtype="<u2")
    assert vals[5 * 72 + 7] == 1
    assert vals[72 * 72 + 2 * 72 + 3] == 1
    np.testing.assert_array_equal(read_id_projection(f), img)


def test_id_projection_wraps_like_quint16() -> None:
    n = 65536 + 3
    img, wrapped = id_projection(np.zeros(n), np.zeros(n), np.zeros(n))
    assert wrapped and img[0, 0, 0] == 3


def test_merge_crop_order_and_stat(tmp_path: Path) -> None:
    rng = np.random.default_rng(5)
    views = [rng.integers(0, 50, (2, 72, 72)).astype(np.uint16) for _ in range(3)]
    data, stat = merge_projections(views, tmp_path / "merged.bin")
    a = np.fromfile(data, dtype="<u4")
    assert a.size == 2 * 3 * 68 * 68
    a = a.reshape(2, 3, 68, 68)  # head-major, then views
    for h in range(2):
        for v in range(3):
            np.testing.assert_array_equal(a[h, v], views[v][h, 2:70, 2:70])
    lines = stat.read_text(encoding="utf-8").splitlines()
    s0 = [int(views[v][0, 2:70, 2:70].sum()) for v in range(3)]
    s1 = [int(views[v][1, 2:70, 2:70].sum()) for v in range(3)]
    assert lines[0] == f"Total events seen by Detector 1{sum(s0)}"
    assert lines[1] == "3 projections from Detector 1"
    assert [int(x) for x in lines[2:5]] == s0
    assert lines[5] == f"Total events seen by Detector 2{sum(s1)}"
    assert lines[6] == "3 projections from Detector 2"
    assert [int(x) for x in lines[7:10]] == s1
    # files as input as well
    f = write_id_projection(tmp_path / "v0.bin", views[0])
    d2, _ = merge_projections([f], tmp_path / "m2.bin")
    np.testing.assert_array_equal(
        np.fromfile(d2, dtype="<u4").reshape(2, 68, 68)[0], views[0][0, 2:70, 2:70]
    )


def test_interfile_binning_and_saturation(tmp_path: Path) -> None:
    # GateProjectionSet::Fill: floor((u + N s / 2) / s); plane YZ: u = y, v = z
    u = np.array([-71.9, 0.0, 0.1, 71.9, 72.1, -1.0])
    v = np.array([-71.9, 0.0, -0.1, 71.9, 0.0, 1.0])
    img = interfile_projection(np.zeros(6), u, v, (72, 72), (2.0, 2.0), 2)
    assert img.shape == (2, 72, 72)
    assert img[0, 0, 0] == 1  # (-71.9, -71.9)
    assert img[0, 36, 36] == 1  # (0, 0)
    assert img[0, 35, 36] == 1  # (0.1, -0.1)
    assert img[0, 71, 71] == 1
    assert img[0, 36, 35] == 1  # (-1, 1)
    assert img.sum() == 5  # 72.1 is outside
    big = interfile_projection(
        np.zeros(70000), np.zeros(70000), np.zeros(70000), (4, 4), (1, 1), 1
    )
    assert big.max() == 65535
    hdr, sin = write_interfile(
        tmp_path / "p.hdr",
        np.concatenate([img, img]),
        pixel_size_mm=(2.0, 2.0),
        n_heads=2,
        n_projections=2,
        time_per_projection_s=45,
        extent_of_rotation_deg=360,
        window_kev=(110, 134),
        rotation_direction="CCW",
    )
    assert sin.stat().st_size == 4 * 72 * 72 * 2
    text = hdr.read_text(encoding="utf-8")
    assert "!matrix size [1] := 72" in text
    assert "imagedata byte order := LITTLEENDIAN" in text


@pytest.mark.legacy
def test_decode_archive_projection(legacy_dir: Path) -> None:
    """INVENTORY §7: `%1.projection` is 2 x 72 x 72 big-endian uint32."""
    f = legacy_dir / "UTILITY" / "GATEMONITOR" / "%1.projection"
    with pytest.raises(ValueError):
        decode_projection_file(f, "<u2")
    img = decode_projection_file(f, ">u4")
    assert img.shape == (2, 72, 72)
    sums = img.reshape(2, -1).sum(axis=1)
    assert list(sums) == [9019, 9858]
    assert [int(img[h].max()) for h in (0, 1)] == [103, 143]
    r, c = np.mgrid[0:72, 0:72]
    cent = [
        (float((img[h] * r).sum() / sums[h]), float((img[h] * c).sum() / sums[h]))
        for h in (0, 1)
    ]
    assert cent[0] == pytest.approx((41.9, 44.6), abs=0.05)
    assert cent[1] == pytest.approx((39.2, 27.5), abs=0.05)
