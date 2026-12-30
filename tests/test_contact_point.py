"""Finger pressure, plate calibration and physical depth of a key press."""

from cmath import rect
from math import radians, sqrt

import pytest
from pydantic import ValidationError

from live2d_maimai.backend.articulation import (
    Projection,
    finger_weight,
    project_forearm,
)
from live2d_maimai.backend.config import Binding, Config
from live2d_maimai.backend.contact_point import grip
from live2d_maimai.backend.plan import PoseError, Task
from live2d_maimai.backend.pressure import project


def test_binding_and_fallback_are_per_model():
    cfg = Config.read()
    data = cfg.arms[0].model_dump()
    for bad in (-1, data["vertex"], data["vertices"]):
        with pytest.raises(ValidationError, match="middle_vertex|middle finger"):
            Binding.model_validate({**data, "middle_vertex": bad})

    unit = {"middle": [[1]], "offsets": [[1, 0]]}
    rig = {
        "unit": [unit, unit],
        "ranges": {
            f"ParamArm{hand}{axis}": limits
            for hand in "RL"
            for axis, limits in ((7, [-10, 0, 10]), (8, [-40, 0, 40]))
        },
    }
    plane = cfg.for_model(cfg.model).cabinet.native
    middle = cfg.for_rig(rig, cfg.model)
    assert middle.button_contact == "middle"
    assert middle.cabinet.native.center_y == plane.middle_center_y
    old = cfg.model_dump(exclude={"button_contact"})
    palm = Config.model_validate(old).for_rig(rig, cfg.model)
    assert palm.button_contact == "palm"
    assert palm.cabinet.native.center_y == plane.center_y
    assert palm.center == middle.center and palm.radius == middle.radius
    assert cfg.for_model(cfg.model).cabinet.native == plane
    for missing in (None, [unit], [unit, {}]):
        assert cfg.for_rig({**rig, "unit": missing}, cfg.model).button_contact == "palm"


def test_repeated_buttons_hold_one_grip_across_subframes():
    a = 0.303
    b = a + 0.09375
    c = b + 0.3913
    g = grip([(a, a, "tap"), (b, c, "tap")], 1.3, None)
    assert finger_weight(g(0)) == finger_weight(g(1.3)) == 0
    assert all(finger_weight(g(a + (c - a) * j / 500)) == 1 for j in range(501))
    assert finger_weight(-6) == 0.5


def test_landing_on_a_rail_releases_the_palm_without_moving_either_press():
    t = 1.0123
    q = Task.tap(t, 0, t)
    q.broad = True
    q.end = t + 0.18
    track = [(t, t, "tap"), (t, q.end, "touch"), (t + 0.215, t + 0.43, "tap")]
    g = grip(track, 2, None, [q])
    assert finger_weight(g(t)) == 1
    assert 0 < finger_weight(g(t + 1 / 120)) < 1
    assert finger_weight(g(t + 1 / 60)) == 0
    assert g(t + 0.09) > 5
    assert all(finger_weight(g(t + u)) == 1 for u in (0.215, 0.3, 0.43))
    # Two adjacent rails need clearance, even when marked as broad contacts.
    q.ownership = ((t, q.end, 0, "1-4"),)
    assert grip(track, 2, None, [q])(t + 0.09) <= 0


@pytest.mark.parametrize("weight", (0.0, 0.4, 1.0))
def test_solve_keeps_the_upper_arm_on_its_sphere_with_an_inclined_hand(weight):
    cfg = Config.read()
    cam = cfg.for_model(cfg.model).cabinet
    vector = 0.026 + (0.054 + 0.007j) * weight
    row = Projection(1.0, 5 + 252j, 0.10, -25, -0.06, vector, weight)
    [(length, angle)] = project([row], cam, 0)
    if not weight:
        s, a = project_forearm(
            row.delta, row.lift, radians(row.bearing), row.bend, abs(vector), cam
        )
        assert (length, radians(angle)) == pytest.approx((s, a))
    else:
        assert angle < row.bearing
    # Independently reconstruct from the camera tilt and the upper joint.
    assert 0 < length < cam.forearm_length
    size = cam.hand_scale / (1 + 0.14 * row.lift * cam.reach_depth / 1150)
    tilt = 0.56 * weight * (1 - length / cam.forearm_length)
    palm = complex(vector.real * (1 - tilt), vector.imag * (1 - tilt * 0.18))
    wrist = row.delta - palm * rect(size, radians(angle) + row.bend)
    elbow = wrist - rect(length, radians(angle))
    dz = cam.reach_depth * (1 - 0.14 * row.lift) - 0.16 * weight * cam.forearm_length
    depth = dz - sqrt(cam.forearm_length**2 - length**2)
    assert abs(complex(abs(elbow), depth)) == pytest.approx(cam.upper_length, abs=0.012)


def test_unreachable_button_reports_the_side_and_time():
    cfg = Config.read()
    cam = cfg.for_model(cfg.model).cabinet
    row = Projection(1.125, 2300j, 0, -12, -0.06, 0.08, 1)
    with pytest.raises(PoseError, match="1.125") as caught:
        project([row], cam, 1)
    assert caught.value.side == 1
