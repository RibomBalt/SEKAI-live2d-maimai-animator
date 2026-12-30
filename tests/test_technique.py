from itertools import pairwise

import pytest

from live2d_maimai.backend.articulation import (
    Linear,
    gesture,
    low_bearing,
    predict_elbow,
    projectable_bearing,
    retraction,
)
from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.clearance import coordinate
from live2d_maimai.backend.config import Config, Movement
from live2d_maimai.backend.geometry import point
from live2d_maimai.backend.phrasing import (
    beat,
    jack_pads,
    jacks,
    meeting,
    shift,
    stay_on_side,
    windows,
)
from live2d_maimai.backend.plan import arrange, schedule
from live2d_maimai.backend.verify import assess, checkpoints, jack_measurements


def score(tokens, div=32):
    return parse(f"&first=1\n&inote_5=(180){{{div}}}{tokens},E")[1]


@pytest.mark.parametrize("key,outer", [("1", 1), ("8", 0), ("4", 1), ("5", 0)])
@pytest.mark.parametrize("div,count", [(16, 4), (24, 4), (32, 17)])
def test_fast_repeats_use_two_pads_and_release_on_each_offbeat(key, outer, div, count):
    notes = score(",".join([key + "b", *([key] * (count - 2)), key + "x"]), div)
    original = [n.export() for n in notes]
    arms = schedule(notes, 3)
    hits = sorted(
        (q.start, h, q) for h, tasks in enumerate(arms) for q in tasks if not q.idle
    )
    assert len(hits) == count
    assert [t for t, _, _ in hits] == pytest.approx([n.start for n in notes])
    assert all(a[1] != b[1] for a, b in pairwise(hits))
    pads = jack_pads(notes)
    for i, (_, h, q) in enumerate(hits):
        pad = key if h == outer else "A" + key
        assert q.pad == pad and q.first == pytest.approx(point(pad))
        assert pads[str(i)]["side"] == h
        assert pads[str(i)]["xy"] == pytest.approx([q.first.real, q.first.imag])
    paths, _ = coordinate(arms, 340, stabilize_elbows=True)
    for h, tasks in enumerate(arms):
        lifts = dict(retraction(tasks))
        for a, b in pairwise([q for q in tasks if not q.idle]):
            peak = (a.end + b.start) / 2
            assert lifts[a.end] == lifts[b.start] == 0
            assert lifts[peak] > 0.7
            assert abs(dict(paths[h])[peak] - a.first) * 340 > 24
    assert original == [n.export() for n in notes]


@pytest.mark.parametrize(
    "tokens,div",
    [
        ("1,1,1,1,1,1", 12),
        ("2,2,2", 32),
        ("6,6,6/1,6,6", 32),
        ("1h[2:1],6,6,6,6", 32),
        ("1-5[0##2:1],6,6,6,6", 32),
        ("1,2,1,2,1,2", 32),
    ],
)
def test_no_pad_split_for_occupied_arms_or_unrelated_taps(tokens, div):
    notes = score(tokens, div)
    assert not list(jacks(notes))
    assert not jack_pads(notes)


def test_sixteenth_at_160_bpm_and_configured_jack_cutoff():
    for bpm, count in [(160, 4), (159, 0)]:
        _, notes = parse(f"&first=1\n&inote_5=({bpm}){{16}}1,1,1,1,E")
        assert len(jack_pads(notes)) == count
        arms, _ = arrange(notes, 3)
        assert sum(bool(q.pad) for arm in arms for q in arm) == count
        style = Movement(jack_interval_ms=67)
        assert not jack_pads(notes, style.jack_interval)
        arms, _ = arrange(notes, 3, movement=style)
        assert not any(q.pad for arm in arms for q in arm)


def test_joining_two_trill_voices_keeps_both_on_the_button():
    notes = score(",".join("141424243434444454647484"), 16)
    assert not jack_pads(notes)


def test_outer_star_head_preserves_the_inner_outer_rebound():
    notes = score("1,1,1,1,1-5[8:1],1,1,1,1,1", 32)
    [run] = jacks(notes)
    assert len(run) == 10 and run[4].kind == "star"
    assert jack_pads(notes)["4"]["pad"] == "1"
    arms, _ = arrange(notes, 4)
    strikes = sorted((q.start, q.pad) for arm in arms for q in arm if q.pad)
    assert [pad for t, pad in strikes] == ["1", "A1"] * 5
    # A head that would have to move off the key still separates the runs.
    other = score("1,1,1,1,1-5[8:1],1,1,1,1", 32)
    assert [len(part) for part in jacks(other)] == [4, 4]
    assert "4" not in jack_pads(other)


def test_idle_hands_wrong_hand_and_wrong_surface_are_detected():
    notes = score("1,1,1,1,1")
    times = sorted({n.start for n in notes} | {i / 60 for i in range(59, 73)})
    cfg = {"center": [0, 0], "radius": 340}
    outer, inner = point("1") * 340, point("A1") * 340
    parked = {t: (inner, outer) for t in times}
    stats, records = assess(notes, cfg, times, parked)
    assert not stats["misses"]
    [run] = jack_measurements(notes, records, parked, {}, cfg)
    assert run["hands"] == "RLRLR"
    assert not run["released"] and not run["visible_at_60fps"]
    assert run["outer_only_misses"] == 3
    swapped = {t: (outer, inner) for t in times}
    assert len(assess(notes, cfg, times, swapped)[0]["misses"]) == 5
    one_pad = {t: (outer, outer) for t in times}
    assert len(assess(notes, cfg, times, one_pad)[0]["misses"]) == 3


def test_jack_between_frames_is_not_a_visible_rebound():
    notes = score("1,1,1,1,1")
    cfg = {"center": [0, 0], "radius": 340}
    inner, outer = point("A1") * 340, point("1") * 340
    samples = {i / 60: (inner, outer) for i in range(59, 73)}
    for i, n in enumerate(notes):
        pose = (inner + 60, outer) if i % 2 else (inner, outer - 60)
        samples[n.start] = samples[int(n.start * 60 + 0.5) / 60] = pose
    stats, records = assess(notes, cfg, sorted(samples), samples)
    assert not stats["misses"]
    [run] = jack_measurements(notes, records, samples, {}, cfg)
    assert run["released"] and run["visible_at_60fps"]
    # Keep each exact hit, but suppress one rebound at presentation time.
    frame = run["strikes"][1]["nearest_frame"]
    assert frame / 60 != notes[1].start
    samples[frame / 60] = (inner, outer)
    [run] = jack_measurements(notes, records, samples, {}, cfg)
    assert all(m["nearest_px"] == 0 for m in run["strikes"])
    assert run["released"] and not run["visible_at_60fps"]


@pytest.mark.parametrize("spec", ["16:1", "8:1", "2:1"])
def test_adjacent_touch_and_double_rail_share_one_continuous_gesture(spec):
    notes = score(f"1>4[{spec}]/8<5[{spec}],A1/D1f/A8", 4)
    rails = [n for n in notes if n.kind == "slide"]
    original = [n.export() for n in notes]
    t = beat(rails[0].start)
    [offset] = windows(notes, "adaptive")[t]
    assert 0 < offset <= 1 / 60
    _, timing = arrange(notes, 5)
    assert timing == [(t, offset)]
    for n in rails:
        p = shift(n, offset)
        assert p.start >= n.start
        assert p.path[-1] == n.path[-1]
        assert p.end - p.start >= n.end - n.start - 1 / 60
    assert [n.export() for n in notes] == original
    assert arrange(notes, 5, "follow")[1] == []


def test_one_free_hand_takes_touch_without_compressing_long_rail():
    notes = score("4>6[2:3],Cf", 4)
    assert not windows(notes, "adaptive")
    assert arrange(notes, 5)[1] == []


def test_exchange_only_at_a_shared_vertex_of_both_outer_arcs():
    rails = [n for n in score("4>5[2:1]/5<4[2:1]") if n.kind == "slide"]
    first, second = rails
    t = meeting(rails)
    assert first.at(t) == pytest.approx(-1j)
    assert second.at(t) == pytest.approx(-1j)
    assert not meeting([shift(first, 0.02), second])
    assert not meeting([first, first])
    assert meeting([shift(n, 0.02) for n in rails]) is not None
    same_side = stay_on_side(rails)
    assert all(z.real >= -1e-6 for _, z in same_side[0].path)
    assert all(z.real <= 1e-6 for _, z in same_side[1].path)
    times = sorted(set(checkpoints(first)) | set(checkpoints(second)))

    def check(paths):
        samples = {u: tuple(p.at(u) * 340 for p in paths) for u in times}
        return assess(rails, {"center": [0, 0], "radius": 340}, times, samples)

    stats, records = check(same_side)
    assert not stats["misses"] and not stats["follow_misses"]
    assert records[0]["hand"] == records[1]["end_hand"]
    assert records[0]["end_hand"] == records[1]["hand"]
    for q in records:
        assert q["handoff_s"] == pytest.approx(t)
        assert q["single_hand_px"] > 600
        assert q["end_px"] < 1e-6
    stats, records = check(rails)
    assert not stats["misses"] and all("handoff_s" not in q for q in records)
    assert check([first, first])[0]["misses"]


def test_low_key_tucks_the_arm_and_shortens_only_the_projection():
    cfg = Config.read()
    cam = cfg.for_model(cfg.model).cabinet
    palm = 320j
    heading = low_bearing(palm, -6, cam)
    elbow = predict_elbow(palm, 0j, heading, -4, 0, cam)
    assert elbow.imag > 380
    assert 40 < -elbow.real < 100
    assert 85 < abs(palm - elbow) < 140
    assert low_bearing(-260j, -68, cam) == -68


def test_rapid_low_sweep_reserves_lateral_reach_without_wrist_twist():
    cfg = Config.read()
    cam = cfg.for_model(cfg.model).cabinet
    palm = 150 + 384j
    bend = -2
    relaxed = projectable_bearing(palm, 0, bend, cam)
    leading = projectable_bearing(palm, 0, bend, cam, lateral_lead=38)
    assert 0 < leading - relaxed < 4
    slow = predict_elbow(palm, 0j, relaxed, bend, 0, cam)
    fast = predict_elbow(palm, 0j, leading, bend, 0, cam)
    assert abs(palm - fast) > abs(palm - slow) + 20
    assert fast.real < slow.real
    for target in (palm.conjugate(), -60 + 320j, 330 + 320j):
        assert projectable_bearing(
            target, 0, bend, cam, lateral_lead=38
        ) == projectable_bearing(target, 0, bend, cam)


def test_rushed_touch_still_has_time_to_enter_the_ring_after_exposure():
    # Just after a presentation frame, the third touch can only be
    # displayed on the following frame. Do not snap from there to the
    # outer ring in a fraction of a millisecond.
    text = "&first=1.0007\n&inote_6=(180){4}1>4[16:1]/8<5[16:1],A1/D1/A8,E"
    ns = parse(text)[1]
    arms, [(start, delay)] = arrange(ns, 3)
    assert 0.016 < delay < 0.020
    paths, _ = coordinate(arms, 340, stabilize_elbows=True)
    for path in paths:
        near = [(t, z) for t, z in path if abs(t - start) < 0.10]
        assert (
            max(
                abs(v - u) / (b - a)
                for (a, u), (b, v) in pairwise(near)
                if b - a > 1e-6
            )
            < 45
        )


@pytest.mark.parametrize("delay", [0.0125, 0.018, 0.0195])
def test_rapid_outer_arc_eases_into_tangent_without_cutting_or_extending(delay):
    original = next(n for n in score("1>4[16:1]", 4) if n.kind == "slide")
    path = shift(original, delay)
    assert path.start == pytest.approx(original.start + delay)
    assert path.path[-1] == original.path[-1]
    assert [p for _, p in path.path] == [p for _, p in original.path]
    speed = [abs(q - p) / (b - a) for (a, p), (b, q) in pairwise(path.path)]
    assert 0 < speed[0] < speed[-1]
    assert max(speed) <= 37 + 1e-7
    assert all(abs(x - speed[-1]) < 1e-7 for x in speed[2:])
    assert shift(original, 0) is original


def test_fixed_shoulders_clear_the_low_mirror_launch_with_the_forearms():
    cfg = Config.read().for_model("v2_15nene_unit")
    cfg.cabinet.posture = False
    notes = score("4>5[2:1]/5<4[2:1]", 4)
    arms, _ = arrange(notes, 4, hand_scale=cfg.cabinet.hand_scale)
    paths, lifts = coordinate(arms, cfg.radius, stabilize_elbows=True)
    for side, tasks in enumerate(arms):
        path = paths[side]
        rail = next(q for q in tasks if q.broad)
        axes = dict(gesture(tasks, path, side, 4, cfg, None, lifts[side]))
        angle = Linear(axes[8])
        # With a stationary torso, near-horizontal hands overlap at
        # buttons 4 and 5. Point down only on entry, then turn up the rim.
        assert 27 < 2.5 * angle(rail.start) - 45 < 42
        assert 2.5 * angle(rail.start + 0.26) - 45 < -40
        assert Linear(path)(rail.start) == pytest.approx(rail.first)


def test_outer_hold_keeps_the_wrapped_feasible_arm_sector():
    cfg = Config.read()
    cam = cfg.for_model(cfg.model).cabinet
    # A small shift of the shoulder as the opposite hand strikes must not
    # rotate the planted forearm through the other end of the reach cone.
    for y in range(145, 165):
        delta = -275 + 1j * y
        assert projectable_bearing(delta, 0, -5, cam, preferred=-101) <= -101
        elbow = predict_elbow(delta, 0j, -101, -5, 0, cam)
        assert 100 < abs(delta - elbow) < 210
    across = 160 + 355j
    assert projectable_bearing(across, 0, -5, cam, preferred=-101) > -40


def test_long_hold_braces_without_locking_or_moving_contacts():
    from live2d_maimai.backend.articulation import settle_holds

    arms = schedule(score("6h[1:1]"), 4)
    tasks = next(arm for arm in arms if any(q.note for q in arm))
    clocks = [i / 60 for i in range(241)]
    poses = [(point("6") * 340, complex(t, 0)) for t in clocks]
    original = poses.copy()
    angles = [-77 - 20 * (t - 1) for t in clocks]
    settle_holds(tasks, clocks, poses, angles)
    assert poses == original
    assert angles[40] == -77 - 20 * (clocks[40] - 1)
    assert 4 < angles[60] - angles[140] < 10
    assert angles[160] == -77 - 20 * (clocks[160] - 1)


def test_wide_shared_slide_release_begins_after_the_tail():
    from live2d_maimai.backend.articulation import Linear
    from live2d_maimai.backend.plan import Task

    rail = score("2p6[8:1]", 4)[-1]
    stroke = Task.from_note(rail)
    stroke.broad = True
    stroke.rail = rail
    stroke.last = -1.28 + 0.44j
    tap = Task.tap(rail.end + 0.34, point("8"), rail.end + 0.34)
    lift = Linear(retraction([stroke, tap]))
    assert lift(rail.end) == lift(tap.start) == 0
    assert lift(rail.end + 0.025) > 0.4
    stroke.last = point("6")
    assert Linear(retraction([stroke, tap]))(rail.end + 0.025) < 0.15
