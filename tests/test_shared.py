"""Several active slides, one uninterrupted physical contact."""

import json

import pytest

from live2d_maimai.backend import handplan
from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.contact_states import inspect_brushes
from live2d_maimai.backend.hands import timeline
from live2d_maimai.backend.plan import ScheduleError, arrange
from live2d_maimai.backend.shared import bundles
from live2d_maimai.backend.strokes import designs, scheduled_paths
from live2d_maimai.backend.verify import assess, checkpoints, surface_requests

CFG = {
    "center": [0, 0],
    "radius": 340,
    "slide_mode": "adaptive",
    "cabinet": {"palm_slides": True},
}
SIX = "5b<7[128:73]*<8[64:55]*<1[64:73]*<2[128:183]*<3[32:55]*<4[1:2]"


def chart(body):
    return parse(f"&first=1\n&inote_5=(142){{4}}{body},E")


def test_six_arcs_are_one_stroke_with_six_separate_endpoints(tmp_path):
    meta, notes = chart(SIX)
    before = [n.export() for n in notes]
    head, *arcs = notes
    assert head.kind == "star" and len(arcs) == 6
    arms, timing = arrange(notes, 8, hands={3: 1})
    tasks = [q for arm in arms for q in arm if q.note and q.note.kind == "slide"]
    assert len(tasks) == 1 and tasks[0].end == max(n.end for n in arcs)
    assert timing == []
    plan = handplan.describe(notes, meta, arms, timing)
    for i, (row, arc) in enumerate(zip(plan["notes"][1:], arcs), 1):
        assert row["hand"] == "L" and row["branch"] == i
        assert row["info"]["shared"] == [1, 2, 3, 4, 5, 6]
        assert row["info"]["passes"] == [[row["time"], row["end"], "L"]]
        assert row["end"] == pytest.approx(arc.end)
        assert (
            max(abs(tasks[0].note.at(t) - arc.at(t)) * 340 for t in checkpoints(arc))
            < 6
        )
    f = tmp_path / "plan.json"
    handplan.write(f, plan)
    locked = handplan.load(f, notes, meta, CFG)
    replay = arrange(notes, 8, hands=locked.hands, starts=locked.starts)
    assert handplan.describe(notes, meta, *replay) == plan
    assert [n.export() for n in notes] == before
    with pytest.raises(ScheduleError, match=r"#1 .*#2 "):
        arrange(notes, 8, hands={1: 0, 2: 1})
    f.write_text(
        json.dumps({"notes": [{"index": 1, "stroke_start": arcs[0].start + 0.01}]})
    )
    with pytest.raises(ValueError, match="重合滑轨"):
        handplan.load(f, notes, meta, CFG)


def test_common_tail_and_extension_do_not_count_as_an_early_brush():
    meta, notes = chart("6V42[2:1],4V28[2:1],2")
    arms, timing = arrange(notes, 8)
    plan = handplan.describe(notes, meta, arms, timing)
    first, second = (r for r in plan["notes"] if r["kind"] == "slide")
    assert first["hand"] == second["hand"]
    assert first["time"] < second["time"] < first["end"] < second["end"]
    for row in (first, second):
        assert row["info"]["passes"] == [[row["time"], row["end"], row["hand"]]]
    states = timeline(arms, 8)
    event = [second["time"] + 0.01, second["time"] + 0.06, second["hand"]]
    invalid = inspect_brushes(
        {"notes": [n.export() for n in notes]},
        [{"index": second["index"], "events": [event]}],
        states,
    )
    assert invalid and invalid[0][-1] == "no other touching hand"


def test_close_curves_use_one_mask_throughout_each_branch():
    _, notes = chart("6xv4[2:1]*qq4[2:1]")
    _, *rails = notes
    traces = designs(rails, CFG)
    assert len(traces) == 2
    guide = traces[id(rails[0])].guides[0]
    assert (
        max(abs(guide.at(t) - n.at(t)) * 340 for n in rails for t in checkpoints(n))
        > 24
    )
    checks = surface_requests(rails, CFG)
    times = sorted({t for n in [guide, *rails] for t in checkpoints(n)})
    samples = {t: (guide.at(t) * 340, 1500j) for t in times}
    targets = [[i, c["time"], 0, 0] for c in checks for i, *_ in c["targets"]]
    assert {v[0] for v in targets} == {0, 1}
    _, hits = assess(rails, CFG, times, samples, {"touches": targets})
    assert [h["px"] for h in hits] == [0, 0]
    # The unassigned palm still has a zero error at the bad sample.
    next(target for target in targets if target[0] == 1)[2] = 25
    _, hits = assess(rails, CFG, times, samples, {"touches": targets})
    assert [h["px"] for h in hits] == [0, 25]


def test_long_parallel_branches_pause_together_but_keep_original_paths():
    _, notes = chart("1x>1[4:13]*V35V71[4:13]")
    before = [n.export() for n in notes]
    traces = list(designs(notes, CFG).values())
    assert len(traces) == 2 and traces[0].rest == pytest.approx(traces[1].rest)
    assert traces[0].rest and traces[0].guides == traces[1].guides
    paths = scheduled_paths(notes, [], CFG)
    assert paths["1"] != paths["2"]
    assert [n.export() for n in notes] == before


@pytest.mark.parametrize(
    "body", ["1-5[4:1]*-5[2:1]", "1<5[4:1]*>5[4:1]", "1-5[4:1]*-3[4:1]", "1w5[4:1]"]
)
def test_common_head_or_endpoint_is_not_enough(body):
    _, notes = chart(body)
    assert not list(bundles(notes, 340))


def test_synchronous_curves_can_delay_together_without_moving_the_guide_star(tmp_path):
    meta, notes = chart("6xv4[2:1]*qq4[2:1]")
    f = tmp_path / "edit.json"
    first = notes[1].start + 0.045
    f.write_text(json.dumps({"notes": [{"index": 2, "stroke_start": first}]}))
    locked = handplan.load(f, notes, meta, CFG)
    arms, timing = arrange(notes, 8, starts=locked.starts)
    plan = handplan.describe(notes, meta, arms, timing)
    paths = scheduled_paths(notes, timing, CFG)
    for i in [1, 2]:
        row = plan["notes"][i]
        assert row["stroke_start"] == pytest.approx(first)
        assert row["time"] == pytest.approx(first - 0.045)
        assert paths[str(i)][0][0] == pytest.approx(first)
        assert paths[str(i)][-1][0] == pytest.approx(notes[i].end)
