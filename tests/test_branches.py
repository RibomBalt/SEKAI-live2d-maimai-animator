"""A shared star tap, the preceding rail and both arriving palms have different roles."""

import pytest

from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.geometry import key
from live2d_maimai.backend.hands import timeline
from live2d_maimai.backend.phrasing import beat, windows
from live2d_maimai.backend.plan import arrange, wait_for_slide
from live2d_maimai.backend.strokes import designs

CFG = {"slide_mode": "adaptive", "radius": 340, "cabinet": {"palm_slides": True}}


@pytest.mark.parametrize("pair", ["3>6[4:1]*p6[4:1]", "6<3[4:1]*q3[4:1]"])
def test_arrive_at_shared_origin_once(pair):
    key_id = int(pair[0])
    prior = "6>3[4:1]" if key_id == 3 else "3<6[4:1]"
    notes = parse(f"&first=1\n&inote_5=(186){{4}}{prior},{pair},,,E")[1]
    heads = [n for n in notes if n.kind == "star" and n.token == pair]
    branches = [n for n in notes if n.kind == "slide" and n.token == pair]
    assert len(heads) == 1 and len(branches) == 2
    t = branches[0].start
    traces = designs(notes, CFG)
    arms, timing = arrange(notes, 4, traces=traces)
    # The arc and loop reconstruct the same key independently. The incoming
    # hand needs a short transfer even if their floats differ by one ulp.
    delay = dict(timing)[beat(t)]
    assert 0 < delay <= 0.075
    assert windows(notes, "follow") == {}
    events = timeline(arms, 4)
    assert (
        sum(
            row[2] == "tap" and abs(row[0] - heads[0].start) < 1e-6
            for group in events.values()
            for row in group
        )
        == 1
    )
    targets = []
    for arm in arms:
        previous, branch = [q for q in arm if not q.idle][-2:]
        assert branch.start == pytest.approx(t + delay)
        assert branch.end == pytest.approx(branches[0].end)
        if previous.stamp is not None:
            assert wait_for_slide(previous, branch)
        else:
            assert previous.end == pytest.approx(t)
        targets.append(branch.first)
    assert len(targets) == 2
    assert min(abs(z - key(key_id)) for z in targets) < 1e-9
    assert abs(targets[0] - targets[1]) * 340 > 100


def test_separate_end_and_double_launch_require_a_transfer():
    notes = parse("&first=1\n&inote_5=(115){8}8<5b[8:1],1-5-8[8:1]*-4-8[8:1]b,,,,E")[1]
    before = [n.export() for n in notes]
    t = beat(notes[-1].start)
    arms, timing = arrange(notes, 5, traces=designs(notes, CFG))
    dt = dict(timing)[t]
    assert 0.012 < dt < 0.10
    assert windows(notes, "follow") == {}
    assert all(
        any(abs(q.start - t - dt) < 1e-6 and q.end == notes[-1].end for q in arm)
        for arm in arms
    )
    assert before == [n.export() for n in notes]


@pytest.mark.parametrize(
    "pattern",
    ["4>8[4:1],8xpp4[4:3]*qq4[4:3]", "6-4[4:1],4pp8[4:3]*qq8[4:3]"],
)
def test_incoming_hand_opens_while_the_head_hand_waits(pattern):
    _, notes = parse(f"&first=1\n&inote_5=(180){{4}}{pattern},,,E")
    entering, first, second = [n for n in notes if n.kind == "slide"]
    assert entering.end == pytest.approx(first.start)
    assert (first.start, first.end) == (second.start, second.end)
    assert abs(entering.path[-1][1] - first.path[0][1]) < 1e-6
    before = [n.export() for n in notes]
    arms, timing = arrange(notes, 5, traces=designs(notes, CFG))
    dt = dict(timing)[beat(first.start)]
    assert 0.05 < dt <= 0.1
    for arm in arms:
        tasks = [q for q in arm if not q.idle]
        prior, branch = tasks[-2:]
        assert branch.start == pytest.approx(first.start + dt)
        assert branch.end == pytest.approx(first.end)
        if prior.stamp is not None:
            assert wait_for_slide(prior, branch)
        else:
            assert prior.end == pytest.approx(entering.end)
            assert abs(prior.last - branch.first) * 340 > 100
    assert before == [n.export() for n in notes]
