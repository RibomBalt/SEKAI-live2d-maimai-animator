"""Export clean, frame-aligned editing layers from the original WebGL canvases."""

import hashlib
import json
import tempfile
from math import ceil, isfinite
from pathlib import Path
from time import monotonic

from .chunks import FORMATS, FPS, destinations, inspect, join, pieces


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
    jobs=None,
    chunk_seconds=15,
    progress="auto",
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
    result = {}
    with pieces(
        sid,
        files,
        layer,
        mode,
        native,
        start,
        count,
        targets,
        estimate=estimate,
        keep_cache=keep_cache,
        jobs=jobs,
        chunk_seconds=chunk_seconds,
        progress=progress,
    ) as (parts, chunks):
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
                    join([part[key] for part in parts], path, chunk_seconds * FPS)
                    result[key] = {
                        **inspect(path, key, count),
                        "path": str(targets[key]),
                    }
                for key, path in outputs.items():
                    path.replace(targets[key])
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
