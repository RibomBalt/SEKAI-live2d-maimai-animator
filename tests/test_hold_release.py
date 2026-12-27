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
