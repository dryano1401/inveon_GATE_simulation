"""T-GEO-ROT and T-GEO-REP: legacy placement and repeater semantics (SH-2, SH-3)."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from inveon.core.transforms import (
    Transform,
    chain_positions,
    compose,
    cubic_array_copy_index,
    cubic_array_ijk,
    cubic_array_positions,
    cubic_array_transforms,
    legacy_frame_rotation,
    legacy_rotation,
    orbit_transform,
    placement,
    ring_transforms,
    rotation_matrix,
)

ATOL = 1e-9  # mm, VALIDATION_PLAN T-GEO-ROT / T-GEO-REP

# ------------------------------------------------------------------ T-GEO-ROT


@pytest.mark.parametrize(
    ("axis", "angle"),
    [((0, 1, 0), 90.0), ((1, 0, 0), 21.8014), ((0, 0, 1), 30.0), ((1, 2, 3), -47.0)],
)
def test_legacy_rotation_is_active_plus_angle(axis, angle) -> None:
    expected = Rotation.from_rotvec(
        np.deg2rad(angle) * np.asarray(axis) / np.linalg.norm(axis)
    ).as_matrix()
    np.testing.assert_allclose(legacy_rotation(axis, angle), expected, atol=1e-12)


def test_rotation_about_y_by_90_maps_x_to_minus_z() -> None:
    R = legacy_rotation("y", 90)
    np.testing.assert_allclose(R @ [1, 0, 0], [0, 0, -1], atol=1e-15)
    np.testing.assert_allclose(R @ [0, 0, 1], [1, 0, 0], atol=1e-15)


def test_frame_rotation_is_inverse() -> None:
    np.testing.assert_allclose(
        legacy_frame_rotation("x", 13.134).T, legacy_rotation("x", 13.134), atol=1e-15
    )


def test_three_point_mapping_housing() -> None:
    """SP-2 ``Housing``: +90 deg about Y, translation (-52, 0, 0) in SPECThead.

    Local points mapped through (a) the active convention used for opengate
    and (b) the literal Geant4 frame convention p_m = F^-1 p + t with
    F = R(-90, Y) (GateVolumePlacement). Expected values by hand: a rotation
    of +90 deg about Y sends local +x to mother -z and local +z to mother +x.
    """
    t = np.array([-52.0, 0.0, 0.0])
    local = np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 0.0, 33.0]])
    expected = np.array([[-52.0, 0.0, 0.0], [-52.0, 0.0, -10.0], [-19.0, 0.0, 0.0]])
    active = placement(t, (0, 1, 0), 90.0).apply(local)
    F = legacy_frame_rotation((0, 1, 0), 90.0)
    frame = local @ np.linalg.inv(F).T + t
    np.testing.assert_allclose(active, expected, atol=ATOL)
    np.testing.assert_allclose(frame, expected, atol=ATOL)


def test_three_point_mapping_phantom_rotate_chain() -> None:
    """CT-3: ``Phantom`` (+30 deg about Z) inside ``Phantom_rotate`` (+90 deg about Y).

    Point (10, 0, 0) in Phantom: Rz(30) -> (8.660254, 5, 0) in Phantom_rotate;
    Ry(90) -> (0, 5, -8.660254) in the world. (0, 0, 40) in Phantom (end
    face of the 80 mm box) -> (0, 0, 40) -> (40, 0, 0): the long axis lies on
    world X as stated in SH-1.
    """
    world_from_rot = placement((0, 0, 0), "y", 90)
    rot_from_phantom = placement((0, 0, 0), "z", 30)
    T = compose(world_from_rot, rot_from_phantom)
    pts = np.array([[10.0, 0.0, 0.0], [0.0, 0.0, 40.0], [0.0, 10.0, 0.0]])
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    expected = np.array(
        [[0.0, 10 * s, -10 * c], [40.0, 0.0, 0.0], [0.0, 10 * c, 10 * s]]
    )
    np.testing.assert_allclose(T.apply(pts), expected, atol=ATOL)


def test_transform_inverse_and_composition() -> None:
    a = placement((1, 2, 3), (1, 1, 0), 33)
    b = placement((-4, 0, 7), "z", -120)
    p = np.array([[0.3, -2.0, 5.0], [1.0, 1.0, 1.0]])
    np.testing.assert_allclose((a @ b).apply(p), a.apply(b.apply(p)), atol=ATOL)
    np.testing.assert_allclose(a.inverse().apply(a.apply(p)), p, atol=ATOL)
    assert (a @ a.inverse()).almost_equal(Transform.identity())


def test_transform_rejects_non_rotation() -> None:
    with pytest.raises(ValueError):
        Transform(np.diag([1.0, 1.0, -1.0]), np.zeros(3))
    with pytest.raises(ValueError):
        rotation_matrix((0, 0, 0), 10)


# ------------------------------------------------------------------ T-GEO-REP


def test_pet_crystal_array_1x20x20_pitch_1p6() -> None:
    """PET-1 crystal cubicArray 1x20x20, repeat vector (0, 1.6, 1.6) mm
    (inveonPET.mac:168-172). Auto-centre: first copy at -(20-1)/2*1.6 = -15.2.
    """
    pos = cubic_array_positions((1, 20, 20), (0.0, 1.6, 1.6))
    assert pos.shape == (400, 3)
    np.testing.assert_allclose(pos[0], [0.0, -15.2, -15.2], atol=ATOL)
    np.testing.assert_allclose(
        pos[1], [0.0, -13.6, -15.2], atol=ATOL
    )  # y fastest (nx = 1)
    np.testing.assert_allclose(pos[19], [0.0, 15.2, -15.2], atol=ATOL)
    np.testing.assert_allclose(pos[20], [0.0, -15.2, -13.6], atol=ATOL)
    np.testing.assert_allclose(pos[399], [0.0, 15.2, 15.2], atol=ATOL)
    # crystalID = iy + 20*iz (PET-2) equals the copy index for nx = 1
    i, j, k = cubic_array_ijk(np.arange(400), (1, 20, 20))
    assert np.all(i == 0)
    np.testing.assert_array_equal(j + 20 * k, np.arange(400))
    np.testing.assert_allclose(pos[:, 1], -15.2 + 1.6 * j, atol=ATOL)
    np.testing.assert_allclose(pos[:, 2], -15.2 + 1.6 * k, atol=ATOL)


def test_pet_block_array_1x1x4_pitch_32() -> None:
    pos = cubic_array_positions((1, 1, 4), (0.0, 0.0, 32.0))
    np.testing.assert_allclose(pos[:, 2], [-48.0, -16.0, 16.0, 48.0], atol=ATOL)
    np.testing.assert_allclose(pos[:, :2], 0.0, atol=ATOL)


def test_cubic_array_x_fastest_order_and_round_trip() -> None:
    n = (3, 2, 4)
    pos = cubic_array_positions(n, (1.0, 10.0, 100.0), centre=(5.0, 6.0, 7.0))
    np.testing.assert_allclose(pos[0], [4.0, 1.0, -143.0], atol=ATOL)
    np.testing.assert_allclose(pos[1] - pos[0], [1.0, 0.0, 0.0], atol=ATOL)
    np.testing.assert_allclose(pos[3] - pos[0], [0.0, 10.0, 0.0], atol=ATOL)
    np.testing.assert_allclose(pos[6] - pos[0], [0.0, 0.0, 100.0], atol=ATOL)
    np.testing.assert_allclose(pos.mean(axis=0), [5.0, 6.0, 7.0], atol=ATOL)
    c = np.arange(24)
    i, j, k = cubic_array_ijk(c, n)
    np.testing.assert_array_equal(cubic_array_copy_index(i, j, k, n), c)
    np.testing.assert_array_equal(c, i + 3 * (j + 2 * k))
    with pytest.raises(ValueError):
        cubic_array_copy_index(3, 0, 0, n)
    with pytest.raises(ValueError):
        cubic_array_ijk(24, n)


def test_cubic_array_without_auto_centre_and_rotation_kept() -> None:
    base = placement((1.0, 0.0, 0.0), "z", 45)
    ts = cubic_array_transforms((2, 1, 1), (3.0, 0.0, 0.0), base, auto_centre=False)
    np.testing.assert_allclose(ts[0].translation, [1.0, 0.0, 0.0], atol=ATOL)
    np.testing.assert_allclose(ts[1].translation, [4.0, 0.0, 0.0], atol=ATOL)
    for t in ts:  # offsets are in the mother frame; rotation unchanged
        np.testing.assert_allclose(t.rotation, base.rotation, atol=1e-15)


def test_pet_ring_16_heads_translation_85p5() -> None:
    """PET-1 ``head`` ring x16 of translation (85.5, 0, 0) (inveonPET.mac:70,189-190)."""
    ring = ring_transforms(16, (85.5, 0.0, 0.0))
    assert len(ring) == 16
    for i, t in enumerate(ring):
        phi = math.radians(22.5 * i)
        np.testing.assert_allclose(
            t.translation, [85.5 * math.cos(phi), 85.5 * math.sin(phi), 0.0], atol=ATOL
        )
        np.testing.assert_allclose(
            t.rotation, rotation_matrix("z", 22.5 * i), atol=1e-12
        )
    # 85.5 * (cos, sin)(22.5 deg)
    np.testing.assert_allclose(
        ring[1].translation, [78.99170, 32.71943, 0.0], atol=1e-5
    )
    np.testing.assert_allclose(ring[4].translation, [0.0, 85.5, 0.0], atol=ATOL)
    np.testing.assert_allclose(ring[8].translation, [-85.5, 0.0, 0.0], atol=ATOL)
    # head 4 local +x (radial, towards BACK) points along world +y
    np.testing.assert_allclose(ring[4].apply_vector([1, 0, 0]), [0, 1, 0], atol=1e-12)


def test_pet_crystal_world_centres_hand_computed() -> None:
    """Head 0 / block 0 / crystal 0 at (85.5, -15.2, -63.2); same in head 4 at
    (15.2, 85.5, -63.2) (rotation +90 deg about Z); crystal 399 of block 3 of
    head 0 at (85.5, 15.2, 63.2). Chain: world <- head <- block <- crystal."""
    heads = ring_transforms(16, (85.5, 0.0, 0.0))
    blocks = cubic_array_transforms((1, 1, 4), (0.0, 0.0, 32.0))
    crystals = cubic_array_transforms((1, 20, 20), (0.0, 1.6, 1.6))
    table = dict(chain_positions([heads, blocks, crystals]))
    assert len(table) == 16 * 4 * 400 == 25600
    origin = np.zeros(3)
    np.testing.assert_allclose(
        table[(0, 0, 0)].apply(origin), [85.5, -15.2, -63.2], atol=ATOL
    )
    np.testing.assert_allclose(
        table[(4, 0, 0)].apply(origin), [15.2, 85.5, -63.2], atol=ATOL
    )
    np.testing.assert_allclose(
        table[(0, 3, 399)].apply(origin), [85.5, 15.2, 63.2], atol=ATOL
    )
    radii = np.array([np.hypot(*t.apply(origin)[:2]) for t in table.values()])
    assert radii.min() >= 85.5 - ATOL  # crystal centres at x = 85.5 in each head frame


def test_ring_partial_span_and_first_angle() -> None:
    ring = ring_transforms(3, (10.0, 0.0, 0.0), first_angle=10.0, angular_span=90.0)
    angles = [
        math.degrees(math.atan2(t.translation[1], t.translation[0])) for t in ring
    ]
    np.testing.assert_allclose(angles, [10.0, 55.0, 100.0], atol=1e-9)


def test_ring_two_spect_heads() -> None:
    """SP-1 ring x2: heads at 0 and 180 deg; head 1 world Y reversed, Z unchanged."""
    heads = ring_transforms(2, (127.5, 0.0, 0.0))
    np.testing.assert_allclose(heads[1].translation, [-127.5, 0.0, 0.0], atol=ATOL)
    np.testing.assert_allclose(heads[1].apply_vector([0, 1, 0]), [0, -1, 0], atol=1e-12)
    np.testing.assert_allclose(heads[1].apply_vector([0, 0, 1]), [0, 0, 1], atol=1e-12)


def test_ring_of_rotated_volume_follows_literal_gate_rule() -> None:
    """GateAngularRepeater: frame F' = R(-phi) F, i.e. active R' = R0 @ R(+phi)."""
    R0 = legacy_rotation("y", 90)
    ring = ring_transforms(4, (10.0, 0.0, 0.0), rotation=R0)
    np.testing.assert_allclose(
        ring[1].rotation, R0 @ rotation_matrix("z", 90), atol=1e-12
    )
    np.testing.assert_allclose(ring[1].translation, [0.0, 10.0, 0.0], atol=ATOL)


def test_orbit_transform() -> None:
    """SH-3 orbiting: SPECThead at (127.5, 0, 0) after 6 deg (one GateLab view)."""
    t = orbit_transform(6.0, (127.5, 0.0, 0.0))
    phi = math.radians(6.0)
    np.testing.assert_allclose(
        t.translation, [127.5 * math.cos(phi), 127.5 * math.sin(phi), 0.0], atol=ATOL
    )
    np.testing.assert_allclose(t.rotation, rotation_matrix("z", 6.0), atol=1e-12)
    assert orbit_transform(0.0, (127.5, 0, 0)).almost_equal(placement((127.5, 0, 0)))
    # axis through an offset point: rotation about the line x = 10, y = 0
    t2 = orbit_transform(180.0, (0.0, 0.0, 0.0), point1=(10, 0, 0), point2=(10, 0, 1))
    np.testing.assert_allclose(t2.translation, [20.0, 0.0, 0.0], atol=ATOL)
    t3 = orbit_transform(90.0, (5.0, 0.0, 0.0), auto_rotation=False)
    np.testing.assert_allclose(t3.rotation, np.eye(3), atol=1e-15)
