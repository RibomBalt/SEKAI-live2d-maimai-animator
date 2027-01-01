from cmath import rect
from itertools import pairwise
from math import pi

import pytest

from live2d_maimai.backend.articulation import gesture, smooth
from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.clearance import coordinate, plan_stops
from live2d_maimai.backend.config import Config, Movement
from live2d_maimai.backend.phrasing import (
    beat,
    clearing_paths,
    shift,
    turns,
    windows,
)
from live2d_maimai.backend.plan import (
    REST,
    Task,
    arrange,
    rest_positions,
    schedule,
    tangent,
    transition,
)
from live2d_maimai.backend.posture import at, stage_motion
from live2d_maimai.backend.verify import assess, checkpoints, rest_measurements, ticks


def notes(tokens, div=16):
    return parse(f"&first=1\n&inote_5=(180){{{div}}}{tokens},E")[1]


def taps(arms):
    return sorted(
        (q.stamp, h) for h, arm in enumerate(arms) for q in arm if q.stamp is not None
    )


@pytest.mark.parametrize("div", [16, 24])
@pytest.mark.parametrize("keys", ["3,4,3,4,3,4", "7,8,7,8,7,8", "8,1,8,1,8,1"])
def test_alternate_trill_on_either_side(div, keys):
    ns = notes(keys, div)
    strikes = taps(schedule(ns, 4))
    assert len(strikes) == len(ns)
    assert all(h != k for (_, h), (_, k) in pairwise(strikes))
    assert [t for t, _ in strikes] == pytest.approx([n.start for n in ns])


@pytest.mark.parametrize("bpm", [180, 110])
def test_final_hold_head_completes_a_reversal(bpm):
    _, ns = parse(f"&first=1\n&inote_5=({bpm}){{16}}6,5,6h[8:1],,,E")
    [(_, _, c, repeat)] = turns(ns)
    assert repeat and c.kind == "hold"
    arms, _ = arrange(ns, 3)
    hits = sorted(
        (q.start, h, q.end) for h, arm in enumerate(arms) for q in arm if q.events
    )
    assert [h for _, h, _ in hits] == [0, 1, 0]
    assert hits[-1][2] == pytest.approx(c.end)
    style = Movement(alternation_interval_ms=80)
    assert not list(turns(ns, style.alternation_interval))
    arms, _ = arrange(ns, 3, movement=style)
    assert not any(q.events for q in arms[1])
    assert not list(turns(notes("6h[16:1],5,6")))


def test_roll_is_not_a_trill_and_has_pass_through_tangent():
    ns = notes("6,7,8,1,2,3")
    assert not list(turns(ns))
    a, b, c = map(Task.from_note, ns[:3])
    v = tangent(a, b, c)
    for step in (b.first - a.last, c.first - b.last):
        assert (v.conjugate() * step).real > 0
    assert tangent(a, b, Task.tap(c.start, a.first)) == pytest.approx(0j)


def test_occupied_hand_keeps_hold_during_trill():
    ns = notes("8h[2:1],3,4,3,4,3")
    arms = schedule(ns, 4)
    assigned = next(i for i, a in enumerate(arms) if any(q.note is ns[0] for q in a))
    assert all(h != assigned for _, h in taps(arms))
    paths, _ = coordinate(arms, 340)
    path = paths[assigned]
    assert all(
        z == pytest.approx(ns[0].path[0][1])
        for t, z in path
        if ns[0].start <= t <= ns[0].end
    )


def test_late_stroke_frees_the_other_hand_but_preserves_head_and_tail():
    ns = notes("8-4[1:2],,," + ",".join(["7", "6"] * 11), 12)
    rail = next(n for n in ns if n.kind == "slide")
    arms, timing = arrange(ns, 5)
    [[start, offset]] = timing
    assert start == beat(rail.start)
    assert offset > 2
    assert taps(arms)[0][0] == 1
    assert all(a[1] != b[1] for a, b in pairwise(taps(arms)[1:]))
    stroke = next(q.note for arm in arms for q in arm if q.note)
    assert stroke.start == pytest.approx(rail.start + offset)
    assert stroke.path[-1] == rail.path[-1]
    assert stroke.end - stroke.start >= 0.21999
    assert clearing_paths(ns, timing)[str(ns.index(rail))] == stroke.export()["path"]
    fixed, no_offsets = arrange(ns, 5, "follow")
    assert no_offsets == []
    assert any(q.note is rail for h in fixed for q in h)


def test_shift_preserves_corners_order_and_clock_of_original():
    ns = notes("3-8V46[1:1],,,5,6,5,6")
    n = next(n for n in ns if n.kind == "slide")
    before = n.export()
    path = shift(n, 0.4)
    assert n.export() == before
    assert path.start == pytest.approx(n.start + 0.4)
    assert path.end == n.end
    assert all(t < u for (t, _), (u, _) in pairwise(path.path))
    remaining = iter(path.path)
    for _, v in n.path:
        assert any(z == v for _, z in remaining)
    for invalid in (-0.1, n.end - n.start):
        with pytest.raises(ValueError):
            shift(n, invalid)


def test_replay_rejects_endpoint_only_and_measures_follow_separately():
    ns = notes("8-4[1:1],,,3", 12)
    slide = next(n for n in ns if n.kind == "slide")
    offsets = windows(ns, "adaptive")[beat(slide.start)]
    late = shift(slide, offsets[-1])
    times = set(ticks(0, 4, 60))
    for n in [*ns, *(shift(slide, d) for d in offsets)]:
        times.update(checkpoints(n))
    times = sorted(times)
    samples = {t: (late.at(t) * 340, ns[-1].path[0][1] * 340) for t in times}
    cfg = {"center": [0, 0], "radius": 340, "slide_mode": "adaptive"}
    result, _ = assess(ns, cfg, times, samples)
    assert result["misses"] == []
    assert len(result["follow_misses"]) == 1
    assert result["retimed"][0]["stroke_start"] == late.start
    samples = {
        t: (late.at(late.start if t < late.end else late.end) * 340, y)
        for t, (_, y) in samples.items()
    }
    result, _ = assess(ns, cfg, times, samples)
    assert result["misses"][0]["kind"] == "slide"


def test_long_transfer_has_room_to_settle_before_a_faster_approach():
    path = dict(transition(Task.tap(0, -0.8), Task.tap(0.5, -0.1), -0.6 + 0.2j))
    assert path[1 / 60] == pytest.approx(-0.8)
    assert path[0.25].real < -0.45
    # transition yields interior samples. The two tasks supply the endpoints.
    steps = [abs(q - p) for p, q in pairwise([-0.8, *path.values(), -0.1])]
    assert steps[0] < max(steps) * 0.1 and steps[-1] < max(steps) * 0.1
    assert steps.index(max(steps)) > len(steps) / 2


def test_recoil_zero_at_a_contact_and_absent_between_swept_taps():
    cfg = Config.read()
    arm = [
        Task.tap(0, 0j, 0),
        Task.tap(0.4, 0.5j, 0.4),
        Task.tap(0.42, 0.7j, 0.4),
        Task.tap(1, 1j, 1),
    ]
    points = [(q.start, q.first) for q in arm]
    values = dict(gesture(arm, points, 0, 1, cfg))
    assert all(dict(values[9])[t] == 0 for t, _ in points)
    assert max(v for t, v in values[9] if 0 < t < 0.4) == 1
    assert all(v == 0 for t, v in values[9] if 0.4 <= t <= 0.42)
    assert smooth([2] * 10, 5) == pytest.approx([2] * 10)


def test_idle_anchors_do_not_generate_repeat_hits_or_wrist_recoil():
    rest = REST[0]
    idle = [Task.tap(t, rest) for t in (0, 0.48, 3)]
    for a, b in pairwise(idle):
        assert not list(transition(a, b, rest))
    paths, _ = coordinate([idle, [Task.tap(t, REST[1]) for t in (0, 3)]], 340)
    path = paths[0]
    assert len(path) >= 181
    assert all(z == rest for _, z in path)
    values = dict(gesture(idle, path, 0, 3, Config.read()))
    for axis in (7, 8, 9):
        assert all(v == pytest.approx(values[axis][0][1]) for _, v in values[axis])
    a, b = [Task.tap(t, rest, t) for t in (0, 0.48)]
    assert any(z != rest for _, z in transition(a, b, rest))


def test_posture_anticipates_low_notes_and_returns_to_neutral():
    stage = stage_motion(notes("4,4,4,4,4,4,4"), 4)
    assert at(stage, 0) == pytest.approx((0, 0))
    assert at(stage, 4) == pytest.approx((0, 0))
    angle, dy = at(stage, 0.98)
    assert angle > 0 and dy < 0
    assert min(p[2] for p in stage) < -2


def test_missing_depth_or_compact_range_retains_wrist_and_forearm_rotation():
    cfg = Config.read()
    ranges = {
        f"ParamArm{side}{i}": v
        for side in "RL"
        for i, v in ((7, [-10, 0, 10]), (8, [-40, 0, 40]), (9, [-1, 0, 1]))
    }
    rig = {"ranges": ranges, "posture": [True, True]}
    # No calibrated middle finger for this compact rig. Only the contact
    # reference falls back, leaving the selected camera channels intact.
    assert cfg.for_rig(rig) == cfg.model_copy(update={"button_contact": "palm"})
    assert cfg.button_contact == "middle"
    primary = cfg.for_rig(rig, cfg.model / "v2_15nene_unit.model3.json")
    assert primary.cabinet.stabilize_elbows
    assert primary.cabinet.reach_depth > primary.cabinet.upper_length
    original = cfg.for_rig(
        rig, cfg.model.parent / "15nene_unit/15nene_unit.model3.json"
    )
    assert original.cabinet.stabilize_elbows
    assert original.cabinet.reach_depth > original.cabinet.upper_length
    assert not cfg.cabinet.stabilize_elbows
    del ranges["ParamArmL9"]
    assert cfg.for_rig(rig).cabinet.articulation
    ranges["ParamArmR8"] = [-1, -1, 1]
    assert cfg.for_rig(rig).cabinet.articulation
    del ranges["ParamArmR8"]
    assert not cfg.for_rig(rig).cabinet.articulation
    assert cfg.cabinet.articulation and cfg.for_rig(rig).cabinet.posture


def test_elbow_drives_a_sweep_while_relative_wrist_bend_stays_small():
    from live2d_maimai.backend.articulation import bearing

    cfg = Config.read()
    arm = [Task.tap(0, -0.6 + 0.6j, 0), Task.tap(0.3, -0.6 - 0.6j, 0.3)]
    points = [(q.start, q.first) for q in arm]
    axes = dict(gesture(arm, points, 0, 0.3, cfg))
    bends = [v for _, v in axes[7]]
    forearm = [v * 2.5 - 45 for _, v in axes[8]]
    assert max(forearm) - min(forearm) > 40
    assert max(map(abs, bends)) <= 9
    assert max(abs(b - a) for a, b in pairwise(bends)) < 1
    assert all(-112 <= bearing(x, y)[0] <= 24 for x in (-1, 1) for y in (-1, 1))


def test_low_reach_anticipation_is_continuous_and_local():
    from live2d_maimai.backend.articulation import lead_low_reaches

    cfg = Config.read()
    heights = [100] * 21
    heights[10] = cfg.cabinet.upper_length
    profile = lead_low_reaches([-20] * 21, heights, cfg.cabinet)
    assert profile[0] == profile[-1] == -20
    assert profile[10] > 0
    assert profile == pytest.approx(profile[::-1])
    assert all(abs(a - b) < 7 for a, b in pairwise(profile))


def test_body_reduces_crouch_for_a_simultaneous_high_target():
    from live2d_maimai.backend.posture import limit_crouch

    class Arm:
        spans = (100, 100)

        def compensate(self, z, angle, dy):
            return z.imag - dy

        def fit(self, target):
            return (target, 0), max(0, target - 1)

    base = [(i / 30, 0, 0) for i in range(91)]
    stage = [(i / 30, 0, -3) for i in range(91)]
    limited = limit_crouch(stage, base, [[(1.5, 0j)]], [Arm()])
    assert limited[45][2] == -0.75
    assert limited[0] == stage[0] and limited[-1] == stage[-1]
    assert all(abs(a[2] - b[2]) < 0.5 for a, b in pairwise(limited))


def test_four_nearby_hits_share_two_sweeps():
    ns = parse("&first=1.013\n&inote_5=(180){16}C/B6/B7/E7,E")[1]
    arms = schedule(ns, 4)
    assert [sum(not q.idle for q in arm) for arm in arms] == [2, 2]


def test_frame_bound_counts_only_geometrically_forced_misses():
    from live2d_maimai.backend.verify import frame_bound

    def bound(chord, start=1.01):
        ns = parse(f"&first={start}\n&inote_5=(180){{16}}{chord},E")[1]
        return sum(b["min_misses"] for b in frame_bound(ns, 340, 260.23))

    assert bound("Chf[1:0]/B3/E3/B4/B5/B6/E7") == 3
    assert bound("1b/B7/E7/D7f") == 1
    assert bound("C/B3/E3/B4") == 0
    # A beat on a display frame has three candidates within ±1 frame.
    assert bound("1b/B7/E7/D7f", 1) == 0


def test_rail_sampling_includes_checks_between_the_motion_keys():
    from live2d_maimai.backend.plan import contact

    rail = next(n for n in notes("3-8[4:1]") if n.kind == "slide")
    keys = dict(contact(Task.from_note(rail)))
    assert {round(t * 240) for t in ticks(rail.start, rail.end, 240)} <= {
        round(t * 240) for t in keys
    }
    assert len(checkpoints(rail)) > len(keys)


def test_side_reach_relaxes_the_waist_without_changing_contact():
    from live2d_maimai.backend.posture import constraints, limit_crouch

    class Arm:
        spans = (100, 100)

        def compensate(self, z, angle, dy):
            return z.real + angle + dy / 10

        def fit(self, target):
            return (min(target, 5), 0), max(0, target - 5)

    base = [(i / 30, 4.4, -1, 0j, 0.5, 1) for i in range(91)]
    stage = [(t, x, -1.3, *extra) for t, x, _, *extra in base]
    path = [[(k / 60, 1 + 0j) for k in range(85, 95)]]
    arm = [Arm()]
    assert list(constraints(stage, path, arm))
    limited = limit_crouch(stage, base, path, arm)
    assert not list(constraints(limited, path, arm))
    assert limited[:31] == stage[:31] and limited[61:] == stage[61:]
    assert 3.5 < limited[45][1] < 4.4
    assert limited[45][3:] == stage[45][3:]
    assert all(abs(a[1] - b[1]) < 0.15 for a, b in pairwise(limited))


@pytest.mark.parametrize("side", [0, 1])
def test_v2_elbow_anticipation_leaves_wrist_flexion_and_lift_intact(side):
    cfg = Config.read().model_copy(update={"button_contact": "palm"})
    camera = cfg.for_model(cfg.model).cabinet
    quiet = cfg.model_copy(
        update={"cabinet": camera.model_copy(update={"stabilize_elbows": False})}
    )
    live = cfg.model_copy(update={"cabinet": camera})
    sign = 1 if side == 0 else -1
    points = [
        (0, -0.6 * sign + 0.6j),
        (0.22, -0.6 * sign - 0.6j),
        (0.48, 0.7 * sign - 0.4j),
        (0.7, -0.6 * sign + 0.6j),
    ]
    tasks = [Task.tap(t, z, t) for t, z in points]
    a, b = [dict(gesture(tasks, points, side, 0.7, c)) for c in (quiet, live)]
    assert a[7] == b[7] and a[9] == b[9]
    assert a[8] != b[8]
    headings = [v * 2.5 - 45 for t, v in b[8]]
    assert max(headings) - min(headings) > 45
    assert max(abs(y - x) for x, y in pairwise(headings)) < 18

    # The finger pad extends past the palm. The elbow turns in before
    # the low strike, reducing the absolute arc without flexing the wrist.
    finger = live.model_copy(update={"button_contact": "middle"})
    c = dict(gesture(tasks, points, side, 0.7, finger))
    assert c[7] == b[7] and c[9] == b[9]
    tucked = [v * 2.5 - 45 for t, v in c[8]]
    inward = [p - q for p, q in zip(headings, tucked, strict=True)]
    assert min(inward) >= -1e-6 and 8 < max(inward) <= 10.001
    assert max(abs(y - x) for x, y in pairwise(tucked)) < 18
    assert max(tucked) - min(tucked) > 35


def test_v2_costume_damped_lag_only_adds_secondary_channels():
    from live2d_maimai.backend.motion import costume_motion, expression

    stage = [(k / 30, 3.0 if 30 <= k < 45 else 0.0, 0, 0j, 0, 0) for k in range(91)]
    faces = list(expression(stage, 3))
    costume_motion(stage, faces)
    assert not any(k.startswith(("ParamArm", "ParamHand")) for k in faces[0][1])
    ribbon = [params["ParamBodySwingC"] for t, params in faces]
    assert ribbon[0] == ribbon[-1] == 0
    assert ribbon[30] < ribbon[34] < 0 < ribbon[45]
    assert abs(ribbon[38]) < 0.02 * abs(ribbon[30])
    assert abs(ribbon[70]) < 0.001
    assert all(abs(value) <= 0.4 for value in ribbon)


def test_fast_unclipped_joint_does_not_cancel_lateral_sway():
    from live2d_maimai.backend.posture import limit_crouch

    class Arm:
        spans = (100, 100)

        def compensate(self, z, angle, dy):
            return z.real + angle

        def fit(self, target):
            return (target, 0), 0

    stage = [(k / 30, 4.0, -1.0) for k in range(91)]
    path = [[(1.5, 0j), (1.5 + 1 / 60, 38 + 0j)]]
    assert limit_crouch(stage, stage, path, [Arm()]) == stage


def test_fast_outer_roll_releases_each_button_without_retiming_the_hit():
    from live2d_maimai.backend.geometry import key
    from live2d_maimai.backend.plan import exposures, samples

    # Two consecutive sweeps at 168 BPM. The third button is already
    # close to the preceding display frame on the first pass.
    run = []
    for group in (0, 9):
        for i in range(4):
            stamp = round(3 / 7 + (group + i) * 5 / 168, 7)
            run.append(Task.tap(stamp, key(i + 1), stamp))
    first = exposures(run)
    steady = exposures(run, stabilize_elbows=True)
    assert first[30] == key(3) and steady[29] == key(3)
    assert steady[31] == key(4)
    assert all(
        k / 60 <= q.start + 1 / 60 and k / 60 >= q.start - 1 / 60
        for k, q in zip(sorted(steady), run, strict=True)
    )
    trajectory = dict(samples(run, 1, targets=steady))
    for hit in run:
        assert trajectory[hit.start] == hit.first


def test_isolated_button_takes_one_whole_hand_in_a_two_frame_window():
    from live2d_maimai.backend.verify import frame_bound

    chord = parse("&first=1.01\n&inote_5=(180){16}Cf/B3/A3/E4/8b,E")[1]
    [b] = frame_bound(chord, 340, 260.23)
    assert b["isolated_buttons"] == ["8b"]
    assert b["min_misses"] == 1
    assert b["min_misses_preserving_buttons"] == 2
    impossible = parse("&first=1.01\n&inote_5=(180){16}1/3/6,E")[1]
    [b] = frame_bound(impossible, 340, 260.23)
    assert b["min_misses_preserving_buttons"] is None


@pytest.mark.parametrize("radius", [290, 340, 370])
def test_park_on_outer_frame_and_keep_chord_assignments(radius):
    positions = rest_positions(radius)
    assert [z * radius for z in positions] == pytest.approx(
        [-(radius + 18), radius + 18]
    )
    ns = notes("2/7,6,7,8,1,2,3,4,5,6,C/B3/B6")
    arms, _ = arrange(ns, 6, radius=radius)
    assert taps(arms) == taps(schedule(ns, 6))
    for h, arm in enumerate(arms):
        assert arm[0].first == arm[-1].last == positions[h]


def test_neighboring_frame_selected_before_other_arm_crosses():
    tasks = [Task.tap(t, -0.55 + 0.8j, t) for t in (0, 3)]
    other = [(t, REST[0]) for t in (0.5, 1, 1.5)]
    stops, crossings = plan_stops(tasks, REST[0], other)
    assert not crossings
    assert stops[1] == pytest.approx(REST[0] * rect(1, -pi / 4))
    assert not plan_stops(tasks, REST[0], [(1, REST[1])])[0]


def test_parked_hand_lifts_temporarily_to_clear_a_full_ring():
    idle = [Task.tap(t, REST[1]) for t in (0, 4)]
    active = [
        Task.tap(k / 60, rect(1, (k - 120) * pi / 120), k / 60) for k in range(241)
    ]
    paths, lifts = coordinate([active, idle], 340)
    assert not lifts[0]
    assert len(paths[0]) == len(active)
    assert all(z == q.first for (_, z), q in zip(paths[0], active))
    assert dict(paths[1])[2].real > REST[1].real + 0.3
    assert all(z == REST[1] for t, z in paths[1] if abs(t - 2) > 0.7)
    depth = dict(gesture(idle, paths[1], 1, 4, Config.read(), retreats=lifts[1]))[9]
    assert dict(depth)[2] == 1
    assert all(v == 0 for t, v in depth if abs(t - 2) > 0.7)


def test_rest_measurement_rejects_sliding_between_two_idle_positions():
    cfg = {"center": [0, 0], "radius": 340}
    motion = {"Meta": {"Duration": 3}, "Curves": []}
    # The hold ends at t=0.1. The final strike is exactly at song end.
    records = [
        {"start": 0, "end": 0.1, "hand": "L"},
        {"start": 3, "end": 3, "at": 3, "hand": "L"},
    ]
    samples = {t: (-358, 358 if 0.58 <= t <= 2.52 else 0) for t in ticks(0, 3, 60)}
    result = rest_measurements(motion, cfg, samples, records)
    assert result["settled_px"]["maximum"] < 1e-6
    assert result["nearest_sensor_px"] == pytest.approx(358 - 340 * 440 / 480)
    samples[1] = (-358, 358 * rect(1, pi / 4))
    assert (
        rest_measurements(motion, cfg, samples, records)["settled_px"]["maximum"] > 200
    )


@pytest.mark.parametrize(
    "token,wait", [("7bV15[1:1]", 1 / 3), ("8<5[0.8721##0.1689]", 0.8721)]
)
def test_single_star_releases_key_only_in_depth_while_waiting(token, wait):
    from live2d_maimai.backend.articulation import retraction
    from live2d_maimai.backend.plan import wait_for_slide

    head, rail = notes(token)
    tap = Task.tap(head.start, head.path[0][1], head.head)
    stroke = Task.from_note(rail)
    assert stroke.start == pytest.approx(head.start + wait)
    assert wait_for_slide(tap, stroke)
    assert not list(transition(tap, stroke, REST[0], 1j, -1j))
    other = [Task.tap(0, REST[1]), Task.tap(4, REST[1])]
    paths, _ = coordinate([[tap, stroke], other], 340)
    waiting = [z for t, z in paths[0] if head.start <= t <= rail.start]
    assert len(waiting) >= int(wait * 60)
    assert all(z == pytest.approx(tap.last) for z in waiting)
    lifts = retraction([tap, stroke])
    assert max(z for _, z in lifts) == pytest.approx(0.56)
    assert all(z == 0 for t, z in lifts if t <= head.start or t >= rail.start)
    # A tap during the wait, even on the original key, is a new task.
    repeated = Task.tap(head.start + 0.1, tap.last, head.start + 0.1)
    assert not wait_for_slide(repeated, stroke)
    assert not wait_for_slide(Task.tap(head.start, -tap.last, head.start), stroke)


def test_long_startup_leaves_room_for_a_rest_and_a_fresh_approach():
    from live2d_maimai.backend.plan import rest_span, wait_for_slide

    head, rail = notes("7-3[1.8##0.5]")
    a = Task.tap(head.start, head.path[0][1], head.start)
    b = Task.from_note(rail)
    assert not wait_for_slide(a, b)
    assert rest_span(a, b) == pytest.approx((1.48, 2.32))
    path = list(transition(a, b, REST[0]))
    for t in rest_span(a, b):
        assert dict(path)[t] == REST[0]
    assert all(z == REST[0] for t, z in path if 1.48 <= t <= 2.32)


def test_hover_observes_busy_intervals_and_hand_changes():
    from live2d_maimai.backend.verify import slide_timing

    head, rail = notes("7-3[0.5##0.4]")
    coincident = notes("7!-4[0##0.25]")[0]
    cfg = {"center": [0, 0], "radius": 340}

    def hit(n):
        return {
            "kind": n.kind,
            "token": n.token,
            "hand": "R",
            "start": n.start,
            "end": n.end,
            "at": n.start,
            "stroke_start": n.start,
        }

    tap, track, other = map(hit, (head, rail, coincident))
    samples = {
        t: (340 * rail.path[0][1], 0j) for t in ticks(head.start, rail.start, 60)
    }
    empty = slide_timing([head, rail], cfg, samples, [tap, track])
    assert empty["hover_px"]["maximum"] == 0
    assert len(empty["hovers"]) == empty["explicit_waits"] == 1
    samples[1.25] = (0j, 0j)
    drift = slide_timing([head, rail], cfg, samples, [tap, track])
    assert drift["hover_px"]["maximum"] == pytest.approx(340)
    # The occupied slide starts on the same beat as the star tap. It
    # must be recognized even when it precedes the tap in chart order.
    overlap = slide_timing([coincident, head, rail], cfg, samples, [other, tap, track])
    assert not overlap["hovers"]
    swap = slide_timing([head, rail], cfg, samples, [tap, {**track, "hand": "L"}])
    assert not swap["hovers"]
    [handoff] = swap["strokes"]
    assert (handoff["tap_hand"], handoff["stroke_hand"]) == ("R", "L")
    assert handoff["wait_ms"] == 500
    assert handoff["delay_ms"] == 0
    premature = slide_timing(
        [head, rail], cfg, samples, [tap, {**track, "stroke_start": 1.4}]
    )
    assert premature["early_strokes"] == 1


def test_zero_wait_is_not_a_hover_even_when_the_head_falls_on_a_video_frame():
    from live2d_maimai.backend.verify import slide_timing

    notes_at_once = notes("1-5[0##0.3]")
    rows = [
        {
            "hand": "L",
            "token": n.token,
            "kind": n.kind,
            "start": 1,
            "at": 1,
            "stroke_start": 1,
            "end": n.end,
        }
        for n in notes_at_once
    ]
    timing = slide_timing(notes_at_once, {"center": [0, 0], "radius": 340}, {}, rows)
    assert timing["wait_ms"]["count"] == timing["explicit_waits"] == 1
    assert timing["wait_ms"]["maximum"] == 0 and timing["hovers"] == []
