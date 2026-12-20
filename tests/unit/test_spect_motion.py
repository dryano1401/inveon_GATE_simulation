"""T-MOTION (analytic): per-run orbit angles and predicted image motion (SP-7, SH-3)."""

from __future__ import annotations

import numpy as np
import pytest

from inveon.core.transforms import legacy_rotation
from inveon.spect.collimators import apertures, project_point
from inveon.spect.geometry import GeometryOverrides, world_transforms
from inveon.spect.legacy import interpret
from inveon.spect.motion import orbit_angles, orbit_speeds

GATELAB = "SPECT/mac/gatelab_run_COBALT57_1MGP10_25.mac"
CALIB = "SPECT/mac/run_calibration_1MGP10_ROR30_CO57.mac"
OV30 = GeometryOverrides(head_translation_mm=127.5)


def _slices(start: float, stop: float, step: float) -> list[tuple[float, float]]:
    n = round((stop - start) / step)
    return [(start + k * step, start + (k + 1) * step) for k in range(n)]


def test_gatelab_orbit_angles_per_run() -> None:
    m = interpret(GATELAB)
    assert orbit_speeds(m) == {"SPECThead": 0.133333333}
    runs = _slices(0, 2700, 45)
    ang = orbit_angles(m, runs)
    assert len(ang) == 60
    # angle at the start of each run (GATE moves volumes at run start)
    assert ang[0]["SPECThead"] == 0.0
    assert ang[1]["SPECThead"] == pytest.approx(5.999999985, abs=1e-12)
    assert ang[59]["SPECThead"] == pytest.approx(353.999999115, abs=1e-9)
    # the move rotates the head ring about +Z through the origin (setPoint1/2)
    mv = m.volumes["SPECThead"].moves[0].params
    assert mv["point1"].value == (0.0, 0.0, 0.0)
    assert mv["point2"].value == (0.0, 0.0, 10.0)


def test_calibration_orbits_the_phantom_not_the_heads() -> None:
    m = interpret(CALIB)
    sp = orbit_speeds(m)
    assert sp == {"Phantom": 0.266667}
    ang = orbit_angles(m, _slices(0, 1350, 45))
    assert len(ang) == 30
    assert ang[1]["Phantom"] == pytest.approx(12.000015, abs=1e-9)


def test_head_override_speed() -> None:
    m = interpret("SPECT/mac/template_1MGP10.mac")
    assert orbit_speeds(m) == {"SPECThead": 0.0}
    assert orbit_speeds(m, 0.4) == {"SPECThead": 0.4}


def test_head_transforms_rotate_positively_about_z() -> None:
    m = interpret(GATELAB)
    wt = dict(world_transforms(m, "SPECThead", OV30, {"SPECThead": 90.0}))
    np.testing.assert_allclose(wt[(0,)].translation, (0, 127.5, 0), atol=1e-9)
    np.testing.assert_allclose(wt[(1,)].translation, (0, -127.5, 0), atol=1e-9)
    np.testing.assert_allclose(
        wt[(0,)].rotation, legacy_rotation((0, 0, 1), 90), atol=1e-12
    )


def test_off_axis_point_moves_as_predicted() -> None:
    m = interpret(GATELAB)
    pt = np.array([0.0, 5.0, 0.0])
    a0 = next(a for a in apertures(m, OV30, 0.0) if a.head == 0)
    p0 = project_point(m, pt, a0, OV30, 0.0)
    # pinhole at x 30, crystal mid-plane x 120: M = 3, inverted image
    assert p0.magnification == pytest.approx(3.0)
    assert p0.head_yz_mm == pytest.approx((-15.0, 0.0))
    assert p0.col == pytest.approx((79.2 - 15.0) / 2.2)
    assert p0.row == pytest.approx(36.0)
    # after +90 deg the point lies on the head-0 axis at 25 mm from the pinhole
    a90 = next(a for a in apertures(m, OV30, 90.0) if a.head == 0)
    p90 = project_point(m, pt, a90, OV30, 90.0)
    assert p90.magnification == pytest.approx(90.0 / 25.0)
    assert (p90.row, p90.col) == pytest.approx((36.0, 36.0))
    # equivalence: rotating the heads by +t = rotating the object by -t
    for t in (6.0, 47.0, 180.0, 354.0):
        rz = legacy_rotation((0, 0, 1), -t)
        for h in (0, 1):
            at = next(a for a in apertures(m, OV30, t) if a.head == h)
            a_0 = next(a for a in apertures(m, OV30, 0.0) if a.head == h)
            q = project_point(m, pt, at, OV30, t)
            r = project_point(m, rz @ pt, a_0, OV30, 0.0)
            assert (q.row, q.col) == pytest.approx((r.row, r.col), abs=1e-9)
