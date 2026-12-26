"""Offline video work can finish out of order. Mux and cache order stay stable."""

import subprocess
import sys
import threading
from pathlib import Path

import pytest

from live2d_maimai.backend import chunks
from live2d_maimai.backend.export_pool import ExportPool, concurrency


def test_order_progress_and_reuse(capsys):
    pool = ExportPool("test", [60, 60, 9], 2, "plain")
    running = threading.Barrier(2)
    last = threading.Event()

    def worker(index):
        if index < 2:
            running.wait(timeout=4)
        if index == 0:
            assert last.wait(timeout=4)
        if index == 2:
            last.set()
        pool.frame(index, 12)
        return index, index == 1

    assert pool.run(worker) == [0, 1, 2]
    log = capsys.readouterr()
    assert not log.out and "\r" not in log.err
    assert "129/129 frames" in log.err and "chunks 3/3" in log.err
    assert "reuse 1" in log.err and "ETA 00:00" in log.err
    assert log.err.index("reuse #2") < log.err.index("saved #1")


def test_cancel_terminates_active_child(capsys):
    pool = ExportPool("test", [60, 60], 2, "off")
    ready = threading.Event()
    children = []

    def worker(index):
        if index == 1:
            assert ready.wait(timeout=4)
            raise ValueError("bad frame")
        with pool.process([sys.executable, "-c", "import time; time.sleep(60)"]) as p:
            children.append(p)
            ready.set()
            p.wait(timeout=5)
        return index, False

    with pytest.raises(ValueError, match="bad frame"):
        pool.run(worker)
    assert children[0].returncode != 0 and not pool.children
    assert not capsys.readouterr().err


def test_options_and_cache_key(monkeypatch):
    assert 1 <= concurrency(None, 5) <= 2
    assert concurrency(3, 2) == 2
    with pytest.raises(ValueError):
        concurrency(0, 1)
    assert chunks.windows(121, False, 60) == [(0, 60), (60, 60), (120, 1)]
    assert chunks.windows(1201, True, 60) == chunks.windows(1201, True)

    def key(variant, size=60, start=0):
        return chunks.fingerprint({}, variant, start, 121, size)

    assert key("video") == key("video", start=0.0)
    assert (
        len(
            {
                key("video"),
                key("native-video"),
                key("model"),
                key("video", 120),
                key("video", start=1),
            }
        )
        == 5
    )


def test_video_recovery_after_mux_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(chunks, "fingerprint", lambda *args: "key")
    monkeypatch.chdir(tmp_path)
    calls = []

    def encode(pool, index, sid, layer, start, first, count, outputs, native):
        calls.append((first, count))
        outputs["video"].write_text(str(first))

    def check(path, key, count):
        if not path.read_text().isdigit():
            raise ValueError()

    monkeypatch.setattr(chunks, "encode", encode)
    monkeypatch.setattr(chunks, "inspect", check)

    def batch(jobs):
        return chunks.pieces(
            "song",
            {},
            "video",
            "video",
            False,
            0,
            129,
            {"video": Path("out.mp4")},
            jobs=jobs,
            chunk_seconds=1,
            progress="off",
        )

    with pytest.raises(subprocess.CalledProcessError), batch(2) as (parts, _):
        assert [part["video"].read_text() for part in parts] == ["0", "60", "120"]
        raise subprocess.CalledProcessError(1, "ffmpeg")

    assert sorted(calls) == [(0, 60), (60, 60), (120, 9)]
    calls.clear()
    parts[1]["video"].write_text("damaged")
    with batch(1) as (parts, _):
        assert calls == [(60, 60)]
    assert not any(p["video"].exists() for p in parts)
