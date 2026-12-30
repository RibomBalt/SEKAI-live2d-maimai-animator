"""Stroke clocks, ownership, and actual hand contact are separate."""

from itertools import pairwise

import pytest

from live2d_maimai.backend.chart import Note, parse
from live2d_maimai.backend.contact_states import (
    active_intervals,
    gesture_checks,
    inspect_brushes,
    validate_tracks,
)
from live2d_maimai.backend.hands import breaks, hand_states, shared_tail, timeline
from live2d_maimai.backend.phrasing import windows
from live2d_maimai.backend.plan import Task, arrange, crossing_cost
from live2d_maimai.backend.strokes import designs, scheduled_paths
from live2d_maimai.backend.touch import touch_strokes

CFG = {"radius": 340, "slide_mode": "adaptive", "cabinet": {"palm_slides": True}}


def score(body, div=8):
    return parse(f"&first=1\n&inote_5=(168){{{div}}}{body},E")[1]


def test_contact_modes_include_holds_shared_tap_and_off_time():
    tasks = [
        Task.tap(0.5, 1j, 0.5),
        Task.from_note(Note("hold", "1h", "", [(1, 1j), (1.5, 1j)], 1)),
        Task.from_note(Note("touch-hold", "Ch", "", [(2, 0j), (2.2, 0j)], 2)),
    ]
    joint = Task.from_note(Note("slide", "1-5", "", [(3, 1j), (4, -1j)], 2))
    joint.stamp = joint.start
    rows = hand_states([*tasks, joint], 5)
    assert rows == [
        [0, 0.5, "off"],
        [0.5, 0.5, "tap"],
        [0.5, 1, "off"],
        [1, 1.5, "tap"],
        [1.5, 2, "off"],
        [2, 2.2, "touch"],
        [2.2, 3, "off"],
        [3, 3, "tap"],
        [3, 4, "touch", 2, "1-5"],
        [4, 5, "off"],
    ]
    assert hand_states([], 5) == [[0, 5, "off"]]


@pytest.mark.parametrize(
    "body", ["8b<4[8:27]b*>4[8:27]", "2q3[2:7]/7p6[2:7]", "8<8[1:2]"]
)
def test_preserve_star_clock_and_all_corners_while_stopping_for_a_tail(body):
    notes = score(body)
    source = [n.export() for n in notes]
    traces = designs(notes, CFG)
    assert traces
    override = scheduled_paths(notes, [], CFG)
    for n in notes:
        if n.kind != "slide":
            continue
        a, b = traces[id(n)].passes
        assert a.start == pytest.approx(n.start) and b.end == pytest.approx(n.end)
        assert a.end + 1 < b.start and a.path[-1][1] == pytest.approx(b.path[0][1])
        path = traces[id(n)].combined()
        assert path.at((a.end + b.start) / 2) == pytest.approx(a.path[-1][1])
        assert abs(n.at((a.end + b.start) / 2) - path.at((a.end + b.start) / 2)) > 0.1
        assert any(row == path.export()["path"] for row in override.values())
        length = lambda m: sum(abs(x - y) for (_, x), (_, y) in pairwise(m.path))
        assert length(n) == pytest.approx(length(a) + length(b), abs=1e-6)
        assert length(b) < 0.35 * length(n)
    assert [n.export() for n in notes] == source
    assert designs(notes, {**CFG, "slide_mode": "follow"}) == {}
    assert not designs(notes, {**CFG, "cabinet": {}})


def test_crossing_pair_tracks_the_branch_and_lifts_during_the_pause():
    notes = score("2q3[2:7]/7p6[2:7]")
    traces = designs(notes, CFG)
    first, second = traces.values()
    assert len(first.folds) == 2 and first.folds == second.folds
    assert all(
        abs(z.real) * 340 > 99
        for trace in (first, second)
        for g in trace.guides
        for _, z in g.path
    )
    arms, timing = arrange(notes, 9, traces=traces)
    assert not timing
    tracks = timeline(arms, 9)
    for rows in tracks.values():
        contact = [r for r in rows if r[2] == "touch"]
        assert len(contact) == 4
        assert contact[0][4] == contact[2][4] == contact[3][4] != contact[1][4]
        assert [*first.rest, "off"] in rows
    [(a, b)] = breaks(tracks, 9)
    assert first.rest[0] < a < b < first.rest[1]


def test_independently_timed_mirror_preserves_each_start_and_end():
    notes = score("4x>5[0.6757##7.014],5x<4[0.6784##6.9902]", div=68)
    a, b = [n for n in notes if n.kind == "slide"]
    # Real independent clocks with a common tail, a few microseconds apart.
    new_start = a.start + 0.024
    scale = (a.end + 0.00001 - new_start) / (b.end - b.start)
    b.path = [(new_start + (t - b.start) * scale, z) for t, z in b.path]
    traces = designs(notes, CFG)
    assert len(traces) == 2
    for n in (a, b):
        trace = traces[id(n)]
        assert trace.paired and len(trace.folds) == 1
        for paths in (trace.passes, trace.guides):
            assert paths[0].start == pytest.approx(n.start, abs=1e-7)
            end = n.end if paths is trace.passes else trace.partner.end
            assert paths[-1].end == pytest.approx(end, abs=1e-7)


def test_short_slides_and_busy_two_handed_sections_arent_split():
    assert not designs(score("1-5[8:1]"), CFG)
    assert not designs(score("1-5[1:2],,,2/8"), CFG)
    assert not designs(score("1-5[1:2],,,2h[4:2]"), CFG)


def test_decimal_wait_at_same_key_allows_one_hand_to_reverse_without_early_clear():
    # Two individually rounded durations can overlap by microseconds.
    t = 2 - 0.000024
    a = Note("slide", "2-5", "", [(1, 1j), (2, -1j)], 0.5)
    b = Note("slide", "5-2", "", [(t, -1j), (3, 1j)], 1.5)
    notes = [a, b]
    assert windows(notes, "follow") == {}
    assert windows(notes, "adaptive") == {t: [0.018]}
    arms, timing = arrange(notes, 4)
    assert timing == [(t, 0.018)]
    assert any(
        [(q.start, q.end) for q in arm if q.note] == [(1, 2), (t + 0.018, 3)]
        for arm in arms
    )
    assert b.start == t and a.end == 2
    for time, point in [(t, 1j), (1.998, -1j), (2, -1j), (2.001, -1j)]:
        b.path[0] = time, point
        assert not windows(notes, "adaptive")


@pytest.mark.parametrize(
    "body,near",
    [
        ("B3,E5,6<3[4:1],,B3/E4,B5/E5,E8,E1,E2,E3", 1),
        ("B6,E5,3>6[4:1],,B6/E6,B4/E5,E2,E1,E8,E7", 0),
    ],
)
def test_opposite_hand_keeps_touch_pairs_at_slide_launch(body, near):
    notes = score(body)
    assert sum(n.guide.kind == "touch_pad" for n in touch_strokes(notes, 340)) == 2
    arms, offsets = arrange(notes, 4, touch_offset_px=(14, 10))
    assert not offsets
    assert sum(q.action == "touch" for q in arms[near]) >= 4
    assert any(q.note and q.note.kind == "slide" for q in arms[1 - near])


@pytest.mark.parametrize(
    "body,side", [("7V52[4:1]/8V61[4:1]", 1), ("2V47[4:1]/1V38[4:1]", 0)]
)
def test_crossing_cost_sees_inside_a_double_v_and_only_prices_shared_time(body, side):
    n, m = [q for q in score(body) if q.kind == "slide"]
    costs = [crossing_cost(n, m), crossing_cost(m, n)]
    assert costs[side] < costs[1 - side]
    assert crossing_cost(None, m) == 0
    assert crossing_cost(n, Task.tap(0, 0).note) == 0
    original = n.path
    n.path = [(t + 1, z) for t, z in original]
    assert crossing_cost(n, m) == 0


def test_mismatched_contact_and_full_early_clear_are_detected():
    chart = {"notes": [{"path": [[1, 0, 0], [3, 1, 1]], "head": 0.5, "token": "1-5"}]}
    tracks = {
        "R": [[0, 1, "off"], [1, 2, "touch", 0.25, "1-6"], [2, 4, "off"]],
        "L": [[0, 4, "off"]],
    }
    hits = [{"token": "1-6", "kind": "slide", "hand": "R", "start": 1, "end": 2}]
    assert not validate_tracks(tracks, 4, hits)
    assert validate_tracks(tracks, 4, [{**hits[0], "hand": "L"}])
    assert validate_tracks(tracks, 4, [{**hits[0], "kind": "hold"}])

    def check(t, u, h="R"):
        return inspect_brushes(chart, [{"index": 0, "events": [[t, u, h]]}], tracks)

    assert not check(1.2, 1.3)
    assert all([check(0.9, 1.1), check(1.2, 3), check(1.2, 1.5, "L"), check(2.2, 2.8)])
    tracks["R"][1][3:] = [0.5, "1-5"]
    assert check(1.2, 1.5)
    assert list(active_intervals({**hits[0], "handoffs": [1.4, 1.8]})) == [
        ("R", 1, 1.4),
        ("L", 1.4, 1.8),
        ("R", 1.8, 2),
    ]


def test_a_gesture_without_lift_or_recovery_is_rejected():
    tracks = {h: [[0, 5, "off"]] for h in "RL"}
    chart = {"rest_gestures": [{"start": 1, "end": 4, "kind": "wipe"}]}
    motion = {"Curves": [{"Id": "ParamHandRF", "Segments": [0, 1]}]}
    [check] = gesture_checks(chart, motion, tracks)
    assert not check["passed"]


def test_coincident_wifi_press_accepts_only_near_identical_physical_contacts():
    from live2d_maimai.backend.verify import assess

    [note] = score("8")
    config = {"center": [0, 0], "radius": 340}
    z = 340 * note.at(1)
    tracks = {
        "R": [[0, 1, "off"], [1, 2, "touch"]],
        "L": [[0, 1, "off"], [1, 1, "tap"], [1, 2, "touch"]],
    }

    def observed(offset):
        return assess([note], config, [1], {1: (z + 0.01, z + offset)})[1]

    hits = observed(0.03)
    assert hits[0]["hand"] == "R" and hits[0]["coincident_hand"] == "L"
    assert not validate_tracks(tracks, 2, hits)
    assert validate_tracks(tracks, 2, observed(1.0))
    tracks["L"].pop(1)
    assert validate_tracks(tracks, 2, hits)


def test_a_raised_glove_cannot_win_a_subpixel_tie():
    from live2d_maimai.backend.verify import assess, contact_lift

    [note] = score("5")
    camera = {"articulation": True, "reach_depth": 470}
    config = {"center": [0, 0], "radius": 340, "cabinet": camera}
    z = 340 * note.at(1)
    motion = {
        "Curves": [
            {"Id": "ParamArmR9", "Segments": [0, 0.56]},
            {"Id": "ParamArmL9", "Segments": [0, 0]},
        ]
    }
    _, [hit] = assess([note], config, [1], {1: (z + 0.03, z + 0.04)}, motion=motion)
    assert hit["hand"] == "L" and "coincident_hand" not in hit
    assert contact_lift(motion, camera, [hit])["maximum"] == 0
    motion["Curves"][1]["Segments"][1] = 0.7
    _, hits = assess([note], config, [1], {1: (z + 0.03, z + 0.04)}, motion=motion)
    assert contact_lift(motion, camera, hits)["maximum"] > 35


@pytest.mark.parametrize("pattern", ("5v2[8:1]/7v2[8:1]", "1-5[8:1]/2-5[8:1]"))
def test_shared_tail_begins_only_after_last_convergence(pattern):
    notes = score(pattern)
    arms, _ = arrange(notes, 4, traces=designs(notes, CFG))
    a, b = [q.rail for arm in arms for q in arm if q.rail]
    tracks = timeline(arms, 4)
    rows = [q for tr in tracks.values() for q in tr if q[2] == "touch"]
    assert len(rows) == 2
    for row, peer in zip(rows, reversed(rows)):
        [(head, token, since)] = row[5]
        assert [head, token] == peer[3:5]
        assert a.start < since < a.end
        assert abs(a.at(since) - b.at(since)) * 340 <= 12
        assert abs(a.at(since - 0.00001) - b.at(since - 0.00001)) * 340 > 12
    idx = next(
        i for i, n in enumerate(notes) if n.token == rows[1][4] and n.kind == "slide"
    )
    data = {"notes": [n.export() for n in notes]}

    def check(t):
        return inspect_brushes(
            data, [{"index": idx, "events": [[t, t + 0.0002, "R"]]}], tracks
        )

    assert not check(since - 0.001)
    assert check(since + 0.001)


def test_rail_crossing_is_not_shared_ownership():
    def stroke(path, begin=1):
        rail = Note("slide", "1-5", "", path, 0)
        task = Task.from_note(rail)
        task.rail = rail
        task.ownership = ((begin, rail.end, 0, "1-5"),)
        return task

    a = stroke([(1, 0j), (3, 1j)])
    # First half coincides. A later bend in *only one* path splits them.
    b = stroke([(1, 0j), (2, 0.5j), (2.5, 1 + 0.75j), (3, 1j)])
    assert shared_tail(a, b, 300) == pytest.approx(3 - 0.5 * 12 / 300)
    assert shared_tail(b, a, 150) == pytest.approx(3 - 0.5 * 12 / 150)
    # Neither an open-ended near miss nor a later arrival qualifies.
    assert shared_tail(a, stroke([(1, 0j), (3, 1.01j)]), 300) is None
    assert shared_tail(a, stroke([(1, 0j), (3.001, 1j)]), 300) is None
    # A handoff must transfer the new owner, never the earlier one.
    assert shared_tail(a, stroke([(1, 0j), (3, 1j)], 2.99), 300) == 2.99
