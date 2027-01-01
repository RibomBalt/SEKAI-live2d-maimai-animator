"""A slide and its intermediate TOUCHes are one gesture, scored separately."""

from itertools import pairwise

import pytest

from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.hands import timeline
from live2d_maimai.backend.plan import arrange, schedule, wait_for_slide
from live2d_maimai.backend.strokes import designs, scheduled_paths
from live2d_maimai.backend.verify import (
    measure_touch,
    slide_timing,
    surface_requests,
    ticks,
)

CFG = {
    "radius": 340,
    "center": [960, 598],
    "slide_mode": "adaptive",
    "cabinet": {"palm_slides": True},
}


def chart(pattern, bpm=238):
    return parse(f"&first=1\n&inote_5=({bpm}){{32}}{pattern},E")[1]


@pytest.mark.parametrize(
    "body", ["1xw5[8:1],,,,,,,,1b,B1,C1f,B5", "8xw4[8:1],,,,,,,,8b,B8,C1f,B4"]
)
def test_wifi_carries_touches_while_opening(body):
    notes = chart(body)
    before = [n.export() for n in notes]
    traces = designs(notes, CFG)
    assert len(traces) == 2
    assert sum(q.broad for arm in schedule(notes, 4) for q in arm) == 2
    carried = next(q for q in traces.values() if q.sensors)
    assert list(carried.sensors) == notes[-3:]
    arms, delays = arrange(notes, 4, traces=traces)
    assert not delays and not scheduled_paths(notes, delays, CFG)
    assert all(len([q for q in arm if q.broad]) == 1 for arm in arms)
    tracks = timeline(arms, 4)
    t = carried.source.start
    assert (
        sum(
            abs(a - t) < 1e-6 and mode == "tap"
            for seq in tracks.values()
            for a, _, mode, *_ in seq
        )
        == 1
    )
    for n in carried.sensors:
        assert all(
            any(a < n.start < b and mode == "touch" for a, b, mode, *_ in seq)
            for seq in tracks.values()
        )
    assert len([q for arm in arms for q in arm if q.stamp]) == 2
    assert before == [n.export() for n in notes]
    checks = surface_requests(notes, CFG)
    for n in notes[-3:]:
        assert any(row["time"] == n.start and row.get("targets") for row in checks)
    assert any(len(row.get("rails", [])) == 2 for row in checks)


def test_retime_one_of_two_busy_hands_without_teleport_or_shortcut():
    notes = chart("1-5[8:1]/8-4[8:1],,,,,,,,1/8,C1f", 182)
    raw = [n.export() for n in notes]
    traces = designs(notes, CFG)
    [trace] = traces.values()
    sensor = notes[-1]
    assert trace.sensors == (sensor,)
    original = trace.source
    [passage] = trace.passes
    assert abs(original.at(sensor.start)) == pytest.approx(0.5)
    assert abs(passage.at(sensor.start)) < 1e-8
    assert passage.path[0] == original.path[0]
    assert passage.path[-1] == original.path[-1]
    assert all(b > a for (a, _), (b, _) in pairwise(passage.path))
    assert sum(
        abs(x - y) for (_, x), (_, y) in pairwise(passage.path)
    ) == pytest.approx(2)
    _, delays = arrange(notes, 4, traces=traces)
    assert not delays
    assert scheduled_paths(notes, delays, CFG) == {
        str(notes.index(original)): passage.export()["path"]
    }
    assert raw == [n.export() for n in notes]
    assert not designs(notes, dict(CFG, slide_mode="follow"))


def test_touch_gap_is_measured_on_carrier_even_if_other_hand_is_closer():
    notes = chart("1-5[8:1],,,,,,,,,,C1")
    trace = next(iter(designs(notes, CFG).values()))
    styled = {id(trace.source): (1, trace, 1, 0.0, 0.0)}
    n = notes[-1]
    layer = {"touches": [[notes.index(n), n.start, 0, 25]]}
    groups, fixed = measure_touch(notes, CFG, {}, lambda *args: 0, layer, styled)
    carrier, wide, hit = fixed[id(n)]
    assert carrier == 1 and wide and groups[0]["on_slide"] == 1
    assert hit["gap_px"] > 24


def test_a_touch_off_the_rail_or_during_wait_keeps_its_own_job():
    assert not designs(chart("1-5[8:1],C1,,,,,,,,,A3"), CFG)
    assert not designs(chart("1-5[8:1],,,,,,,,,,C1h[8:1]"), CFG)


@pytest.mark.parametrize(
    "grid,rail,keys",
    [(384, "1b-5[8:1]", "1b/8bh[1:2]"), (96, "8-4[8:1]", "2/8")],
)
def test_diameter_during_two_key_strikes_carries_the_next_c(grid, rail, keys):
    prefix = f"&first=1\n&inote_5=(185){{{grid}}}" + rail + "," * (grid // 4)
    _, notes = parse(prefix + keys + ",C1f,E")
    original = [n.export() for n in notes]
    traces = designs(notes, CFG)
    [tr] = traces.values()
    [(sensor, tick, source)] = tr.contacts()
    assert tr.fixed_clock and source is tr.source and sensor is notes[-1]
    assert 0 < tick - sensor.start <= 1 / 60
    [line] = tr.passes
    assert abs(line.at(tick)) * 340 < 60
    assert sum(abs(b - a) for (_, a), (_, b) in pairwise(line.path)) == pytest.approx(2)
    arms, delays = arrange(notes, 6, traces=traces)
    assert not delays
    assert scheduled_paths(notes, delays, CFG) == {
        str(notes.index(source)): line.export()["path"]
    }
    owners = {i: h for h, arm in enumerate(arms) for q in arm for i in q.events}
    launch = next(
        n for n in notes if n.kind == "tap" and n.at(tick) == source.path[0][1]
    )
    assert (
        owners[notes.index(launch)]
        == owners[notes.index(source)]
        == owners[len(notes) - 1]
    )
    for i, n in enumerate(notes):
        if n.kind == "hold":
            [held] = [q for q in arms[owners[i]] if i in q.events]
            assert owners[i] != owners[
                notes.index(source)
            ] and held.end == pytest.approx(n.end)
    assert [n.export() for n in notes] == original
    assert not designs(notes, dict(CFG, slide_mode="follow"))
    for body in ("2/7,C1f", keys + ",C1f/B1", keys + ",C1h[8:1]"):
        _, other = parse(prefix + body + ",E")
        assert not any(tr.sensor_times for tr in designs(other, CFG).values())


@pytest.mark.parametrize(
    "rails,keys", [("1x-5[8:1]/5x-1[8:1]", "1b/5b"), ("8-4[8:1]/4-8[8:1]", "8/4")]
)
def test_opposed_diameters_lead_with_the_low_hand_then_exchange(rails, keys):
    score = f"&first=1\n&inote_5=(200){{384}}{rails}" + "," * 96 + keys
    _, notes = parse(score + ",C1f,E")
    original = [n.export() for n in notes]
    traces = designs(notes, CFG)
    up, down = sorted(traces.values(), key=lambda tr: -tr.source.path[0][1].imag)
    [(sensor, t, source)] = up.contacts()
    assert source is up.source and sensor is notes[-1]
    assert not down.sensors and 0 < t - sensor.start <= 1 / 60
    [meeting] = up.folds
    assert down.folds == (meeting,) and t < meeting
    assert abs(up.passes[0].at(t)) < abs(down.passes[0].at(t))
    arms, delays = arrange(notes, 3, traces=traces)
    assert not delays and all(sum(not q.idle for q in arm) == 2 for arm in arms)
    clocks = scheduled_paths(notes, delays, CFG)
    for tr in (up, down):
        [line] = tr.passes
        assert abs(line.at(meeting)) < 1e-6
        assert all(a < b for (a, _), (b, _) in pairwise(line.path))
        assert clocks[str(notes.index(tr.source))] == line.export()["path"]
    assert [n.export() for n in notes] == original


@pytest.mark.parametrize(
    "pair", ["2<8[4:1]-4[4:1]/5pp4[2:1]", "7>1[4:1]-5[4:1]/4qq5[2:1]"]
)
def test_turn_into_diameter_keeps_fingers_apart_at_low_common_key(pair):
    notes = chart(pair, 185)
    a, b = designs(notes, CFG).values()
    assert a.source.path[-1][1] == b.source.path[-1][1]
    assert a.passes == (a.source,) and b.passes == (b.source,)
    p, q = a.guides[0].path[-1][1], b.guides[0].path[-1][1]
    assert 295 < abs(p - q) * 340 < 297


def test_opening_row_is_one_continuous_pass_and_six_independent_measurements():
    score = "&first=1\n&inote_5=(235){48}1-5[8:1]/2-5[8:1]" + "," * 13
    _, notes = parse(score + "C1f/B2/B3/E3/B4/E5,E")
    original = [n.export() for n in notes]
    traces = designs(notes, CFG)
    arms, timing = arrange(notes, 4, traces=traces)
    assert not timing
    assert all(sum(not task.idle for task in arm) == 2 for arm in arms)
    assert all(sum(len(task.sensor_hits) for task in arm) == 3 for arm in arms)
    paths = scheduled_paths(notes, timing, CFG)
    assert set(paths) == {"2", "3"}
    for q in notes[2:4]:
        tr = traces[id(q)]
        [stroke] = tr.passes
        assert stroke.at(q.start) == pytest.approx(q.at(q.start))
        assert stroke.at(q.end) == pytest.approx(q.at(q.end))
        assert sum(abs(v - z) for (_, z), (_, v) in pairwise(stroke.path)) == (
            pytest.approx(abs(q.path[-1][1] - q.path[0][1]))
        )
        assert all(t < u for (t, _), (u, _) in pairwise(stroke.path))
        assert paths[str(notes.index(q))] == stroke.export()["path"]
    assert [n.export() for n in notes] == original
    assert not designs(notes, dict(CFG, slide_mode="follow"))
    requests = {
        (i, row["time"])
        for row in surface_requests(notes, CFG)
        for i, *_ in row.get("targets", [])
    }
    tail = notes[-1]
    tr = traces[id(notes[2])]
    tick = next(t for n, t, _ in tr.contacts() if n is tail)
    assert tick > tail.start
    assert {(9, tick), (9, tail.start)} <= requests
    # At the selected instant only the wrong glove is covering E5.
    masks = {"touches": [[9, tail.start, 0, 0], [9, tick, 25, 0]]}
    styled = {id(tr.source): (2, tr, 0, 0, 0)}
    _, fixed = measure_touch(notes, CFG, {}, lambda *args: 0, masks, styled)
    assert fixed[id(tail)][2]["gap_px"] > 24
    _, remote = parse(score + "C1f/B2/B3/E7/B4/E5,E")
    assert not any(q.sensors for q in designs(remote, CFG).values())


def test_mirrored_slide_keeps_both_heads_stationary_until_launch():
    notes = chart("2/7,,,,1x-5[8:1]/8x-4[8:1]")
    arms, _ = arrange(notes, 4, traces=designs(notes, CFG))
    for arm in arms:
        i = next(i for i, q in enumerate(arm) if q.broad)
        assert wait_for_slide(arm[i - 1], arm[i])


def test_outer_touch_run_includes_the_finish_and_frees_the_other_hand():
    notes = chart("5<1b[4:1],,,,,,,,A5/1,,A6,,A7,,A8,,A1/6", 160)
    original = [n.export() for n in notes]
    traces = designs(notes, CFG)
    [tr] = traces.values()
    assert [q.token for q in tr.sensors] == ["A5", "A6", "A7", "A8", "A1"]
    assert tr.source.start == pytest.approx(tr.sensors[0].start)
    assert tr.source.end == pytest.approx(tr.sensors[-1].start)
    arms, timing = arrange(notes, 4, traces=traces)
    [holder] = [h for h, arm in enumerate(arms) if any(1 in q.events for q in arm)]
    assert all(
        any(i in q.events for q in arms[holder])
        for i, n in enumerate(notes)
        if n.kind == "touch"
    )
    assert all(
        any(i in q.events for q in arms[1 - holder])
        for i, n in enumerate(notes)
        if n.kind == "tap"
    )
    assert not timing
    assert [n.export() for n in notes] == original


def test_outer_touch_at_an_arc_join_is_claimed_exactly_once():
    notes = chart("4>8[4:1],,,,,,,,8b<4[4:1]/A4,,A3,,A2,,A1,,A8,,A7,,A6,,A5,,A4", 160)
    groups = designs(notes, CFG)
    hits = [q for tr in groups.values() for q in tr.sensors]
    assert len(groups) == 2
    assert len(hits) == len(set(map(id, hits))) == 9


def test_decimal_audio_origin_does_not_split_a_hit_and_its_hand_state():
    _, notes = parse("&first=1.5333\n&inote_5=(160){4}E5/B4/B5/8,E")
    arms, _ = arrange(notes, 4)
    times = [q.start for arm in arms for q in arm if q.stamp is not None]
    assert all(t == 1.5333 or abs(t - 1.5333) > 0.001 for t in times)


@pytest.mark.parametrize(
    "keys,side", [("2-5[24:1]/6-1[24:1]", "2"), ("7-4[24:1]/3-8[24:1]", "7")]
)
def test_c_falls_under_the_lower_glove_between_separated_chords(keys, side):
    _, notes = parse(f"&first=1\n&inote_5=(70){{48}}{keys}" + "," * 13 + "C1f,E")
    raw = [n.export() for n in notes]
    traces = designs(notes, CFG)
    assert len(traces) == 2
    [carried] = [tr for tr in traces.values() if tr.sensors]
    assert carried.source.token.startswith(side)
    assert carried.sensors == (notes[-1],)
    assert carried.passes[0] is carried.source
    assert 125 < abs(carried.source.at(notes[-1].start)) * 340 < 135
    arms, delays = arrange(notes, 5, traces=traces)
    assert not delays
    assert len([q for arm in arms for q in arm if q.broad]) == 2
    assert [n.export() for n in notes] == raw


def test_c_does_not_attach_to_remote_chords():
    _, notes = parse(
        "&first=1\n&inote_5=(70){48}2-4[24:1]/6-8[24:1]" + "," * 13 + "C1f,E"
    )
    assert not any(tr.sensors for tr in designs(notes, CFG).values())


@pytest.mark.parametrize(
    "body,near",
    [
        ("1w5[32:3]" + "," * 18 + "B1,C1f,B4/B5/B6", {"B1", "C1f", "B4", "B5"}),
        ("8w4[32:3]" + "," * 18 + "B8,C1f,B3/B4/B5", {"B8", "C1f", "B4", "B5"}),
        ("4w8[32:3]" + "," * 18 + "B4,C1f,B1/B7/B8", {"B4", "C1f", "B1"}),
        ("5w1[32:3]" + "," * 18 + "B5,C1f,B1/B2/B8", {"B5", "C1f", "B8"}),
    ],
)
def test_wifi_transverse_row_uses_both_palms_and_one_progress_clock(body, near):
    _, notes = parse(f"&first=1\n&inote_5=(189){{64}}{body},E")
    raw = [n.export() for n in notes]
    traces = designs(notes, CFG)
    assert len(traces) == 2
    assert near in [{n.token for n in tr.sensors} for tr in traces.values()]
    touched = [id(n) for tr in traces.values() for n in tr.sensors]
    assert len(set(touched)) == len(touched) == 5
    arms, delays = arrange(notes, 4, traces=traces)
    assert all(any(q.broad for q in arm) for arm in arms)
    paths = scheduled_paths(notes, delays, CFG)
    if body[0] in "18":
        assert len(paths) == 3
        # The guide continues to travel linearly, the three clearance
        # fronts go through the B sensors at the same accelerated phase.
        for key, path in paths.items():
            n = notes[int(key)]
            t, x, y = next(row for row in path if abs(row[0] - notes[-1].start) < 1e-6)
            delta = n.path[-1][1] - n.path[0][1]
            assert abs((complex(x, y) - n.path[0][1]) / delta - 0.77917) < 1e-4
            assert abs(n.at(t) - complex(x, y)) > 0.15
    else:
        assert all(tr.palm_angle is not None for tr in traces.values())
        assert not paths
    assert not delays
    assert [n.export() for n in notes] == raw


@pytest.mark.parametrize(
    "head,chord", [("5w1b[12:1]", "D1/A1f/D2"), ("4w8[12:1]", "D8/A8f/D1")]
)
def test_low_wifi_spreads_between_the_displayed_rays(head, chord):
    _, notes = parse(
        "&first=1\n&inote_5=(132){96}"
        + head
        + "," * 24
        + head[0]
        + "bx,,,"
        + chord
        + ",E"
    )
    original = [n.export() for n in notes]
    traces = designs(notes, CFG)
    assert len(traces) == 2
    assert sorted(len(s.sensors) for s in traces.values()) == [1, 2]
    arms, timing = arrange(notes, 4, traces=traces)
    assert all(any(q.broad for q in arm) for arm in arms)
    assert not timing
    for tr in traces.values():
        a, b = [v for _, v in tr.source.path]
        ray = tr.target(b) - a
        assert tr.inset and tr.target(a) == a and abs(tr.target(b)) == pytest.approx(1)
        assert (ray / (b - a)).real * abs(b - a) == pytest.approx((ray / -a).real)
        assert tr.guides[0].path[-1][1] == pytest.approx(tr.target(b))
        # The real contact clock is continuous and leaves a tail.
        [s] = tr.passes
        assert all(
            t > u and abs(q - a) > abs(p - a) for (u, p), (t, q) in pairwise(s.path)
        )
        assert abs(s.at(notes[-1].start) - a) / abs(b - a) == pytest.approx(0.84)
    assert len(scheduled_paths(notes, [], CFG)) == 3
    req = surface_requests(notes, CFG)
    assert any(len(r.get("rails", [])) == 4 for r in req)
    assert [n.export() for n in notes] == original
    assert not designs(notes, {**CFG, "slide_mode": "follow"})


def test_early_c_uses_only_the_diameter_in_a_mixed_pair():
    # The 2→5 and 4→8 stars launch with two key strikes. C arrives
    # 3.8 ms later, too early for a separate press and return.
    prefix = "&first=1\n&inote_5=(163){384}2x-5b[8:1]/4x-8b[8:1]" + "," * 96
    _, notes = parse(prefix + "2b/4b>5p4[4:13],C1f,E")
    c = next(n for n in notes if n.kind == "touch")
    keys = [
        n
        for n in notes
        if n.token in {"2b", "4b>5p4[4:13]"} and n.kind in {"star", "tap"}
    ]
    rails = [n for n in notes if n.kind == "slide" and n.start < c.start]
    original = [q.export() for q in notes]
    traces = designs(notes, CFG)
    [tr] = [q for q in traces.values() if q.sensors]
    assert tr.source is rails[1] and tr.fixed_clock
    [(pad, time, source)] = tr.contacts()
    assert pad is c and source is rails[1]
    assert 0 < time - c.start < 1 / 60
    assert abs(tr.passes[0].at(time)) * 340 < 60
    arms, delays = arrange(notes, 9, traces=traces)
    owners = {i: h for h, arm in enumerate(arms) for q in arm for i in q.events}
    for rail, key in zip(rails, keys, strict=True):
        assert owners[notes.index(rail)] == owners[notes.index(key)]
    assert owners[notes.index(c)] == owners[notes.index(rails[1])]
    assert str(notes.index(rails[0])) not in scheduled_paths(notes, delays, CFG)
    assert [q.export() for q in notes] == original


@pytest.mark.parametrize("hook", ["1p5[8:1]*q5[8:1]", "8q4[8:1]*p4[8:1]"])
def test_center_touch_enters_a_mirror_fork_without_rewinding(hook):
    from live2d_maimai.backend.handplan import describe
    from live2d_maimai.backend.plan import samples

    meta, notes = parse(f"&first=1\n&inote_5=(180){{4}}{hook},C,E")
    original = [n.export() for n in notes]
    traces = designs(notes, CFG)
    [carrier] = [q for q in traces.values() if q.sensors]
    assert carrier.fixed_clock
    assert carrier.sensors == (notes[-1],)
    assert all(tr.passes == (tr.source,) and tr.paired for tr in traces.values())
    arms, timing = arrange(notes, 4, traces=traces)
    rows = describe(notes, meta, arms, timing)["notes"]
    assert not timing
    assert rows[-1]["info"]["on_slide"] == notes.index(carrier.source)
    assert rows[-1]["hand"] != rows[0]["hand"]
    assert rows[-1]["info"]["hit"] == rows[-1]["time"]
    assert all(q["time"] == q["stroke_start"] for q in rows if q["kind"] == "slide")
    h = "RL".index(rows[-1]["hand"])
    launch = notes[-1].start
    assert (
        max(
            abs(z) * 340 for t, z in samples(arms[h], h) if launch <= t < launch + 0.045
        )
        < 175
    )
    assert [n.export() for n in notes] == original


def test_early_center_on_solo_diameter_with_opposite_key():
    prefix = "&first=1\n&inote_5=(235){96}4-8[8:1]" + "," * 24
    _, notes = parse(prefix + "1b,C1f,E")
    traces = designs(notes, CFG)
    [trace] = traces.values()
    [(sensor, tick, rail)] = trace.contacts()
    assert sensor is notes[-1] and rail.kind == "slide"
    assert 0 < tick - sensor.start < 1 / 60
    arms, timing = arrange(notes, 4, traces=traces)
    assert not timing
    owners = {i: h for h, arm in enumerate(arms) for q in arm for i in q.events}
    key = next(n for n in notes if n.kind == "tap")
    assert (
        owners[notes.index(sensor)]
        == owners[notes.index(rail)]
        != owners[notes.index(key)]
    )


def test_wifi_free_transfer_is_separate_from_a_hover_and_keeps_landing_error():
    notes = chart("1xw5[8:1],,,,,,,,1b,B1,C1f,B5")
    traces = designs(notes, CFG)
    rail = next(
        q for q in traces.values() if q.guides[0].path[0][1] != q.source.path[0][1]
    )
    star = next(n for n in notes if n.kind == "star")
    start, goal = rail.guides[0].path[0]
    origin = star.path[0][1]
    offset = abs(goal - origin) * CFG["radius"]
    assert offset > 100
    samples = {}
    for t in ticks(star.start, start, 60):
        z = origin + (goal - origin) * (t - star.start) / (start - star.start)
        samples[t] = (complex(*CFG["center"]) + z * CFG["radius"], 0j)
    records = [
        {
            "kind": n.kind,
            "hand": "R",
            "token": n.token,
            "start": n.start,
            "end": n.end,
            "at": n.start,
            "stroke_start": n.start,
        }
        for n in [star, rail.source]
    ]
    records[1].update(guide_offset_px=offset, launch_error_px=26)
    timing = slide_timing([star, rail.source], CFG, samples, records)
    assert not timing["hovers"]
    [flight] = timing["transfers"]
    assert flight["launch_error_px"] == 26 and flight["maximum_px"] > 100
