"""Real ffmpeg samples exercise VP9 alpha, grayscale levels and chunk timing."""

import json
import subprocess
from pathlib import Path

import pytest

from live2d_maimai.backend import alpha


def test_interframe_estimation_windows():
    windows = alpha.windows(9193, True)
    assert len(windows) == 5
    assert all(n == 120 and 0 <= i <= 9193 - n for i, n in windows)
    assert alpha.windows(120, True) == [(0, 120)]
    assert alpha.windows(1801, False) == [(0, 900), (900, 900), (1800, 1)]


def test_estimation_rejects_invalid_range(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("tmp").mkdir()
    Path("chart.json").write_text('{"duration":2}')
    Path("tmp/catalog.json").write_text(
        json.dumps({"song": {"files": {"chart.json": "chart.json"}}})
    )
    for start, length in [(2, 1), (-0.5, 1), (0, 0), (0, float("nan"))]:
        with pytest.raises(ValueError, match="time range"):
            alpha.render("song", "chart", None, start, length, None, True)
    with pytest.raises(ValueError, match="model layer"):
        alpha.render("song", "model", None, 0, None, None, True)
    with pytest.raises(ValueError, match="extension"):
        alpha.render("song", "chart", None, 0, None, Path("demo.mov"), False)


def test_transparency_through_concat_and_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(alpha, "CHUNK", 6)
    cache = tmp_path / "chunks"
    cache.mkdir()
    encoded = []

    def encode(song, layer, start, count, outputs, *, native=False):
        assert not native
        encoded.append((start, tuple(outputs)))
        src = (
            "color=color=black@0:s=1920x1080:r=60:d=0.1,format=rgba,"
            f"drawbox=x={200 + int(start * 400)}:y=500:w=400:h=200:c=white@1:t=fill:replace=1"
        )
        args = [
            "ffmpeg",
            "-loglevel",
            "error",
            "-filter_threads",
            "1",
            "-f",
            "lavfi",
            "-i",
            src,
        ]
        for key, path in outputs.items():
            args.extend(["-map", "0:v", *alpha.CODECS[key], path])
        subprocess.run(args, check=True)

    monkeypatch.setattr(alpha, "encode", encode)

    def get(first):
        return alpha.chunk("song", "model", 0, 6, cache, first, "both")

    a = get(0)
    assert get(0) == a and len(encoded) == 1
    a["mask"].write_bytes(b"truncated")
    assert get(0) == a and encoded[-1] == (0, ("mask",))
    b = get(6)
    assert encoded[-1][0] == 0.1
    targets = alpha.destinations(tmp_path / "clip", "both")
    for key, path in targets.items():
        alpha.join([a[key], b[key]], path)
        stats = alpha.inspect(path, key, 12)
        assert stats["max_pts_error_ms"] <= 0.334
        if key != "color":
            assert (stats["alpha_min"], stats["alpha_max"]) == (0, 255)
        with pytest.raises(ValueError, match="frame count"):
            alpha.inspect(path, key, 11)
    # The protected copy is not a segment belonging to either chunk.
    marker = cache / "unrelated"
    marker.write_text("keep")
    alpha.release([a, b], targets)
    assert list(cache.iterdir()) == [marker]
    assert all(p.exists() for p in targets.values())
