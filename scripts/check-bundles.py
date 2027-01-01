"""Render and decode a five-second sample of every playable local chart."""

import argparse
import csv
import json
import shutil
import subprocess
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
from math import isfinite
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from live2d_maimai.backend.chart import difficulties, fields
from live2d_maimai.backend.config import Config
from live2d_maimai.backend.ik import model_file
from live2d_maimai.backend.video import FPS, inspect_video
from live2d_maimai.cli import song_id, source_id

ROOT = Path(__file__).resolve().parents[1]
SPAN = 5
FRAMES = SPAN * FPS


def levels(source):
    with ZipFile(source) as bundle:
        charts = [
            p
            for p in bundle.namelist()
            if Path(p).name == "maidata.txt" and "__MACOSX" not in p
        ]
        if len(charts) != 1:
            raise ValueError("Expected one maidata.txt")
        score = bundle.read(charts[0]).decode("utf-8-sig")
    result = sorted(difficulties(fields(score)), reverse=True)
    if not result:
        raise ValueError("No playable charts")
    return result


def window(chart, focus=None):
    """Centre on a requested regression or the busiest four seconds, with margins."""
    if chart["duration"] < SPAN:
        raise ValueError("Track is shorter than five seconds")
    if focus is None:
        times = sorted(n["path"][0][0] for n in chart["notes"])
        if not times:
            raise ValueError("No chart events to sample")
        _, first = max(
            (bisect_right(times, t + 4) - i, -t) for i, t in enumerate(times)
        )
        focus = -first + 2
    if not isinstance(focus, (int, float)) or not isfinite(focus):
        raise ValueError("Sample position must be a finite timestamp")
    last = int((chart["duration"] - SPAN) * FPS + 1e-6)
    return min(last, max(0, round((focus - SPAN / 2) * FPS))) / FPS


def decode(path):
    """Decode both streams. A hash or a container frame count alone misses freezes."""
    inspect_video(path, SPAN, FRAMES)
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-nostdin",
            "-threads",
            "1",
            "-i",
            path,
            "-filter_threads",
            "1",
            "-map",
            "0:v:0",
            "-vf",
            "scale=64:36",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "pipe:1",
            "-map",
            "0:a:0",
            "-f",
            "null",
            "-",
        ]
    )
    return check_frames(data)


def check_frames(data):
    stride = 64 * 36
    if len(data) != FRAMES * stride:
        raise ValueError("Incomplete 60 FPS decode")
    images = {data[i : i + stride] for i in range(0, len(data), stride)}
    if len(images) < 2 or any(max(q) - min(q) < 4 for q in images):
        raise ValueError("Blank or frozen sample")
    return len(images)


def workspace(base):
    """Each catalog belongs to one chart. Never replace the main preview catalog."""
    work = ROOT / "tmp" / "check-bundles" / base
    (work / "config").mkdir(exist_ok=True, parents=True)
    for name in ("public", "maimai-assets"):
        if not (work / name).exists():
            (work / name).symlink_to(ROOT / name, target_is_directory=True)
    shutil.copyfile(ROOT / "config/config.yml", work / "config/config.yml")
    return work


def playback(report, clip):
    """Attach full-song measurements only to the exact motion and timeline tested."""
    for field, key in (
        ("song", "sid"),
        ("motion_sha256", "motion_sha256"),
        ("chart_sha256", "chart_sha256"),
    ):
        if report[field] != clip[key]:
            raise ValueError(f"Playback report mismatch for {field}")
    if not report["passed"]:
        raise ValueError("Full-song playback failed")
    return {
        "samples": report["runtime_samples"],
        "contacts": report["contacts"],
        "group_credits": len(report["group_credits"]),
        "misses": len(report["misses"]),
        "position_px": report["position_px"]["maximum"],
        "control_px": report["control_px"]["maximum"],
        "timing_ms": report["timing_ms"]["maximum"],
        "over_8ms": report["over_8ms"],
        "frame60_misses": len(report["frame60_misses"]),
        "follow_misses": len(report["follow_misses"]),
    }


def check(source, level, model, config, output, focus, cache, verify=False):
    sid = song_id(source_id(source), level, model, config)
    work = workspace(sid)
    log = work / "check.log"
    clip = output / f"{source.stem}-d{level}.mp4"
    plan = work / "artifacts" / "evidence" / sid / "plan.json"
    chart_file = work / "artifacts" / f"{sid}.chart.json"
    motion = work / "artifacts" / f"{sid}.motion3.json"
    replay = work / "tmp" / "replay.json"
    with log.open("w") as stream:

        def run(*args):
            subprocess.run(
                ["maimai", *args],
                cwd=work,
                check=True,
                stdout=stream,
                stderr=subprocess.STDOUT,
            )

        run("generate", source, "-d", str(level))
        chart = json.loads(chart_file.read_text())
        run("plan", source, "-d", str(level), "--plan-in", plan, "-o", replay)
        rows = json.loads(plan.read_text())
        if rows != json.loads(replay.read_text()) or len(rows["notes"]) != len(
            chart["notes"]
        ):
            raise ValueError("Plan round trip mismatch")
        start = window(chart, focus)
        run(
            "video",
            sid,
            "--start",
            str(start),
            "--seconds",
            str(SPAN),
            "-j",
            "1",
            "--progress",
            "plain",
            "-o",
            clip,
            *(["--keep-cache"] if cache else []),
        )
        if verify:
            run("verify", sid)
    unique = decode(clip)
    result = {
        "sid": sid,
        "notes": len(rows["notes"]),
        "start": start,
        "frames": FRAMES,
        "unique": unique,
        "file": clip.name,
        "bytes": clip.stat().st_size,
        "plan_sha256": sha256(plan.read_bytes()).hexdigest(),
        "motion_sha256": sha256(motion.read_bytes()).hexdigest(),
        "chart_sha256": sha256(chart_file.read_bytes()).hexdigest(),
        "sha256": sha256(clip.read_bytes()).hexdigest(),
    }
    if verify:
        report = json.loads(plan.with_name("report.json").read_bytes())
        result["playback"] = playback(report, result)
    return result


def discover(assets):
    return {
        p
        for p in assets.rglob("*")
        if p.is_file()
        and (
            p.suffix.lower() == ".adx"
            or (p.parent == assets / "adx" and p.suffix.lower() == ".zip")
        )
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="*", type=Path)
    parser.add_argument("-j", "--jobs", type=int, default=2)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "artifacts/videos/bundles"
    )
    parser.add_argument(
        "--focus",
        type=Path,
        help="JSON mapping of filename stems with -dN suffix to target seconds",
    )
    parser.add_argument("--keep-cache", action="store_true")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Also run WebGL verification on each entire song and record the results",
    )
    args = parser.parse_args()
    assets = ROOT / "maimai-assets"
    sources = sorted({p.resolve() for p in args.sources} or discover(assets))
    if not sources or args.jobs < 1:
        parser.error("Provide at least one chart and a positive job count")
    if len({source.stem for source in sources}) != len(sources):
        parser.error("Duplicate names would overwrite clips")
    focus = json.loads(args.focus.read_text()) if args.focus else {}
    if not isinstance(focus, dict):
        parser.error("--focus expects an object keyed by name-dN")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    config = Config.read(ROOT / "config/config.yml")
    model = model_file(ROOT / config.model)
    queue = []
    results = []
    for src in sources:
        try:
            queue.extend((i, src, d) for i, d in enumerate(levels(src)))
        except (OSError, BadZipFile, ValueError, RuntimeError) as err:
            results.append({"source": src.name, "error": str(err)})
            print(f"FAIL {src.name} {err}", flush=True)
    total = len(queue) + len(results)
    print(f"{len(sources)} packages, {total} cases, {args.jobs} workers", flush=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = {
            pool.submit(
                check,
                src,
                d,
                model,
                config,
                out,
                focus.get(f"{src.stem}-d{d}"),
                args.keep_cache,
                args.verify,
            ): (src, d)
            for _, src, d in sorted(queue)
        }
        for f in as_completed(futures):
            src, d = futures[f]
            row = {"source": src.name, "difficulty": d}
            try:
                row.update(f.result())
                status = f"PASS {row['frames']} frames at {row['start']:.3f}s"
                if args.verify:
                    status += (
                        f", {row['playback']['contacts']} contacts across full song"
                    )
            except (
                OSError,
                ValueError,
                KeyError,
                subprocess.CalledProcessError,
            ) as err:
                sid = song_id(source_id(src), d, model, config)
                log = f"tmp/check-bundles/{sid}/check.log"
                row.update(sid=sid, error=str(err), log=log)
                status = f"FAIL {err} ({log})"
            results.append(row)
            print(f"[{len(results)}/{total}] {src.name} D{d} {status}", flush=True)
            save(out, results)
    save(out, results)
    failures = sum("error" in r for r in results)
    print(f"{total - failures}/{total} passed")
    return int(failures > 0)


def save(out, results):
    ordered = sorted(results, key=lambda r: (r["source"], -r.get("difficulty", 0)))
    index = out / "index.json"
    tmp = out / "index.tmp"
    tmp.write_text(json.dumps(ordered, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(index)
    # Keep the portable summary next to the full reports. A preview-only
    # run has no playback columns, so missing checks never look like zeros.
    fields = [
        "source",
        "difficulty",
        "sid",
        "notes",
        "start",
        "frames",
        "unique",
        "plan_sha256",
        "motion_sha256",
        "chart_sha256",
        "sha256",
    ]
    fields.extend(dict.fromkeys(k for row in ordered for k in row.get("playback", {})))
    if any("error" in row for row in ordered):
        fields.extend(("error", "log"))
    with tmp.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream, fields, extrasaction="ignore", lineterminator="\n"
        )
        writer.writeheader()
        for row in ordered:
            metrics = {
                k: round(v, 6) if isinstance(v, float) else v
                for k, v in row.get("playback", {}).items()
            }
            writer.writerow({**row, **metrics})
    tmp.replace(out / "index.csv")


if __name__ == "__main__":
    raise SystemExit(main())
