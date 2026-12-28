"""Generation of the configured unit rigs, including the bare-model path."""

from cmath import phase, rect
from math import cos, pi, radians, sin

import pytest

from live2d_maimai.backend.articulation import project_forearm
from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.config import Config
from live2d_maimai.backend.dynamics import attacks, drive, focus_track
from live2d_maimai.backend.ik import probe
from live2d_maimai.backend.plan import Task, impact_offset
from live2d_maimai.backend.unit import UnitArm


@pytest.fixture(
    scope="module", params=["v2_15nene_unit", "15nene_unit", "v2_14emu_unit"]
)
def unit(request):
    config = Config.read()
    if (
        not config.model_path(request.param).exists()
        and request.param == "v2_14emu_unit"
    ):
        pytest.skip("Optional reference model absent")
    model, rig = probe(request.param, config)
    return rig, config.for_rig(rig, model)


def test_native_circle_is_a_uniform_view_change(unit):
    _, cfg = unit
    cam = cfg.cabinet
    plane = cam.native
    assert plane.radius == pytest.approx(
        cfg.radius * cam.body_scale / cfg.scale, abs=1e-9
    )
    assert plane.center_y == pytest.approx(
        cam.body_origin_y + (cfg.center[1] - cfg.origin_y) * cam.body_scale / cfg.scale
    )


@pytest.mark.parametrize("side", [0, 1])
def test_five_axis_solve_with_wrist_and_finger_changes(unit, side):
    rig, cfg = unit
    arm = UnitArm(rig, side, cfg)
    points = [(i / 60, rect(1, pi * i / 60)) for i in range(121)]
    arm.prepare(points, 2)
    previous = None
    for t, pos in points:
        finger = 5 * cos(t * 8)
        wrist = -4 + 4 * sin(t * 7)
        u, v, w, a, b = arm.pose(pos, t, wrist, finger)
        assert w == wrist and 0 <= a <= 40 and 0 <= b <= 20
        # Reconstruct the forward position by composing the measured local
        # vectors and rotations, including both slopes of the shortening axis.
        upper = arm.upper + arm.stride * a / 40
        long, mid, short = arm.lower(wrist, finger)
        lower = (
            long + (mid - long) * b / arm.knot
            if b <= arm.knot
            else mid + (short - mid) * (b - arm.knot) / (20 - arm.knot)
        )
        turn = radians(u if u >= 0 else u * 0.9)
        elbow = upper * rect(1, turn)
        flex = radians(4 * min(60, v) + max(0, v - 60) * 8 / 3)
        assert abs(elbow + lower * rect(1, turn - flex) - arm.relative(pos)) < 0.04
        if previous is not None:
            assert abs(phase(elbow / previous)) < radians(12)
        previous = elbow


def test_projected_bones_preserve_length_and_wrist(unit):
    rig, cfg = unit
    cam = cfg.cabinet
    hand = rig["unit"][0]["hand_length"]
    for delta, direction, lift in [
        (160 + 380j, -1.5, 0),
        (-220 - 160j, -1.4, 0.68),
        (180 - 140j, -1, 1),
    ]:
        bend = -0.09
        length, aim = project_forearm(delta, lift, direction, bend, hand, cam)
        depth = cam.reach_depth * (1 - 0.14 * lift)
        wrist = delta - rect(
            hand * cam.hand_scale / (1 + (cam.reach_depth - depth) / 1150), aim + bend
        )
        elbow = wrist - rect(length, aim)
        assert length >= cam.forearm_length * 0.04
        z = (cam.forearm_length**2 - length**2) ** 0.5
        assert (
            min(
                abs(abs(elbow) ** 2 + (depth + h) ** 2 - cam.upper_length**2)
                for h in (z, -z)
            )
            < 1e-5
        )


def test_attack_preparation_does_not_move_contacts():
    _, notes = parse("&first=2\n&inote_5=(150){4}1b,1,1,")
    first = Task.tap(2, -1j, 2)
    next_hit = Task.tap(2.4, -1j, 2.4)
    wheel = Task.tap(2.8, -1j, 2.8)
    wheel.wheel = True
    tasks = [first, next_hit, wheel]
    attacks([tasks, []], notes)
    assert first.attack > next_hit.attack > 0 and not wheel.attack
    assert impact_offset(0, 0.4, first.attack) == 0
    assert (
        impact_offset(-0.01, 0.4, first.attack)
        < 0
        < impact_offset(0.01, 0.4, first.attack)
    )
    assert impact_offset(0.1, 0.4, first.attack) < 0
    assert impact_offset(0.01, 0.075, first.attack) == 0
    signals = drive([first], [(0, 0j), (4, 0j)], 0, 4)
    peak = lambda a: max(range(len(a)), key=a.__getitem__)
    assert peak(signals.shoulder) < peak(signals.arm) < peak(signals.fingers) <= 120
    assert 120 <= peak(signals.wrist) < 126
    assert all(v[0] == v[-1] == 0 for v in vars(signals).values())


def test_gaze_leads_head_and_blink_avoids_high_effort():
    stage = [
        (i / 30, 0, 0, complex(i == 120), int(104 <= i <= 135), 0) for i in range(200)
    ]
    eyes, head, blink = zip(*focus_track(stage))
    assert eyes.index(max(eyes, key=abs)) < head.index(max(head, key=abs)) < 120
    assert max(blink) == 1 and max(blink[104:136]) == 0


def test_rounded_duration_uses_the_last_pose_once(unit):
    from live2d_maimai.backend.plan import frames

    rig, cfg = unit
    arm = UnitArm(rig, 0, cfg)
    for duration, k in ((3.8666667, 232), (3.86667, 233), (3.8666666, 232)):
        times = [0, *frames(0, duration), duration]
        arm.prepare(((t, 0j) for t in times), duration)
        assert len(arm.bounds) == k + 1
        assert len(arm.angles) == len(times)
