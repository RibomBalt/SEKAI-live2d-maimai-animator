"""Video and editing layers share an integer frame clock and checked cache."""

import hashlib
import json
import subprocess
import sys
import tempfile
from contextlib import contextmanager, suppress
from pathlib import Path

from .export_pool import ExportPool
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
    "video": [
        "-c:v", "libx264", "-threads", "4", "-preset", "veryfast", "-crf", "17",
        "-pix_fmt", "yuv420p", "-video_track_timescale", "60000",
    ],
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
    if mode == "video":
        return {"video": Path(f"{stem}.mp4")}
    return {key: Path(f"{stem}{SUFFIX[key]}") for key in FORMATS[mode]}


def windows(frames, estimate, step=CHUNK):
    """Keep complete GOPs when measuring inter-frame codecs."""
    if estimate and frames > 600:
        return [(round((k + 0.5) * frames / 5 - 60), 120) for k in range(5)]
    return [(i, min(step, frames - i)) for i in range(0, frames, step)]


def fingerprint(files, layer, start, frames, step):
    digest = hashlib.sha256(
        json.dumps([layer, float(start), frames, CODECS, step, FPS]).encode()
    )
    inputs = [
        *map(Path, files.values()),
        Path("public/live2dcubismcore.min.js"),
        *Path("maimai-assets/assets").glob("*.svg"),
        *WEB.glob("*.js"),
        WEB / "index.html",
        *WEB.glob("*.css"),
        *WEB.glob("*.mjs"),
        WEB / "export/frames.mjs",
    ]
    for path in sorted(inputs):
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()[:24]


def encode(pool, index, sid, layer, start, first, count, outputs, native):
    cmd = [
        "node",
        WEB / "export/frames.mjs",
        sid,
        layer,
        str(start),
        str(first),
        str(count),
    ]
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
        "mjpeg" if layer == "video" else "png",
        "-i",
        "pipe:0",
    ]
    for key, path in outputs.items():
        args.extend(["-map", "0:v", "-an", *CODECS[key], path])
    with (
        pool.process(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as browser,
        pool.process(args, stdin=browser.stdout) as encoder,
    ):
        browser.stdout.close()
        for line in browser.stderr:
            if line.startswith(b"frame ") and line[6:].strip().isdigit():
                pool.frame(index, int(line[6:]))
            elif not pool.stop:
                print(line.decode(errors="replace"), end="", file=sys.stderr)
        if browser.wait():
            raise RuntimeError(
                f"Renderer failed for chunk {index + 1} at frame {first}"
            )
        if encoder.wait():
            raise subprocess.CalledProcessError(encoder.returncode, args)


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
    if key in ("color", "video"):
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


def chunk(pool, index, sid, layer, start, count, folder, first, mode, native):
    paths = destinations(folder / str(first), mode)
    missing = {}
    for key, path in paths.items():
        if path.is_file():
            try:
                inspect(path, key, count)
                continue
            except (
                ValueError,
                KeyError,
                subprocess.CalledProcessError,
                FileNotFoundError,
            ):
                pass
        missing[key] = path
    if missing:
        with tempfile.TemporaryDirectory(dir=folder) as work:
            outputs = {key: Path(work) / path.name for key, path in missing.items()}
            encode(pool, index, sid, layer, start, first, count, outputs, native)
            for key, path in outputs.items():
                inspect(path, key, count)
                path.replace(paths[key])
    return paths, not missing


def join(paths, target, step, audio=None):
    # WebM has a millisecond time base. Set exact non-final durations to avoid drift.
    inputs, mapping = [], ["-an"]
    if audio:
        source, start, duration = audio
        inputs = ["-ss", str(start), "-t", str(duration), "-i", source]
        mapping = ["-map", "1:a", "-c:a", "aac", "-b:a", "192k"]
    with tempfile.TemporaryDirectory(dir=paths[0].parent) as work:
        manifest = Path(work) / "pieces.txt"
        manifest.write_text(
            "".join(
                f"file '../{p.name}'\nduration {step / FPS:.6f}\n" for p in paths[:-1]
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
                *inputs,
                "-map",
                "0:v",
                *mapping,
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


@contextmanager
def pieces(
    sid,
    files,
    layer,
    mode,
    native,
    start,
    count,
    targets,
    *,
    estimate=False,
    keep_cache=False,
    jobs=None,
    chunk_seconds=15,
    progress="auto",
):
    """Keep completed chunks on any failure, including mux and final inspection."""
    if chunk_seconds < 1:
        raise ValueError("chunk_seconds must be positive")
    step = chunk_seconds * FPS
    spans = windows(count, estimate, step)
    variant = ("native-" if native else "") + layer
    pool = ExportPool(f"{sid} {variant}", [n for _, n in spans], jobs, progress)
    cache = Path("artifacts/tmp")
    cache.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        folder = (
            Path(tmp)
            if estimate
            else cache / fingerprint(files, variant, start, count, step)
        )
        folder.mkdir(exist_ok=True)

        def render(index):
            first, size = spans[index]
            return chunk(
                pool, index, sid, layer, start, size, folder, first, mode, native
            )

        parts = pool.run(render)
        if progress != "off":
            print(
                f"{sid} {'estimating' if estimate else 'muxing and verifying'}",
                file=sys.stderr,
                flush=True,
            )
        yield parts, spans
        if not estimate and not keep_cache:
            release(parts, targets)
