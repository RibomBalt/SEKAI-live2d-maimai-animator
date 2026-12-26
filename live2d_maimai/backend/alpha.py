"""Export clean, frame-aligned editing layers from the original WebGL canvases."""

import hashlib
import json
import subprocess
import tempfile
from contextlib import suppress
from math import ceil, isfinite
from pathlib import Path
from time import monotonic

from .ik import WEB

FPS = 60
CHUNK = 15 * FPS
FORMATS = {
    "webm": ("webm",),
    "mp4-pair": ("color", "mask"),
    "both": ("webm", "color", "mask"),
}
SUFFIX = {"webm": ".webm", "color": "-color.mp4", "mask": "-mask.mp4"}
COLOR = "scale=out_color_matrix=bt709:in_range=pc:out_range=tv,format="
MASK = "alphaextract,scale=in_range=pc:out_range=tv,format=yuv420p"
# Keep tags and levels identical on both H.264 tracks. In particular, a
# limited-range grayscale image needs to be expanded before alphamerge.
# fmt: off
TAGS = ["-color_range", "tv", "-colorspace", "bt709",
        "-color_primaries", "bt709", "-color_trc", "bt709"]
CODECS = {
    "webm": [
        "-vf", COLOR + "yuva420p", *TAGS, "-c:v", "libvpx-vp9",
        "-deadline", "good", "-cpu-used", "4", "-threads", "4", "-row-mt", "1",
        "-tile-columns", "1", "-crf", "32", "-b:v", "0", "-g", "120", "-auto-alt-ref", "0",
    ],
    "color": [
        "-vf", COLOR + "yuv420p", *TAGS, "-c:v", "libx264", "-threads", "3",
        "-preset", "medium", "-tune", "animation", "-crf", "17", "-g", "120",
        "-video_track_timescale", "60000",
    ],
    "mask": [
        "-vf", MASK, *TAGS, "-c:v", "libx264", "-threads", "2",
        "-preset", "medium", "-crf", "10", "-g", "120", "-video_track_timescale", "60000",
    ],
}
# fmt: on


def destinations(stem, mode):
    return {key: Path(f"{stem}{SUFFIX[key]}") for key in FORMATS[mode]}


def windows(frames, estimate):
    """Keep complete GOPs when measuring inter-frame codecs."""
    if estimate and frames > 600:
        return [(round((k + 0.5) * frames / 5 - 60), 120) for k in range(5)]
    return [(i, min(CHUNK, frames - i)) for i in range(0, frames, CHUNK)]


def fingerprint(files, layer, start, frames):
    digest = hashlib.sha256(json.dumps([layer, start, frames, CODECS, CHUNK]).encode())
    inputs = [
        *map(Path, files.values()),
        Path("public/live2dcubismcore.min.js"),
        *Path("maimai-assets/assets").glob("*.svg"),
        *WEB.glob("*.js"),
        WEB / "index.html",
        WEB / "export/alpha.mjs",
    ]
    for path in sorted(inputs):
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()[:24]


def encode(sid, layer, start, count, outputs, *, native=False):
    cmd = ["node", WEB / "export/alpha.mjs", sid, layer, str(start), str(count)]
    if native:
        cmd.append("native")
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-y",
        "-filter_threads",
        "2",
        "-threads",
        "2",
        "-f",
        "image2pipe",
        "-framerate",
        str(FPS),
        "-vcodec",
        "png",
        "-i",
        "pipe:0",
    ]
    for key, path in outputs.items():
        args.extend(["-map", "0:v", "-an", *CODECS[key], path])
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as browser:
        try:
            subprocess.run(args, stdin=browser.stdout, check=True)
        finally:
            browser.stdout.close()
        if browser.wait():
            raise RuntimeError("Alpha renderer failed")


def inspect(path, key, count):
    info = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "packet=pts_time:stream=codec_name,width,height,r_frame_rate:stream_tags=alpha_mode",
                "-of",
                "json",
                path,
            ]
        )
    )
    (stream,) = info["streams"]
    pts = sorted(float(p["pts_time"]) for p in info["packets"])
    vp9 = key == "webm"
    if (
        stream["width"],
        stream["height"],
        stream["r_frame_rate"],
        stream["codec_name"],
    ) != (1920, 1080, "60/1", "vp9" if vp9 else "h264") or len(pts) != count:
        raise ValueError(f"Incorrect stream format or frame count in {path}")
    # WebM timestamps have a 1 ms timebase. MP4 tracks use 60,000 ticks/s.
    error = max(abs(t - i / FPS) for i, t in enumerate(pts))
    if error > (0.00051 if vp9 else 0.000001):
        raise ValueError(f"Timing drift in {path}: {error}")
    stats = {
        "bytes": path.stat().st_size,
        "frames": count,
        "max_pts_error_ms": round(error * 1000, 6),
    }
    if key == "color":
        return stats
    # The Matroska muxer can uppercase metadata keys when stream-copying.
    tags = {k.lower(): v for k, v in stream.get("tags", {}).items()}
    if vp9 and tags.get("alpha_mode") != "1":
        raise ValueError("Missing WebM AlphaMode")
    # ffmpeg's native VP9 decoder can ignore AlphaMode. Check actual opacity.
    alpha = subprocess.check_output(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-xerror",
            "-threads",
            "2",
            *(["-c:v", "libvpx-vp9"] if vp9 else []),
            "-i",
            path,
            "-vf",
            "alphaextract" if vp9 else "scale=in_range=tv:out_range=pc,format=gray",
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    if len(alpha) != 1920 * 1080 or alpha[0] > 1 or alpha[-1] > 1 or max(alpha) < 128:
        raise ValueError(f"Missing transparency or foreground in {path}")
    return {
        **stats,
        "alpha_min": min(alpha),
        "alpha_max": max(alpha),
        "partial_pixels": len(alpha) - alpha.count(0) - alpha.count(255),
    }


def chunk(sid, layer, start, count, folder, first, mode, *, native=False):
    paths = destinations(folder / str(first), mode)
    missing = {}
    for key, path in paths.items():
        if path.is_file():
            try:
                inspect(path, key, count)
                continue
            except ValueError, KeyError, subprocess.CalledProcessError:
                pass
        missing[key] = path
    if missing:
        with tempfile.TemporaryDirectory(dir=folder) as work:
            outputs = {key: Path(work) / path.name for key, path in missing.items()}
            encode(sid, layer, start + first / FPS, count, outputs, native=native)
            for key, path in outputs.items():
                inspect(path, key, count)
                path.replace(paths[key])
    else:
        print(sid, layer, "reuse", first, flush=True)
    return paths


def join(paths, target):
    # All non-final chunks are exactly 15 s. Avoid a per-chunk WebM rounding offset.
    with tempfile.TemporaryDirectory(dir=paths[0].parent) as work:
        manifest = Path(work) / "pieces.txt"
        manifest.write_text(
            "".join(
                f"file '../{p.name}'\nduration {CHUNK / FPS:.6f}\n" for p in paths[:-1]
            )
            + f"file '../{paths[-1].name}'\n"
        )
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-xerror",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                manifest,
                "-map",
                "0:v",
                "-an",
                "-c:v",
                "copy",
                *(
                    ["-movflags", "+faststart", "-video_track_timescale", "60000"]
                    if target.suffix == ".mp4"
                    else []
                ),
                target,
            ],
            check=True,
        )


def release(parts, targets):
    """Only remove successfully muxed scratch files from this invocation."""
    keep = {path.resolve() for path in targets.values()}
    for chunk_files in parts:
        for path in chunk_files.values():
            if path.resolve() not in keep:
                path.unlink(missing_ok=True)
    # Another format may still have resumable chunks in the same folder.
    with suppress(OSError):
        next(iter(parts[0].values())).parent.rmdir()


def render(
    sid,
    layer,
    mode,
    start,
    seconds,
    output,
    estimate,
    keep_cache=False,
    *,
    native=False,
):
    files = json.loads(Path("tmp/catalog.json").read_text())[sid]["files"]
    if "motion.json" not in files and layer != "chart":
        raise ValueError("Run generate or batch for a model layer")
    length = json.loads(Path(files["chart.json"]).read_text())["duration"]
    if not 0 <= start < length or (
        seconds is not None and (not isfinite(seconds) or seconds <= 0)
    ):
        raise ValueError("Invalid time range")
    duration = min(length - start, seconds if seconds is not None else length)
    # A decimal such as 2.05 may land just above an integer frame boundary.
    count = max(1, ceil(duration * FPS - 1e-8))
    mode = mode or ("both" if estimate else "mp4-pair")
    if estimate and output:
        raise ValueError("Estimates only produce a report")
    suffix = "-clip" if start or seconds is not None else ""
    variant = ("native-" if native else "") + layer
    stem = output or Path(f"artifacts/videos/{sid}-{variant}{suffix}")
    if stem.suffix:
        if mode == "webm" and stem.suffix == ".webm":
            stem = stem.with_suffix("")
        else:
            raise ValueError("Use a filename prefix without an extension")
    targets = destinations(stem, mode)
    then = monotonic()
    chunks = windows(count, estimate)
    cache = Path("artifacts/tmp")
    cache.mkdir(exist_ok=True, parents=True)
    result = {}
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        folder = (
            Path(tmp) if estimate else cache / fingerprint(files, variant, start, count)
        )
        folder.mkdir(exist_ok=True, parents=True)
        parts = []
        for first, size in chunks:
            parts.append(
                chunk(sid, layer, start, size, folder, first, mode, native=native)
            )
            if estimate:
                print(sid, layer, f"window {len(parts)}/{len(chunks)}", flush=True)
            else:
                print(sid, layer, f"{first + size}/{count}", flush=True)
        if estimate:
            sampled = sum(size for _, size in chunks)
            for key in targets:
                size = sum(part[key].stat().st_size for part in parts)
                result[key] = {
                    "bytes": size,
                    "projected_bytes": round(size * count / sampled),
                }
        else:
            stem.parent.mkdir(exist_ok=True, parents=True)
            with tempfile.TemporaryDirectory(dir=stem.parent) as work:
                outputs = destinations(Path(work) / "clean", mode)
                for key, path in outputs.items():
                    join([part[key] for part in parts], path)
                    result[key] = {
                        **inspect(path, key, count),
                        "path": str(targets[key]),
                    }
                for key, path in outputs.items():
                    path.replace(targets[key])
            if not keep_cache:
                release(parts, targets)
    measure = "projected_bytes" if estimate else "bytes"
    totals = {
        fmt: sum(result[k][measure] for k in keys)
        for fmt, keys in FORMATS.items()
        if fmt != "both" and all(k in result for k in keys)
    }
    report = {
        "song": sid,
        "layer": layer,
        "native": native,
        "chart_sha256": hashlib.sha256(
            Path(files["chart.json"]).read_bytes()
        ).hexdigest(),
        "motion_sha256": hashlib.sha256(
            Path(files["motion.json"]).read_bytes()
        ).hexdigest()
        if layer != "chart"
        else None,
        "start": start,
        "duration": duration,
        "estimate": estimate,
        "frames": count,
        "frames_encoded": sum(n for _, n in chunks),
        "windows": chunks,
        "elapsed_s": round(monotonic() - then, 3),
        "outputs": result,
        "total_bytes": totals,
    }
    if output is None:
        end = "-estimate" if estimate else suffix
        dest = Path("artifacts/evidence") / sid / f"alpha-{variant}{end}.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(report, indent=2) + "\n")
    for key, size in totals.items():
        print(
            sid,
            layer,
            key,
            "estimated" if estimate else "actual",
            round(size / 2**20, 2),
            "MiB",
        )
    if not estimate:
        for path in targets.values():
            print(path)
    return report
