import json

from live2d_maimai.backend.report import (
    compare_technique,
    digest,
    measured,
    media,
    technique,
)


def test_low_reach_summary_keeps_cross_body_hits_separate():
    reaches = [
        {"key": k, "upper_deg": angle, "own_side": same, "forearm_px": 66, "at": at}
        for k, angle, same, at in [
            ("4", 10, True, 2),
            ("5", 12, True, 2),
            ("4", 4, False, 1),
            ("5", 8, False, 3),
        ]
    ]
    report = "\n".join(technique([{"song": "test", "low_reaches": reaches}]))
    assert "inspect=low&t=1&wrists=1" in report
    assert "同侧 4 键共 1 次，大臂偏角中位数 10.0°" in report
    assert "同侧 5 键共 1 次，大臂偏角中位数 12.0°" in report
    assert "跨身 4、5 键共 2 次，大臂偏角中位数 6.0°" in report


def test_technique_comparison_needs_current_motion_timeline_and_model(tmp_path):
    folder = tmp_path / "evidence"
    folder.mkdir()
    name = "umiyuri-d5-v2"
    hashes = {"motion_sha256": "m", "chart_sha256": "c", "moc_sha256": "model"}
    row = {"song": name, "model": "v2_15nene_unit.moc3", **hashes}
    both = {"count": 3, "median_upper_deg": 10, "median_forearm_px": 66}
    data = {"reach": {"both": both}}
    record = {**hashes, "before": data, "after": data}
    output = folder / "technique-v2.json"
    output.write_text(json.dumps({"songs": {name: record}}))
    assert name in list(compare_technique(tmp_path, [row]))[-1]
    for key in hashes:
        assert not list(compare_technique(tmp_path, [{**row, key: "stale"}]))
    del record["chart_sha256"], row["chart_sha256"]
    output.write_text(json.dumps({"songs": {name: record}}))
    assert not list(compare_technique(tmp_path, [row]))


def test_measurements_require_matching_motion_and_local_chart(tmp_path):
    folder = tmp_path / "evidence" / "test"
    folder.mkdir(parents=True)
    chart = tmp_path / "test.chart.json"
    motion = tmp_path / "test.motion3.json"
    chart.write_text("chart")
    motion.write_text("motion")
    row = {
        "song": "test",
        "motion_sha256": digest(motion),
        "chart_sha256": digest(chart),
    }
    (folder / "report.json").write_text(json.dumps(row))
    assert list(measured(tmp_path)) == [row]
    chart.write_text("updated")
    assert not list(measured(tmp_path))
    chart.unlink()  # Derived timeline isn't distributed with the motions.
    assert list(measured(tmp_path)) == [row]
    motion.write_text("updated")
    assert not list(measured(tmp_path))


def test_audit_must_match_both_playback_and_local_video(tmp_path):
    folder = tmp_path / "evidence" / "test"
    folder.mkdir(parents=True)
    path = tmp_path / "videos" / "test.mp4"
    path.parent.mkdir()
    path.write_bytes(b"old")
    row = {"song": "test", "motion_sha256": "a", "chart_sha256": "b"}
    audit = {
        "song": "test",
        "bytes": 3,
        "video_sha256": digest(path),
        "reference_motion_sha256": "a",
        "reference_chart_sha256": "b",
    }
    (folder / "video.json").write_text(json.dumps(audit))
    assert list(media(tmp_path, [row])) == [audit]
    assert not list(media(tmp_path, [{**row, "motion_sha256": "changed"}]))
    assert not list(media(tmp_path, [{**row, "chart_sha256": "changed"}]))
    path.write_bytes(b"new")
    assert not list(media(tmp_path, [row]))


def test_primary_results_prioritize_v2_without_counting_old_model_twice(tmp_path):
    from pathlib import Path

    from live2d_maimai.backend.report import report

    for song in ["7-wonders-d5", "7-wonders-d5-v2"]:
        target = tmp_path / "evidence" / song / "report.json"
        target.parent.mkdir(parents=True)
        source = Path("artifacts/evidence") / song / "report.json"
        target.write_bytes(source.read_bytes())
        motion = Path(f"artifacts/{song}.motion3.json")
        (tmp_path / motion.name).write_bytes(motion.read_bytes())
    report(tmp_path)
    first = (tmp_path / "RESULTS.md").read_text()
    second = (tmp_path / "RESULTS-15nene_unit.md").read_text()
    assert "v2_15nene_unit" in first.splitlines()[0]
    assert "7-wonders-d5-v2.motion3.json" in first
    assert "7-wonders-d5.motion3.json" not in first
    assert "RESULTS-15nene_unit.md" in first
    assert "7-wonders-d5.motion3.json" in second
    assert "7-wonders-d5-v2.motion3.json" not in second
    assert all("1,286 / 1,286" in data for data in (first, second))


def test_picture_checks_need_matching_video_motion_and_chart(tmp_path):
    from live2d_maimai.backend.report import pictures

    folder = tmp_path / "evidence" / "test"
    folder.mkdir(parents=True)
    row = {
        "song": "test",
        "reference_motion_sha256": "m",
        "reference_chart_sha256": "c",
        "video_sha256": "v",
    }
    data = {
        "song": "test",
        "motion_sha256": "m",
        "chart_sha256": "c",
        "video_sha256": "v",
        "passed": True,
        "moving_neighbors": 2,
        "max_rgb_mae": 2,
        "max_hand_rgb_mae": 3,
        "checks": [{}],
    }
    (folder / "pictures.json").write_text(json.dumps(data))
    assert (
        "— | [通过](evidence/test/pictures.json)" in list(pictures(tmp_path, [row]))[-1]
    )
    data["max_elbow_rgb_mae"] = 4.125
    (folder / "pictures.json").write_text(json.dumps(data))
    assert (
        "4.12 | [通过](evidence/test/pictures.json)"
        in list(pictures(tmp_path, [row]))[-1]
    )
    for key in ("reference_motion_sha256", "reference_chart_sha256", "video_sha256"):
        assert not list(pictures(tmp_path, [{**row, key: "obsolete"}]))


def test_seam_measurement_requires_current_model_motion_and_camera(tmp_path):
    from pathlib import Path

    from live2d_maimai.backend.report import joints

    row = {"song": "id", "chart_sha256": "a", "motion_sha256": "b", "moc_sha256": "c"}
    folder = tmp_path / "evidence/id"
    folder.mkdir(parents=True)
    report = {
        **row,
        "camera_sha256": digest(Path("live2d_maimai/frontend/camera.js")),
        "passed": True,
        "frames": 120,
        "L": {"disconnected_frames": 0, "minimum_shared_pixels": 34},
        "R": {"disconnected_frames": 0, "minimum_shared_pixels": 19},
    }
    path = folder / "shoulders.json"
    path.write_text(json.dumps(report))
    assert "19 / 34" in "\n".join(joints(tmp_path, [row]))
    for key in ("camera_sha256", "motion_sha256", "chart_sha256", "moc_sha256"):
        path.write_text(json.dumps({**report, key: "old"}))
        assert not list(joints(tmp_path, [row]))


def test_launch_report_only_uses_current_canvas_measurements(tmp_path):
    from pathlib import Path

    from live2d_maimai.backend.report import launches

    sid = "7-wonders-d5-v2"
    folder = Path("artifacts/evidence") / sid
    row = json.loads((folder / "report.json").read_text())
    stats = json.loads((folder / "launches.json").read_text())
    target = tmp_path / "evidence" / sid / "launches.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(stats))
    assert any("星星启动" in line for line in launches(tmp_path, [row]))
    assert any("launches.json" in line for line in launches(tmp_path, [row]))
    for key in ("renderer_sha256", "motion_sha256", "chart_sha256", "song"):
        target.write_text(json.dumps({**stats, key: "stale"}))
        assert not any("launches.json" in line for line in launches(tmp_path, [row]))
    target.write_text(json.dumps({**stats, "passed": False}))
    assert not any("launches.json" in line for line in launches(tmp_path, [row]))
    assert not list(launches(tmp_path, [{"song": sid}]))


def test_slide_index_distinguishes_wait_from_delayed_start(tmp_path):
    import csv

    from live2d_maimai.backend.report import slide_index

    stroke = {
        "token": "1-5[0.6##1]",
        "head_s": 1.0,
        "tap_s": 1.0,
        "tap_hand": "L",
        "explicit_wait": True,
        "guide_start_s": 1.6,
        "wait_ms": 600,
        "stroke_hand": "R",
        "stroke_start_s": 1.64,
        "delay_ms": 40.0,
        "end_s": 2.6,
    }
    rows = [{"song": "example", "slide_timing": {"strokes": [stroke]}}]
    output = "\n".join(slide_index(tmp_path, rows, "SLIDES.csv"))
    assert "L → R" in output and "1.6000 | 1.6400" in output
    assert "song=example&inspect=launch&t=1.0" in output
    with (tmp_path / "SLIDES.csv").open(encoding="utf-8-sig", newline="") as fp:
        [entry] = csv.DictReader(fp)
    assert float(entry["wait_ms"]) == 600
    assert float(entry["delay_ms"]) == 40
    assert entry["token"] == stroke["token"]
    assert not list(slide_index(tmp_path, [], "EMPTY.csv"))
    assert not (tmp_path / "EMPTY.csv").exists()


def test_native_comparison_matches_model_motion_chart_and_both_views(tmp_path):
    from pathlib import Path

    from live2d_maimai.backend.report import native_playback

    folder = tmp_path / "evidence" / "song"
    folder.mkdir(parents=True)
    target = folder / "native.json"
    row = {
        "song": "song",
        "motion_sha256": "motion",
        "chart_sha256": "chart",
        "moc_sha256": "model",
    }
    hashes = {
        f"{name}_sha256": digest(Path(f"live2d_maimai/frontend/{name}.js"))
        for name in ("renderer", "camera")
    }
    result = {
        **row,
        **hashes,
        "passed": True,
        "samples": 52,
        "frames": 40,
        "palm_error_px": 0.005,
        "vertex_error_px": 0.001,
        "pixels": [{"mismatch": 0}],
    }
    target.write_text(json.dumps(result))
    text = "\n".join(native_playback(tmp_path, [row]))
    assert "40 | 52 | 0.00500 | 0.00100 | [通过]" in text
    assert "未运行第三方播放器" in text
    for key in [*row, *hashes]:
        target.write_text(json.dumps({**result, key: "obsolete"}))
        assert not list(native_playback(tmp_path, [row]))
    target.write_text(
        json.dumps({**result, "passed": False, "pixels": [{"mismatch": 7}]})
    )
    text = "\n".join(native_playback(tmp_path, [row]))
    assert "差异像素共 7 个" in text
    assert "[未通过]" in text


def test_report_separates_group_credits_and_early_releases(tmp_path):
    from live2d_maimai.backend.report import playback

    row = {
        "song": "group",
        "contacts": 26,
        "misses": [],
        "group_credits": [{}] * 9,
        "early_releases": [{"retained_fraction": 0.84, "end": 1.0, "release": 0.92}],
        "over_8ms": 1,
        "frame60_misses": [{}] * 11,
        "frame60_bounds": [],
        "retimed": [],
        "follow_misses": [],
        "trills": [],
        "alternated": 0,
        "passed": True,
        "position_px": {"p95": 25, "maximum": 25},
        "timing_ms": {"maximum": 10},
        "coverage": 1,
    }
    output = "\n".join(playback([row], tmp_path))
    assert "17 个直接命中，9 个由同组触点计入" in output
    assert "25 px 表示超出" in output
    assert "84.00%" in output and "80.00 ms" in output
    assert "漏采 11 个接触" in output


def test_button_report_distinguishes_mesh_registration_and_glove_length():
    from live2d_maimai.backend.report import button_markers

    hand = {
        "vertex": 58,
        "presses": 13,
        "checked": 13,
        "palm_to_finger": {
            "neutral_px": 100,
            "minimum_px": 99,
            "maximum_px": 102,
            "samples": 21,
        },
    }
    checks = {
        "mode": "middle",
        "hidden": 0,
        "maximum_px": 0.0003,
        "hands": [hand, hand],
    }
    row = {"buttons": checks}
    report = "\n".join(button_markers([row, row]))
    assert "中指指腹" in report and "52 / 52" in report
    assert "84 个单手采样" in report and "2.00%" in report
    assert "0.0003 px" in report
    palm = {
        **checks,
        "mode": "palm",
        "hands": [{"vertex": 80, "presses": 1, "checked": 1}],
    }
    [line] = button_markers([{"buttons": palm}])
    assert "掌心" in line and "80" in line
    assert not list(button_markers([{}]))
