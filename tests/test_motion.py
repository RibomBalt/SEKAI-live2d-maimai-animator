import hashlib
import json
from itertools import pairwise
from pathlib import Path
from statistics import median
from zipfile import ZipFile

import pytest
from pydantic import ValidationError

from live2d_maimai.backend.bundle import unpack
from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.config import Config
from live2d_maimai.backend.contact_states import active_intervals
from live2d_maimai.backend.geometry import key
from live2d_maimai.backend.motion import curve, simplify
from live2d_maimai.backend.plan import samples, schedule
from live2d_maimai.backend.verify import assess, peak_acceleration, ticks


def chart(text):
    return parse("&first=1\n&inote_5=(120){4}" + text + ",E")[1]


def test_bundle_flat_and_nested(tmp_path):
    source = tmp_path / "a.zip"
    with ZipFile(source, "w") as z:
        z.writestr("a/maidata.txt", "\ufeff&title=Song")
        z.writestr("a/track.mp3", b"audio")
        z.writestr("../outside", b"do not extract")
    dest = tmp_path / "out"
    dest.mkdir()
    (dest / "bg.png").touch()
    assert unpack(source, dest) == "&title=Song"
    assert sorted(p.name for p in dest.iterdir()) == ["maidata.txt", "track.mp3"]
    assert not (tmp_path / "outside").exists()
    assert unpack(dest, tmp_path / "again") == "&title=Song"


def test_config_rejects_invalid_binding():
    data = Config.read().model_dump()
    data["arms"][1]["vertex"] = 900
    with pytest.raises(ValidationError):
        Config.model_validate(data)
    with pytest.raises(ValidationError):
        Config.model_validate({**Config.read().model_dump(), "fps": 30})


def test_preserve_hold_and_slide_when_taps_cross():
    notes = chart("1h[2:1]/5,4,2-6[4:1],2/7")
    arms = schedule(notes, 5)
    for arm in arms:
        assert all(first.end <= second.start + 1e-7 for first, second in pairwise(arm))
        pts = list(samples(arm, 0))
        assert all(a[0] <= b[0] + 1e-7 for a, b in pairwise(pts))
        for task in arm:
            if task.start == task.end:
                continue
            for t, z in pts:
                if task.start <= t <= task.end:
                    assert z == pytest.approx(task.note.at(t))


def test_sweep_preserves_every_contact():
    notes = chart("Chf[1:0]/B3/E3/B4/B5/B6/E7")
    arms = schedule(notes, 3)
    hits = [q for arm in arms for q in arm if abs(q.start - 1) <= 1 / 60]
    assert len(hits) == 7
    assert {q.first for q in hits} == {n.at(1) for n in notes}


def test_wifi_both_sides_move_together():
    tasks = schedule(chart("1w5[4:1]"), 4)
    rails = [q for arm in tasks for q in arm if q.start < q.end]
    assert len(rails) == 2
    assert {r.first for r in rails} == {key(1)}
    assert {r.last for r in rails} == {key(4), key(6)}


def test_do_not_silently_accept_impossible_hold():
    with pytest.raises(ValueError, match="sustained"):
        schedule(chart("1h[1:1]/4h[1:1]/7h[1:1]"), 5)


def test_simplification_and_ranges():
    assert simplify([(0, 0), (1, 1), (2, 2), (3, 1)], 0.01) == [(0, 0), (2, 2), (3, 1)]
    assert curve("arm", [(0.5, 1)], 1, {"arm": (-1, 0, 1)})["Segments"] == [
        0,
        1,
        0,
        1,
        1,
    ]
    with pytest.raises(ValueError, match="exceeds"):
        curve("arm", [(0, 1.1)], 1, {"arm": (-1, 0, 1)})


def test_evaluator_rejects_nearest_hand_switch_and_mid_hold_error():
    notes = chart("Ch[4:1]")
    times = ticks(1, 1.5, 240)
    positions = {t: (0j, 99j) if t < 1.25 else (99j, 0j) for t in times}
    stats, _ = assess(notes, {"center": [0, 0], "radius": 100}, times, positions)
    assert stats["coverage"] == 0
    assert stats["misses"][0]["px"] == 99


def test_acceleration_penalizes_a_turn_even_at_constant_speed():
    assert peak_acceleration([0, 12j]) == 0
    assert peak_acceleration([0, 12j, 24j]) == 0
    assert peak_acceleration([0, 12j, 0]) == 24
    assert peak_acceleration([0, 12j, 12 + 12j]) == pytest.approx(12 * 2**0.5)


def test_cancelled_playback_preserves_previous_samples_and_images(
    tmp_path, monkeypatch
):
    from live2d_maimai.backend import verify

    monkeypatch.chdir(tmp_path)
    Path("tmp").mkdir()
    evidence = Path("artifacts/evidence/a")
    evidence.mkdir(parents=True)
    files = [
        Path("tmp/a.json"),
        Path("tmp/a.contacts.json"),
        evidence / "end.jpg",
        evidence / "report.json",
    ]
    for path in files:
        path.write_bytes(b"previous")
    score = "&first=1\n&inote_5=(120){4}4,E"
    meta, notes = parse(score)
    Path("maidata.txt").write_text(score)
    Path("chart.json").write_text(
        json.dumps(
            {
                **meta,
                "notes": [n.export() for n in notes],
                "duration": 2,
                "config": {"arms": []},
            }
        )
    )
    Path("motion.json").write_text(json.dumps({"Meta": {"Duration": 2}, "Curves": []}))
    entry = {
        "files": {name: name for name in ("chart.json", "motion.json", "track.mp3")}
    }

    def interrupt(command, **kwargs):
        request = json.loads(command[-1].read_text())
        for path in request["shots"]:
            Path(path).write_bytes(b"partial")
        raise InterruptedError

    monkeypatch.setattr(verify.subprocess, "run", interrupt)
    with pytest.raises(InterruptedError):
        verify.verify("a", entry)
    assert all(path.read_bytes() == b"previous" for path in files)
    assert set(Path("tmp").iterdir()) | set(evidence.iterdir()) == set(files)


def test_contact_order_handles_motion_keys_next_to_the_display_frame():
    notes = chart("C")
    a, b, end = 1.0164, 1.0165667, 1 + 1 / 60
    times = [1, a, b, end]
    positions = {t: (x + 0j, 200j) for t, x in zip(times, (95, 1.1, 0.49, 0.46))}
    _, [hit] = assess(notes, {"center": [0, 0], "radius": 100}, times, positions)
    assert hit["at"] == b
    # Same beat, before rounding the exact chart time to a motion key.
    times.insert(1, 1.00000004)
    positions[1] = (0.67j, 200j)
    positions[times[1]] = (0.65j, 200j)
    _, [hit] = assess(notes, {"center": [0, 0], "radius": 100}, times, positions)
    assert hit["at"] == 1


def test_evaluator_distinguishes_subframe_hit():
    notes = chart("C")
    times = [1 - 1 / 60, 1, 1.012, 1 + 1 / 60]
    positions = {t: (0j if t == 1.012 else 25j, 200j) for t in times}
    stats, _ = assess(notes, {"center": [0, 0], "radius": 100}, times, positions)
    assert stats["coverage"] == 1 and stats["frame60_coverage"] == 0
    assert stats["timing_ms"]["maximum"] == pytest.approx(12)


def assert_replayed_plan(sid, report):
    """Compare player observations with the exported choices, including handoffs."""
    plan = json.loads(Path(f"artifacts/evidence/{sid}/plan.json").read_text())
    hits = json.loads(Path(f"tmp/{sid}.contacts.json").read_text())
    assert len(hits) == report["contacts"]
    scored = []
    for i, n in enumerate(plan["notes"]):
        assert n["index"] == i
        if n["kind"] == "wifi" and n["lane"] == 0:
            assert n["hand"] == "both"
            continue
        scored.append(n)
    for n, h in zip(scored, hits, strict=True):
        assert (n["kind"], n["token"]) == (h["kind"], h["token"])
        assert abs(n["time"] - h["start"]) < 1e-6
        assert n["hand"] in (h["hand"], h.get("coincident_hand")), n
        info = n["info"]
        assert info.get("on_slide") == h.get("on_slide"), n
        if "stroke_start" in n:
            assert abs(n["stroke_start"] - h["stroke_start"]) < 1e-6
            for (a, b, side), (hand, u, v) in zip(
                info["passes"], active_intervals(h), strict=True
            ):
                assert side == hand and max(abs(a - u), abs(b - v)) < 1e-6, n
        else:
            at = h["at"] if h["start"] == h["end"] else h["start"]
            assert abs(info["hit"] - at) < 1e-6, n
            assert (
                abs(info.get("release", h["end"]) - h.get("release", h["end"])) < 1e-6
            )
            # A trill can continue across repeated taps on the original
            # outer key, without splitting into two distinct surfaces.
            if "pad" in info or "pad" in h:
                assert info["pad"] == h.get("pad", h["token"][0]), n


@pytest.mark.parametrize(
    "model,suffix", [("v2_15nene_unit", "-v2"), ("15nene_unit", "")]
)
def test_evidence_matches_distributed_motion(model, suffix):
    moc = Path(f"public/models/15nene/{model}/{model}.moc3")
    moc_hash = hashlib.sha256(moc.read_bytes()).hexdigest()
    files = list(Path("artifacts").glob("*.motion3.json"))
    levels = {"7-wonders": 5, "tsunagite": 6, "umiyuri": 5}
    for id in (
        f"{sid}-d{i}{suffix}"
        for sid, max_level in levels.items()
        for i in range(2, max_level + 1)
    ):
        path = Path(f"artifacts/{id}.motion3.json")
        assert path in files
        motion = json.loads(path.read_text())
        meta = motion["Meta"]
        assert motion["Version"] == 3
        assert meta["Fps"] == 60 and not meta["Loop"]
        assert meta["CurveCount"] == len(motion["Curves"])
        count = 0
        for c in motion["Curves"]:
            s = c["Segments"]
            assert s[0] == 0 and s[-2] == meta["Duration"]
            assert all(b > a for a, b in pairwise(s[::3]))
            assert all(kind == 0 for kind in s[2::3])
            assert s[1] == s[-1]
            count += len(s[2::3])
        assert count == meta["TotalSegmentCount"]
        assert count + len(motion["Curves"]) == meta["TotalPointCount"]
        report = json.loads(Path(f"artifacts/evidence/{id}/report.json").read_text())
        assert_replayed_plan(id, report)
        assert report["model"] == moc.name and report["moc_sha256"] == moc_hash
        if suffix == "-v2":
            names = {curve["Id"] for curve in motion["Curves"]}
            assert {
                "ParamHairSideA",
                "ParamHairSideA2",
                "ParamHairBackA",
                "ParamBodySwingB",
            } <= names
            assert all(
                f"ParamArm{hand}{axis}" in names for hand in "RL" for axis in (7, 8, 9)
            )
        assert report["wrist"]["min_elbow_clearance_px"] > 0
        assert report["wrist"]["min_sampled_forearm_px"] > 30
        assert report["wrist"]["max_sampled_bend_deg"] < 7
        assert report["wrist"]["bend_step_deg"]["maximum"] < 0.5
        assert report["wrist_turn_deg"] < 18
        # A palm edge can properly be tens of pixels from its driven
        # centre. Keep both the <2 px centre regression and the sensor gate.
        assert report["control_px"]["maximum"] < 2
        assert report["position_px"]["maximum"] <= 24
        for group in report["touch_strokes"] + report["palm_slides"]:
            assert group["guide_peak_px"] < 2
        overlap = report["rail_overlap"]
        if any(m["paired"] for m in report["palm_slides"]):
            assert (
                overlap["samples"] > 0
                and overlap["overlap"] == 0
                and overlap["peak_pixels"] == 0
            )
        states = report["hand_states"]
        assert (
            states["passed"] and not states["failures"] and not states["early_clears"]
        )
        assert all(
            q["free"] and all(f["passed"] for f in q["grips"])
            for q in states["gestures"]
        )
        if id.startswith(("7-wonders-d5", "tsunagite-d6")):
            assert report["brushes"] and states["gestures"]
            assert any(
                g["rest"] and g["rest"][1] - g["rest"][0] > 3.5
                for g in report["palm_slides"]
            )
        assert report["motion_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert report["passed"] and report["coverage"] == 1 and report["drift"] == 0
        assert report["overlay_matches_motion"]
        assert report["star_clock"] == "chart"
        # Geometry is sampled from the replayed shoulder, elbow and wrist.
        # Keep the forearm foreshortened on its own side without a singular
        # projection or a renewed outward flare at either low button.
        for button in ("4", "5"):
            side = [
                r for r in report["low_reaches"] if r["key"] == button and r["own_side"]
            ]
            assert median(r["upper_deg"] for r in side) < 15
            assert max(r["upper_deg"] for r in side) < 30
            assert 40 < median(r["forearm_px"] for r in side) < 110
        if id.startswith("tsunagite-d6"):
            groups = report["jacks"]
            assert sorted(len(g["strikes"]) for g in groups) == [4] * 6 + [17]
            long = max(groups, key=lambda g: len(g["strikes"]))
            assert long["hands"] == "RL" * 8 + "R"
            assert sum(g["outer_only_misses"] for g in groups) == 21
            for g in groups:
                hits = g["strikes"]
                assert g["released"] and g["visible_at_60fps"]
                assert all(h["nearest_px"] < 14 for h in hits)
                assert all(
                    h["frame_release_px"] > 50 and h["frame_lift_px"] > 45
                    for h in hits[1:-1]
                )
                assert all(
                    a["hand"] != b["hand"] and a["pad"] != b["pad"]
                    for a, b in pairwise(hits)
                )
                assert all(
                    h["ms"] < 0.01 and h["frame_px"] < 24 and h["spacing_px"] > 70
                    for h in hits
                )
                assert all(
                    h["release_px"] > 50 and h["lift_px"] > 40 for h in hits[1:-1]
                )
            short = [r for r in report["touch_slides"] if 120 < r["start"] < 124]
            assert len(short) == 10
            assert all(
                r["speed_factor"] < 1.30
                and r["peak_speed_change_px"] < 110
                and r["peak_palm_acceleration_px_per_frame2"] < 150
                and r["peak_elbow_acceleration_px_per_frame2"] < 165
                for r in short
            )
        if id.startswith(("tsunagite-d5", "tsunagite-d6")):
            paired = [
                r
                for r in report["slide_timing"]["strokes"]
                if r["handoff_s"] is not None
            ]
            assert len(paired) == 2 and paired[0]["handoff_s"] == paired[1]["handoff_s"]
            assert all(
                r["stroke_hand"] != r["end_hand"] and r["stroke_ms"] > 1300
                for r in paired
            )
        timing = report["slide_timing"]
        assert timing["early_strokes"] == 0
        assert timing["hover_px"]["maximum"] < 2
        assert len(timing["strokes"]) == timing["rails"]
        assert (
            sum(q["lane"] != 1 for q in timing["strokes"]) == timing["wait_ms"]["count"]
        )
        assert (
            sum(q["explicit_wait"] and q["lane"] != 1 for q in timing["strokes"])
            == timing["explicit_waits"]
        )
        for q in timing["strokes"]:
            paired = any(
                g["paired"]
                and g["token"] == q["token"]
                and g["start"] == q["guide_start_s"]
                for g in report["palm_slides"]
            )
            if paired:
                assert q["maximum_px"] <= 24
            else:
                assert q["maximum_px"] < 2
            assert q["delay_ms"] >= 0
            assert q["stroke_hand"] in ("R", "L")
            assert q["head_s"] + q["wait_ms"] / 1000 == pytest.approx(
                q["guide_start_s"]
            )
            assert q["guide_start_s"] + q["delay_ms"] / 1000 == pytest.approx(
                q["stroke_start_s"]
            )
            assert q["stroke_ms"] + q["delay_ms"] == pytest.approx(q["slide_ms"])
            assert q["end_s"] == pytest.approx(
                q["stroke_start_s"] + q["stroke_ms"] / 1000
            )
        folder = Path("artifacts/evidence") / id
        for filename, source, source_hash in [
            ("launches", "chart.js", "renderer_sha256"),
            ("shoulders", "camera.js", "camera_sha256"),
        ]:
            proof = json.loads((folder / f"{filename}.json").read_text())
            assert proof["passed"]
            assert all(
                proof[k] == report[k] for k in ("song", "chart_sha256", "motion_sha256")
            )
            module = Path("live2d_maimai/frontend") / source
            assert proof[source_hash] == hashlib.sha256(module.read_bytes()).hexdigest()
            if filename == "launches":
                assert proof["groups"] == timing["wait_ms"]["count"]
                assert sum(proof["palettes"].values()) == proof["lanes"]
                if report["brushes"]:
                    assert proof["brush_samples"] >= sum(
                        len(event["events"]) for event in report["brushes"]
                    )
                assert proof["before_head_samples"] == 2 * proof["lanes"]
                assert proof["maximum_star_error_px"] < 0.01
                assert proof["maximum_track_error_px"] < 0.01
                assert proof["maximum_wait_rotation_rad"] < 1e-6
            else:
                assert proof["frames"] == report["frames"]
                assert proof["moc_sha256"] == moc_hash
                assert all(proof[hand]["minimum_shared_pixels"] > 0 for hand in "RL")
        assert timing["hover_px"]["count"] == sum(
            item["frames"] for item in timing["hovers"]
        )
        assert all(
            h["tap"] <= h["launch"] <= h["stroke_start"] < h["end"]
            for h in timing["hovers"]
        )
        assert all(
            m["head"] + m["wait_ms"] / 1000 == pytest.approx(m["start"])
            and m["start"] + m["slide_ms"] / 1000 == pytest.approx(m["end"])
            and m["start"] < m["stroke_start"] < m["end"]
            for m in report["retimed"]
        )
        rest = report["rest"]
        assert rest["nearest_sensor_px"] > 24
        assert rest["minimum_palm_spacing_px"] > 48
        assert rest["settled_px"]["maximum"] < 2
        assert sum(i["frames"] for i in rest["intervals"]) == (
            rest["settled_px"]["count"] + rest["raised_px"]["count"]
        )
        assert all(
            i["between"]
            in (("5–6", "6–7", "7–8") if i["hand"] == "R" else ("1–2", "2–3", "3–4"))
            for i in rest["intervals"]
        )
        assert report["projection_error_px"] < 0.001
        assert report["alternated"] == len(report["trills"])
        assert report["timing_ms"]["maximum"] <= 1000 / 60
        assert report["wrist"]["bend_deg"]["count"] == 2 * report["frames"]
        assert report["contact_lift_px"]["count"] == report["contacts"]
        assert report["contact_lift_px"]["maximum"] < 0.001
        changes = report["direction_changes"]
        assert changes["total"] == changes["alternating"] + changes["one_switch"]
        assert changes["same_hand"] == 0
        assert changes["alternating"] >= report["alternated"]
        types = report["by_kind"]
        assert {k: v["contacts"] for k, v in types.items()} == report["kinds"]
        assert sum(v["contacts"] for v in types.values()) == report["contacts"]
        assert sum(v["over_8ms"] for v in types.values()) == report["over_8ms"]
        assert sum(v["frame60_misses"] for v in types.values()) == len(
            report["frame60_misses"]
        )
        assert all(v["misses"] == 0 for v in types.values())
        assert len(report["outside_target"]) == report["over_8ms"]
        assert all(
            h["group_size"] >= 3 and h["ms"] > 8 for h in report["outside_target"]
        )
        for sweep in report["sweeps"]:
            steps = sweep["steps"]
            assert sum(len(s["hits"]) for s in steps) >= 3
            assert all(abs(s["at"] - sweep["start"]) <= 1 / 60 for s in steps)
            assert all(a["at"] < b["at"] for a, b in pairwise(steps))
        chart_path = Path(f"artifacts/{id}.chart.json")
        if chart_path.exists():
            assert (
                report["chart_sha256"]
                == hashlib.sha256(chart_path.read_bytes()).hexdigest()
            )


def test_audio_alignment_measures_shift():
    from random import Random

    from live2d_maimai.backend.audit import alignment

    rng = Random(123)
    original = [rng.uniform(-1, 1) for _ in range(12000)]
    lagged = [0.0] * 30 + original
    checks = alignment(original, lagged)
    assert len(checks) == 3
    for check in checks:
        assert check["lag_ms"] == 5
        assert check["correlation"] == pytest.approx(1)


def test_lift_checks_actual_strike_and_internal_hold_vertices():
    from live2d_maimai.backend.verify import contact_lift

    def arm(hand, values):
        return curve(f"ParamArm{hand}9", values, 1, {f"ParamArm{hand}9": (-1, 0, 1)})

    motion = {
        "Curves": [
            arm("R", [(0, 1), (0.5, 0), (0.61, 0.8), (0.75, 0), (1, 0)]),
            arm("L", [(0, 0), (1, 0)]),
        ],
    }
    cfg = {"articulation": True, "reach_depth": 470}
    # The sweep lands at .500 even though the chart requests .491.
    tap = {"hand": "R", "start": 0.491, "end": 0.491, "at": 0.5}
    hold = {"hand": "R", "start": 0.5, "end": 0.75, "at": 0.7}
    assert contact_lift(motion, cfg, [tap])["maximum"] == 0
    assert contact_lift(motion, cfg, [hold])["maximum"] == pytest.approx(0.8 * 65.8)
    assert contact_lift(motion, cfg, [dict(hold, hand="L")])["maximum"] == 0
    stroke = dict(hold, stroke_start=0.75, end=1)
    assert contact_lift(motion, cfg, [stroke])["maximum"] == 0
    assert contact_lift(motion, cfg, [dict(tap, at=0.25)])["maximum"] == pytest.approx(
        0.5 * 65.8
    )
    assert contact_lift(motion, None, [tap]) is None
    assert contact_lift({"Curves": []}, cfg, [tap]) is None
    with pytest.raises(ValueError, match="Unpaired"):
        contact_lift({"Curves": motion["Curves"][:1]}, cfg, [tap])


@pytest.mark.parametrize(
    ("hands", "category"),
    [("RLR", "alternating"), ("RRL", "one_switch"), ("LLL", "same_hand")],
)
def test_fast_direction_changes_include_asymmetric_triples(hands, category):
    notes = chart("{24}1,4,2")
    # Only the chosen hand can reach each target during that strike's window.
    times = sorted(
        {time for n in notes for time in [n.start, round(n.start * 60) / 60]}
    )
    positions = {
        t: tuple(n.at(n.start) * 340 if side == hand else 900j for side in "RL")
        for n, hand in zip(notes, hands, strict=True)
        for t in times
        if abs(t - n.start) <= 1 / 60
    }
    result, _ = assess(notes, {"center": [0, 0], "radius": 340}, times, positions)
    assert not result["trills"]
    assert result["direction_changes"]["total"] == 1
    assert result["direction_changes"][category] == 1


def test_sweep_steps_merge_synchronous_hits_and_use_hold_onset():
    from live2d_maimai.backend.verify import sweep_groups

    def hit(kind, token, hand, at, end=1):
        return {
            "kind": kind,
            "token": token,
            "hand": hand,
            "start": 1,
            "end": end,
            "at": at,
        }

    records = [
        hit("tap", "3", "R", 1),
        hit("slide", "4-1", "L", 1.4, end=2),
        hit("touch", "E3", "R", 0.99),
        hit("hold", "7h", "L", 1.32, end=1.8),
    ]
    assert sweep_groups(records[:3]) == []
    group = sweep_groups(records)[0]
    assert group["start"] == 1
    assert [s["at"] for s in group["steps"]] == [0.99, 1]
    assert {h["token"] for h in group["steps"][1]["hits"]} == {"7h", "3"}


def test_strict_diagnostics_report_both_clocks_even_when_default_passes(
    tmp_path, monkeypatch, capsys
):
    from live2d_maimai.backend import verify

    monkeypatch.chdir(tmp_path)
    Path("tmp").mkdir()
    Path("tmp/catalog.json").write_text('{"example": {"files": {"motion.json": "a"}}}')
    row = {
        "song": "example",
        "passed": True,
        "follow_misses": [{}],
        "frame60_misses": [{}, {}],
    }
    monkeypatch.setattr(verify, "verify", lambda *_: row)
    verify.verify_all([])
    assert not capsys.readouterr().err
    with pytest.raises(SystemExit) as failure:
        verify.verify_all(["example"], strict_frames=True, strict_slides=True)
    assert failure.value.code == 1
    log = capsys.readouterr().err
    assert "--strict-slides 未通过，1 条轨迹" in log
    assert "--strict-frames 未通过，2 个接触" in log
    row["follow_misses"].clear()
    verify.verify_all(["example"], strict_slides=True)
