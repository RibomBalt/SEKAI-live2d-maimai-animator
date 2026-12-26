"""Rhythm, ownership and speed of coordinated rim passages."""

from cmath import phase
from itertools import pairwise
from math import ceil, floor
from statistics import mean

import pytest

from live2d_maimai.backend.articulation import retraction
from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.clearance import coordinate
from live2d_maimai.backend.geometry import key
from live2d_maimai.backend.phrasing import beat, trill_bridges
from live2d_maimai.backend.plan import schedule
from live2d_maimai.backend.sweeps import accented_runs, rail_pickups


def score(tokens, div=16):
    return parse(f"&first=1\n&inote_5=(177.6){{{div}}}{','.join(tokens)},E")[1]


def actual(arms):
    return {
        (q.stamp, q.first): h
        for h, tasks in enumerate(arms)
        for q in tasks
        if q.stamp is not None
    }


def assert_rotation(path, start, end, direction):
    positions = {
        round(t * 60): z for t, z in path if abs(t * 60 - round(t * 60)) < 1e-5
    }
    frames = [positions[i] for i in range(ceil(start * 60), floor(end * 60) + 1)]
    assert len(frames) > 8
    assert all(abs(abs(z) - 1) < 0.005 for z in frames)
    steps = [phase(b / a) * direction for a, b in pairwise(frames)]
    assert min(steps) > 0.70 * mean(steps)
    assert max(steps) < 1.24 * mean(steps)


@pytest.mark.parametrize(
    "digits", ["141424243434444454647484", "858575756565555545352515"]
)
def test_trill_keeps_the_same_two_pulses_through_unison(digits):
    notes = score(digits)
    [phrase] = trill_bridges(notes)
    assert len(phrase) == len(notes)
    arms = schedule(notes, 4)
    hands = actual(arms)
    strikes = [hands[beat(n.start), n.path[0][1]] for n in notes]
    assert all(h != k for h, k in pairwise(strikes))
    # The middle five contacts stay on the authored button. Check both
    # the release in depth and the lateral room made for the next hand.
    paths, _ = coordinate(arms, 340, stabilize_elbows=True)
    for tasks, path in zip(arms, paths):
        lift = dict(retraction(tasks))
        hits = [q for q in tasks if q.unison]
        assert len(hits) in (2, 3)
        for q in hits:
            assert lift[q.start] == 0
            assert dict(path)[q.start] == q.first
        for a, b in pairwise(hits):
            mid = (a.end + b.start) / 2
            assert lift[mid] > 0.7
            assert abs(dict(path)[mid] - a.first) * 340 > 100


@pytest.mark.parametrize(
    "text",
    ["44444444", "14144444", "141444454", "141444,,454", "14,1444454", "14144444,54"],
)
def test_no_bridge_on_a_rest_or_missing_counterbeat(text):
    notes = score("" if s == "," else s for s in text)
    assert not list(trill_bridges(notes))


@pytest.mark.parametrize("start,direction,grace", [(1, 1, False), (8, -1, True)])
def test_steady_wheel_and_off_grid_accent(start, direction, grace):
    tokens = [""] * 49
    for i in range(25):
        k = (start - 1 + direction * i) % 8 + 1
        tokens[2 * i] = str(k)
        if i % 12 == 0:
            opposite = (k + 3) % 8 + 1
            tokens[2 * i] += f"/{opposite}b"
            if grace and i < 24:
                tokens[2 * i + 3] = f"{opposite}h[1:0]"
    notes = score(tokens, 48)
    original = [n.export() for n in notes]
    [run] = accented_runs(notes)
    assert len(run) == 25
    arms = schedule(notes, 4)
    hands = actual(arms)
    wheel = {(t, key(k)) for t, k in run}
    [owner] = {hands[point] for point in wheel}
    assert len(hands) == len(notes)
    assert all(h == 1 - owner for point, h in hands.items() if point not in wheel)
    paths, _ = coordinate(arms, 340, stabilize_elbows=True)
    assert_rotation(paths[owner], run[0][0], run[-1][0], direction)
    assert [n.export() for n in notes] == original


def test_sweep_changes_hands_only_on_the_reversing_chord():
    tokens = [
        "1/5b",
        "2",
        "3",
        "4",
        "5",
        "6",
        "7",
        "8",
        "1",
        "2/6b",
        "3",
        "4",
        "5",
        "6",
        "7",
        "8",
        "1",
        "2",
        "3/6b",
        "5",
        "4",
        "3",
        "2",
        "1",
        "8b/Cf",
    ]
    notes = score(tokens, 24)
    first, reverse = accented_runs(notes)
    assert first[-1][0] == reverse[0][0]
    assert reverse[-1][1] == 8
    hands = actual(schedule(notes, 4))
    [left] = {hands[t, key(k)] for t, k in first}
    [right] = {hands[t, key(k)] for t, k in reverse}
    assert left != right


@pytest.mark.parametrize(
    "star,buttons,direction", [("5b<8", "1234", 1), ("1b<6", "5432", -1)]
)
def test_slide_arm_keeps_turning_through_the_repeated_lane(star, buttons, direction):
    notes = score([f"{star}[32:3]", *([""] * 7), *buttons, *buttons, "1/5"], 32)
    [(rail, run)] = rail_pickups(notes)
    arms = schedule(notes, 3)
    [owner] = [h for h, tasks in enumerate(arms) if any(q.note is rail for q in tasks)]
    hands = actual(arms)
    assert [hands[t, key(k)] for t, k in run] == [1 - owner] * 4 + [owner] * 5
    paths, _ = coordinate(arms, 340, stabilize_elbows=True)
    assert_rotation(paths[owner], rail.start, run[-1][0], direction)


@pytest.mark.parametrize("token", ["5-8[32:3]", "5<8[32:4]", "5<6[32:3]"])
def test_pickups_require_matching_shape_clock_and_direction(token):
    notes = score([token, *([""] * 7), *"12341234", "1/5"], 32)
    assert not list(rail_pickups(notes))
