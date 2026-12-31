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
from live2d_maimai.backend.dynamics import support_buttons
from live2d_maimai.backend.geometry import key
from live2d_maimai.backend.plan import PoseError, Task
from live2d_maimai.backend.posture import limit_reach
from live2d_maimai.backend.pressure import cone, project, reach, settle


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
def test_elbow_stays_on_the_upper_arm_sphere_with_a_rigid_glove(weight):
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
    # Reconstruct from the full-size wrist-to-pad vector in the camera.
    assert 0 < length < cam.forearm_length
    size = cam.hand_scale / (1 + 0.14 * row.lift * cam.reach_depth / 1150)
    wrist = row.delta - vector * rect(size, radians(angle) + row.bend)
    elbow = wrist - rect(length, radians(angle))
    dz = cam.reach_depth * (1 - 0.14 * row.lift) - 0.16 * weight * cam.forearm_length
    depth = dz - sqrt(cam.forearm_length**2 - length**2)
    assert abs(complex(abs(elbow), depth)) == pytest.approx(cam.upper_length, abs=0.012)


def test_cross_body_reach_retains_both_sectors_at_the_angular_seam():
    cfg = Config.read()
    cam = cfg.for_model(cfg.model).cabinet
    row = Projection(0, -260, 0, -25, -0.06, 0.08, 1)
    negative, positive = cone(row, reach(row, cam), cam, reserve=True)
    assert negative[0] == -145 and negative[1] < 0
    assert positive[0] > 0 and positive[1] == 55


def test_wifi_approach_leaves_the_preceding_touch_grip_locked():
    rows = [Projection(i / 120, 150j, 0, 0, 0, 0.026, 0) for i in range(9)]
    angles = [0.0] * 8 + [-60.0]
    settle(rows, angles, [(0, 2 / 120)])
    assert angles[:3] == [0, 0, 0]
    assert angles[-1] == -60
    assert angles[3:] == pytest.approx([-10, -20, -30, -40, -50, -60])


def test_finger_reach_preserves_a_turn_limited_by_a_palm_at_a_subframe():
    class ShortArm:
        def compensate(self, point, lean, y):
            return point + lean

        def can_reach(self, target, spread):
            return abs(target) <= (8 if spread < -8 else 2)

    stage = [(i / 30, 5, -3, 0j, 1, 0) for i in range(31)]
    t = 0.513
    points = [[(t, 2)]]
    assert limit_reach(stage, points, [ShortArm()])[15][1] == 0
    assert (
        limit_reach(stage, points, [ShortArm()], [lambda u: -9 if u == t else 0])
        == stage
    )


@pytest.mark.parametrize("side,button", [(0, 5), (1, 4)])
def test_low_rapid_presses_share_one_crouch_and_lower_the_striking_shoulder(
    side, button
):
    stage = [(i / 30, 0, -1, 0j, 1, 0, 0, 0, 0, 0, 0) for i in range(91)]
    tracks = [[], []]
    tracks[side] = [(t, t, "tap") for t in (1.0, 1.1, 1.2)]
    tracks[1 - side] = [(1.0, 1.2, "touch")]
    paths = [[(0, key(button)), (3, key(button))] for _ in tracks]
    support_buttons(stage, tracks, paths, 1)
    assert stage[0][1:] == stage[-1][1:]
    assert stage[24][2] < stage[0][2]
    assert max(row[2] for row in stage[30:37]) < -3.6
    assert stage[33][9 + side] < -2.6
    assert stage[33][10 - side] == 0
    assert stage[48][2] > stage[36][2]


def test_unreachable_button_reports_the_side_and_time():
    cfg = Config.read()
    cam = cfg.for_model(cfg.model).cabinet
    row = Projection(1.125, 2300j, 0, -12, -0.06, 0.08, 1)
    with pytest.raises(PoseError, match="1.125") as caught:
        project([row], cam, 1)
    assert caught.value.side == 1


def test_free_hand_prepares_for_a_crossed_sweep_without_overriding_touch():
    track = [(0.40, 0.62, "touch"), (1.4, 1.4, "tap")]
    ready = grip(track, 2.0, None, ready=[(0.35, 1.4)])
    assert finger_weight(ready(0.52)) == 0
    assert finger_weight(ready(0.97)) == 1
    assert finger_weight(ready(1.4)) == 1
    assert finger_weight(ready(1.96)) == 0


@pytest.mark.parametrize("shift", [-75, 60])
def test_shoulder_depth_does_not_change_glove_geometry(shift):
    cfg = Config.read()
    cam = cfg.for_model(cfg.model).cabinet
    row = Projection(1.0, 260 - 86j, 0.1, -82, -0.06, 0.080 + 0.007j, 1)
    depth, vector = reach(row, cam)
    turned = row._replace(shoulder_shift=shift)
    assert reach(turned, cam) == pytest.approx((depth + shift, vector))
    [(length, angle)] = project([turned], cam, 0)
    assert angle == row.bearing
    elbow = row.delta - (vector + length) * rect(1, radians(angle))
    dz = depth + shift - sqrt(cam.forearm_length**2 - length**2)
    assert abs(complex(abs(elbow), dz)) == pytest.approx(cam.upper_length, abs=0.02)
