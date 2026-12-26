"""Run from the repository root."""

import argparse
import hashlib
import json
from pathlib import Path

from pydantic import ValidationError

from .backend.bundle import audio_duration, unpack
from .backend.chart import difficulties, fields, parse
from .backend.config import Config, Preview
from .backend.ik import probe, reachability
from .backend.motion import generate
from .backend.phrasing import jack_pads
from .backend.strokes import scheduled_paths

OUT = Path("artifacts")
CAT = Path("tmp/catalog.json")
NAMES = {
    "[DX] 7 Wonders": "7-wonders",
    "[DX] 系ぎて": "tsunagite",
    "[ST] ウミユリ海底譚": "umiyuri",
}


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    )


def build(source, config, model, rig, difficulty=None, output=None, all_levels=False):
    source = Path(source)
    base = NAMES.get(
        source.stem, hashlib.sha256(str(source.resolve()).encode()).hexdigest()[:12]
    )
    media = OUT / "media" / base
    text = unpack(source, media)
    duration = audio_duration(media / "track.mp3")
    levels = (
        sorted(difficulties(fields(text)), reverse=True) if all_levels else [difficulty]
    )
    if not levels:
        raise ValueError("No playable inote")
    for level in levels:
        meta, notes = parse(text, level)
        publish(meta, notes, config, model, rig, duration, media, base, output)


def publish(meta, notes, config, model, rig, duration, media, base, output):
    sid = f"{base}-d{meta['difficulty']}"
    if model is None:
        sid += "-chart"
    elif model.parent.name == "v2_15nene_unit":
        sid += "-v2"
    elif model.parent.name != "15nene_unit":
        sid += "-" + hashlib.sha256(str(model.resolve()).encode()).hexdigest()[:8]
    chart = OUT / f"{sid}.chart.json"
    if model is None:
        chart = output or chart
    else:
        output = output or OUT / f"{sid}.motion3.json"

    cfg = config.model_dump(exclude={"model", "arm_profiles"})
    timing = []
    performance = {}
    files = {"chart.json": chart, "track.mp3": media / "track.mp3"}
    if model is not None:
        if chart.resolve() == output.resolve():
            raise ValueError("Motion and preview paths must differ")
        motion, timing = generate(notes, duration, rig, config, performance=performance)
        save(output, motion)
        refs = json.loads(model.read_text())["FileReferences"]
        files["motion.json"] = output
        files["model.moc3"] = model.parent / refs["Moc"]
        for i, name in enumerate(refs["Textures"]):
            files[f"atlas{i}.png"] = model.parent / name
    save(
        chart,
        {
            **meta,
            "duration": duration,
            "config": cfg,
            "notes": [n.export() for n in notes],
            **performance,
            "strokes": timing,
            "clearing_paths": scheduled_paths(notes, timing, cfg) if model else {},
            "jack_pads": jack_pads(notes) if model else {},
        },
    )
    if (media / "bg.png").exists():
        files["bg.png"] = media / "bg.png"
    catalog = json.loads(CAT.read_text()) if CAT.exists() else {}
    label = " · 仅谱面" if model is None else ""
    if model and model.parent.name != "15nene_unit":
        label = " · " + model.parent.name
    catalog[sid] = {
        "title": f"{meta['title']} · {meta['difficulty']}{label}",
        "files": {k: str(v.resolve()) for k, v in files.items()},
    }
    save(CAT, catalog)
    print(
        f"{sid}  {len(notes)} records  {duration:.4f}s  {output or chart}", flush=True
    )
    return sid


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("请提供正整数")
    return number


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, default=Path("config/config.yml"))
    sub = ap.add_subparsers(dest="action", required=True)
    commands = {
        "generate": "生成 motion3 和同步预览",
        "chart": "仅生成谱面预览，不加载模型",
        "batch": "处理 maimai-assets/adx 下全部 zip",
        "probe": "测量手部可达性",
    }
    for name, help_text in commands.items():
        cmd = sub.add_parser(name, help=help_text)
        if name in ("generate", "batch", "chart"):
            cmd.add_argument(
                "--note-speed", type=float, help="音符流速，每秒经过的判定环半径数"
            )
            cmd.add_argument("--note-size", type=float, help="音符大小倍率")
        if name != "chart":
            cmd.add_argument("--model", type=Path, help="模型目录或 model3.json")
        if name == "batch":
            cmd.add_argument("--all-difficulties", action="store_true")
        if name == "probe":
            cmd.add_argument("--all-models", action="store_true")
        if name in ("generate", "chart"):
            cmd.add_argument("source", type=Path)
            cmd.add_argument("-d", "--difficulty", type=int)
            cmd.add_argument("-o", "--output", type=Path)
    sub.add_parser("report", help="汇总当前匹配的验收报告")
    verify = sub.add_parser("verify", help="浏览器回放与逐判定误差检查")
    verify.add_argument(
        "--strict-frames", action="store_true", help="固定 60 FPS 漏采时也返回非零状态"
    )
    verify.add_argument(
        "--strict-slides",
        action="store_true",
        help="若有未逐时贴合星星的路径则返回非零状态",
    )
    verify.add_argument("songs", nargs="*")
    audit = sub.add_parser("audit", help="解码完整 MP4，逐帧检查时间戳并与音源对齐")
    audit.add_argument("songs", nargs="+")
    alpha = sub.add_parser("alpha", help="导出透明 WebM、彩色与蒙版 MP4 或试算占用")
    alpha.add_argument("song")
    alpha.add_argument(
        "--layer", choices=["model", "overlay", "chart"], default="model"
    )
    alpha.add_argument(
        "--format",
        choices=["webm", "mp4-pair", "both"],
        help="默认导出双 MP4，估算时默认比较两种格式",
    )
    alpha.add_argument("--start", type=float, default=0)
    alpha.add_argument("--seconds", type=float)
    alpha.add_argument("--estimate", action="store_true")
    alpha.add_argument("-o", "--output", type=Path, help="输出路径前缀，无扩展名")
    video = sub.add_parser("video", help="离线生成指定曲目的 MP4")
    video.add_argument("song")
    video.add_argument("-o", "--output", type=Path)
    video.add_argument("--start", type=float, default=0)
    video.add_argument("--seconds", type=float)
    for exporter in (alpha, video, audit):
        exporter.add_argument(
            "--native",
            action="store_true",
            help="仅使用原生模型参数和全局取景，关闭机台投影",
        )
    for exporter in (alpha, video):
        exporter.add_argument(
            "--keep-cache", action="store_true", help="成功后保留可复用的编码分段"
        )
        exporter.add_argument(
            "-j",
            "--jobs",
            type=positive,
            help="同时渲染的分段数，默认按 CPU 选择 1 或 2",
        )
        exporter.add_argument(
            "--chunk-seconds",
            type=positive,
            default=15,
            help="分段时长，正整数秒，默认 15",
        )
        exporter.add_argument(
            "--progress",
            choices=["auto", "plain", "off"],
            default="auto",
            help="进度输出到标准错误，默认终端单行、重定向逐行",
        )
    args = ap.parse_args()
    if getattr(args, "output", None) and any(
        args.output.resolve().is_relative_to(Path(folder).resolve())
        for folder in ("public", "maimai-assets")
    ):
        ap.error("Original assets are read-only")
    if args.action == "audit":
        from .backend.audit import audit

        checks = [audit(sid, native=args.native) for sid in args.songs]
        if not all(checks):
            raise SystemExit(1)
        return
    if args.action in ("alpha", "video"):
        from .backend import alpha, video

        options = {
            "keep_cache": args.keep_cache,
            "native": args.native,
            "jobs": args.jobs,
            "chunk_seconds": args.chunk_seconds,
            "progress": args.progress,
        }
        try:
            if args.action == "alpha":
                alpha.render(
                    args.song,
                    args.layer,
                    args.format,
                    args.start,
                    args.seconds,
                    args.output,
                    args.estimate,
                    **options,
                )
            else:
                video.export(
                    args.song, args.output, args.start, args.seconds, **options
                )
        except KeyboardInterrupt:
            ap.exit(130, "已中断导出，可用相同参数续跑。\n")
        return
    if args.action == "report":
        from .backend.report import report

        report()
        return
    if args.action == "verify":
        from .backend.verify import verify_all

        verify_all(args.songs, args.strict_frames, args.strict_slides)
        return
    config = Config.read(args.config)
    if args.action in ("generate", "batch", "chart"):
        overrides = {
            name: getattr(args, name)
            for name in ("note_speed", "note_size")
            if getattr(args, name) is not None
        }
        try:
            config.preview = Preview.model_validate(
                config.preview.model_dump() | overrides
            )
        except ValidationError as exc:
            ap.error(str(exc))
    if args.action == "chart":
        build(args.source, config, None, None, args.difficulty, args.output)
        return
    if args.action == "probe":
        targets = (
            sorted(
                Path("public/models/15nene").glob("*/*.model3.json"),
                key=lambda p: (p.parent.name != "v2_15nene_unit", p),
            )
            if args.all_models
            else [args.model or config.model]
        )
        report = {}
        for target in targets:
            model, rig = probe(target, config)
            report[model.parent.name] = reachability(
                model, rig, config.for_rig(rig, model)
            )
        if args.all_models:
            save(OUT / "evidence" / "reachability.json", report)
        if not report or max(r["maximum_px"] for r in report.values()) > 24:
            raise SystemExit(1)
        return
    model, rig = probe(args.model or config.model, config)
    config = config.for_rig(rig, model)
    if args.action == "batch":
        for source in sorted(Path("maimai-assets/adx").glob("*.zip")):
            build(source, config, model, rig, all_levels=args.all_difficulties)
    else:
        build(args.source, config, model, rig, args.difficulty, args.output)
