"""Offline 60 fps export. Frame timestamps do not depend on actual render speed."""

import json
import subprocess
from math import ceil, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from .chunks import FPS, join, pieces


def export(
    sid,
    output=None,
    start=0,
    seconds=None,
    keep_cache=False,
    *,
    native=False,
    jobs=None,
    chunk_seconds=15,
    progress="auto",
):
    entry = json.loads(Path("tmp/catalog.json").read_text())[sid]
    chart = json.loads(Path(entry["files"]["chart.json"]).read_text())
    if not 0 <= start < chart["duration"] or (
        seconds is not None and (not isfinite(seconds) or seconds <= 0)
    ):
        raise ValueError("Invalid export range")
    duration = min(
        chart["duration"] - start, seconds if seconds is not None else chart["duration"]
    )
    suffix = "-clip" if seconds is not None or start else ""
    if native:
        suffix = "-native" + suffix
    output = output or Path(f"artifacts/videos/{sid}{suffix}.mp4")
    if output.suffix.lower() != ".mp4":
        raise ValueError("Expected mp4 output")
    output.parent.mkdir(exist_ok=True, parents=True)
    frames = max(1, ceil(duration * FPS - 1e-8))
    with TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp) / "render.mp4"
        files = entry["files"]
        with pieces(
            sid,
            files,
            "video",
            "video",
            native,
            start,
            frames,
            {"video": output},
            keep_cache=keep_cache,
            jobs=jobs,
            chunk_seconds=chunk_seconds,
            progress=progress,
        ) as (parts, _):
            join(
                [part["video"] for part in parts],
                work,
                chunk_seconds * FPS,
                audio=(files["track.mp3"], start, duration),
            )
            info = inspect_video(work, duration, frames)
            work.replace(output)
    print(output, info)


def inspect_video(work, duration, frames):
    info = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=width,height,codec_name,codec_type,start_time,duration,r_frame_rate,nb_frames",
                "-of",
                "json",
                work,
            ]
        )
    )
    streams = {s["codec_type"]: s for s in info["streams"]}
    video = streams["video"]
    if (
        video["width"],
        video["height"],
        video["r_frame_rate"],
        video["codec_name"],
    ) != (1920, 1080, "60/1", "h264") or streams["audio"]["codec_name"] != "aac":
        raise ValueError("Unexpected output format")
    if int(video["nb_frames"]) != frames:
        raise ValueError("Encoded frame count mismatch")
    for stream in streams.values():
        if (
            abs(float(stream["duration"]) - duration) > 1 / 60
            or abs(float(stream["start_time"])) > 1 / 60
        ):
            raise ValueError("Output timestamps exceed tolerance")
    return info
