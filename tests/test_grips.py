"""Simultaneously held TOUCH sensors keep independent coverage intervals."""

from itertools import pairwise

import pytest

from live2d_maimai.backend import handplan
from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.hands import timeline
from live2d_maimai.backend.plan import ScheduleError, arrange
from live2d_maimai.backend.touch import touch_strokes
from live2d_maimai.backend.verify import assess, checkpoints, surface_requests

CFG = {
    "center": [0, 0],
    "radius": 340,
    "cabinet": {"palm_slides": True, "hand_scale": 1830},
}
CHORD = "D5h[2:1]/A4h[2:1]/A5h[2:1]"
STAIRS = "E4h[1:2],E6h[2:3],B4h[1:1],B5h[2:1]"


def score(body):
    return parse(f"&first=1\n&inote_5=(180){{2}}{body},E")


@pytest.mark.parametrize(
    "body,owners",
    [
        ("5w1b[8:1],B1/C1f/A1/B5/A5", "LLLRR"),
        ("4w8b[8:1],B8/C1f/A8/B4/A4", "RRRLL"),
    ],
)
def test_sweep_the_diameter_before_opening_a_fan(body, owners):
    meta, notes = parse(f"&first=1\n&inote_5=(201){{4}}{body},E")
    original = [n.export() for n in notes]
    parts = list(touch_strokes(notes, 340, hand_scale=1830))
    assert sorted(len(p.sensors) for p in parts) == [2, 3]
    arms, offsets = arrange(notes, 3, hand_scale=1830)
    assert len(offsets) == 1 and offsets[0][1] == pytest.approx(0.05)
    plan = handplan.describe(notes, meta, arms, offsets)["notes"]
    row = [n for n in plan if n["kind"] == "touch"]
    assert [n["hand"] for n in row] == list(owners)
    assert all(abs(n["info"]["hit"] - n["time"]) <= 0.008 for n in row)
    assert [n.export() for n in notes] == original


@pytest.mark.parametrize("key,end,hand", [(1, 5, "L"), (8, 4, "R")])
def test_inner_ring_leaves_the_outer_key_and_rail_free(key, end, hand):
    pads = "/".join(f"B{i}f" for i in range(1, 9) if i != key)
    prefix = f"&first=1\n&inote_5=(201){{128}}{key}-{end}b[16:1]" + "," * 32
    meta, notes = parse(prefix + f"{pads}/{key}b,C1f,E")
    strokes = list(touch_strokes(notes, 340, hand_scale=1830))
    assert sorted(len(s.sensors) for s in strokes) == [2, 6]
    assert sum(len(s.sensor_times) for s in strokes) == 8
    arms, timing = arrange(notes, 3, hand_scale=1830)
    assert not timing
    plan = handplan.describe(notes, meta, arms, timing)["notes"]
    assert all(n["hand"] == hand for n in plan if n["kind"] in ("tap", "slide"))
    touches = [n for n in plan if n["kind"] == "touch"]
    assert len(touches) == 8
    assert sum(n["hand"] == hand for n in touches) == 2
    assert touches[-1]["token"] == "C1f" and touches[-1]["hand"] != hand
    assert all(abs(n["info"]["hit"] - n["time"]) <= 1 / 60 for n in touches)
    _, other = parse(prefix + f"{pads}/{key}b,C1h[8:1],E")
    assert not any(
        s.guide.kind == "touch_sweep"
        for s in touch_strokes(other, 340, hand_scale=1830)
    )


def test_three_held_pads_free_the_other_hand_for_a_run(tmp_path):
    meta, notes = score(CHORD + "/3,{4}2,1")
    arms, timing = arrange(notes, 6, hand_scale=1830)
    plan = handplan.describe(notes, meta, arms, timing)
    assert [n["hand"] for n in plan["notes"]] == list("RRRLLL")
    assert [s[:3] for s in timeline(arms, 6)["R"] if s[2] == "touch"] == [
        [1, notes[0].end, "touch"]
    ]
    path = tmp_path / "chord.json"
    handplan.write(path, plan)
    locks = handplan.load(path, notes, meta, CFG)
    replay = arrange(notes, 6, hands=locks.hands, hand_scale=1830)
    assert handplan.describe(notes, meta, *replay) == plan
    with pytest.raises(ScheduleError, match=r"#0 .*#1 "):
        arrange(notes, 6, hand_scale=1830, hands={0: 0, 1: 1})


def test_split_by_reachable_pads_and_support_only_calibrated_rigs():
    _, notes = score("E2h[8:1]/A3h[8:1]/E3h[8:1]/A1hf[8:1]")
    parts = list(touch_strokes(notes, 340, hand_scale=1830))
    assert {frozenset(n.token[:2] for n in q.sensors) for q in parts} == {
        frozenset(("E2", "A1")),
        frozenset(("A3", "E3")),
    }
    assert not list(touch_strokes(notes, 340))
    for pattern in ["A1h[4:1]/A4h[4:1]/A7h[4:1]", "D5h[4:1]/A4h[2:1]/A5h[2:1]"]:
        with pytest.raises(ScheduleError, match="More than two"):
            arrange(score(pattern)[1], 6, hand_scale=1830)


def test_join_later_checks_each_onset_and_the_whole_hold():
    meta, notes = score(STAIRS)
    original = [n.export() for n in notes]
    arms, timing = arrange(notes, 6, hand_scale=1830)
    plan = handplan.describe(notes, meta, arms, timing)
    assert [r["hand"] for r in plan["notes"]] == list("LRLR")
    assert all(row["info"]["hit"] == row["time"] for row in plan["notes"])
    times = sorted({t for n in notes for t in checkpoints(n)})
    guides = [next(q.note for q in arm if q.grips) for arm in arms]
    assert guides[1].at(notes[0].start) == notes[0].path[0][1]
    assert guides[1].at(notes[2].start) != guides[1].at(notes[0].start)
    samples = {t: [n.at(t) * 340 for n in guides] for t in times}
    requests = surface_requests(notes, CFG)
    masks = [[i, r["time"], 0, 0] for r in requests for i, *_ in r["targets"]]
    for i, n in enumerate(notes):
        assert [v[1] for v in masks if v[0] == i] == checkpoints(n)
    _, hits = assess(notes, CFG, times, samples, {"touches": masks})
    assert [h["px"] for h in hits] == [0] * 4
    # A single intermediate failure on the working hand must be detected.
    next(v for v in masks if v[0] == 2 and 2.6 < v[1] < 3)[3] = 25
    _, hits = assess(notes, CFG, times, samples, {"touches": masks})
    assert [h["px"] for h in hits] == [0, 0, 25, 0]
    assert [n.export() for n in notes] == original


def test_arc_with_touch_chords_preserves_both_strikes_and_rail():
    from live2d_maimai.backend.clearance import coordinate, rim_transfers

    # The second hand covers compact chords while a single hand
    # continues at the original rate around the rim.
    _, notes = parse(
        "&first=1\n&inote_5=(160){4}"
        "8/1>8[4:5],,E1/B1/B8,,E3,E4,E5,E6,"
        "7/8>7[4:5],,E7/D7,E8/D8,E1/D1,E2/D2,E3/D3,E4/D4,5/3h[4:1],E"
    )
    arms, timing = arrange(notes, 9, "follow", hand_scale=1830)
    assert timing == []
    paths, _ = coordinate(arms, 340, stabilize_elbows=True)
    original = [dict(path) for path in paths]
    turns = list(rim_transfers(arms, paths))
    assert [(h, entry) for h, _, _, entry, _ in turns] == [(0, True), (1, False)]
    for h, arm in enumerate(arms):
        assert dict(paths[h]) != original[h]
        for q in arm:
            for t, z in paths[h]:
                if q.start <= t <= q.end:
                    assert z == original[h][t]


@pytest.mark.parametrize(
    "body,side",
    [
        ("B2/B3/E3/A3f/B4/E4/7bx", "L"),
        ("B5/B6/E6/A6f/B7/E7/2bx", "R"),
        ("B1/E1/A1f/B2/E2/B8/5bx", "L"),
        ("B1/E1/B7/B8/E8/A8f/4bx", "R"),
    ],
)
def test_one_short_sweep_frees_the_other_hand_for_the_button(body, side):
    meta, notes = score(body)
    regular = [n.export() for n in notes]
    arms, timing = arrange(notes, 4, hand_scale=1830)
    hands = handplan.describe(notes, meta, arms, timing)["notes"]
    sensors, button = hands[:-1], hands[-1]
    assert all(n["hand"] == side for n in sensors)
    assert button["hand"] != side and button["info"]["hit"] == 1
    assert all(abs(n["info"]["hit"] - 1) <= 0.008 for n in sensors)
    [stroke] = touch_strokes(notes, 340, hand_scale=1830)
    assert stroke.guide.kind == "touch_sweep"
    assert abs(stroke.guide.path[0][1] - stroke.guide.path[-1][1]) * 340 < 120
    assert next(t for t in timeline(arms, 4)[side] if t[2] == "touch")[:2] == [
        stroke.guide.start,
        stroke.guide.end,
    ]
    assert regular == [n.export() for n in notes]


def test_a_busy_button_hand_can_hold_while_the_other_palm_brushes_five_points():
    meta, notes = score("5bxh[1:2],B3/B4/B5/E5/B6")
    arms, timing = arrange(notes, 6, hand_scale=1830)
    hold, *row = handplan.describe(notes, meta, arms, timing)["notes"]
    assert hold["hand"] == "R" and "release" not in hold["info"]
    assert all(
        n["hand"] == "L" and abs(n["info"]["hit"] - n["time"]) < 1 / 60 for n in row
    )
    assert any(
        a == 1 and b == notes[0].end and mode == "tap"
        for a, b, mode, *_ in timeline(arms, 6)["R"]
    )


@pytest.mark.parametrize(
    "body",
    [
        "C1h[2:3],,,E1/B1/B4/E5/B5/B8",
        "C1fh[1:2]/B3/E3/B6/E7,,,,B2/B3/B4/B5/B6/B7",
    ],
)
def test_both_grips_remain_playable_after_the_last_held_sample(body):
    meta, notes = score(body)
    arms, timing = arrange(notes, 6, hand_scale=1830)
    plan = handplan.describe(notes, meta, arms, timing)["notes"]
    end = notes[0].end
    assert plan[0]["kind"] == "touch-hold" and "release" not in plan[0]["info"]
    assert any(
        a == 1 and b == end and action == "touch"
        for a, b, action, *_ in timeline(arms, 6)[plan[0]["hand"]]
    )
    assert {n["hand"] for n in plan[-6:]} == {"L", "R"}
    if body.startswith("C1h["):
        assert all(n["info"]["hit"] == pytest.approx(end) for n in plan[-6:])
    else:
        assert all(end < n["info"]["hit"] < end + 1 / 60 for n in plan[-6:])
    # Validate every hit at the planned instant on the original target.
    requests = surface_requests(notes, CFG)
    for i, n in enumerate(plan[-6:], len(notes) - 6):
        assert any(
            abs(r["time"] - n["info"]["hit"]) < 1e-8
            and any(idx == i for idx, *_ in r["targets"])
            for r in requests
        )


def test_roll_across_a_held_center_keeps_the_same_hand_on_both_chords():
    meta, notes = parse("&first=1\n&inote_5=(189){8}E1/C1h[8:3]/B4/E5/B8,,,E3/E7,E")
    before = [n.export() for n in notes]
    arms, timing = arrange(notes, 4, hand_scale=1830)
    plan = handplan.describe(notes, meta, arms, timing)["notes"]
    assert [r["hand"] for r in plan] == list("RRLLRLR")
    assert all(n["info"]["hit"] == pytest.approx(n["time"]) for n in plan)
    [roll] = [q for q in arms[0] if q.grips]
    assert (roll.start, roll.end) == (notes[1].start, notes[1].end)
    assert roll.grips[0].roll
    assert abs(roll.first - roll.last) * 340 > 100
    assert [n.export() for n in notes] == before
    targets = surface_requests(notes, CFG)
    assert sum(any(i == 1 for i, *_ in r["targets"]) for r in targets) == len(
        checkpoints(notes[1])
    )
    assert any(
        r["time"] == notes[-1].start and any(i == 6 for i, *_ in r["targets"])
        for r in targets
    )


def test_full_panel_counts_distinct_actual_hits_and_keeps_uncovered_gaps():
    body = "/".join(f"{k}{i}" for i in range(1, 9) for k in "BDE")
    meta, notes = score(body + "/C1f")
    strokes = list(touch_strokes(notes, 340, hand_scale=1830))
    assert len(strokes) == 2
    assert not any(
        s.guide.kind == "touch_group"
        for s in touch_strokes(score(body + "/B1")[1], 340, hand_scale=1830)
    )
    times = sorted(
        {t for s in strokes for t in [*s.sensor_times, *checkpoints(s.guide), 1]}
    )
    samples = {t: [s.guide.at(t) * 340 for s in strokes] for t in times}
    plan = handplan.describe(notes, meta, *arrange(notes, 4, hand_scale=1830))["notes"]
    assert all(n["info"]["group"] == "full_panel" for n in plan)
    masks = []
    for i, n in enumerate(plan):
        h = "RL".index(n["hand"])
        row = next(
            r
            for r in surface_requests(notes, CFG)
            if abs(r["time"] - n["info"]["hit"]) < 1e-8
        )
        gap = [0, 0]
        gap[h] = 0 if i < 12 else 25
        masks.append([i, row["time"], *gap])
    below, _ = assess(notes, CFG, times, samples, {"touches": masks})
    assert len(below["misses"]) == 13 and not below["group_credits"]
    masks[12][2:] = [0, 0]
    result, hits = assess(notes, CFG, times, samples, {"touches": masks})
    assert result["coverage"] == 1 and len(result["group_credits"]) == 12
    assert hits[-1]["group_direct"] == hits[-1]["group_required"] == 13
    assert hits[-1]["group_credited"] and hits[-1]["px"] == 25
    assert not hits[0]["group_credited"]
    missing, _ = assess(notes, CFG, times, samples, {"touches": masks[:-1]})
    assert not missing["group_credits"]
    assert missing["misses"]


@pytest.mark.parametrize(
    "body",
    [
        "A6/A7/A8/D6/D7/D8/D1/E6/E7/E8/E1/B7/C",
        "A3/A2/A1/D4/D3/D2/D1/E4/E3/E2/E1/B2/C",
    ],
)
def test_dense_side_panel_uses_two_strokes_without_group_credit(body):
    meta, notes = score(body)
    strokes = list(touch_strokes(notes, 340, hand_scale=1830))
    assert sorted(len(p.sensors) for p in strokes) == [6, 7]
    assert {id(q) for p in strokes for q in p.sensors} == {id(q) for q in notes}
    for stroke in strokes:
        assert stroke.guide.kind == "touch_sweep"
        (_, a), (_, b) = stroke.guide.path
        assert a.imag < b.imag and abs(a - b) * 340 < 260
        assert all(abs(u - notes[0].start) < 1 / 60 for u in stroke.sensor_times)
    arms, delays = arrange(notes, 4, hand_scale=1830)
    assert not delays
    assert all(len([q for q in arm if not q.idle]) == 1 for arm in arms)
    plan = handplan.describe(notes, meta, arms, delays)["notes"]
    assert len(plan) == 13
    assert all("group" not in row["info"] for row in plan)


def test_upper_chord_grips_keep_the_elbow_below_the_hand():
    _, notes = score("E1/B1/B8,E8h[4:1]/D8h[4:1]/A8h[4:1]")
    strikes = list(touch_strokes(notes, 340, hand_scale=1830))
    assert len(strikes) == 2
    for q in strikes:
        assert len(q.sensors) == 3
        assert -105 <= q.grips[0].angle <= -60
        assert q.grips[0].gap < 19


def test_adjacent_touch_clocks_keep_both_ticks_in_one_palm():
    meta, notes = parse("&first=1\n&inote_5=(160){192}B4,E5,E")
    arms, timing = arrange(notes, 3, hand_scale=1830)
    handplan_rows = handplan.describe(notes, meta, arms, timing)["notes"]
    [grip] = [q for tasks in arms for q in tasks if q.events]
    assert grip.first == grip.last
    assert grip.events == (0, 1)
    assert [r["info"]["hit"] for r in handplan_rows] == pytest.approx(
        [n.start for n in notes]
    )
    assert grip.end - grip.start == pytest.approx(1 / 128)


def test_next_grip_windup_never_turns_an_earlier_contact():
    from live2d_maimai.backend.articulation import gesture
    from live2d_maimai.backend.config import Config
    from live2d_maimai.backend.plan import Task

    a, b = Task.tap(1.0, 0.25j, 1), Task.tap(7 / 6, -0.7j, 7 / 6)
    a.palm_angle, b.palm_angle = 10, -70
    tasks = [a, b]
    points = [(0, a.first), (a.start, a.first), (b.start, b.first), (2, b.first)]
    axes = dict(gesture(tasks, points, 1, 2, Config.read()))
    angle = [v * 2.5 - 45 + w for (_, v), (_, w) in zip(axes[8], axes[7], strict=True)]
    assert angle[60] == pytest.approx(a.palm_angle)
    assert angle[70] == pytest.approx(b.palm_angle)
    assert max(abs(y - x) for x, y in pairwise(angle[60:71])) < 18


def test_opening_chord_can_turn_before_the_release_without_cutting_a_hold():
    from live2d_maimai.backend.articulation import gesture
    from live2d_maimai.backend.config import Config
    from live2d_maimai.backend.plan import samples

    _, notes = score("C1fh[1:2]/B3/E3/B6/E7,,,,B2/B3/B4/B5/B6/B7")
    arms, _ = arrange(notes, 6, hand_scale=1830)
    side, held = next(
        (h, q) for h, arm in enumerate(arms) for q in arm if 0 in q.events
    )
    assert held.end == notes[0].end
    assert held.last == 0j
    grip = held.grips[side]
    assert grip.aim_until < held.end - 0.2
    path = list(samples(arms[side], side))
    axes = dict(gesture(arms[side], path, side, 6, Config.read()))
    angles = [v * 2.5 - 45 + w for (_, v), (_, w) in zip(axes[8], axes[7], strict=True)]
    assert angles[60] == pytest.approx(grip.angle)
    assert max(abs(a - b) for a, b in pairwise(angles)) < 18
    # A second sustained sensor joining a chord needs its bearing to
    # remain fixed until release, even after the last approach.
    staggered = arrange(score(STAIRS)[1], 6, hand_scale=1830)[0]
    assert all(
        q.grips[h].aim_until is None
        for h, arm in enumerate(staggered)
        for q in arm
        if q.grips
    )


def test_center_hold_rolls_into_two_outward_sweeps_on_release():
    tail = "B2/A2/B3/A3/D3/B6/A6/B7/A7/D7"
    meta, notes = score("C1fh[1:1]/B3/B4/B5/B6,," + tail)
    strokes = list(touch_strokes(notes, 340, hand_scale=1830))
    wings = [s for s in strokes if s.guide.kind == "touch_sweep"]
    assert [len(s.sensors) for s in wings] == [5, 5]
    t = notes[0].end
    for sweep in wings:
        assert all(t < u < t + 1 / 60 for u in sweep.sensor_times)
        assert abs(sweep.guide.path[0][1]) < abs(sweep.guide.path[-1][1])
    arms, delays = arrange(notes, 4, hand_scale=1830)
    held = next(q for arm in arms for q in arm if 0 in q.events)
    assert held.end == t and 0 < abs(held.last) < 0.4
    for h, arm in enumerate(arms):
        sweep = next(q for q in arm if q.start > t and q.start < t + 1 / 60)
        assert len(sweep.events) == 5
        assert all(notes[i].path[0][1].real * (2 * h - 1) > 0 for i in sweep.events)
    plan = handplan.describe(notes, meta, arms, delays)
    assert all(0 < row["info"]["hit"] - t < 1 / 60 for row in plan["notes"][-10:])


def test_single_free_touch_does_not_cancel_the_paired_hold_grip():
    meta, notes = score("C1fh[2:5]/B3/B6")
    [held] = touch_strokes(notes, 340, hand_scale=1830)
    assert held.sensors == (notes[0], notes[1])
    arms, delays = arrange(notes, 6, hand_scale=1830)
    plan = handplan.describe(notes, meta, arms, delays)["notes"]
    assert plan[0]["hand"] == plan[1]["hand"] != plan[2]["hand"]
    assert all(row["info"]["hit"] == notes[0].start for row in plan)
    assert all(q.end == notes[0].end for arm in arms for q in arm if 0 in q.events)
