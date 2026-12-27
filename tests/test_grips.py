"""Simultaneously held TOUCH sensors keep independent coverage intervals."""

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
    arms, timing = arrange(notes, 9, hand_scale=1830)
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
