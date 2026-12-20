"""T-IDS (analytic part): SPECT 2 x 5184 pixel ID map (SP-4, SP-7a)."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.spect.collimators import COLLIMATORS
from inveon.spect.geometry import GeometryOverrides
from inveon.spect.ids import (
    IMAGE_SIDE,
    N_PIXELS_PER_HEAD,
    copies_from_unique_volume_id,
    flat_index,
    from_flat_index,
    ids_from_row_col,
    pixel_centre_table,
    row_col,
)
from inveon.spect.legacy import interpret

OV30 = GeometryOverrides(head_translation_mm=127.5)


def _model(col: str):
    h, c, _ = COLLIMATORS[col]
    return interpret("SPECT/mac/template_1MGP10.mac:44-62", h, c)


def test_row_col_is_a_bijection() -> None:
    c, p = np.meshgrid(np.arange(9), np.arange(576), indexing="ij")
    r, k = row_col(c.ravel(), p.ravel())
    assert len({(a, b) for a, b in zip(r, k, strict=True)}) == 5184
    assert r.min() == 0 and r.max() == IMAGE_SIDE - 1
    c2, p2 = ids_from_row_col(r, k)
    np.testing.assert_array_equal(c2, c.ravel())
    np.testing.assert_array_equal(p2, p.ravel())


def test_row_col_legacy_formula_examples() -> None:
    # SP-7a: row = 24*(c//3) + p//24, col = 24*(c%3) + p%24
    assert tuple(map(int, row_col(0, 0))) == (0, 0)
    assert tuple(map(int, row_col(1, 0))) == (0, 24)
    assert tuple(map(int, row_col(3, 0))) == (24, 0)
    assert tuple(map(int, row_col(0, 25))) == (1, 1)
    assert tuple(map(int, row_col(8, 575))) == (71, 71)
    with pytest.raises(ValueError):
        row_col(9, 0)
    with pytest.raises(ValueError):
        row_col(0, 576)


def test_flat_index_roundtrip() -> None:
    i = np.arange(2 * N_PIXELS_PER_HEAD)
    h, c, p = from_flat_index(i)
    np.testing.assert_array_equal(flat_index(h, c, p), i)


def test_unique_volume_id_parsing() -> None:
    h, m, p = copies_from_unique_volume_id(
        ["pixel_rep_7-0_1_0_4_575", b"pixel_rep_7-0_0_0_8_0"]
    )
    assert list(h) == [1, 0] and list(m) == [4, 8] and list(p) == [575, 0]
    with pytest.raises(ValueError):
        copies_from_unique_volume_id(["pixel-0_1"])


@pytest.mark.parametrize("col", sorted(COLLIMATORS))
def test_centre_table_layout(col: str) -> None:
    t = pixel_centre_table(_model(col), OV30)
    assert t.shape == (2, 9, 576, 3)
    x_mid = 127.5 + (-7.5 if col in ("1MGP10", "1MHR05", "1MHR05_30") else -12.5)
    np.testing.assert_allclose(t[0, :, :, 0], x_mid, atol=1e-9)
    np.testing.assert_allclose(t[1, :, :, 0], -x_mid, atol=1e-9)
    # image row follows world Z for both heads; image col follows +Y on head 0
    # and -Y on head 1 (head 1 is the ring copy rotated 180 deg about Z)
    c, p = np.meshgrid(np.arange(9), np.arange(576), indexing="ij")
    r, k = row_col(c, p)
    z_exp = (r - 35.5) * 2.2  # 24 x 2.2 = 52.8 = module pitch: uniform pitch
    y_exp = (k - 35.5) * 2.2
    np.testing.assert_allclose(t[0, :, :, 2], z_exp, atol=1e-9)
    np.testing.assert_allclose(t[0, :, :, 1], y_exp, atol=1e-9)
    np.testing.assert_allclose(t[1, :, :, 2], z_exp, atol=1e-9)
    np.testing.assert_allclose(t[1, :, :, 1], -y_exp, atol=1e-9)
    # all 10368 centres distinct
    assert len(np.unique(np.round(t.reshape(-1, 3), 6), axis=0)) == 10368


def test_centre_table_rotates_with_head_angle() -> None:
    m = _model("1MGP10")
    t0 = pixel_centre_table(m, OV30)
    t90 = pixel_centre_table(m, OV30, head_angle_deg=90.0)
    rz = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    np.testing.assert_allclose(t90, t0 @ rz.T, atol=1e-9)
