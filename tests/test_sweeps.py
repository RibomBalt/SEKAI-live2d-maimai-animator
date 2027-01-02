import re
from cmath import phase
from itertools import pairwise
from math import pi

import pytest

from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.clearance import (
    coordinate,
    guard_holds,
    round_holds,
    stagger_elbows,
    wind_up,
)
from live2d_maimai.backend.config import Movement
from live2d_maimai.backend.geometry import key, point
from live2d_maimai.backend.phrasing import parallel_sweeps
from live2d_maimai.backend.plan import Task, arrange, exposures, samples
from live2d_maimai.backend.sweeps import (
    accents,
    counterbalance,
    full_turns,
    lap_entries,
    lap_overlay,
    lap_pads,
    opposing,
    ring_groups,
    solo_wheels,
    turn_body,
    wheel_runs,
)
from live2d_maimai.backend.touch import palm_offset, touch_jobs, touch_strokes
from live2d_maimai.backend.verify import assess, checkpoints, surface_requests, ticks


def score(body, div=16, first=1):
    return parse(f"&first={first}\n&inote_5=(168){{{div}}}{body},E")[1]


@pytest.mark.parametrize("order", ["18765432", "81234567"])
@pytest.mark.parametrize("sweep", [None, (18, 7), (0, 0)])
def test_wide_touch_sweep_preserves_each_sensor_and_one_angular_rate(order, sweep):
    notes = score(",".join(["E" + order[0], *(f"B{k}/E{k}" for k in order[1:])]))
    snapshot = [n.export() for n in notes]
    [stroke] = touch_strokes(notes, 340)
    assert len(stroke.sensors) == 15
    assert stroke.guide.kind == "wide_arc"
    assert len(touch_jobs(notes, 340)) == 1
    arms, _ = arrange(notes, 4, touch_offset_px=(14, 10), touch_sweep_offset_px=sweep)
    [(h, task)] = [(h, q) for h, arm in enumerate(arms) for q in arm if not q.idle]
    offset = palm_offset(h, sweep if sweep is not None else (14, 10), 340)
    assert task.first == pytest.approx(stroke.guide.path[0][1] + offset)
    assert task.last == pytest.approx(stroke.guide.path[-1][1] + offset)
    z = task.first - offset
    for (a, x), (b, y) in pairwise(task.note.path):
        assert abs(y - offset) == pytest.approx(abs(z), abs=1e-8)
        assert phase((y - offset) / (x - offset)) / (b - a) == pytest.approx(
            (1 if order[0] == "8" else -1) * pi / 4 / (60 / 168 / 4)
        )
    assert [n.export() for n in notes] == snapshot


def test_sweep_calibration_leaves_stationary_chords_and_single_row_arcs_alone():
    notes = score("B4/B8/E8/E4,,,,E3,E4,E5,E6")
    before, _ = arrange(notes, 4, touch_offset_px=(14, 10))
    after, _ = arrange(
        notes, 4, touch_offset_px=(14, 10), touch_sweep_offset_px=(18, 7)
    )
    assert after == before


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
    config = {
        "center": [960, 598],
        "radius": 340,
        "cabinet": {"touch_offset_px": [14, 10], "touch_sweep_offset_px": [18, 7]},
    }
    [stroke] = touch_strokes(notes, 340)
    guide = stroke.guide
    times = sorted(
        set(ticks(0.9, 1.4, 60) + checkpoints(guide) + [n.start for n in notes])
    )
    actual = {t: (complex(960 - 18, 598 - 7) + 340 * guide.at(t), 0j) for t in times}
    masks = []
    for request in surface_requests(notes, config):
        for index, *_ in request["targets"]:
            masks.append([index, request["time"], 0, 0])
    result, records = assess(notes, config, times, actual, {"touches": masks})
    assert not result["misses"]
    assert result["touch_strokes"][0]["guide_peak_px"] < 1e-6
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


@pytest.mark.parametrize(
    "body,lanes",
    [
        ("4/7,6/3,2/5,1/4h[8:3]", {"4321", "7654"}),
        ("2/5,6/3,7/4,5h[4:1]/8", {"2345", "5678"}),
        ("2/5,6/3,7/4,8/5h[8:1]", {"2345", "5678"}),
        ("7/2,3/8,1/4,5/2", {"7812", "2345"}),
    ],
)
def test_parallel_sweep_keeps_both_lanes_through_the_last_chord(body, lanes):
    notes = score(body, div=24)
    arms, _ = arrange(notes, 4, hand_scale=1830)
    assert {
        "".join(notes[i].token[0] for q in arm for i in q.events) for arm in arms
    } == lanes
    assert len(list(parallel_sweeps(notes, 0.08))) == 6
    assert not list(parallel_sweeps(notes, 0.05))


def test_parallel_sweep_needs_two_steps_and_manual_locks_still_win():
    for body in ("4/7,3/6", "4/7,3/6,4/7", "4/7,B3/B6,2/5", "4/7,3/6,2/7"):
        assert not list(parallel_sweeps(score(body, div=24), 0.08))
    notes = score("4/7,3/6,2/5,1/4h[8:3]", div=24)
    arms, _ = arrange(notes, 4, hands={4: 0, 6: 1})
    assert any(4 in q.events for q in arms[0])
    assert any(6 in q.events for q in arms[1])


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
        hold = next(q for q in arm if q.note and q.note.kind == "hold")
        assert turn.hold_start == pytest.approx(hold.start)
        assert hold.last == pytest.approx(lane[0].first)
        assert (
            max(abs(z - hold.last) for t, z in paths[h] if hold.end <= t <= turn.start)
            < 0.15
        )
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
    assert 10 < high[-1][1] * 2.5 - 45 < 20
    assert not list(full_turns(notes, 0.035))
    stage = [(k / 30, 0, -4, 0j, 1, 0, 0, 0, 0, 0, 0) for k in range(91)]
    turn_body(stage, [turn], Movement())
    before = stage[round((turn.start - 0.06) * 30)]
    middle = stage[round((turn.start + turn.end) * 15)]
    finish = stage[round(turn.end * 30)]
    assert before[6] * direction < -7 and finish[6] * direction > 7
    # Positive PositionY raises the entire model. Load the support leg
    # on each side and reach with the shoulders, keeping the feet planted.
    assert before[2] < middle[2] - 1 and finish[2] < middle[2] - 1
    assert max(p[2] for p in stage) < 0
    assert min(*before[9:], *finish[9:]) > max(middle[9:]) + 3
    assert all(p[1] * p[7] < 0 for p in [before, finish])
    assert stage[0][1:] == stage[-1][1:]
    # An explicit HOLD order can still require a real exchange.
    swapped, _ = arrange(notes, 3, hands={0: 1, 1: 0, 2: 0})
    swapped_paths, _ = coordinate(swapped, 340, stabilize_elbows=True)
    [exchange] = wind_up(notes, swapped, swapped_paths)
    assert exchange.hold_start is None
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


def winding_laps(mirror=False, gap=0.36):
    # Four opposing pairs at the start. The partner holds one button
    # through two further passes, leaving one missing beat in each lap.
    def tap(i, lane):
        t = round(1.00118 + i * 0.02815315, 7)
        button = (lane + i) % 8 + 1
        return Task.tap(t, key(9 - button if mirror else button), t)

    owner = [tap(i, 0) for i in range(24) if i not in (8, 16)]
    other = [tap(i, 4) for i in range(4)]
    text = "8h[8:5]" if mirror else "1h[8:5]"
    [hold] = score(text, first=tap(4, 4).start)
    other.append(Task.from_note(hold))
    for lane in [owner, other]:
        t = lane[0].start - gap
        lane.insert(0, Task.tap(t, -lane[0].first, t))
    return (other, owner) if mirror else (owner, other)


@pytest.mark.parametrize("mirror", [False, True])
def test_crossed_wind_up_releases_into_a_lap_around_the_held_button(mirror):
    arms = winding_laps(mirror)
    [wheel] = solo_wheels(arms)
    h = int(mirror)
    assert wheel.hand == h and len(wheel.bypasses) == 2
    assert wheel.windup == pytest.approx(0.33)
    paths, _ = coordinate(arms, 340, stabilize_elbows=True, wheels=[wheel])
    round_holds([wheel], paths)
    for arm, path in zip(arms, paths, strict=True):
        pinned = dict(path)
        for q in arm:
            assert pinned[q.start] == q.first and pinned[q.end] == q.last
    for a, b, hold in wheel.bypasses:
        active = [z for t, z in paths[h] if a < t < b]
        assert min(abs(z - hold.first) for z in active) > 0.36
        assert all(
            z == pytest.approx(hold.first)
            for t, z in paths[1 - h]
            if hold.start <= t <= hold.end
        )
    bends = [(i / 60, -3 + i * 0.01) for i in range(151)]
    bearings = [
        ({7: bends.copy(), 8: [(i / 60, 0) for i in range(151)]}, None) for _ in arms
    ]
    guard_holds([wheel], bearings)
    # Leading with the elbow must not overwrite the relaxed wrist
    # curve. This also covers a mirrored entry from the other side.
    assert all(axes[7] == bends for axes, _ in bearings)
    lower, upper = [b[0][8] for b in bearings[:: 1 - 2 * h]]
    assert lower[60][1] < -18 and upper[60][1] > 36
    assert -46 < upper[80][1] * 2.5 - 45 < -39
    assert upper[74][1] == upper[80][1]
    for axis in (lower, upper):
        assert max(2.5 * abs(v - u) for (_, u), (_, v) in pairwise(axis[60:66])) < 17.6
    stage = [(i / 30, 0, 0, 0j, 1, 0, 0, 0, 0, 0, 0) for i in range(91)]
    counterbalance(stage, [wheel], Movement())
    before, crossing, after = stage[27], stage[33], stage[42]
    assert before[6] * (1 - 2 * h) < -7 and after[6] * (1 - 2 * h) > 7
    assert before[1] * before[7] < 0 and after[1] * after[7] < 0
    assert crossing[9 + h] < 3 and crossing[10 - h] > 6
    assert before[2] < stage[35][2] and after[2] < stage[35][2]
    assert stage[0][1:] == stage[-1][1:]


def diameter_laps(mirror, tail=""):
    # One full beat of the star is left after the trill. The last tap
    # is on the rail origin and both ends are struck again together.
    body = (
        "1-5[1:1],2,3,2,3,2,4,2,3,2,3,2,1,,,,,,"
        "{48}1b/5,2/6,3/7,4/8,1h[12:5]/5,6,7,8,,2,3,4,5,6,7,8,,2,3,4,5,6,7,8"
    )
    if mirror:
        body = re.sub(r"(^|[-/,}])([1-8])", lambda m: m[1] + str(9 - int(m[2])), body)
    return parse(f"&first=0.1\n&inote_5=(177.6){{12}}{body}{tail},E")[1]


def test_lap_replay_reconstructs_the_inner_pad_from_the_unmodified_notes():
    notes = score("1b/5,2/6,3/7,4/8,1h[12:5]/5,6,7,8,,2,3,4,5,6,7,8", div=48)
    cfg = {"center": [960, 540], "radius": 312.8}
    center = complex(*cfg["center"])
    times = sorted(set(ticks(0.9, 2, 60)).union(*(checkpoints(n) for n in notes)))
    hold = next(n for n in notes if n.kind == "hold")
    outer = {
        n.start: n.path[0][1]
        for n in notes
        if n.token in ("5", "6", "7", "8") and n.start < hold.start
    }
    inner = {
        n.start: n.token[0]
        for n in notes
        if n.kind == "tap" and (n.start >= hold.start or int(n.token[0]) <= 4)
    }

    def replay(prefix):
        samples = {
            t: (
                center + cfg["radius"] * outer.get(t, key(1)),
                center + cfg["radius"] * point(prefix + inner[t])
                if t in inner
                else center,
            )
            for t in times
        }
        return assess(notes, cfg, times, samples)

    result, records = replay("A")
    assert not result["misses"]
    hits = [r for r in records if "pad" in r]
    assert len(hits) == len(inner)
    assert all(r["hand"] == "L" and r["outer_only_px"] > 45 for r in hits)
    wrong, _ = replay("")
    assert len(wrong["misses"]) == len(hits)


@pytest.mark.parametrize("mirror", [False, True])
def test_inner_sweep_uses_the_scored_a_sensors_and_leaves_the_hold_on_the_button(
    mirror,
):
    tail = ",,2,3,4,5,6,7,8,1,2,3,4,D8"
    if mirror:
        tail = re.sub(r"([1-8])", lambda m: str(9 - int(m[1])), tail)
    notes = diameter_laps(mirror, tail)
    snapshot = [n.export() for n in notes]
    arms, _ = arrange(notes, 5)
    [wheel] = solo_wheels(arms)
    paths, _ = coordinate(arms, 340, stabilize_elbows=True, wheels=[wheel])
    round_holds([wheel], paths, True)
    stamps = lap_pads(notes, 0.08)
    hints = lap_overlay(notes, 0.08)
    assert not lap_pads(notes, 0.025)
    assert len(stamps) == len(hints) == 33
    assert not any(q.sweep_pad for q in arms[1 - wheel.hand])
    for h, tasks in enumerate(arms):
        pos = dict(paths[h])
        for q in tasks:
            if not wheel.start - 1e-6 <= q.start <= wheel.end + 1e-6:
                continue
            if not q.sweep_pad:
                assert pos[q.start] == q.first and pos[q.end] == q.last
                continue
            [i] = q.events
            assert q.sweep_pad == stamps[i] == "A" + notes[i].token[0]
            assert pos[q.start] == pytest.approx(point(q.sweep_pad))
            assert complex(*hints[str(i)]["xy"]) == pytest.approx(pos[q.start])
    assert [n.export() for n in notes] == snapshot


@pytest.mark.parametrize("mirror", [False, True])
def test_open_entry_keeps_the_elbow_down_behind_three_laps(mirror):
    # The final missed button coincides exactly with the HOLD release.
    tail = ",,2,3,4,5,6,7,8,1,2,3,4,D8"
    if mirror:
        tail = re.sub(r"([1-8])", lambda m: str(9 - int(m[1])), tail)
    notes = diameter_laps(mirror, tail)
    arms, _ = arrange(notes, 5)
    [wheel] = solo_wheels(arms)
    h = 1 - int(mirror)
    assert wheel.hand == h and not wheel.windup
    assert any(q.events == (3, 13) for q in arms[1 - h])
    assert len(wheel.bypasses) == 3
    hold = wheel.overhead
    assert hold is not None and hold in arms[1 - h]
    assert notes[-1].start - wheel.period < wheel.return_at <= notes[-1].start
    assert len(lap_entries(notes, 0.08)) == 34
    assert not lap_entries(notes, 0.025)
    paths, _ = coordinate(arms, 340, stabilize_elbows=True, wheels=[wheel])
    before = [dict(path) for path in paths]
    round_holds([wheel], paths, True)
    for hand, path in enumerate(paths):
        pinned = {q.start for q in arms[hand]} | {q.end for q in arms[hand]}
        for t, z in path:
            if t in pinned or hand != h and not hold.end < t < wheel.return_at:
                assert z == before[hand][t]
    flight = [z for t, z in paths[1 - h] if hold.end < t < wheel.return_at]
    assert -1.18 < min(z.imag for z in flight) < -1.04
    assert max(abs(z) for z in flight) < 1.18
    bearings = [({8: [(t, 0) for t, _ in path]}, None) for path in paths]
    shifts = guard_holds([wheel], bearings, True)
    assert shifts[h](hold.start + 0.25) == -0.13
    depth = shifts[1 - h]
    assert depth(hold.start + 0.25) == 0.42
    assert depth(wheel.start - 0.05) == depth(wheel.return_at + 0.02) == 0
    assert all(
        -34 < v * 2.5 - 45 < -30
        for t, v in bearings[1 - h][0][8]
        if hold.start + 0.05 < t < hold.end
    )


def test_release_path_does_not_override_an_occupied_arm():
    notes = diameter_laps(False, ",,2,3/8,4,5,6,7,8,1,2,3,4")
    arms, _ = arrange(notes, 5)
    assert all(not wheel.return_at for wheel in solo_wheels(arms))


@pytest.mark.parametrize("mirror", [False, True])
@pytest.mark.parametrize("middle", [False, True])
def test_locked_crossed_entry_keeps_the_original_diameter_pickup(mirror, middle):
    notes = diameter_laps(mirror)
    # Keep support for old hand plans that explicitly ask for a crossed start.
    roles = {i: 1 - h for i, h in lap_entries(notes, 0.08).items()}
    roles[3] = 1 - int(mirror)
    arms, _ = arrange(notes, 5, hands=roles)
    [wheel] = solo_wheels(arms)
    assert wheel.hand == int(mirror)
    pickup = wheel.pickup
    assert pickup in arms[1 - wheel.hand]
    assert pickup.events == (3, 13)
    assert pickup.start == pytest.approx(notes[13].start)
    assert pickup.end == pytest.approx(notes[3].end)
    assert pickup.last == pytest.approx(-wheel.origin)
    paths, _ = coordinate(arms, 340, stabilize_elbows=True, wheels=[wheel])
    before = [dict(path) for path in paths]
    round_holds([wheel], paths, middle)
    for h, path in enumerate(paths):
        pinned = {q.start for q in arms[h]} | {q.end for q in arms[h]}
        for t, z in path:
            if t in pinned or (h != wheel.hand and t <= pickup.end):
                assert z == before[h][t]
    # The planted hand can lift and re-strike without changing sides.
    withdrawn = [
        z - pickup.last
        for t, z in paths[1 - wheel.hand]
        if pickup.end < t < wheel.start
    ]
    assert max(map(abs, withdrawn)) < (0.13 if middle else 0.36)
    if middle:
        # No detour to the low rim or rebound through the chest.
        setup = [
            z for t, z in paths[wheel.hand] if pickup.start + 0.10 <= t < wheel.start
        ]
        assert max(z.imag for z in setup) < -0.60
        assert all(0.78 <= abs(z) <= 1.001 for z in setup)
        assert abs(setup[0] - wheel.origin) < 1
        assert -0.12 < min(z.imag for z in withdrawn) < -0.09
        assert max(abs(z.real) for z in withdrawn) <= 0.051
    else:
        assert min(z.imag for z in withdrawn) == pytest.approx(-0.16)
    bearings = [({8: [(t, 0) for t, _ in path]}, None) for path in paths]
    shifts = guard_holds([wheel], bearings, middle)
    if middle:
        lead, trail = shifts[:: 1 - 2 * wheel.hand]
        assert 0.05 < lead(wheel.start) < 0.2 and -0.22 < trail(wheel.start) < -0.1
        assert all(f(pickup.start) == f(wheel.end) == 0 for f in shifts)
        lower, upper = [dict(axes[8]) for axes, _ in bearings[:: 1 - 2 * wheel.hand]]
        # A nearly vertical free forearm while the diameter clears.
        assert all(
            -95 < angle * 2.5 - 45 < -69
            for t, angle in lower.items()
            if pickup.end <= t <= wheel.start
        )
        assert -20 < upper[wheel.start] * 2.5 - 45 < -4
        # The high hand settles while the sweeping hand circles it.
        hold = wheel.bypasses[0][2]
        assert all(
            -46 < value * 2.5 - 45 < -42
            for t, value in upper.items()
            if hold.start + 0.23 < t < hold.end - 0.10
        )
    else:
        assert shifts == [None, None]
    locked, _ = arrange(notes, 5, hands={3: wheel.hand})
    assert any(3 in q.events for q in locked[wheel.hand])
    assert not any(w.pickup for w in solo_wheels(locked))


def test_no_wind_up_on_a_busy_entry_or_bypass_through_another_contact():
    arm, other = winding_laps(gap=0.19)
    [wheel] = solo_wheels([arm, other])
    assert not wheel.windup
    t = arm[8].start + wheel.period
    arm.insert(9, Task.tap(t, 0j, t))
    wheels = list(solo_wheels([arm, other]))
    assert len(wheels) == 2
    assert all(not (w.start < t < w.end) for w in wheels)
    assert not list(solo_wheels([arm, other], 0.025))


def test_compensation_starts_beyond_half_a_turn_and_leaves_paired_lanes_alone():
    def lane(n):
        return [Task.tap(1 + i * 0.05, key(i + n), 1 + i * 0.05) for i in range(36)]

    assert not list(solo_wheels([lane(1)[:5], []]))
    assert not list(solo_wheels([lane(1), lane(5)]))
    [wheel] = solo_wheels([lane(1), []])
    stage = [(i / 30, 0, 0, 0j, 1, 0, 0, 0, 0, 0, 0) for i in range(121)]
    counterbalance(stage, [wheel], Movement())
    assert stage[26][6] < 0 < stage[38][6]
    assert stage[56][2] < stage[38][2] and stage[56][6] < stage[38][6]


def test_accelerating_wheel_passes_a_hold_without_a_second_wind_up():
    # The tempo changes immediately after the first bypass. The eighth
    # button is a real strike and cannot be absorbed into either free arc.
    tasks = []
    for i in range(21):
        if i % 8 == 6:
            continue
        t = 1 + min(8, i) * 0.0375 + max(0, i - 8) * 0.025
        tasks.append(Task.tap(t, key(i % 8 + 1), t))
    [n] = score("7h[1:1]", first=0.8)
    hold = Task.from_note(n)
    [wheel] = solo_wheels([[hold], tasks])
    assert wheel.start == 1 and wheel.end == pytest.approx(1.6)
    assert len(wheel.bypasses) == 2 and not wheel.windup
    assert wheel.bypasses[0][1] == tasks[6].start
    assert wheel.bypasses[1][1] - wheel.bypasses[1][0] == pytest.approx(0.05)
    tasks[6] = Task.tap(tasks[6].start, key(5), tasks[6].stamp)
    assert len(list(solo_wheels([[hold], tasks]))) == 2
