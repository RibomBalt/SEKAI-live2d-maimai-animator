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
        {"source": "A.adx", "difficulty": 5},
    ]
    check["save"](tmp_path, cases)
    assert json.loads((tmp_path / "index.json").read_text()) == list(reversed(cases))
