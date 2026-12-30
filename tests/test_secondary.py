"""Test the delay, direction and isolation of the secondary motion."""

from copy import deepcopy
from itertools import pairwise

import pytest

from live2d_maimai.backend.config import Movement
from live2d_maimai.backend.dynamics import shoulder_chain
from live2d_maimai.backend.motion import expression
from live2d_maimai.backend.secondary import costume_motion


def idle():
    return [(k / 30, 0, 0, 0j, 0, 0, 0, 0, 0, 0, 0) for k in range(151)]


def test_shoulder_anticipates_high_hand_and_respects_low_anchor():
    ready = idle()
    support = [(0, 0)] * len(ready)
    rise = [(0, 0j), (1.7, 0j), (2, -0.94j), (2.5, -0.94j), (3, 0j), (5, 0j)]
    # Start and end on either side of the rim. Both hands at the
    # centre already require a little shoulder travel across the chest.
    side = 0.75 + 0.12j
    paths = [[(t, z - side.conjugate()) for t, z in rise], [(0, side), (5, side)]]
    shoulder_chain(ready, paths, support, 0)
    assert ready == idle()
    shoulder_chain(ready, paths, support, 1)
    assert max(p[9] for p in ready[48:60]) > ready[69][9] > 1
    assert min(p[9] for p in ready[82:94]) < -0.1
    assert max(abs(p[9]) for p in ready) < 9.5
    assert all(q[:9] == r[:9] and q[10] == 0 for q, r in zip(ready, idle()))
    assert ready[0][1:] == ready[-1][1:]
    held = idle()
    shoulder_chain(held, paths, [(1, 0)] * len(held), 1)
    assert max(abs(p[9]) for p in held) < 0.26


def test_turn_and_rise_move_shoulders_in_opposite_and_common_directions():
    for attr, opposite in [(6, True), (2, False)]:
        stage = [list(row) for row in idle()]
        for k in range(50, 100):
            stage[k][attr] = 6 if opposite else -5
        paths = [[(0, p), (5, p)] for p in (-0.75 + 0.12j, 0.75 + 0.12j)]
        shoulder_chain(stage, paths, [(0, 0)] * len(stage), 1)
        assert abs(stage[49][9]) > 0.5
        assert stage[49][9] == pytest.approx(stage[49][10] * (-1 if opposite else 1))
        assert stage[100][9] * stage[49][9] < 0


@pytest.mark.parametrize("field", (1, 2, 6, 7, 9, 10))
def test_attachment_inertia_does_not_move_the_bones_or_face(field):
    stage = [list(q) for q in idle()]
    for k in range(43, 62):
        stage[k][field] = -6 if field == 2 else 6
    faces = list(expression(stage, 5))
    original = deepcopy(faces)
    costume_motion(stage, faces)
    rest = list(expression(idle(), 5))
    costume_motion(idle(), rest)
    for (_, p), (_, source) in zip(faces, original):
        assert all(
            p[k] == v
            for k, v in source.items()
            if not k.startswith(("ParamHair", "ParamSkirt"))
        )
        assert not any(
            k.startswith(("ParamArm", "ParamHand", "ParamShoulder")) for k in p
        )
    peak = lambda key: max(abs(p[key]) for t, p in faces)
    if field == 2:
        assert peak("ParamHuwaControl") > 0.3
        assert peak("ParamHairHuwa2") > 0.10
        assert peak("ParamBodySwingB") > 0.15
    else:
        assert peak("ParamHairSideA") > 0.015
        assert peak("ParamBodySwingE") > 0.015
    for key in (
        "ParamHairFront",
        "ParamHairBackA",
        "ParamHairHuwa2",
        "ParamBodySwingC",
        "ParamHeadSwingB",
        "ParamHuwaControl",
    ):
        values = [p[key] for _, p in faces]
        assert values[0] == values[-1] == 0
        assert max(map(abs, values)) <= 0.55
        assert max(abs(b - a) for a, b in pairwise(values)) < 0.84
        assert abs(values[135] - rest[135][1][key]) < 0.002


def test_gain_and_supported_channels_control_the_costume():
    rows = [list(row) for row in idle()]
    for p in rows[45:70]:
        p[1] = 3
    a = list(expression(rows, 5))
    b = deepcopy(a)
    limited = {"ParamHairSide", "ParamHairBack", "ParamBodySwingA"}
    costume_motion(rows, a, Movement(hair_swing=0), limited)
    costume_motion(rows, b, Movement(accessory_swing=0), limited)
    assert a[45][1]["ParamHairSide"] == 0
    assert b[45][1]["ParamHairSide"] < 0
    assert a[45][1]["ParamBodySwingA"] < 0
    assert b[45][1]["ParamBodySwingA"] == 0
    assert not any("ParamHuwaControl" in p for _, p in a)
