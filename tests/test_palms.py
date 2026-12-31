"""The contact solver may move the centre of a palm, never the scored rail."""

from itertools import pairwise
from math import isclose

import pytest

from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.palms import (
    adjust,
    fit,
    mirrored,
    outline,
    pull,
    separating_axis,
)
from live2d_maimai.backend.strokes import delayed, designs

CFG = {"slide_mode": "adaptive", "radius": 340, "cabinet": {"palm_slides": True}}


@pytest.mark.parametrize("angle", [-70, -51, -28])
def test_mirror_meets_at_the_thumb_or_fingertips(angle):
    notes = parse("&first=1\n&inote_5=(238){8}1-5[8:1]/8-4[8:1],E")[1]
    source = [n.export() for n in notes]
    pair = sorted(
        designs(notes, CFG).values(), key=lambda q: q.guides[0].path[0][1].real
    )
    raw = [q.guides[0] for q in pair]
    adjusted = adjust(
        raw, [q.passes[0] for q in pair], [lambda _: angle] * 2, 340, 1830
    )
    clock = pair[0].folds[0]
    shapes, pads = zip(*(outline(h, angle, 1) for h in (0, 1)))
    p = [q.at(clock) * 340 for q in adjusted]
    _, deficit = separating_axis(shapes, p[1] - p[0])
    assert deficit <= 1
    assert all(abs(pull(-v, discs)) <= 8 for v, discs in zip(p, pads))
    assert isclose(p[0].real, -p[1].real) and isclose(
        p[0].imag, p[1].imag, abs_tol=1e-8
    )
    for a, b in zip(raw, adjusted):
        assert a.path[0] == b.path[0] and a.path[-1] == b.path[-1]
        assert [t for t, _ in a.path] == [t for t, _ in b.path]
    assert source == [n.export() for n in notes]


@pytest.mark.parametrize("token", ["3>6[4:1]*p6[4:1]", "6<3[4:1]*q3[4:1]"])
def test_concentric_arc_preserves_inside_and_outside_branches(token):
    notes = parse(f"&first=1\n&inote_5=(186){{8}}{token},E")[1]
    traces = designs(notes, CFG)
    assert len(traces) == 2
    a, b = traces.values()
    for trace in (a, b):
        [rail] = trace.passes
        [guide] = trace.guides
        # Neither hand is forced onto the opposite side of its rail as
        # the arc changes from left/right to above/below and back.
        for progress in (0.3, 0.5, 0.7):
            t = rail.start + progress * (rail.end - rail.start)
            assert 340 * abs(rail.at(t) - guide.at(t)) < 35
    assert a.guides[0].path[0] == a.source.path[0]
    assert b.guides[0].path[0] != b.source.path[0]


@pytest.mark.parametrize(("height", "angle"), [(0, -62), (0, -65), (-340, -65)])
def test_mirrored_crossing_uses_fingers_in_centre_and_thumb_at_rim(height, angle):
    # At a similar wrist pitch, the 11103 centre crossing and the 798
    # upper crossing require different parts of the hand to stay in contact.
    target = height * 1j
    start = target - 72, target + 72
    [delta] = mirrored([start], [(target, target)], [(angle, angle)], 1)
    palms = [z + d for z, d in zip(start, delta)]
    shapes, pads = zip(*(outline(h, angle, 1) for h in (0, 1)))
    assert separating_axis(shapes, palms[1] - palms[0])[1] <= 1
    for z, discs in zip(palms, pads):
        assert abs(pull(target - z, discs)) < 6


@pytest.mark.parametrize("key", range(1, 9))
@pytest.mark.parametrize("delay", [0, 0.042])
def test_opposite_straight_diameters_exchange_once_at_centre(key, delay):
    # ド屑 D5, 81.913s. Two endpoints alone also look like a tilted
    # reflection. Both paths must use the same centre-only handoff.
    other = (key + 3) % 8 + 1
    pair = f"{key}-{other}[8:1]/{other}-{key}[8:1]"
    _, notes = parse(f"&first=81.39130434782609\n&inote_5=(115){{4}}{pair},E")
    src = [n.export() for n in notes]
    traces = list(designs(notes, CFG).values())
    assert len(traces) == 2
    for tr in delayed(traces, delay, 340):
        [guide] = tr.guides
        [mid] = tr.folds
        assert tr.source.start + delay < mid < tr.source.end
        if not delay:
            assert mid == pytest.approx(82.04347826087, abs=1e-7)
        assert abs(tr.passes[0].at(mid)) < 1e-6
        assert all(z.real * tr.source.path[0][1].real > 0 for _, z in guide.path)
        assert guide.path[-1][1] == pytest.approx(tr.partner.path[-1][1])
    assert src == [n.export() for n in notes]


@pytest.mark.parametrize("key", range(1, 9))
def test_opposite_circles_exchange_once_at_far_rim(key):
    # A tilted symmetry axis can cross x=0 far from the other hand.
    score = f"&first=1\n&inote_5=(210){{8}}{key}b<{key}[4:7]*>{key}[4:7],E"
    notes = parse(score)[1]
    a, b = designs(notes, CFG).values()
    middle = (a.source.start + a.source.end) / 2
    assert a.folds == b.folds == pytest.approx([middle])
    assert abs(a.source.at(middle) - b.source.at(middle)) < 1e-6
    for t in [middle - 0.5, middle + 0.5]:
        for first, second in [(a, b), (b, a)]:
            measured = first.guides[0].at(t)
            rail = first if t < middle else second
            assert 340 * abs(measured - rail.source.at(t)) < 1


@pytest.mark.parametrize(
    "body,swaps",
    [
        ("3<1[16:9]/8<2[16:9]", 1),
        ("4>1v3[8:5]/5<8v6[8:5]", 0),
    ],
)
def test_tilted_crossing_and_tangential_return_have_different_owners(body, swaps):
    notes = parse(f"&first=1\n&inote_5=(190){{4}}{body},E")[1]
    a, b = designs(notes, CFG).values()
    assert a.paired and b.paired and len(a.folds) == swaps and a.folds == b.folds
    for t in a.folds:
        assert abs(a.source.at(t) - b.source.at(t)) < 1e-6
    for pair in (a, b):
        [guide] = pair.guides
        assert guide.path[0] == pytest.approx(pair.source.path[0])
        finish = pair.partner if swaps else pair.source
        assert guide.path[-1][1] == pytest.approx(finish.path[-1][1])


@pytest.mark.parametrize(
    "body, swaps",
    [
        ("2<1v3[24:5]/6>5v7[24:5]", 0),
        ("3v1[8:1]/7v5[8:1]", 0),
        ("2v3[8:1]/6v7[8:1]", 0),
        ("2v8[8:1]/6v4[8:1]", 1),
    ],
)
def test_opposing_v_arms_stay_on_their_side_through_a_single_meeting(body, swaps):
    notes = parse(f"&first=1\n&inote_5=(102){{4}}{body},E")[1]
    traces = designs(notes, CFG)
    assert len(traces) == 2
    for tr in traces.values():
        assert len(tr.folds) == swaps
        guide = tr.guides[0]
        assert all(z.real * guide.path[0][1].real > 0 for t, z in guide.path)
        assert min(abs(z.real) * 340 for _, z in guide.path if abs(z.imag) < 0.22) > 100


def test_replay_compares_each_possible_clock_after_glove_separation():
    from live2d_maimai.backend.phrasing import beat
    from live2d_maimai.backend.verify import match_traces

    cfg = {**CFG, "cabinet": {"palm_slides": True, "hand_scale": 1830}}
    notes = parse("&first=1\n&inote_5=(201){4}4b-7[8:1]/5b-2[8:1],E")[1]
    traces = sorted(
        designs(notes, cfg).values(), key=lambda q: q.guides[0].path[0][1].real
    )
    angles = [lambda _: -60] * 2
    paths = adjust(
        [q.guides[0] for q in traces], [q.passes[0] for q in traces], angles, 340, 1830
    )

    def gap(t, z, h):
        return abs(paths[h].at(t) - z) * 340

    launch = beat(traces[0].source.start)
    matches = match_traces(notes, cfg, gap, angles, variants={launch: [0.0344432]})
    for h, tr in enumerate(traces):
        assert matches[id(tr.source)][2:] == pytest.approx((h, 0, 0))


def test_reflected_arc_to_loop_hands_off_only_at_the_interior_crossing():
    _, notes = parse("&first=1\n&inote_5=(132){4}1<7q4b[8:3]*>3p6b[8:3],E")
    initial = [n.export() for n in notes]
    a, b = designs(notes, CFG).values()
    [swap] = a.folds
    assert b.folds == a.folds
    assert a.source.start < swap < a.source.end
    assert abs(a.source.at(swap) - b.source.at(swap)) < 1.0e-6
    assert a.guides[0].path[-1][1] == pytest.approx(b.source.path[-1][1])
    assert b.guides[0].path[-1][1] == pytest.approx(a.source.path[-1][1])
    assert [n.export() for n in notes] == initial


@pytest.mark.parametrize(
    "body", ["2xqq4[8:4],,,,,7pp4[32:11]", "7xpp5[8:4],,,,,2qq5[32:11]"]
)
def test_staggered_loops_use_separate_starts_but_share_both_crossings(body):
    from live2d_maimai.backend.handplan import describe
    from live2d_maimai.backend.plan import arrange
    from live2d_maimai.backend.strokes import alternatives, scheduled_paths

    meta, notes = parse(f"&first=1\n&inote_5=(132){{32}}{body},E")
    source = [n.export() for n in notes]
    a, b = designs(notes, CFG).values()
    assert a.pair_start == b.pair_start == b.source.start > a.source.start
    assert a.fixed_clock and b.fixed_clock
    assert len(a.folds) == 2 and a.folds == b.folds
    for t in a.folds:
        assert abs(a.passes[0].at(t) - b.passes[0].at(t)) * 340 < 0.1
    assert all(
        z.real * tr.source.path[0][1].real > 0
        for tr in (a, b)
        for _, z in tr.guides[0].path[:-1]
    )
    for tr in (a, b):
        [p] = tr.passes
        assert p.start == tr.source.start
        assert p.end == tr.source.end
        assert all(x[0] < y[0] for x, y in zip(p.path, p.path[1:]))
        assert all(
            any(abs(z - w) < 1.0e-6 for _, w in p.path) for _, z in tr.source.path
        )
    [(_, options)] = alternatives(notes, CFG, {})
    assert len(options[0]) == 2
    p = scheduled_paths(notes, [], CFG)
    assert p[str(notes.index(a.source))] == a.passes[0].export()["path"]
    arms, timing = arrange(notes, 4, hand_scale=1830)
    assert not timing
    rows = describe(notes, meta, arms, timing)["notes"]
    passes = [r["info"]["passes"] for r in rows if r["kind"] == "slide"]
    assert len(passes) == 2
    for x, y in zip(*passes, strict=True):
        assert x[2] != y[2]
        assert x[1] == y[1]
    assert source == [n.export() for n in notes]


@pytest.mark.parametrize(
    "pair",
    [
        "1V73[4:1]/6V83[4:1]",
        "3V16[4:1]/8V26[4:1]",
        "1V37[4:1]/2-7[4:1]",
        "3bV16[8:27]/8bV26[8:27]",
    ],
)
def test_outside_bends_exchange_on_the_approach_and_keep_the_common_tail(pair):
    _, notes = parse(f"&first=1\n&inote_5=(184){{4}}{pair},E")
    original = [n.export() for n in notes]
    a, b = designs(notes, CFG).values()
    [t] = a.folds
    assert b.folds == a.folds
    assert abs(a.passes[0].at(t) - b.passes[0].at(t)) * 340 <= 12
    assert a.rest == b.rest
    assert bool(a.rest) == ("27" in pair)
    for tr in (a, b):
        assert tr.passes[0].start < t < tr.passes[0].end
        assert tr.passes[-1].end == tr.source.end
        assert tr.passes[-1].path[-1] == tr.source.path[-1]
        for u, z in tr.source.path[1:-1]:
            assert any(abs(q - z) < 1e-6 for p in tr.passes for _, q in p.path)
    assert [n.export() for n in notes] == original


def test_opposed_loops_finish_both_exchanges_before_taking_a_break():
    _, notes = parse("&first=1\n&inote_5=(188){4}1qq6[1:2]/5qq2[1:2],E")
    a, b = designs(notes, CFG).values()
    assert a.rest == pytest.approx(b.rest)
    assert len(a.folds) == 2 and a.folds == b.folds
    for tr in (a, b):
        early, tail = tr.passes
        assert early.start < min(tr.folds) < max(tr.folds) < early.end
        assert early.end < tail.start
        assert early.path[-1][1] == tail.path[0][1]
        assert tr.guides[0].path[-1][1] == pytest.approx(tr.guides[1].path[0][1])
        assert tail.end == tr.source.end


@pytest.mark.parametrize("token", ["5<4[4:1]*p4[4:1]", "4>5[4:1]*q5[4:1]"])
def test_open_low_nested_pair_without_moving_the_head(token):
    _, notes = parse(f"&first=1\n&inote_5=(114){{4}}{token},E")
    a, b = designs(notes, CFG).values()
    start, inside = (tr.guides[0].path[0][1] for tr in (a, b))
    assert all(start == pytest.approx(tr.source.path[0][1]) for tr in (a, b))
    assert abs(start - inside) * 340 > 255
    assert a.passes[0].path == a.source.path and b.passes[0].path == b.source.path


def test_high_mirrored_launch_leaves_room_for_the_opening_fingers():
    centers = (-88 - 257j, 88 - 257j)
    sensors = (-73 - 257j, 73 - 257j)
    [move] = mirrored([centers], [sensors], [(-65, -65)], 1)
    hands = [c + d for c, d in zip(centers, move)]
    assert (hands[1] - hands[0]).real > 205
    assert hands[0].imag == hands[1].imag
    for h, (p, z) in enumerate(zip(hands, sensors)):
        assert abs(pull(z - p, outline(h, -65, 1)[1])) < 8


def test_opposite_loops_handoff_on_glass_then_in_air():
    from live2d_maimai.backend.contact_states import active_intervals
    from live2d_maimai.backend.handplan import describe
    from live2d_maimai.backend.plan import arrange
    from live2d_maimai.backend.strokes import scheduled_paths

    meta, notes = parse("&first=1\n&inote_5=(200){4}4pp2[4:5]/8pp6[4:5],E")
    snapshot = [n.export() for n in notes]
    traces = designs(notes, CFG)
    arms, timing = arrange(notes, 5, traces=traces)
    plan = describe(notes, meta, arms, timing)["notes"]
    paths = scheduled_paths(notes, timing, CFG)
    for i, note in enumerate(notes):
        if note.kind != "slide":
            continue
        trace = traces[id(note)]
        near, across = trace.folds
        a, b = trace.passes
        assert a.start == note.start and b.end == note.end
        assert a.start < near < a.end < across < b.start
        assert b.start - a.end > 0.24
        assert a.path[-1][1] == b.path[0][1]
        assert all(
            z in [w for part in (a, b) for _, w in part.path] for _, z in note.path
        )
        assert str(i) in paths
        intervals = list(
            active_intervals(
                {
                    "hand": plan[i]["hand"],
                    "start": note.start,
                    "end": note.end,
                    "passes": [(a.start, a.end), (b.start, b.end)],
                    "handoffs": list(trace.folds),
                }
            )
        )
        assert plan[i]["info"]["passes"] == [
            [round(l, 9), round(r, 9), h] for h, l, r in intervals
        ]
        assert [h for h, _, _ in intervals] == list(
            "LRL" if note.token[0] == "4" else "RLR"
        )
    assert [n.export() for n in notes] == snapshot
    assert designs(notes, dict(CFG, slide_mode="follow")) == {}


def test_two_loops_to_a_common_end_trade_at_the_inside_crossing():
    # Alea jacta est! D4. Chasing the original q/p tokens across the
    # centre made the later part look like an unrelated early clear.
    _, notes = parse("&first=1\n&inote_5=(162){4}4q1[4:1]/6p1[4:1],E")
    snapshot = [n.export() for n in notes]
    a, b = designs(notes, CFG).values()
    [t] = a.folds
    assert b.folds == a.folds
    assert abs(a.source.at(t) - b.source.at(t)) < 1e-6
    assert abs(a.source.at(t)) < 0.8
    after = (t + a.source.end) / 2
    for tr in (a, b):
        tip = tr.guides[0].at(after)
        assert abs(tip - tr.partner.at(after)) < abs(tip - tr.source.at(after))
    assert [n.export() for n in notes] == snapshot


@pytest.mark.parametrize(
    "bpm, body, inside, lift",
    [(128, "3qq4[4:5]/6<4[4:5]", 0, 1), (132, "2xqq5[4:5]/7xpp5[4:5]", 2, 0)],
)
def test_long_unequal_rails_keep_both_paths_and_reassign_during_rest_only_if_needed(
    bpm, body, inside, lift
):
    _, notes = parse(f"&first=1\n&inote_5=({bpm}){{4}}{body},E")
    a, b = designs(notes, CFG).values()
    assert a.rest == pytest.approx(b.rest)
    assert a.folds == b.folds
    stop, resume = a.rest
    assert sum(t < stop for t in a.folds) == inside
    assert sum(stop < t < resume for t in a.folds) == lift
    for tr in (a, b):
        first, last = tr.passes
        assert first.end == pytest.approx(stop)
        assert last.start == pytest.approx(resume)
        assert first.path[-1][1] == pytest.approx(last.path[0][1])
        assert last.end == tr.source.end
        assert last.path[-1][1] == tr.source.path[-1][1]
        vertices = {z for part in tr.passes for _, z in part.path}
        assert all(z in vertices for _, z in tr.source.path)


def test_staggered_bends_share_only_the_two_handed_portion():
    _, notes = parse("&first=1\n&inote_5=(162){16}2V84[4:1],2v4[16:3],E")
    a, b = designs(notes, CFG).values()
    assert a.source.start < a.pair_start == b.pair_start == b.source.start
    assert a.partner is b.source and b.partner is a.source
    assert a.passes == (a.source,) and b.passes == (b.source,)
    t = (a.source.start + a.pair_start) / 2
    assert a.guides[0].at(t) == pytest.approx(a.source.at(t))
    assert abs(a.guides[0].path[-1][1] - b.guides[0].path[-1][1]) * 340 > 200


@pytest.mark.parametrize(
    "bpm,body,swaps",
    [
        (202, "3qq4[4:1]/7qq8[4:1]", 0),
        (202, "7qq8[4:1]/3qq4[4:1]", 0),
        (155, "4pp7[8:7]/8pp3[8:7]", 1),
        (155, "8pp3[8:7]/4pp7[8:7]", 1),
    ],
)
def test_opposed_loop_keeps_the_shallow_excursion_on_its_original_hand(
    bpm, body, swaps
):
    notes = parse(f"&first=1\n&inote_5=({bpm}){{4}}{body},E")[1]
    saved = [n.export() for n in notes]
    pair = list(designs(notes, CFG).values())
    a, b = pair
    assert a.folds == b.folds and len(a.folds) == swaps
    for trace in pair:
        [guide] = trace.guides
        [rail] = trace.passes
        assert rail.path == trace.source.path
        for t in trace.folds:
            assert abs(rail.at(t)) < 0.04
            assert t < (rail.start + rail.end) / 2
        # A low and high pass can graze the midline in projection.
        # At the centre keep the palm on the same side as its own start.
        side = guide.path[0][1].real
        near = [z for t, z in guide.path if abs(rail.at(t)) < 0.18]
        assert near and all(z.real * side > 0 for z in near)
        assert guide.path[-1][1].real * side > 0
    assert saved == [n.export() for n in notes]


@pytest.mark.parametrize("pair", ["7-4[8:1]/8-4[8:1]", "2-5[8:1]/1-5[8:1]"])
def test_incoming_diameter_clears_a_low_shared_end_without_premature_contact(pair):
    notes = parse(f"&first=1\n&inote_5=(185){{8}}{pair},E")[1]
    a, b = designs(notes, CFG).values()
    p, q = a.guides[0], b.guides[0]
    assert a.source.end == b.source.end == p.end == q.end
    assert a.source.at(p.end) == b.source.at(q.end)
    # At the low rim both flat hands have to stay outside the common
    # endpoint, with one fingertip reaching in from each side.
    target = a.source.at(p.end)
    assert p.at(p.end).real < target.real < q.at(q.end).real or (
        q.at(q.end).real < target.real < p.at(p.end).real
    )
    assert abs(p.at(p.end) - q.at(q.end)) * 340 >= 295


def test_near_tangent_glove_is_stable_under_baked_wrist_rounding():
    # While two branches still share a rail, the inside edge rotates
    # across the line between thumb and index. A small change to the
    # second wrist must not send the first palm to the next fingertip.
    pairs = [(-410.5 - 111j, -201.5 - 111j)] * 61
    sensors = [(-306 - 111j,) * 2] * len(pairs)

    def right(delta):
        angles = [
            (-66.86 - 0.342 * i, -63.04 - 0.067 * i + delta) for i in range(-30, 31)
        ]
        return [r for r, _ in fit(pairs, sensors, angles, 1)][8:-8]

    guide = right(0)
    assert max(abs(a - b) for a, b in pairwise(guide)) < 6
    for offset in (-0.024, 0.024):
        assert max(abs(a - b) for a, b in zip(guide, right(offset))) < 4


@pytest.mark.parametrize("delay", [0.0, 0.024])
def test_small_gloves_can_both_finish_a_low_diameter_after_delayed_launch(delay):
    notes = parse("&first=1\n&inote_5=(185){8}7-4[8:1]/8-4[8:1],E")[1]
    radius, scale = 312.8, 1732.5
    config = {
        **CFG,
        "radius": radius,
        "cabinet": {"palm_slides": True, "hand_scale": scale},
    }
    traces = list(designs(notes, config).values())
    a, b = delayed(traces, delay, radius, hand_scale=scale)
    assert a.source.end == b.source.end == a.passes[-1].end == b.passes[-1].end
    assert a.passes[-1].path[-1][1] == b.passes[-1].path[-1][1]
    # Avoid both an early brush of the other rail and a miss at the shared end.
    assert (
        289 <= radius * abs(a.guides[-1].path[-1][1] - b.guides[-1].path[-1][1]) <= 291
    )


@pytest.mark.parametrize("pair", ["4q8[8:1]/5<8[8:1]", "4-8[8:1]/5<8[8:1]"])
def test_high_shared_ends_accept_the_thumb_of_a_smaller_glove(pair):
    notes = parse(f"&first=1\n&inote_5=(132){{8}}{pair},E")[1]
    cfg = {
        **CFG,
        "radius": 312.8,
        "cabinet": {"palm_slides": True, "hand_scale": 1732.5},
    }
    a, b = designs(notes, cfg).values()
    goal = a.passes[-1].path[-1][1]
    assert goal == pytest.approx(b.passes[-1].path[-1][1])
    offsets = [(q.guides[-1].path[-1][1] - goal) * cfg["radius"] for q in (a, b)]
    assert offsets[0] == pytest.approx(-offsets[1])
    assert 95 < abs(offsets[0]) < 100
    for q in (a, b):
        assert q.guides[0].path[0] == q.passes[0].path[0]


def test_low_mirror_separates_fingertips_while_the_elbow_folds():
    scale = 1732.5 / 1830
    z = 312.3j
    points = (-145 + z, 145 + z)
    [d] = mirrored([points], [(z - 16, z + 16)], [(-39, -39)], scale)
    r, l = [p + a for p, a in zip(points, d)]
    # The forearm can point more directly through the glass after baking,
    # changing the palm's bearing from -39 to about -25 degrees.
    shapes = [outline(h, -25, scale)[0] for h in (0, 1)]
    assert separating_axis(shapes, l - r)[1] < 0
    assert r == pytest.approx(-l.conjugate())
    assert 130 < l.real < 142


@pytest.mark.parametrize("angle", [-48, -40, -25, -17])
def test_low_mirror_keeps_guide_height_through_projection(angle):
    # Both a 4<8 / 5>1 pair and a full 4<4 / 5>5 circle can meet
    # here with the forearm almost perpendicular to the cabinet.
    scale = 1732.5 / 1830
    z = 312.3j
    points = [(-145 + z, 145 + z)]
    rails = [(z - 16, z + 16)]
    [before] = mirrored(points, rails, [(-46, -46)], scale)
    [after] = mirrored(points, rails, [(angle, angle)], scale)
    assert max(abs(a - b) for a, b in zip(before, after)) < 1
    assert 32 < after[0].imag < 44


@pytest.mark.parametrize("pair", ["7x-5[8:1]/8x-5[8:1]", "1x-4[8:1]/2x-4[8:1]"])
def test_same_side_straights_reach_a_low_shared_end_with_both_pads(pair):
    notes = parse(f"&first=1\n&inote_5=(190){{8}}{pair},E")[1]
    source = [n.export() for n in notes]
    cfg = {
        **CFG,
        "radius": 312.8,
        "cabinet": {"palm_slides": True, "hand_scale": 1732.5},
    }
    a, b = designs(notes, cfg).values()
    tips = []
    for trace in (a, b):
        [rail] = trace.passes
        [guide] = trace.guides
        assert guide.end == rail.end == trace.source.end
        tip = (guide.at(guide.end) - rail.at(guide.end)) * cfg["radius"]
        assert 40 < tip.imag < 50
        tips.append(tip)
    assert 268 < abs(tips[0] - tips[1]) < 276
    assert [n.export() for n in notes] == source
