"""Run from the repository root."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ValidationError

from .backend import handplan
from .backend.bundle import audio_duration, unpack
from .backend.chart import difficulties, fields, parse
from .backend.config import Config, Preview, model_folder
from .backend.ik import model_file, probe, reachability
from .backend.motion import generate, schedule_score
from .backend.phrasing import jack_pads
from .backend.storage import exclusive, register, save
from .backend.strokes import scheduled_paths

OUT = Path("artifacts")
CAT = Path("tmp/catalog.json")
NAMES = {
    "[DX] 7 Wonders": "7-wonders",
    "[DX] 系ぎて": "tsunagite",
    "[ST] ウミユリ海底譚": "umiyuri",
}


def source_id(source):
    return NAMES.get(
        source.stem, hashlib.sha256(str(source.resolve()).encode()).hexdigest()[:12]
    )


def model_suffix(model, config):
    if model is None:
        return "-chart"
    profile = config.profile(model)
    if profile and profile.suffix is not None:
        return profile.suffix
    path = config.model_path(model).resolve()
    return "-" + hashlib.sha256(str(path).encode()).hexdigest()[:8]


def song_id(base, level, model, config):
    return f"{base}-d{level}" + model_suffix(model, config)


def list_presets(config):
    default = config.profile_name(config.model)
    print("  预设  |  后缀  |  身体倍率 / 原点 Y / 掌面倍率  |  模型路径")
    for name, profile in config.arm_profiles.items():
        if not profile.path:
            continue
        cam = config.for_model(name).cabinet
        framing = (
            f"{cam.body_scale:g} / {cam.body_origin_y} / {cam.hand_scale:g}"
            if cam
            else "原生"
        )
        mark = "*" if default == name else " "
        suffix = profile.suffix if profile.suffix is not None else "路径摘要"
        try:
            model_file(profile.path)
            info = ""
        except ValueError as exc:
            info = f"  （不可用 {exc}）"
        print(
            f"{mark} {name}  |  {suffix or '无'}  |  {framing}  |  {profile.path}{info}"
        )


def plan_path(sid, source, target):
    folder = OUT / "evidence" / sid
    default = folder / "plan.json"
    if source and default.resolve() == source.resolve():
        default = folder / "resolved-plan.json"
    return target or default


def protect(outputs, *inputs):
    used = {path.resolve() for path in (*inputs, CAT) if path}
    for path in outputs:
        dest = path.resolve()
        if dest in used or path.is_dir():
            raise ValueError(
                f"输入、手序、动作和预览文件应使用不同路径，冲突位置 {path}"
            )
        used.add(dest)


def plan_only(args, config):
    model = model_file(config.model_path(args.model))
    config = config.for_model(model)
    CAT.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=CAT.parent) as cache:
        text = unpack(args.source, Path(cache))
        duration = audio_duration(Path(cache) / "track.mp3")
    meta, notes = parse(text, args.difficulty)
    sid = song_id(source_id(args.source), meta["difficulty"], model, config)
    target = plan_path(sid, args.plan_in, args.output)
    if args.template and not args.output:
        target = target.with_name("template.json")
    protect(
        [target], args.plan_in, OUT / f"{sid}.motion3.json", OUT / f"{sid}.chart.json"
    )
    if args.template:
        data = handplan.template(notes, meta)
    else:
        locks = (
            handplan.load(args.plan_in, notes, meta, config.model_dump())
            if args.plan_in
            else None
        )
        arms, timing = schedule_score(notes, duration, config, locks)
        data = handplan.describe(notes, meta, arms, timing)
    handplan.write(target, data)
    print(f"{sid}  {len(notes)} records  {target}")


def build(
    source,
    config,
    model,
    rig,
    difficulty=None,
    output=None,
    all_levels=False,
    **options,
):
    source = Path(source)
    base = source_id(source)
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
        with exclusive(song_id(base, meta["difficulty"], model, config)):
            publish(
                meta,
                notes,
                config,
                model,
                rig,
                duration,
                media,
                base,
                output,
                **options,
            )


def publish(
    meta,
    notes,
    config,
    model,
    rig,
    duration,
    media,
    base,
    output,
    *,
    plan_in=None,
    plan_out=None,
    max_attempts=3,
):
    sid = song_id(base, meta["difficulty"], model, config)
    chart = OUT / f"{sid}.chart.json"
    if model is None:
        chart = output or chart
    else:
        output = output or OUT / f"{sid}.motion3.json"

    cfg = config.model_dump(exclude={"model", "arm_profiles", "face"})
    timing = []
    performance = {}
    files = {"chart.json": chart, "track.mp3": media / "track.mp3"}
    if model is not None:
        target = plan_path(sid, plan_in, plan_out)
        protect(
            [chart, output, target],
            plan_in,
            *(media / f for f in ("maidata.txt", "track.mp3", "bg.png")),
        )
        locks = handplan.load(plan_in, notes, meta, cfg) if plan_in else None

        def export_plan(arms, timing):
            handplan.write(target, handplan.describe(notes, meta, arms, timing))

        motion, timing = generate(
            notes,
            duration,
            rig,
            config,
            performance=performance,
            locks=locks,
            on_plan=export_plan,
            max_attempts=max_attempts,
        )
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
            "jack_pads": jack_pads(notes, config.movement.jack_interval)
            if model
            else {},
        },
    )
    if (media / "bg.png").exists():
        files["bg.png"] = media / "bg.png"
    label = " · 仅谱面" if model is None else ""
    name = config.profile_name(model)
    profile = config.arm_profiles.get(name)
    if model and (not profile or profile.suffix != ""):
        label = " · " + files["model.moc3"].stem
    entry = {
        "native": bool(model and config.cabinet and config.cabinet.native),
        "title": f"{meta['title']} · {meta['difficulty']}{label}",
        "files": {k: str(v.resolve()) for k, v in files.items()},
    }
    if profile:
        entry["profile"] = name
        entry["priority"] = list(config.arm_profiles).index(name)
        if profile.checks:
            entry["checks"] = profile.checks.model_dump(exclude_none=True)
    register(CAT, sid, entry)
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
    costume = argparse.ArgumentParser(add_help=False)
    costume.add_argument(
        "--model-config", type=Path, help="选择或覆盖一个模型预设的 YAML 文件"
    )
    sub.add_parser(
        "presets", parents=[costume], help="列出配置中可选的同族模型、取景和输出后缀"
    )
    commands = {
        "generate": "生成 motion3 和同步预览",
        "plan": "仅拆解谱面，导出手序 JSON，不运行姿态求解",
        "chart": "仅生成谱面预览，不加载模型",
        "batch": "处理 maimai-assets/adx 下全部 zip",
        "probe": "测量手部可达性",
    }
    for name, help_text in commands.items():
        cmd = sub.add_parser(
            name, parents=[] if name == "chart" else [costume], help=help_text
        )
        if name in ("plan", "generate", "batch", "chart"):
            cmd.add_argument(
                "--note-speed", type=float, help="音符流速，每秒经过的判定环半径数"
            )
        if name in ("generate", "batch", "chart"):
            cmd.add_argument("--note-size", type=float, help="音符大小倍率")
        if name != "chart":
            models = cmd.add_mutually_exclusive_group() if name == "probe" else cmd
            models.add_argument(
                "--model", type=Path, help="预设名、模型目录或 model3.json"
            )
        if name in ("plan", "generate", "batch"):
            cmd.add_argument(
                "--prefer-paging",
                action=argparse.BooleanOptionalAction,
                default=None,
                help="倾向按左右区域拆分大圈。--no-prefer-paging 倾向单手扫完整段，连续同向扫在段间换手",
            )
        if name in ("generate", "batch", "probe"):
            cmd.add_argument(
                "--button-contact",
                choices=("middle", "palm"),
                help="TAP、星头和 HOLD 的触键点",
            )
        if name == "batch":
            cmd.add_argument("--all-difficulties", action="store_true")
        if name == "probe":
            models.add_argument(
                "--all-models", action="store_true", help="探测当前模型的同级目录"
            )
            models.add_argument(
                "--all-presets", action="store_true", help="仅探测配置中有路径的预设"
            )
        if name in ("generate", "chart", "plan"):
            cmd.add_argument("source", type=Path)
            cmd.add_argument("-d", "--difficulty", type=int)
            cmd.add_argument("-o", "--output", type=Path)
        if name in ("generate", "plan"):
            inputs = cmd.add_mutually_exclusive_group() if name == "plan" else cmd
            inputs.add_argument(
                "--plan-in",
                type=Path,
                help="导入完整或局部手序，保留指定项，冲突时报错",
            )
            if name == "plan":
                inputs.add_argument(
                    "--template",
                    action="store_true",
                    help="仅列出源音符，在尚无可行手序时用于局部指定",
                )
        if name == "generate":
            cmd.add_argument(
                "--plan-out",
                type=Path,
                help="保存实际手序，默认 artifacts/evidence/<ID>/plan.json",
            )
        if name in ("generate", "batch"):
            cmd.add_argument(
                "--max-attempts",
                type=positive,
                default=3,
                help="自动模式最大总尝试次数（含首次，默认 3），指定手序后只尝试一次",
            )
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
    try:
        run(ap, args)
    except (ValueError, OSError) as error:
        ap.error(str(error))


def run(ap, args):
    outputs = [getattr(args, key, None) for key in ("output", "plan_out")]
    outputs = [p for p in outputs if p]
    for path in outputs:
        if any(
            path.resolve().is_relative_to(Path(folder).resolve())
            for folder in ("public", "maimai-assets")
        ):
            ap.error("Original assets are read-only")
    if outputs and hasattr(args, "source"):
        protect(
            outputs,
            args.source,
            args.config,
            getattr(args, "model_config", None),
            getattr(args, "plan_in", None),
            getattr(args, "model", None),
        )
        if args.source.is_dir() and any(
            path.name in ("maidata.txt", "track.mp3", "bg.png")
            and path.resolve().is_relative_to(args.source.resolve())
            for path in outputs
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

        report(config=Config.read(args.config))
        return
    if args.action == "verify":
        from .backend.verify import verify_all

        verify_all(args.songs, args.strict_frames, args.strict_slides)
        return
    custom = getattr(args, "model_config", None)
    config = Config.read(args.config, custom)
    if getattr(args, "prefer_paging", None) is not None:
        config.movement.prefer_paging = args.prefer_paging
    if contact := getattr(args, "button_contact", None):
        config.button_contact = contact
    if (
        custom
        and getattr(args, "model", None)
        and config.profile_name(args.model) != config.profile_name(config.model)
    ):
        ap.error("--model 和 --model-config 选择了不同的模型预设")
    if args.action == "presets":
        list_presets(config)
        return
    if args.action in ("plan", "generate", "batch", "chart"):
        overrides = {
            name: getattr(args, name)
            for name in ("note_speed", "note_size")
            if getattr(args, name, None) is not None
        }
        try:
            config.preview = Preview.model_validate(
                config.preview.model_dump() | overrides
            )
        except ValidationError as exc:
            ap.error(str(exc))
    if args.action == "plan":
        plan_only(args, config)
        return
    if args.action == "chart":
        build(args.source, config, None, None, args.difficulty, args.output)
        return
    if args.action == "probe":
        if args.all_models:
            folder = model_folder(config.model)
            targets = sorted(
                folder.parent.glob("*/*.model3.json"),
                key=lambda p: (p.parent != folder, p),
            )
        elif args.all_presets:
            targets = [p.path for p in config.arm_profiles.values() if p.path]
        else:
            targets = [args.model or config.model]
        report = {}
        for target in targets:
            model, rig = probe(target, config)
            name = config.profile_name(model) or model.parent.name
            report[name] = reachability(model, rig, config.for_rig(rig, model))
        if args.all_presets:
            save(OUT / "evidence" / "presets.json", report)
        elif args.all_models:
            save(OUT / "evidence" / "reachability.json", report)
        if not report or max(r["maximum_px"] for r in report.values()) > 24:
            raise SystemExit(1)
        return
    model, rig = probe(args.model or config.model, config)
    config = config.for_rig(rig, model)
    if args.action == "batch":
        for source in sorted(Path("maimai-assets/adx").glob("*.zip")):
            build(
                source,
                config,
                model,
                rig,
                all_levels=args.all_difficulties,
                max_attempts=args.max_attempts,
            )
    else:
        build(
            args.source,
            config,
            model,
            rig,
            args.difficulty,
            args.output,
            plan_in=args.plan_in,
            plan_out=args.plan_out,
            max_attempts=args.max_attempts,
        )
