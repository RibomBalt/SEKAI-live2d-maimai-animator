"""Only ordinary holds preceding a crowded transfer can release early."""

from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.contact_states import active_intervals, validate_tracks
from live2d_maimai.backend.handplan import describe
from live2d_maimai.backend.hands import timeline
from live2d_maimai.backend.phrasing import hold_releases
from live2d_maimai.backend.plan import arrange
from live2d_maimai.backend.verify import assess, checkpoints

CFG = {
    "center": [0, 0],
    "radius": 340,
    "slide_mode": "adaptive",
    "cabinet": {"palm_slides": True, "hand_scale": 1830},
}


def score(text):
    return parse(f"&first=1\n&inote_5=(160){{4}}{text},E")


def test_hold_stairs_approach_upper_left_grip_on_near_side():
    meta, notes = score(
        "5/3h[4:1],4h[4:1],5h[4:1],6h[4:1],E8h[4:1]/D8h[4:1]/A8h[4:1],,1"
    )
    snapshot = [n.export() for n in notes]
    arms, timing = arrange(notes, 5, hand_scale=1830)
    records = describe(notes, meta, arms, timing)["notes"]
    assert [r["hand"] for r in records[:8]] == list("RLLRRRRR")
    released = [r["index"] for r in records if "release" in r["info"]]
    assert released == [1, 3, 4]
    for i in released:
        n = notes[i]
        until = records[i]["info"]["release"]
        assert n.start + (n.end - n.start) * 0.75 - 1.0e-8 <= until < n.end
    assert [r for r in timeline(arms, 5)["R"] if r[2] == "touch"] == [
        [notes[5].start, notes[5].end, "touch"]
    ]
    assert [n.export() for n in notes] == snapshot


def test_full_duration_preferred_without_a_crowded_transfer():
    assert not hold_releases(score("3h[4:1],4h[4:1],5h[4:1],6h[4:1]")[1])
    assert not hold_releases(score("B7h[4:1],2/7")[1])
    meta, notes = score("5h[4:1],2/6")
    arms, timing = arrange(notes, 4, "follow", hand_scale=1830)
    assert "release" not in describe(notes, meta, arms, timing)["notes"][0]["info"]


def test_replay_measures_whole_hold_then_each_sample_through_release():
    meta, notes = score("4h[4:1]/5h[4:1],3/6")
    arms, timing = arrange(notes, 4, hand_scale=1830)
    records = describe(notes, meta, arms, timing)["notes"]
    assert [r["hand"] for r in records] == list("LRLR")
    releases = hold_releases(notes)
    times = sorted(set(checkpoints(notes[0])) | set(releases.values()))
    until = releases[id(notes[0])]
    samples = {
        t: [340 * notes[i].path[0][1] for i in ((1, 0) if t <= until else (3, 2))]
        for t in times
    }
    stats, hits = assess(notes, CFG, times, samples)
    assert not stats["misses"]
    assert len(stats["early_releases"]) == 2
    assert all(h["full_hold_px"] > 250 for h in hits[:2])
    assert list(active_intervals(hits[0])) == [("L", 1, until)]
    assert not validate_tracks(timeline(arms, 4), 4, hits)
    strict, _ = assess(notes, dict(CFG, slide_mode="follow"), times, samples)
    assert len(strict["misses"]) == 2
    samples[until][1] += 25
    assert assess(notes, CFG, times, samples)[1][0]["px"] > 24
    samples[until][1] -= 25
    samples[times[2]][1] += 25
    assert assess(notes, CFG, times, samples)[1][0]["px"] > 24


def test_hold_before_a_fork_can_free_the_anchor_hand_early():
    for pattern in [
        "7h[4:1],5-2[8:1]*-8[8:1]",
        "7h[4:1],5h[4:1],4h[4:1],5pp8[16:5]*qq2[16:5]",
    ]:
        meta, notes = score(pattern)
        arms, timing = arrange(notes, 5, hand_scale=1830, hands={0: 0})
        records = describe(notes, meta, arms, timing)["notes"]
        [head] = [q for q in records if q["kind"] == "star"]
        assert records[0]["hand"] == head["hand"] == "R"
        assert [r["index"] for r in records if "release" in r["info"]] == [0]
        until = records[0]["info"]["release"]
        assert 0 < notes[0].end - until <= 0.09000001
        assert until >= notes[0].start + 0.75 * (notes[0].end - notes[0].start)
        anchor, branch = [q for q in arms[0] if not q.idle][-2:]
        assert abs(anchor.last - branch.first) < 1e-6
        assert {r["hand"] for r in records[-2:]} == {"L", "R"}
    assert not hold_releases(score("7h[4:1],5-2[8:1]")[1])
    assert not hold_releases(score("E7h[4:1],5-2[8:1]*-8[8:1]")[1])


def test_parallel_sweep_can_release_the_last_hold_to_keep_the_near_key():
    meta, notes = score("{24}4/7,3/6,2/5,1/4h[8:3],,,,,,8,,,5,{16}4,5")
    arms, timing = arrange(notes, 4, hand_scale=1830)
    records = describe(notes, meta, arms, timing)["notes"]
    hold = records[7]
    assert hold["hand"] == records[5]["hand"] == records[9]["hand"]
    assert hold["hand"] != records[8]["hand"]
    assert 0 < notes[7].end - hold["info"]["release"] <= 0.09
    assert hold["info"]["release"] >= notes[7].start + 0.75 * (
        notes[7].end - notes[7].start
    )
    assert not hold_releases(notes, 0.05)
    assert not hold_releases(score("1/4h[4:1],5")[1])
