"""MM-1: native frames and the CT object <-> world transform (pure maths)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from inveon.core.configuration import load_config
from inveon.core.transforms import Transform, compose, legacy_rotation
from inveon.ct.geometry import phantom_volume_specs
from inveon.multimodality import frames as fr

CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs" / "ct"


def test_constants_match_ct_config() -> None:
    ph = load_config(CONFIG_DIR / "default.yaml").modality_config.phantom
    specs = phantom_volume_specs(ph)
    assert specs[0].rotation == fr.CT_PHANTOM_ROTATE_ROTATION
    assert specs[1].rotation == fr.CT_PHANTOM_BOX_ROTATION


def test_object_to_world_explicit_matrix() -> None:
    T = fr.ct_object_to_ct_world()
    c, s = np.cos(np.deg2rad(30)), np.sin(np.deg2rad(30))
    ry = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], dtype=float)
    rz = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    np.testing.assert_allclose(T.rotation, ry @ rz, atol=1e-12)
    np.testing.assert_allclose(T.translation, 0.0)
    # the image long axis (object z) lies along world +X
    np.testing.assert_allclose(T.apply([0, 0, 1]), [1, 0, 0], atol=1e-12)
    np.testing.assert_allclose(T.apply([1, 0, 0]), [0, s, -c], atol=1e-12)


def test_matches_geant4_frame_convention() -> None:
    """Literal G4PVPlacement convention p_mother = F^-1 p_local (F = R(-angle))."""
    from inveon.core.transforms import legacy_frame_rotation

    f_outer = legacy_frame_rotation((0, 1, 0), 90.0)
    f_inner = legacy_frame_rotation((0, 0, 1), 30.0)
    p = np.array([3.0, -2.0, 8.0])
    expected = np.linalg.inv(f_outer) @ (np.linalg.inv(f_inner) @ p)
    np.testing.assert_allclose(
        fr.ct_object_to_ct_world().apply(p), expected, atol=1e-12
    )


def test_inverse_and_roundtrip() -> None:
    rng = np.random.default_rng(5)
    p = rng.normal(size=(50, 3)) * 20
    T = fr.ct_object_to_ct_world()
    np.testing.assert_allclose(
        fr.ct_world_to_ct_object().apply(T.apply(p)), p, atol=1e-12
    )
    np.testing.assert_allclose(
        fr.pet_world_to_ct_world().apply(fr.ct_world_to_pet_world().apply(p)),
        p,
        atol=1e-12,
    )


def test_object_convention_is_identity_not_registration() -> None:
    assert fr.ct_object_to_pet_world().almost_equal(Transform.identity())
    assert fr.transform_between("ct_object", "spect_world").almost_equal(
        Transform.identity()
    )
    assert fr.transform_between("pet_world", "spect_world").almost_equal(
        Transform.identity()
    )
    assert fr.transform_between("ct_world", "pet_world").almost_equal(
        fr.ct_object_to_ct_world().inverse()
    )
    assert fr.transform_between("pet_world", "ct_world").almost_equal(
        fr.ct_object_to_ct_world()
    )
    T = compose(
        Transform(legacy_rotation((0, 1, 0), 90.0), np.zeros(3)),
        Transform(legacy_rotation((0, 0, 1), 30.0), np.zeros(3)),
    )
    assert fr.transform_between("ct_object", "ct_world").almost_equal(T)
    with pytest.raises(ValueError):
        fr.transform_between("ct_object", "mri_world")
    assert set(fr.FRAME_DESCRIPTIONS) == {
        "pet_world",
        "spect_world",
        "ct_world",
        "ct_object",
    }


def test_central_projection() -> None:
    g = fr.CTProjectionGeometry()
    assert (g.sod_mm, g.sdd_mm) == (150.0, 275.0)
    assert g.magnification == pytest.approx(275.0 / 150.0)
    np.testing.assert_allclose(
        g.project([[10.0, -4.0, 0.0]]), [[10 * 275 / 150, -4 * 275 / 150]]
    )
    np.testing.assert_allclose(g.project([[0.0, 0.0, 50.0]]), [[0.0, 0.0]])
    np.testing.assert_allclose(
        g.project([[5.0, 0.0, 125.0]]), [[5.0, 0.0]]
    )  # on the plane
    g165 = fr.CTProjectionGeometry(detector_z_mm=165.0)
    assert g165.magnification == pytest.approx(315.0 / 150.0)
    with pytest.raises(ValueError):
        g.project([[0.0, 0.0, -200.0]])
