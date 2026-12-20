"""T-CT-BIN: pixel binning reproduces the GATE cubicArray copy number."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.core.transforms import cubic_array_copy_index, cubic_array_positions
from inveon.ct.detector import PixelGrid, sensitive_fraction

PITCH = 0.033  # 125MMCTScanner.mac:59 / 165MMCTScanner.mac


@pytest.mark.parametrize("n", [(3072, 2048), (4096, 4096)])
def test_centres_match_cubic_array(n: tuple[int, int]) -> None:
    nx, ny = n
    g = PixelGrid(nx, ny, PITCH, PITCH)
    # separable check (the full 4096^2 table would need ~400 MB)
    px = cubic_array_positions((nx, 1, 1), (PITCH, PITCH, 0.0))
    py = cubic_array_positions((1, ny, 1), (PITCH, PITCH, 0.0))
    np.testing.assert_allclose(g.centres_x(), px[:, 0], atol=1e-12)
    np.testing.assert_allclose(g.centres_y(), py[:, 1], atol=1e-12)
    # pixel IDs equal the cubicArray copy number c = i + nx*(j + ny*k)
    rng = np.random.default_rng(1)
    ix = rng.integers(0, nx, 10000)
    iy = rng.integers(0, ny, 10000)
    np.testing.assert_array_equal(
        g.pixel_id(ix, iy), cubic_array_copy_index(ix, iy, 0, (nx, ny, 1))
    )
    # a small full cubicArray table: rows are copy numbers
    sub = cubic_array_positions((nx, 3, 1), (PITCH, PITCH, 0.0))
    assert sub.shape == (3 * nx, 3)


@pytest.mark.parametrize("n", [(3072, 2048), (4096, 4096)])
def test_binning_roundtrip(n: tuple[int, int]) -> None:
    nx, ny = n
    g = PixelGrid(nx, ny, PITCH, PITCH)
    rng = np.random.default_rng(2)
    pid = rng.integers(0, nx * ny, 20000)
    c = g.centre_of(pid)
    off = rng.uniform(-0.49, 0.49, (pid.size, 2)) * PITCH
    np.testing.assert_array_equal(
        g.bin_positions(c[:, 0] + off[:, 0], c[:, 1] + off[:, 1]), pid
    )
    # corners: pixel 0 at (-x, -y), last pixel at (+x, +y)
    hx, hy = g.half_extent_mm
    assert g.bin_positions(-hx + 1e-6, -hy + 1e-6) == 0
    assert g.bin_positions(hx - 1e-6, hy - 1e-6) == nx * ny - 1
    assert g.bin_positions(hx + 1e-6, 0.0) == -1
    assert g.bin_positions(0.0, -hy - 1e-6) == -1
    assert hx == pytest.approx(0.5 * nx * PITCH)


def test_ix_iy_inverse() -> None:
    g = PixelGrid(3072, 2048, PITCH, PITCH)
    ix, iy = g.ix_iy(g.pixel_id([0, 3071, 5, 1536], [0, 2047, 7, 1024]))
    np.testing.assert_array_equal(ix, [0, 3071, 5, 1536])
    np.testing.assert_array_equal(iy, [0, 2047, 7, 1024])


def test_sensitive_fraction_125mm_as_written() -> None:
    """F-CT1: only the 10.1376 x 6.7584 mm cluster footprint is sensitive."""
    g = PixelGrid(3072, 2048, PITCH, PITCH)
    f = sensitive_fraction(g, (10.1376 / 2, 6.7584 / 2))
    fx, fy = f.max(axis=0), f.max(axis=1)
    full_x = np.flatnonzero(np.isclose(fx, 1.0))
    full_y = np.flatnonzero(np.isclose(fy, 1.0))
    assert (full_x[0], full_x[-1], full_x.size) == (1383, 1688, 306)
    assert (full_y[0], full_y[-1], full_y.size) == (922, 1125, 204)
    assert fx[1382] == pytest.approx(0.6, abs=1e-9) and fx[1689] == pytest.approx(
        0.6, abs=1e-9
    )
    assert fy[921] == pytest.approx(0.4, abs=1e-9) and fy[1126] == pytest.approx(
        0.4, abs=1e-9
    )
    assert np.count_nonzero(fx) == 308 and np.count_nonzero(fy) == 206
    assert f.sum() == pytest.approx(307.2 * 204.8, rel=1e-9)


def test_sensitive_fraction_165mm_as_written() -> None:
    g = PixelGrid(4096, 4096, PITCH, PITCH)
    f = sensitive_fraction(g, (13.5168 / 2, 13.5168 / 2))
    fx = f.max(axis=0)
    full = np.flatnonzero(np.isclose(fx, 1.0))
    assert (full[0], full[-1], full.size) == (1844, 2251, 408)
    assert fx[1843] == pytest.approx(0.8, abs=1e-9) and fx[2252] == pytest.approx(
        0.8, abs=1e-9
    )
    assert f.sum() == pytest.approx(409.6**2, rel=1e-9)


def test_sensitive_fraction_full_extent_is_one() -> None:
    g = PixelGrid(64, 32, PITCH, PITCH)
    f = sensitive_fraction(g, g.half_extent_mm)
    np.testing.assert_allclose(f, 1.0)
