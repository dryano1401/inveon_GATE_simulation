"""CT projections: counts vs summed-energy images, rebinning, toRaw emulation."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.ct.detector import PixelGrid
from inveon.ct.projections import (
    COUNTS_NAME,
    ENERGY_NAME,
    counts_image,
    energy_image,
    rebin,
    toraw_histogram,
    write_position_txt,
    write_toraw,
)


def test_counts_and_energy_images_are_distinct() -> None:
    g = PixelGrid(4, 3, 1.0, 1.0)
    pid = [0, 0, 5, 11]
    e = [10.0, 20.0, 30.0, 40.0]
    c = counts_image(pid, g)
    w = energy_image(pid, e, g)
    assert c.shape == (3, 4) and c.dtype == np.uint32
    assert c[0, 0] == 2 and c[1, 1] == 1 and c[2, 3] == 1 and c.sum() == 4
    assert w[0, 0] == 30.0 and w[1, 1] == 30.0 and w[2, 3] == 40.0
    assert energy_image([], [], g).dtype == np.float64
    assert COUNTS_NAME != ENERGY_NAME


def test_rebin_block_sum_drops_remainder() -> None:
    a = np.arange(5 * 7).reshape(5, 7)
    r = rebin(a, 2)
    assert r.shape == (2, 3)
    assert r[0, 0] == a[0:2, 0:2].sum() and r[1, 2] == a[2:4, 4:6].sum()
    assert rebin(np.ones((4, 4), dtype=np.float32), 4)[0, 0] == pytest.approx(16.0)


def test_toraw_binning_float32_truncation() -> None:
    # size = maxsize*binsize*2+1 = 21, half = 10
    r = toraw_histogram(
        [0.0, 0.05, -0.05, 0.1, -0.15, 99.0],
        [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        binsize=10,
        maxsize=1,
    )
    assert (r.size, r.half, r.dropped) == (21, 10, 1)
    # x*10+10 -> 10, 10.5, 9.5, 11, 8.5 ; trunc -> 10, 10, 9, 11, 8
    np.testing.assert_array_equal(np.flatnonzero(r.array[10]), [8, 9, 10, 11])
    assert r.array[10, 10] == 2 and r.array.sum() == 5


def test_toraw_write_order_big_endian_x_major(tmp_path) -> None:
    r = toraw_histogram([0.3], [-0.2], binsize=10, maxsize=1)  # ix=13, iy=8
    assert r.array[8, 13] == 1
    p = write_toraw(tmp_path / "output.raw", r)
    raw = np.frombuffer(p.read_bytes(), dtype=">i4")
    assert raw.size == 21 * 21
    # toRaw writes array[j][i] with j (x) as the outer loop
    assert raw[13 * 21 + 8] == 1 and raw.sum() == 1
    t = write_position_txt(tmp_path / "position.txt", [1.5, -2.0], [0.25, 3.0])
    assert t.read_text(encoding="utf-8").splitlines() == [
        "1.500000 0.250000",
        "-2.000000 3.000000",
    ]
