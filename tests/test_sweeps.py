from cmath import phase
from itertools import pairwise
from math import pi

import pytest

from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.clearance import coordinate, stagger_elbows, wind_up
from live2d_maimai.backend.config import Movement
from live2d_maimai.backend.geometry import key
from live2d_maimai.backend.plan import Task, arrange, exposures, samples
from live2d_maimai.backend.sweeps import (
    accents,
    full_turns,
    opposing,
    ring_groups,
    turn_body,
    wheel_runs,
)
from live2d_maimai.backend.touch import palm_offset, touch_jobs, touch_strokes
from live2d_maimai.backend.verify import assess, checkpoints, surface_requests, ticks


def score(body, div=16, first=1):
    return parse(f"&first={first}\n&inote_5=(168){{{div}}}{body},E")[1]


@pytest.mark.parametrize("order", ["18765432", "81234567"])
def test_wide_touch_sweep_preserves_each_sensor_and_one_angular_rate(order):
    notes = score(",".join(["E" + order[0], *(f"B{k}/E{k}" for k in order[1:])]))
    snapshot = [n.export() for n in notes]
    [stroke] = touch_strokes(notes, 340)
    assert len(stroke.sensors) == 15
    assert stroke.guide.kind == "wide_arc"
    assert len(touch_jobs(notes, 340)) == 1
    arms, _ = arrange(notes, 4, touch_offset_px=(14, 10))
    [(h, task)] = [(h, q) for h, arm in enumerate(arms) for q in arm if not q.idle]
    offset = palm_offset(h, (14, 10), 340)
    assert task.first == pytest.approx(stroke.guide.path[0][1] + offset)
    assert task.last == pytest.approx(stroke.guide.path[-1][1] + offset)
    z = task.first - offset
    for (a, x), (b, y) in pairwise(task.note.path):
        assert abs(y - offset) == pytest.approx(abs(z), abs=1e-8)
        assert phase((y - offset) / (x - offset)) / (b - a) == pytest.approx(
            (1 if order[0] == "8" else -1) * pi / 4 / (60 / 168 / 4)
        )
    assert [n.export() for n in notes] == snapshot


def test_only_neighbouring_be_pairs_and_regular_arcs_are_joined():
    assert not list(touch_strokes(score("B8/E2,B4/E2,C/B5/E5,E2"), 340))
    assert not list(touch_strokes(score("E3,E4,E5,E4,E3"), 340))
    assert not list(touch_strokes(score("E2,E3,,E4,E5"), 340))
    assert not list(touch_strokes(score("E2,E3,E4,E5", div=4), 340))
    assert not list(touch_strokes(score("B3/E3"), 440))
    [a, b] = touch_strokes(score("B4/B8/E8/E4"), 340)
    assert all(len(arc.sensors) == 2 for arc in [a, b])
    [plain] = touch_strokes(score("E3,E4,E5,E6"), 340)
    assert plain.guide.kind == "touch_arc"


def test_independent_surface_check_cannot_borrow_the_idle_hand():
    notes = score("E1,B8/E8,E7/B7,E6/B6")
    config = {"center": [960, 598], "radius": 340}
    [stroke] = touch_strokes(notes, 340)
    guide = stroke.guide
    times = sorted(
        set(ticks(0.9, 1.4, 60) + checkpoints(guide) + [n.start for n in notes])
    )
    actual = {t: (complex(960, 598) + 340 * guide.at(t), 0j) for t in times}
    masks = []
    for request in surface_requests(notes, config):
        for index, *_ in request["targets"]:
            masks.append([index, request["time"], 0, 0])
    result, records = assess(notes, config, times, actual, {"touches": masks})
    assert not result["misses"]
    assert {r["hand"] for r in records} == {"R"}
    assert max(r["palm_center_px"] for r in records) > 24
    for sample in masks:
        if sample[0] == 3:
            sample[2] = 25
    result, _ = assess(notes, config, times, actual, {"touches": masks})
    assert len(result["misses"]) == 1
    assert len(result["frame60_misses"]) == 1
    assert len(assess(notes, config, times, actual)[0]["misses"]) == len(notes)


def test_jack_visibility_checks_the_unrounded_time_and_its_exposure():
    notes = score("8,8,8,8", div=32, first=1.01234567)
    requests = surface_requests(notes, {"center": [960, 598], "radius": 340})
    actual = {(q["time"], q["strike"]) for q in requests}
    for i, n in enumerate(notes):
        assert (n.start, i % 2) in actual
        assert (round(n.start * 60) / 60, i % 2) in actual


@pytest.mark.parametrize("phase0", [0, 3 / 7, 5 / 7, 11 / 14, 6 / 7, 13 / 14])
@pytest.mark.parametrize("order", ["1234", "8765"])
def test_roll_keeps_key_times_and_adjacent_frames_on_the_same_circle(phase0, order):
    run = []
    for j, k in enumerate(order):
        t = 1 + phase0 / 60 + j * 5 / 168
        run.append(Task.tap(t, key(k), t))
    frames = exposures(run, stabilize_elbows=True)
    path = dict(samples(run, 0, targets=frames))
    assert all(path[q.start] == q.first for q in run)
    assert all(abs(v) == pytest.approx(1, abs=1e-7) for v in path.values())
    for t, v in path.items():
        k = round(t * 60)
        if abs(k - t * 60) < 1e-6 and k in frames:
            assert abs(v - frames[k]) * 340 <= 20.501
    turns = [phase(b / a) for a, b in pairwise(path.values())]
    assert all(turn * (1 if order == "1234" else -1) >= -1e-6 for turn in turns)


def test_opposite_lanes_remain_continuous_through_a_crossover():
    notes = score("6/2,5/1,4/8,3/7,2/6,1/5,8/4,7,6,5,4,3,2", div=24)
    runs = wheel_runs(list(ring_groups(notes)))
    assert {len(r.keys) for r in runs} == {7, 13}
    arms, _ = arrange(notes, 3)
    assert {sum(not q.idle for q in arm) for arm in arms} == {7, 13}
    for arm in arms:
        for a, b in pairwise(q for q in arm if not q.idle):
            assert phase(b.first / a.first) == pytest.approx(-pi / 4)


@pytest.mark.parametrize(("first", "direction"), [(3, 1), (2, -1)])
def test_full_turn_unwinds_at_midpoint_without_moving_contacts(first, direction):
    other = first + 4
    row = ",".join(
        f"{(first - 1 + i * direction) % 8 + 1}/{(other - 1 + i * direction) % 8 + 1}"
        for i in range(9)
    )
    notes = score(f"{first}h[8:3]/{other}h[8:3],,,,,,,,,,,,,,,,{row},,,,,,,,7", div=32)
    arms, _ = arrange(notes, 3)
    paths, _ = coordinate(arms, 340, stabilize_elbows=True)
    before = [dict(path) for path in paths]
    [turn] = wind_up(notes, arms, paths)
    assert turn.direction == direction
    for h, arm in enumerate(arms):
        lane = [q for q in arm if q.stamp and turn.start <= q.stamp <= turn.end]
        assert len(lane) == 9
        assert lane[4].first == pytest.approx((2 * h - 1) * key(first))
        after = dict(paths[h])
        assert before[h] != after
        for q in arm:
            for t in (q.start, q.end):
                if t in before[h]:
                    assert after[t] == before[h][t]
    axes = [({8: [(turn.start, 0), (turn.end, 0)]}, None) for h in range(2)]
    stagger_elbows([turn], axes, paths)
    high, low = (a[8] for a, _ in axes[::direction])
    assert high[-1][1] > 0 > low[-1][1]
    assert 15 < high[-1][1] * 2.5 - 45 < 30
    assert not list(full_turns(notes, 0.035))
    stage = [(k / 30, 0, -4, 0j, 1, 0, 0, 0, 0, 0, 0) for k in range(91)]
    turn_body(stage, [turn], Movement())
    before = stage[round((turn.start - 0.06) * 30)]
    middle = stage[round((turn.start + turn.end) * 15)]
    finish = stage[round(turn.end * 30)]
    assert before[6] * direction < -7 and finish[6] * direction > 7
    assert before[2] > middle[2] < finish[2]
    assert all(p[1] * p[7] < 0 for p in [before, finish])
    assert stage[0][1:] == stage[-1][1:]
    # Explicit locks take precedence. Don't force the entry or the
    # exit when an editor asked for the reverse starting order.
    locked, _ = arrange(notes, 3, hands={2: 1})
    paths, _ = coordinate(locked, 340, stabilize_elbows=True)
    assert not list(wind_up(notes, locked, paths))


def test_twist_crouch_and_slanted_downstrokes_are_mirrored():
    def drive(body):
        return accents(score(body, div=48), 2)

    down = drive("1/8,2/7,3/6,4/5")
    assert down[28][1] < -1 and down[34][1] > 4
    assert max(abs(p[0]) for p in down) < 1e-5
    right = drive("1/2,8/3,7/4,6/5")
    left = drive("8/7,1/6,2/5,3/4")
    assert right[31][0] == pytest.approx(-left[31][0])
    assert right[31][0] > 4
    cw = drive("1/5,2/6,3/7,4/8")
    ccw = drive("4/8,3/7,2/6,1/5")
    assert cw[28][2] < -4 and cw[33][2] > 7.5
    assert cw[33][2] == pytest.approx(-ccw[33][2])
    assert cw[0] == cw[-1] == (0, 0, 0)
    cross = score("2,6,2,6,2,6", div=24)
    assert len(opposing(list(ring_groups(cross)))) == 1
    assert max(abs(p[2]) for p in accents(cross, 2)) > 3
