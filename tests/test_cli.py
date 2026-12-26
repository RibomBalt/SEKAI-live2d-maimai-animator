import json
import os
import subprocess
from pathlib import Path

import pytest


def test_chart_cli_without_model_or_browser(tmp_path):
    root = Path.cwd()
    source = root / "maimai-assets" / "adx" / "[DX] 7 Wonders.zip"
    subprocess.run(
        [
            "maimai",
            "--config",
            root / "config/config.yml",
            "chart",
            source,
            "-d",
            "4",
            "-o",
            tmp_path / "preview.json",
        ],
        check=True,
        cwd=tmp_path,
        env={**os.environ, "CHROME": "/no/browser"},
    )
    data = json.loads((tmp_path / "preview.json").read_text())
    assert data["difficulty"] == 4
    assert len(data["notes"]) == 705
    assert data["config"]["preview"] == {"note_speed": 2.4, "note_size": 1.5}
    files = json.loads((tmp_path / "tmp/catalog.json").read_text())[
        "7-wonders-d4-chart"
    ]["files"]
    assert set(files) == {"track.mp3", "chart.json", "bg.png"}
    assert abs(data["duration"] - 153.214375) < 1e-6
    cmd = [
        "maimai",
        "--config",
        root / "config/config.yml",
        "chart",
        source,
        "-d",
        "4",
        "-o",
        "custom.json",
    ]
    subprocess.run(
        [*cmd, "--note-speed", "3.7", "--note-size", "1.85"], cwd=tmp_path, check=True
    )
    custom = json.loads((tmp_path / "custom.json").read_text())
    assert custom["config"].pop("preview") == {"note_speed": 3.7, "note_size": 1.85}
    data["config"].pop("preview")
    assert data == custom


@pytest.mark.parametrize(
    "flag,value",
    [("--note-speed", "nan"), ("--note-size", "3.1"), ("--note-speed", "-1")],
)
def test_reject_invalid_preview_parameter(flag, value):
    result = subprocess.run(
        ["maimai", "chart", "unused.zip", flag, value],
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 2
    assert flag[2:].replace("-", "_") in result.stderr


def test_protected_assets():
    result = subprocess.run(
        ["maimai", "generate", "unused.zip", "-o", "maimai-assets/no.json"],
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 2 and "read-only" in result.stderr
