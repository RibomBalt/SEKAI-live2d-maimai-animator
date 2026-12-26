"""Validate the encoded delivery, including every video timestamp and audio alignment."""

import hashlib
import json
import subprocess
from array import array
from math import ceil, sqrt, sumprod
from pathlib import Path

from .bundle import audio_duration

RATE = 6000


def pcm(path):
    # Decode the full stream; seeking to isolated MP3 frames can lose encoder padding.
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-i",
            path,
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            str(RATE),
            "-f",
            "f32le",
            "pipe:1",
        ]
    )
    return array("f", raw)


def alignment(original, encoded):
    """Compare high-energy 125 ms windows in the beginning, middle and end."""
    size = RATE // 8
    radius = RATE // 20
    length = min(len(original), len(encoded))
    result = []
    for part in range(3):
        first = part * length // 3 + radius
        last = (part + 1) * length // 3 - size - radius

        def energy(i):
            window = original[i : i + size]
            return sumprod(window, window)

        if first > last:
            continue
        i = max(range(first, last + 1, size), key=energy)
        a = original[i : i + size]
        norm = energy(i)
        if norm < 1e-6:
            continue

        def correlation(lag, i=i, a=a, norm=norm):
            b = encoded[i + lag : i + lag + size]
            return sumprod(a, b) / sqrt(max(1e-18, norm * sumprod(b, b)))

        lag = max(range(-radius, radius + 1), key=correlation)
        result.append(
            {
                "at_s": i / RATE,
                "lag_ms": 1000 * lag / RATE,
                "correlation": correlation(lag),
            }
        )
    return result


def audit(song, *, native=False):
    files = json.loads(Path("tmp/catalog.json").read_text())[song]["files"]
    video = Path("artifacts/videos") / (song + ("-native.mp4" if native else ".mp4"))
    audio = Path(files["track.mp3"])
    duration = audio_duration(audio)
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-xerror",
            "-threads",
            "3",
            "-i",
            video,
            "-map",
            "0:v:0",
            "-f",
            "null",
            "-",
        ],
        check=True,
    )
    timing = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "packet=pts_time,flags",
            "-of",
            "csv=p=0",
            video,
        ],
        text=True,
    )
    packets = sorted(
        (float(t), flags)
        for t, flags in (line.split(",", 1) for line in timing.splitlines() if line)
    )
    pts = [t for t, _ in packets]
    maximum = max(abs(t - i / 60) for i, t in enumerate(pts))
    tracks = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_name,codec_type,width,height,r_frame_rate,nb_frames,duration,start_time",
                "-of",
                "json",
                video,
            ]
        )
    )["streams"]
    streams = {s["codec_type"]: s for s in tracks}
    v = streams["video"]
    checks = alignment(pcm(audio), pcm(video))
    ok = (
        len(pts) == ceil(duration * 60 - 1e-8)
        and maximum < 1e-5
        and (v["width"], v["height"], v["r_frame_rate"], v["codec_name"])
        == (1920, 1080, "60/1", "h264")
        and streams["audio"]["codec_name"] == "aac"
        and all(
            abs(float(s["duration"]) - duration) <= 1 / 60
            and float(s["start_time"]) == 0
            for s in tracks
        )
        and len(checks) == 3
        and all(abs(c["lag_ms"]) <= 8 and c["correlation"] > 0.9 for c in checks)
    )
    with video.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    data = {
        "song": song,
        "projection": "native" if native else "cabinet",
        "bytes": video.stat().st_size,
        "video_sha256": digest,
        # Record the catalog state used for this audit. The A/V test measures
        # clocks and stream integrity, independently of the model pose test.
        "reference_motion_sha256": hashlib.sha256(
            Path(files["motion.json"]).read_bytes()
        ).hexdigest()
        if "motion.json" in files
        else None,
        "reference_chart_sha256": hashlib.sha256(
            Path(files["chart.json"]).read_bytes()
        ).hexdigest(),
        "audio_sha256": hashlib.sha256(audio.read_bytes()).hexdigest(),
        "passed": ok,
        "duration_s": duration,
        "frames": len(pts),
        # Every independent chunk starts on a keyframe, including a short tail.
        "keyframes": [i for i, (_, flags) in enumerate(packets) if "K" in flags],
        "max_pts_error_ms": maximum * 1000,
        "streams": tracks,
        "audio_alignment": checks,
    }
    root = Path("artifacts/evidence") / song
    root.mkdir(exist_ok=True, parents=True)
    report = "native-video.json" if native else "video.json"
    (root / report).write_text(json.dumps(data, indent=2))
    print(
        song,
        "frames",
        len(pts),
        "max timestamp error (ms)",
        maximum * 1000,
        "audio",
        checks,
        "passed",
        ok,
        flush=True,
    )
    return ok
