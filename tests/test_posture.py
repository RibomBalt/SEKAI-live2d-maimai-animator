"""Sustained contact geometry and transfer of weight across the cabinet."""

from itertools import pairwise

import pytest

from live2d_maimai.backend.geometry import key
from live2d_maimai.backend.plan import Task
from live2d_maimai.backend.posture import align_shoulders, diagonal_phrases


def contacts(chords):
    return [[Task.tap(t, key(pair[h]), t) for t, pair in chords] for h in (0, 1)]


def stage():
    return [(k / 30, 0, 0, 0j, 0, 0, 0, 0, 0, 0, 0) for k in range(181)]


def test_alternating_launches_share_a_stance_until_the_mirror_phrase():
    # ウミユリ海底譚 106.25s. A level slide tail and tap can fall
    # between the diagonal pairs and should neither cancel nor flip them.
    chords = [
        (1.0, (7, 8)),
        (1.5, (7, 8)),
        (1.75, (4, 1)),
        (2.0, (7, 8)),
        (2.25, (6, 3)),
        (2.5, (7, 8)),
        (3.0, (1, 2)),
        (3.25, (8, 5)),
        (3.5, (1, 2)),
        (4.0, (1, 2)),
        (4.5, (1, 2)),
    ]
    arms = contacts(chords)
    expected = [(1.0, 2.5, -1.0), (3.0, 4.5, 1.0)]
    for order in (arms, arms[::-1]):
        phrases = list(diagonal_phrases(order))
        assert len(phrases) == 2
        for a, b in zip(phrases, expected, strict=True):
            assert a == pytest.approx(b)
        poses = stage()
        align_shoulders(poses, order, 1)
        assert -5.4 < poses[22][1] < 0
        assert all(q[1] < -5 and q[9] < q[10] for q in poses[31:73])
        assert all(q[1] > 5 and q[9] > q[10] for q in poses[91:133])
        assert all(x[1] <= y[1] for x, y in pairwise(poses[75:91]))
        assert max(abs(x[1] - y[1]) for x, y in pairwise(poses)) < 1.5
        assert poses[0] == stage()[0] and poses[-1] == stage()[-1]
        assert max(q[2] for q in poses) <= 0


def test_axis_is_quiet_on_single_hits_and_quickly_reversing_pairs():
    for chords in (
        [(1, (7, 8))],
        [(1 + i * 0.04, (7, 8)) for i in range(8)],
        [(1 + i * 0.25, (7, 8) if i % 2 else (1, 2)) for i in range(10)],
    ):
        assert not list(diagonal_phrases(contacts(chords)))
    arms = contacts([(t, (7, 8)) for t in (1, 1.5, 2, 2.5)])
    poses = stage()
    align_shoulders(poses, arms, 0)
    assert poses == stage()
    align_shoulders(poses, [arms[0], []], 1)
    assert poses == stage()


@pytest.mark.parametrize("pair, far, sign", [((1, 2), 6, 1), ((7, 8), 3, -1)])
def test_rejoin_diagonal_after_a_shared_tail_on_the_far_rim(pair, far, sign):
    # The hands meet on the opposite side between otherwise consistent
    # diagonals. Follow that reach before resuming the original stance.
    chords = [(t, pair) for t in (1, 1.5, 2, 2.5, 3, 3.5)]
    away = stage()
    arms = contacts([*chords[:3], (2.25, (far, far)), *chords[3:]])
    align_shoulders(away, arms, 1)
    assert sign * away[48][1] > 5
    assert sign * away[64][1] < sign * away[60][1] < sign * away[56][1]
    assert abs(away[68][1]) < 0.02
    assert sign * away[91][1] > 5
    assert max(abs(x[1] - y[1]) for x, y in pairwise(away)) < 1.2
    # A convergence *towards* the active side does not reverse that tilt.
    same = stage()
    align_shoulders(
        same, contacts([*chords[:3], (2.25, (9 - far, 9 - far)), *chords[3:]]), 1
    )
    assert sign * same[68][1] > 5
