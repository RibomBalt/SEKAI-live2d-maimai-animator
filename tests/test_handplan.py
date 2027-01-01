"""Decompose a score, edit it, replay it, and diagnose conflicting instructions."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from live2d_maimai.backend import handplan, motion
from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.config import Config
from live2d_maimai.backend.ik import model_file
from live2d_maimai.backend.phrasing import continuations, shift
from live2d_maimai.backend.plan import PoseError, ScheduleError
from live2d_maimai.backend.verify import read_strokes, sample_times


@pytest.fixture
def config():
    config = Config.read()
    return config.for_model(model_file(config.model))


def score(body, bpm=120, grid=4):
    return parse(f"&title=试验\n&first=1\n&inote_5=({bpm}){{{grid}}}{body},E")


def arrange(chart, config, locks=None):
    meta, notes = chart
    arms, timing = motion.schedule_score(notes, 10, config, locks)
    return handplan.describe(notes, meta, arms, timing)


def patch(path, chart, config, rows, **headers):
    path.write_text(json.dumps({**headers, "notes": rows}))
    meta, notes = chart
    return handplan.load(path, notes, meta, config.model_dump())


def test_edit_head_and_timing_without_editing_chart(tmp_path, config):
    chart = score("1-5[2:1],,,3")
    meta, notes = chart
    original = [n.export() for n in notes]
    inputs = [
        {"index": 0, "hand": "L"},
        {"index": 1, "hand": "R", "stroke_start": 1.58},
    ]
    locks = patch(tmp_path / "edit.json", chart, config, inputs)
    plan = arrange(chart, config, locks)
    head, slide, tail = plan["notes"]
    assert head["hand"] == "L" and head["time"] == slide["head"] == 1
    assert slide["hand"] == "R" and slide["time"] == 1.5
    assert slide["info"]["passes"] == [[1.58, 2.5, "R"]]
    assert tail["hand"] == "L" and tail["info"]["hit"] == 2.5
    assert original == [n.export() for n in notes]

    # The additional candidate clock must be rediscovered in playback.
    cfg = config.model_dump()
    variants = handplan.launches(notes, cfg, locks.extra)
    assert variants == {1.5: [0.08]}
    samples = sample_times(
        notes,
        {"duration": 5, "config": cfg, "manual_starts": locks.extra},
        {"Curves": []},
    )
    rail = notes[1]
    late = shift(rail, 0.08)
    assert all(t in samples for t, _ in late.path)
    for path, delay in [(rail, 0), (late, 0.08)]:

        def gap(t, z, hand, path=path):
            return 1000 if hand == 0 else abs(z - path.at(t))

        measured = read_strokes(notes, cfg, gap, variants=variants)
        assert measured[id(rail)][:2] == (delay, 1)
    assert plan["title"] == meta["title"]


@pytest.mark.parametrize(
    "pattern",
    [
        "8-3[4:1]*q4[4:1]",
        "1xw5[8:1],,,,,,,,1b,B1,C1f,B5",
        "Chf[1:0]/B3/E3/B4/B5/B6/E7",
        "1-5[8:1]/8-4[8:1]",
        "1,2,3,4,5,6,7,8",
        "1h[4:1]/1",
        "1/1",
        "1-5[1:6]",
    ],
)
def test_plan_round_trip_each_source_event(tmp_path, pattern, config):
    chart = score(pattern, 238, 32)
    meta, notes = chart
    plan = arrange(chart, config)
    rows = plan["notes"]
    assert [r["index"] for r in rows] == list(range(len(notes)))
    path = tmp_path / "plans/plan.json"
    handplan.write(path, plan)
    assert json.loads(path.read_text()) == plan
    assert len(
        [line for line in path.read_text().splitlines() if '"index"' in line]
    ) == len(notes)
    locks = handplan.load(path, notes, meta, config.model_dump())
    assert arrange(chart, config, locks) == plan
    if "*" in pattern:
        assert [r["kind"] for r in rows] == ["star", "slide", "slide"]
        assert [r["branch"] for r in rows[1:]] == [1, 2]
    if "w" in pattern:
        wifi = [r for r in rows if r["kind"] == "wifi"]
        assert {r["hand"] for r in wifi} == {"L", "R", "both"}
        assert len({r["hand"] for r in rows[-3:]}) == 1
    if pattern == "1-5[1:6]":
        start, end = rows[1]["info"]["passes"]
        assert start[1] < end[0] and start[2] == end[2]


@pytest.mark.parametrize(
    "rows,problem",
    [
        ([{"index": 4, "hand": "L"}], "超出"),
        ([{"index": 0, "time": 1.1}], "time"),
        ([{"index": 0, "token": "2"}], "token"),
        ([{"index": 0, "stroke_start": 1.5}], "只有 slide"),
        ([{"index": 1, "hand": "both"}], "WiFi"),
        ([{"index": 1, "hand": "l"}], "无法读取"),
        ([{"index": 1, "stroke_start": 1.4}], "实际起划"),
        ([{"index": 1, "stroke_start": 2.5}], "实际起划"),
        ([{"index": 0}, {"index": 0}], "重复"),
        ([{"index": 1, "stroke_strat": 1.61}], "stroke_strat"),
    ],
)
def test_fail_closed_on_bad_patch(tmp_path, config, rows, problem):
    with pytest.raises(ValueError, match=problem):
        patch(tmp_path / "p", score("1-5[2:1]"), config, rows)


def test_identity_and_timing_constraints(tmp_path, config):
    src = tmp_path / "edit"
    chart = score("1-5[2:1]/8-4[2:1]")
    for field in ({"chart_sha256": "other"}, {"difficulty": 1}):
        with pytest.raises(ValueError):
            patch(src, chart, config, [], **field)
    times = [{"index": 2, "stroke_start": 1.6}, {"index": 3, "stroke_start": 1.7}]
    with pytest.raises(ValueError, match="同时启动"):
        patch(src, chart, config, times)
    with pytest.raises(ValueError, match="follow"):
        patch(src, chart, config.model_copy(update={"slide_mode": "follow"}), times[:1])
    with pytest.raises(ValueError, match="越过"):
        patch(
            src,
            score("1-5[2:1],3-7[2:1]"),
            config,
            [{"index": 1, "stroke_start": 2.01}],
        )
    with pytest.raises(ValueError, match="沿轨"):
        patch(
            src,
            score("1xw5[8:1],,,,,,,,1b,B1,C1f,B5", 238, 32),
            config,
            [{"index": 2, "stroke_start": 1.28}],
        )


def test_conflict_identifies_both_holds_and_never_retries(tmp_path, config, capsys):
    chart = score("3h[2:1]/7h[2:1]")
    locks = patch(
        tmp_path / "p", chart, config, [{"index": i, "hand": "R"} for i in (0, 1)]
    )
    with pytest.raises(ScheduleError, match=r"1\.000000s #0 3h.*R.*#1 7h.*R"):
        motion.generate(chart[1], 4, None, config, locks=locks, max_attempts=8)
    assert "重试" not in capsys.readouterr().err


def test_retry_owner_and_leave_a_plan_on_manual_failure(monkeypatch, config):
    meta, notes = score("1,3")
    plans = []

    def collect(arms, timing):
        plans.append(handplan.describe(notes, meta, arms, timing))

    def unreachable(*args):
        if len(plans) == 1:
            raise PoseError("RL".index(plans[-1]["notes"][0]["hand"]), 1, "reach")
        return {"motion": True}

    monkeypatch.setattr(motion, "animate", unreachable)
    result, _ = motion.generate(notes, 5, None, config, on_plan=collect, max_attempts=2)
    assert result == {"motion": True}
    assert (
        len(plans) == 2 and plans[0]["notes"][0]["hand"] != plans[1]["notes"][0]["hand"]
    )
    plans.clear()
    with pytest.raises(ValueError, match=r"手动.*1\.000000s.*reach.*#0.*1"):
        motion.generate(
            notes,
            5,
            None,
            config,
            on_plan=collect,
            locks=handplan.Locks(),
            max_attempts=2,
        )
    assert len(plans) == 1


def test_automatic_retry_has_a_hard_bound(monkeypatch, config):
    _, notes = score("1,2,3")
    attempts = []

    def unreachable(*args):
        attempts.append(args)
        raise PoseError(1, 1, "reach")

    monkeypatch.setattr(motion, "animate", unreachable)
    with pytest.raises(ValueError, match="尝试 2 次"):
        motion.generate(notes, 5, None, config, max_attempts=2)
    assert len(attempts) == 2
    with pytest.raises(ValueError, match="positive"):
        motion.generate(notes, 5, None, config, max_attempts=0)


def test_plan_cli_has_no_runtime_dependency_or_catalog_side_effect(tmp_path):
    root = Path.cwd()
    cmd = [
        "maimai",
        "--config",
        root / "config/config.yml",
        "plan",
        root / "maimai-assets/adx/[DX] 7 Wonders.zip",
        "--model",
        root / "public/models/15nene/v2_15nene_unit",
        "-d",
        "4",
        "-o",
        "score.json",
    ]

    def run(*options):
        return subprocess.run(
            [*cmd, *options],
            check=False,
            cwd=tmp_path,
            capture_output=True,
            text=True,
            env={**os.environ, "CHROME": "/no/browser"},
        )

    assert run().returncode == 0
    plan = (tmp_path / "score.json").read_bytes()
    assert len(json.loads(plan)["notes"]) == 705
    assert not (tmp_path / "tmp/catalog.json").exists()
    assert run("--plan-in", "score.json").returncode == 2
    assert (tmp_path / "score.json").read_bytes() == plan


def test_template_for_impossible_row_and_shared_fan_press(tmp_path, config):
    meta, notes = score("1h[1:1]/2h[1:1]/7h[1:1]")
    template = handplan.template(notes, meta)
    assert [q["index"] for q in template["notes"]] == [0, 1, 2]
    assert not any("hand" in q for q in template["notes"])
    with pytest.raises(ScheduleError):
        arrange((meta, notes), config)
    chart = score("8w4[8:1],8")
    plan = arrange(chart, config)
    tap = next(row for row in plan["notes"] if row["kind"] == "tap")
    tap["hand"] = "L" if tap["hand"] == "R" else "R"
    handplan.write(tmp_path / "w.json", plan)
    meta, notes = chart
    locks = handplan.load(tmp_path / "w.json", notes, meta, config.model_dump())
    assert arrange(chart, config, locks) == plan


@pytest.mark.parametrize(("start", "parts"), [(1.65, 2), (3.95, 1)])
def test_manual_long_slide_recomputes_rest_and_overlay(tmp_path, config, start, parts):
    from live2d_maimai.backend.strokes import scheduled_paths

    chart = score("1-5[2:3]")
    meta, notes = chart
    locks = patch(tmp_path / "p", chart, config, [{"index": 1, "stroke_start": start}])
    plan = arrange(chart, config, locks)
    assert len(plan["notes"][1]["info"]["passes"]) == parts
    handplan.write(tmp_path / "p", plan)
    loaded = handplan.load(tmp_path / "p", notes, meta, config.model_dump())
    assert loaded.starts == locks.starts and arrange(chart, config, loaded) == plan
    preview = scheduled_paths(notes, list(locks.starts.items()), config.model_dump())
    assert preview["1"][0][0] == pytest.approx(start)
    assert preview["1"][-1][0] == pytest.approx(notes[1].end)


def test_decimal_wait_meets_simultaneous_press_without_early_hit(tmp_path, config):
    body = "4-8[2.2857##0.1429],5-1[2.25##0.1429]" + "," * 63 + "4b/5b"
    meta, notes = chart = score(body, 210, 32)
    before = [n.export() for n in notes]
    plan = arrange(chart, config)
    a, b = [n for n in plan["notes"] if n["kind"] == "slide"]
    x, y = [n for n in plan["notes"] if n["kind"] == "tap"]
    assert x["hand"] == a["hand"] != b["hand"] == y["hand"]
    for row in (x, y, a, b):
        hit = row["stroke_start"] if "stroke_start" in row else row["info"]["hit"]
        assert abs(hit - x["time"]) < 1e-7
    assert 1e-5 < b["time"] - a["time"] < 2e-5
    handplan.write(tmp_path / "p", plan)
    locks = handplan.load(tmp_path / "p", notes, meta, config.model_dump())
    assert arrange(chart, config, locks) == plan
    assert before == [n.export() for n in notes]


@pytest.mark.parametrize(
    "pattern, links",
    [
        ("2V86[4:1],6V82[4:1],2V86[4:1],6V82[4:1],2q2[4:1]", {1: 3, 3: 5, 5: 7, 7: 9}),
        ("2V86[4:1],8,6V82[4:1],8,2V86[4:1]", {1: 4, 4: 7}),
        ("2V86[4:1],,6V82[4:1],,2V86[4:1]", {1: 3, 3: 5}),
    ],
)
def test_continuous_strokes_keep_a_hand_across_heads_and_taps(config, pattern, links):
    chart = score(pattern, bpm=128)
    _, notes = chart
    original = [n.export() for n in notes]
    assert continuations(notes) == links
    plan = arrange(chart, config)["notes"]
    for parent, child in links.items():
        assert plan[parent]["hand"] == plan[child]["hand"]
        assert plan[child]["stroke_start"] == pytest.approx(notes[child].start)
    assert original == [n.export() for n in notes]


def test_continuous_strokes_are_a_preference(tmp_path, config):
    chart = score("2V86[4:1],8,6V82[4:1],8,2V86[4:1]", bpm=128)
    locks = patch(
        tmp_path / "swap.json",
        chart,
        config,
        [{"index": 1, "hand": "R"}, {"index": 4, "hand": "L"}],
    )
    plan = arrange(chart, config, locks)["notes"]
    assert [plan[i]["hand"] for i in [1, 4, 7]] == ["R", "L", "L"]
    for pattern in (
        "2V86[4:1],6V82[4:1]*q1[4:1],2V86[4:1]",
        "2V86[4:1],6w2[4:1]",
        "2V86[4:1],5V82[4:1]",
        "2V86[4:1],,,6V82[4:1]",
    ):
        assert not continuations(score(pattern)[1])


def test_staggered_long_crossing_exports_the_target_tail(config):
    chart = score("4x>5[0.6757##7.014]/5x<4[0.699514865##6.9902]")
    plan = arrange(chart, config)
    rails = [r for r in plan["notes"] if r["kind"] == "slide"]
    assert len(rails) == 2 and rails[0]["end"] != rails[1]["end"]
    for row in rails:
        passes = row["info"]["passes"]
        assert len(passes) == 3
        assert passes[0][2] != passes[-1][2]
        assert passes[-1][1] == row["end"]


def test_mixed_touch_chord_keeps_the_hold_and_frees_both_sides_at_release(config):
    chart = score("E1/C1h[8:3]/B4/E5/B8,,,E3/E7", 189, 8)
    rows = arrange(chart, config)["notes"]
    assert all(r["info"]["hit"] == r["time"] for r in rows[:5])
    assert rows[0]["hand"] == rows[1]["hand"] == rows[4]["hand"]
    assert rows[2]["hand"] == rows[3]["hand"] != rows[1]["hand"]
    assert rows[5]["hand"] != rows[6]["hand"]
    assert all(0 <= r["info"]["hit"] - r["time"] < 1 / 60 for r in rows[5:])


def test_compact_radial_chords_are_free_to_follow_a_full_speed_star(config):
    rows = arrange(
        score("7/8>7[4:5],,E7/D7,E8/D8,E1/D1,E2/D2,E3/D3,E4/D4", 160),
        config.model_copy(update={"slide_mode": "follow"}),
    )["notes"]
    assert rows[2]["stroke_start"] == rows[2]["time"]
    assert rows[2]["hand"] == rows[1]["hand"]
    assert all(n["hand"] != rows[2]["hand"] for n in rows[3:13])
    assert all(n["info"]["hit"] == n["time"] for n in rows[3:])


@pytest.mark.parametrize(
    ("rails", "row", "grid", "ticks"),
    [
        ("1-5[8:1]/2-5[8:1]", "C1f/B2/B3/E3/B4/E5", 48, 13),
        ("7-4[8:1]/8-4[8:1]", "B7,E7,,C1f,B6,B5,E5", 384, 100),
        ("2-5[8:1]/7-4[8:1]", "2x/7x,C1/B3/B4/B5/E5/B6", 48, 12),
        ("2-5[8:1]/7-4[8:1]", "2x/7x,C1/B4/B5/E5", 96, 24),
    ],
)
def test_opening_touches_travel_with_the_two_rails(
    rails, row, grid, ticks, config, tmp_path
):
    chart = score(rails + "," * ticks + row, 235, grid)
    plan = arrange(chart, config)
    notes = plan["notes"]
    a, b = [n for n in notes if n["kind"] == "slide"]
    sensors = [n for n in notes if n["kind"] == "touch"]
    assert a["stroke_start"] == b["stroke_start"] == a["time"] < sensors[0]["time"]
    assert a["hand"] != b["hand"]
    assert sum(n["hand"] == "R" for n in sensors) == len(sensors) // 2
    for n in sensors:
        info = n["info"]
        rail = notes[info["on_slide"]]
        assert rail in [a, b]
        assert n["time"] <= info["hit"] < n["time"] + 1 / 60
        assert any(
            t <= info["hit"] < u and side == n["hand"]
            for t, u, side in rail["info"]["passes"]
        )
    if row.startswith("2x"):
        taps = [n for n in notes if n["kind"] == "tap"]
        assert len(taps) == 2
        assert all(n["info"]["hit"] == a["time"] for n in taps)
        assert {n["hand"] for n in taps} == {"L", "R"}
        # The R palm takes the last sensor after picking up L's branch.
        tail = next(n for n in sensors if n["token"] == "E5")
        assert tail["hand"] != notes[tail["info"]["on_slide"]]["hand"]
    path = tmp_path / "plan.json"
    handplan.write(path, plan)
    locks = handplan.load(path, chart[1], chart[0], config.model_dump())
    assert arrange(chart, config, locks) == plan


def test_button_during_split_launch_reuses_the_waiting_palm(tmp_path, config):
    chart = score("3-7[8:1],5<4[4:1]*p4[4:1],5", bpm=114)
    rows = arrange(chart, config)["notes"]
    assert rows[2]["hand"] == rows[3]["hand"] == rows[5]["hand"] == "R"
    assert rows[4]["hand"] == "L"
    assert rows[3]["stroke_start"] > rows[5]["time"]
    locks = patch(tmp_path / "flip.json", chart, config, [{"index": 5, "hand": "L"}])
    assert arrange(chart, config, locks)["notes"][5]["hand"] == "L"


@pytest.mark.parametrize(
    "body,first",
    [
        ("8/1>8[4:5],,E1/B1/B8,,E3,E4,E5,E6", "L"),
        ("7/8>7[4:5],,E7/D7,E8/D8,E1/D1,E2/D2,E3/D3,E4/D4", "L"),
        ("1/8<1[4:5],,E1/B1/B8,,E7,E6,E5,E4", "R"),
    ],
)
def test_rim_relay_changes_hands_in_air_and_round_trips(tmp_path, config, body, first):
    from live2d_maimai.backend.strokes import designs
    from live2d_maimai.backend.verify import guide_errors

    chart = score(body, 160)
    _, notes = chart
    original = [n.export() for n in notes]
    output = arrange(chart, config)
    rail = output["notes"][2]
    assert rail["stroke_start"] == rail["time"]
    assert rail["hand"] == first
    a, b = rail["info"]["passes"]
    assert a[1] + 0.12 < b[0]
    assert a[2] == first and b[2] != first
    assert all(x["time"] == x["info"]["hit"] for x in output["notes"][3:])
    [trace] = designs(notes, config.model_dump()).values()
    assert trace.relay
    r, s = trace.passes
    assert r.path[-1][1] == s.path[0][1]
    assert r.start == notes[2].start and s.end == notes[2].end
    assert all(z in [w for _, w in r.path + s.path] for _, z in notes[2].path)

    def distance(t, z, h):
        return 0 if h == int(t >= s.start) else 100

    assert guide_errors([trace], (0,), distance, None, {}) == [0]
    assert guide_errors([trace], (1,), distance, None, {}) == [100]
    locks = patch(tmp_path / "replay.json", chart, config, output["notes"])
    assert arrange(chart, config, locks) == output
    assert [n.export() for n in notes] == original
    with pytest.raises(ValueError, match="分手接力"):
        patch(
            tmp_path / "late.json",
            chart,
            config,
            [{"index": 2, "stroke_start": rail["time"] + 0.2}],
        )


def test_center_touch_leaves_the_other_palm_at_the_star(config):
    chart = score("2>7[8:7],C1,,8,1,2", 160)
    head, rail, pad, *_ = arrange(chart, config)["notes"]
    assert rail["hand"] == head["hand"] == "L"
    assert pad["hand"] == "R"
    assert rail["stroke_start"] == pad["info"]["hit"]
    assert rail["info"]["passes"][-1][-1] == "R"


def test_seven_joined_slides_keep_one_hand_past_star_heads_and_a_touch(config):
    # 11358 D5, the continuous passage starting at 91.875 s. The D4
    # double slide at this time is a different pattern altogether.
    chart = score(
        "1x/8x<3[4:1],3V17[4:1],7V13[4:1],3<1[4:1],1V75[4:1],5V71[4:1],1q2[4:1],C1",
        bpm=128,
    )
    _, notes = chart
    plan = arrange(chart, config)["notes"]
    rails = [p for p in plan if p["kind"] == "slide"]
    assert len(rails) == 7
    assert len(continuations(notes)) == 6
    assert {p["hand"] for p in rails} == {"R"}
    assert all(p["info"]["passes"] == [[p["time"], p["end"], "R"]] for p in rails)
    assert all(
        p["hand"] == "L"
        for p in plan
        if p["kind"] in ("star", "touch") and p["time"] >= rails[0]["time"]
    )


def test_concurrent_long_rails_are_not_a_chain(config):
    chart = score("3qq4[4:5]/6<4[4:5]", bpm=128)
    assert not continuations(chart[1])
    a, b = [p for p in arrange(chart, config)["notes"] if p["kind"] == "slide"]
    assert a["time"] == b["time"] and a["end"] == b["end"]
    for first, second in zip(a["info"]["passes"], b["info"]["passes"], strict=True):
        assert first[:2] == second[:2]
        assert first[2] != second[2]


def roles(chart, config, locks=None):
    return "".join(row["hand"] for row in arrange(chart, config, locks)["notes"])


def test_single_hand_sweep_preference_and_manual_overrides(config):
    circle = score("1,2,3,4,5,6,7,8", grid=32)
    assert config.movement.prefer_paging is False
    assert roles(circle, config) == "L" * 8
    forced = handplan.Locks(hands={0: 1, 4: 0})
    assert roles(circle, config, forced) == "LLLLRRRR"
    config.movement.prefer_paging = True
    assert roles(circle, config) == "LLLLRRRR"
    assert (
        roles(circle, config, handplan.Locks(hands=dict.fromkeys(range(8), 0)))
        == "R" * 8
    )


def test_same_direction_repeats_change_hands_between_arcs_only(config):
    assert roles(score("1,2,3,4,1,2,3,4,1,2,3,4", grid=32), config) == "LLLLRRRRLLLL"
    assert roles(score("8,7,6,5,8,7,6,5,8,7,6,5", grid=32), config) == "RRRRLLLLRRRR"
    # A coupled sweep has two independent lanes. A run of slow taps
    # remains free to switch at the centre of the screen.
    assert roles(score("1/5,2/6,3/7,4/8,5/1", grid=32), config) == "LR" * 5
    assert roles(score("1,2,3,4,5,6,7,8", grid=16), config) == "LLLLRRRR"


@pytest.mark.parametrize(
    ("begin", "key", "home", "far"), [("8", "7", "R", "L"), ("1", "2", "L", "R")]
)
def test_opening_hold_sees_only_incoming_heads_and_respects_locks(
    config, begin, key, home, far
):
    # Our Wrenally: repeated taps only become visible after the long
    # opening hold has started. Reading ahead an entire measure would
    # send the opposite arm across the chest for the first strike.
    body = begin + "h[1:2]" + "," * 16 + ",,".join([key] * 6)
    chart = score(body, grid=32)
    assert roles(chart, config) == home + far * 6
    assert (
        roles(chart, config, handplan.Locks(hands={0: "RL".index(far)}))
        == far + home * 6
    )
    config.preview.note_speed = 0.5
    assert roles(chart, config) == far + home * 6


def test_visible_opening_accounts_for_three_frames_after_the_hit(config):
    # At speed 2.4 the lead is 533 ms. The first 7 arrives 562.5 ms
    # after the 8 HOLD, and is visible within the reading allowance.
    chart = score("8h[1:2]" + "," * 9 + "7,,7,,7", grid=32)
    assert roles(chart, config) == "LRRR"
    config.preview.note_speed = 3.0
    assert roles(chart, config) == "RLLL"
