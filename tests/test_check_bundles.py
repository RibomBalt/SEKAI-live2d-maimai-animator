import csv
import json
import runpy
from pathlib import Path
from zipfile import ZipFile

import pytest

check = runpy.run_path(str(Path(__file__).parents[1] / "scripts/check-bundles.py"))


def test_all_local_bundles_and_playable_difficulties(tmp_path):
    (tmp_path / "adx").mkdir()
    (tmp_path / "nested").mkdir()
    main = tmp_path / "adx" / "main.zip"
    extra = tmp_path / "nested" / "extra.ADX"
    main.touch()
    (extra.parent / "unrelated.zip").touch()
    with ZipFile(extra, "w") as z:
        z.writestr("__MACOSX/maidata.txt", "ignored")
        z.writestr("pack/maidata.txt", "\ufeff&inote_2=1,E\n&inote_3=E\n&inote_5=2,E")
    assert check["discover"](tmp_path) == {main, extra}
    assert check["levels"](extra) == [5, 2]
    with ZipFile(main, "w") as z:
        z.writestr("a/maidata.txt", "&inote_2=E")
    with pytest.raises(ValueError, match="playable"):
        check["levels"](main)


def test_sample_window_rounds_to_a_frame_and_keeps_all_five_seconds():
    chart = {
        "duration": 20.008,
        "notes": [{"path": [[t, 0, 0]]} for t in (0, 18, 10, 12, 10)],
    }
    window = check["window"]
    assert window(chart) == 9.5
    assert window(chart, 0) == 0
    assert window(chart, 19) == 15
    assert window(chart, 10.01) == 451 / 60
    with pytest.raises(ValueError, match="finite"):
        window(chart, float("nan"))
    with pytest.raises(ValueError, match="shorter"):
        window({"duration": 4.99})


def test_decode_checks_every_frame_and_rejects_blank_and_frozen_samples():
    inspect = check["check_frames"]
    frame = bytes(range(256)) * 9
    assert inspect(frame * 299 + frame[::-1]) == 2
    with pytest.raises(ValueError, match="Incomplete"):
        inspect(frame * 299)
    for last in (bytes(len(frame)), frame):
        with pytest.raises(ValueError, match="Blank or frozen"):
            inspect(frame * 299 + last)


def test_index_keeps_failed_sources_and_sorts_the_completed_difficulties(tmp_path):
    cases = [
        {"source": "B.adx", "error": "failed"},
        {"source": "A.adx", "difficulty": 2},
        {"source": "A.adx", "difficulty": 5, "playback": {"contacts": 123}},
    ]
    check["save"](tmp_path, cases)
    assert json.loads((tmp_path / "index.json").read_text()) == list(reversed(cases))
    with (tmp_path / "index.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [r["contacts"] for r in rows] == ["123", "", ""]
    assert rows[-1]["error"] == "failed"


def test_playback_requires_success_and_the_same_song_motion_and_chart():
    clip = {"sid": "chart-d5", "motion_sha256": "motion", "chart_sha256": "chart"}
    report = {
        "song": clip["sid"],
        "motion_sha256": clip["motion_sha256"],
        "chart_sha256": clip["chart_sha256"],
        "passed": True,
        "runtime_samples": 31_500,
        "contacts": 413,
        "group_credits": [{"index": i, "group_credited": True} for i in range(3)],
        "misses": [],
        "position_px": {"maximum": 22},
        "control_px": {"maximum": 0.12},
        "timing_ms": {"maximum": 15},
        "over_8ms": 4,
        "frame60_misses": [1, 2],
        "follow_misses": [3],
    }
    metrics = check["playback"](report, clip)
    assert metrics["samples"] == 31_500
    assert metrics["contacts"] == 413 and metrics["group_credits"] == 3
    assert metrics["position_px"] == 22 and metrics["control_px"] == 0.12
    assert metrics["timing_ms"] == 15 and metrics["over_8ms"] == 4
    assert metrics["misses"] == 0
    assert metrics["frame60_misses"] == 2 and metrics["follow_misses"] == 1
    for field in ("song", "motion_sha256", "chart_sha256"):
        with pytest.raises(ValueError, match=field):
            check["playback"]({**report, field: "stale"}, clip)
    with pytest.raises(ValueError, match="playback failed"):
        check["playback"]({**report, "passed": False}, clip)
