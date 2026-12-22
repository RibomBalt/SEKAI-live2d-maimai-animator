import json
import os
import subprocess
from pathlib import Path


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
    files = json.loads((tmp_path / "tmp/catalog.json").read_text())[
        "7-wonders-d4-chart"
    ]["files"]
    assert set(files) == {"track.mp3", "chart.json", "bg.png"}
    assert abs(data["duration"] - 153.214375) < 1e-6


def test_protected_assets():
    result = subprocess.run(
        ["maimai", "generate", "unused.zip", "-o", "maimai-assets/no.json"],
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 2 and "read-only" in result.stderr
