#!/usr/bin/env python3
"""批量把 adx/zip 谱面导出为完整 MP4 或透明双 MP4/WebM。"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from zipfile import BadZipFile, ZipFile

ORIG_CWD = Path.cwd()
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ADX_DIR = ROOT / "maimai-assets" / "adx"
DEFAULT_CONFIG = ROOT / "config" / "config.yml"
DEFAULT_OUTPUT_DIR = ROOT / "artifacts" / "videos" / "render"
PROTECTED_DIRS = (ROOT / "public", ROOT / "maimai-assets")

DIFFICULTY_NAMES = {
    1: "easy",
    2: "basic",
    3: "advanced",
    4: "expert",
    5: "master",
    6: "remaster",
}
DIFFICULTY_ALIASES = {
    "easy": 1,
    "basic": 2,
    "advanced": 3,
    "expert": 4,
    "master": 5,
    "remaster": 6,
    "re:master": 6,
    "re-master": 6,
    "re_master": 6,
    "re master": 6,
}
FIELDS_RE = re.compile(r"^&([^=\n]+)=(.*?)(?=^&|\Z)", re.MULTILINE | re.DOTALL)
INOTE_RE = re.compile(r"inote_([0-9]+)")
SID_RE = re.compile(r"^(\S+)\s+\d+\s+records\s+", re.MULTILINE)


class ScriptError(Exception):
    """参数或环境错误，退出码 2。"""


class TaskError(Exception):
    """单个任务失败，不影响其他任务。"""


@dataclass
class Task:
    index: int
    source: Path
    difficulty: int
    level_text: str = ""
    sid: str | None = None
    outputs: list[Path] = field(default_factory=list)
    prefix: Path | None = None
    status: str = "pending"
    error: str | None = None
    log: Path | None = None
    commands: list[str] = field(default_factory=list)

    @property
    def difficulty_name(self) -> str:
        return DIFFICULTY_NAMES.get(self.difficulty, str(self.difficulty))


@dataclass
class Context:
    args: argparse.Namespace
    mode: str
    layer: str | None
    config_path: Path
    model_arg: str | None
    output_dir: Path
    log_dir: Path
    manifest_path: Path
    plan_in: Path | None
    plan_out: Path | None
    env: dict[str, str] = field(default_factory=dict)


class Console:
    def __init__(self) -> None:
        self._lock = threading.Lock()

    def out(self, text: str) -> None:
        with self._lock:
            print(text, flush=True)

    def err(self, text: str) -> None:
        with self._lock:
            print(text, file=sys.stderr, flush=True)

    def child(self, prefix: str, line: str) -> None:
        with self._lock:
            sys.stderr.write(f"[{prefix}] {line}")
            if not line.endswith("\n"):
                sys.stderr.write("\n")
            sys.stderr.flush()


class ManifestWriter:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, int], dict] = {}
        self._order: list[tuple[str, int]] = []

    def set(self, key: tuple[str, int], entry: dict) -> None:
        with self._lock:
            if key not in self._entries:
                self._order.append(key)
            self._entries[key] = entry
            self._write()

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        counts: dict[str, int] = {}
        for entry in self._entries.values():
            status = str(entry.get("status", "unknown"))
            counts[status] = counts.get(status, 0) + 1
        data = {
            "version": 1,
            "root": str(ROOT),
            "summary": counts,
            "tasks": [self._entries[key] for key in self._order],
        }
        tmp = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        tmp.replace(self.path)


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("请提供正整数") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("请提供正整数")
    return number


def non_negative_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("请提供非负数字") from exc
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("请提供非负有限数字")
    return number


def positive_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("请提供正数") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("请提供正的有限数字")
    return number


def fmt_num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def clip_num(value: float) -> str:
    # alpha 拒绝文件名前缀中的点号（会当成扩展名），用下划线保留小数。
    return fmt_num(value).replace(".", "_")


def clip_suffix(start: float | None, seconds: float | None) -> str:
    if (start is None or start == 0) and seconds is None:
        return ""
    value = 0.0 if start is None else start
    suffix = f"-clip-{clip_num(value)}s"
    return suffix + (f"-{clip_num(seconds)}s" if seconds is not None else "-end")


def user_path(value: str | Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = ORIG_CWD / path
    return path.resolve()


def resolve_model_arg(value: str | None) -> str | None:
    if value is None:
        return None
    path = Path(value).expanduser()
    candidate = path if path.is_absolute() else ORIG_CWD / path
    if candidate.exists() or "/" in value or value.startswith("."):
        return str(candidate.resolve())
    return value


def assert_writable(path: Path, label: str) -> None:
    resolved = path.resolve()
    for folder in PROTECTED_DIRS:
        folder = folder.resolve()
        if resolved == folder or resolved.is_relative_to(folder):
            raise ScriptError(f"{label} 不能指向只读素材目录: {path}")


def read_maidata(source: Path) -> str:
    try:
        if source.is_dir():
            files = [
                path
                for path in source.rglob("maidata.txt")
                if "__MACOSX" not in path.parts
            ]
            if len(files) != 1:
                raise ValueError("Expected one maidata.txt")
            return files[0].read_text(encoding="utf-8-sig")
        with ZipFile(source) as archive:
            names = [
                name
                for name in archive.namelist()
                if Path(name).name == "maidata.txt"
                and "__MACOSX" not in Path(name).parts
            ]
            if len(names) != 1:
                raise ValueError("Expected one maidata.txt")
            return archive.read(names[0]).decode("utf-8-sig")
    except (BadZipFile, OSError, UnicodeError) as exc:
        raise ValueError(f"无法读取 maidata.txt: {exc}") from exc


def parse_levels(text: str) -> tuple[dict[int, str], str]:
    meta = {
        match[1].strip(): match[2].strip()
        for match in FIELDS_RE.finditer(text.lstrip("\ufeff"))
    }
    levels = {
        int(match[1]): meta.get(f"lv_{match[1]}", "")
        for key, value in meta.items()
        if (match := INOTE_RE.fullmatch(key)) and value.strip() not in ("", "E")
    }
    if not levels:
        raise ValueError("No playable inote")
    return levels, meta.get("title", "")


def parse_difficulty_spec(
    values: list[str] | None, all_difficulties: bool
) -> list[str | int]:
    tokens: list[str] = []
    for value in values or []:
        tokens.extend(part.strip() for part in value.split(",") if part.strip())
    if all_difficulties:
        if any(token.lower() != "all" for token in tokens):
            raise ScriptError("--all-difficulties 不能与具体难度同用")
        return ["all"]
    if not tokens:
        return ["highest"]
    if any(token.lower() == "all" for token in tokens):
        if len(tokens) != 1:
            raise ScriptError("--difficulty all 不能与其他难度混用")
        return ["all"]
    specs: list[str | int] = []
    for token in tokens:
        lowered = token.lower()
        if lowered in ("highest", "max"):
            specs.append("highest")
        elif lowered in DIFFICULTY_ALIASES:
            specs.append(DIFFICULTY_ALIASES[lowered])
        elif token.isdigit():
            level = int(token)
            if level < 1:
                raise ScriptError(f"无效难度: {token}")
            specs.append(level)
        else:
            names = ", ".join(DIFFICULTY_NAMES.values())
            raise ScriptError(
                f"未知难度 {token!r}；可用名称: {names}，或 highest/all/数字难度键"
            )
    return specs


def resolve_levels(levels: dict[int, str], specs: list[str | int]) -> list[int]:
    if "all" in specs:
        return sorted(levels, reverse=True)
    result: list[int] = []
    for spec in specs:
        level = max(levels) if spec == "highest" else int(spec)
        if level not in levels:
            raise ValueError(f"谱面缺少难度 {level}（可用: {sorted(levels)}）")
        if level not in result:
            result.append(level)
    return result


def has_maidata(directory: Path) -> bool:
    return any(
        path.name == "maidata.txt" and "__MACOSX" not in path.parts
        for path in directory.rglob("maidata.txt")
    )


def discover_sources(values: list[str] | None) -> list[Path]:
    if not values:
        if not DEFAULT_ADX_DIR.is_dir():
            raise ScriptError(f"找不到默认输入目录: {DEFAULT_ADX_DIR}")
        found = sorted(
            path
            for path in DEFAULT_ADX_DIR.iterdir()
            if path.is_file() and path.suffix.lower() in (".zip", ".adx")
        )
        if not found:
            raise ScriptError(f"在 {DEFAULT_ADX_DIR} 下没有找到 .zip/.adx 文件")
        return [path.resolve() for path in found]
    result: list[Path] = []
    seen: set[Path] = set()
    for value in values:
        path = user_path(value)
        if not path.exists():
            raise ScriptError(f"输入不存在: {value}")
        if path.is_dir():
            if has_maidata(path):
                candidates = [path]
            else:
                candidates = sorted(
                    child
                    for child in path.rglob("*")
                    if child.is_file() and child.suffix.lower() in (".zip", ".adx")
                )
                if not candidates:
                    raise ScriptError(f"目录中没有 maidata.txt 或 .zip/.adx: {value}")
        else:
            if path.suffix.lower() not in (".zip", ".adx"):
                raise ScriptError(
                    f"不支持的输入类型: {value}（需要 .zip、.adx 或目录）"
                )
            candidates = [path]
        for candidate in candidates:
            candidate = candidate.resolve()
            if candidate not in seen:
                seen.add(candidate)
                result.append(candidate)
    return result


def expand_tasks(
    sources: list[Path], specs: list[str | int]
) -> tuple[list[Task], list[dict]]:
    tasks: list[Task] = []
    errors: list[dict] = []
    seen: set[tuple[Path, int]] = set()
    for source in sources:
        try:
            text = read_maidata(source)
            levels, _title = parse_levels(text)
            selected = resolve_levels(levels, specs)
        except (ValueError, OSError) as exc:
            errors.append(
                {"source": str(source), "status": "failed", "error": str(exc)}
            )
            continue
        for level in selected:
            key = (source, level)
            if key in seen:
                continue
            seen.add(key)
            tasks.append(
                Task(
                    index=len(tasks),
                    source=source,
                    difficulty=level,
                    level_text=levels.get(level, ""),
                )
            )
    return tasks, errors


def predict_sids(
    tasks: list[Task], mode: str, config_path: Path, model_arg: str | None
) -> None:
    """尽量提前算出 sid，便于生成前跳过已存在视频和解析手序目录。

    失败时保持 None，由生成命令的实际输出解析，不阻断主流程。
    """
    try:
        import live2d_maimai.cli as cli_module
        from live2d_maimai.backend.config import Config
        from live2d_maimai.backend.ik import model_file
    except Exception:  # noqa: BLE001
        return
    try:
        config = Config.read(config_path)
        if mode == "chart":
            model = None
            selected = config
        else:
            model = model_file(config.model_path(model_arg))
            selected = config.for_model(model)
        for task in tasks:
            try:
                base = cli_module.source_id(task.source)
                try:
                    task.sid = cli_module.song_id(
                        base, task.difficulty, model, selected
                    )
                except TypeError:
                    task.sid = cli_module.song_id(base, task.difficulty, model)
            except Exception:  # noqa: BLE001
                task.sid = None
    except Exception:  # noqa: BLE001
        for task in tasks:
            task.sid = None


def output_paths(task: Task, ctx: Context) -> tuple[list[Path], Path | None]:
    if not task.sid:
        raise TaskError("尚未解析曲目 ID")
    suffix = clip_suffix(ctx.args.start, ctx.args.seconds)
    native = "-native" if ctx.args.native else ""
    if ctx.args.format == "video":
        return [ctx.output_dir / f"{task.sid}{native}{suffix}.mp4"], None
    if task.sid.endswith("-chart") and ctx.layer == "chart":
        tag = "-native" if ctx.args.native else ""
        prefix = ctx.output_dir / f"{task.sid}{tag}{suffix}"
    else:
        variant = "native-" if ctx.args.native else ""
        prefix = ctx.output_dir / f"{task.sid}-{variant}{ctx.layer}{suffix}"
    if ctx.args.format == "mp4-pair":
        return [Path(f"{prefix}-color.mp4"), Path(f"{prefix}-mask.mp4")], prefix
    if ctx.args.format == "webm":
        return [Path(f"{prefix}.webm")], prefix
    return [
        Path(f"{prefix}.webm"),
        Path(f"{prefix}-color.mp4"),
        Path(f"{prefix}-mask.mp4"),
    ], prefix


def assign_outputs(task: Task, ctx: Context) -> None:
    task.outputs, task.prefix = output_paths(task, ctx)


def outputs_exist(task: Task) -> bool:
    return bool(task.outputs) and all(
        path.is_file() and path.stat().st_size > 0 for path in task.outputs
    )


def plan_input_file(task: Task, ctx: Context, total: int) -> Path | None:
    if ctx.plan_in is None:
        return None
    if ctx.plan_in.is_file():
        if total != 1:
            raise TaskError("多个任务时 --plan-in 必须提供目录")
        return ctx.plan_in
    names: list[str] = []
    if task.sid:
        names.append(f"{task.sid}.json")
    names.append(f"{task.source.stem}-d{task.difficulty}.json")
    for name in names:
        candidate = ctx.plan_in / name
        if candidate.is_file():
            return candidate
    raise TaskError(f"找不到手序文件: {ctx.plan_in} 下需要 {' 或 '.join(names)}")


def plan_output_file(task: Task, ctx: Context, total: int) -> Path | None:
    if ctx.plan_out is None:
        return None
    if ctx.plan_out.suffix.lower() == ".json" and total == 1:
        return ctx.plan_out
    name = (
        f"{task.sid}.json"
        if task.sid
        else f"{task.source.stem}-d{task.difficulty}.json"
    )
    return ctx.plan_out / name


def generate_command(task: Task, ctx: Context, total: int) -> list[str]:
    action = "generate" if ctx.mode == "full" else "chart"
    cmd = [
        "uv",
        "run",
        "maimai",
        "--config",
        str(ctx.config_path),
        action,
        str(task.source),
        "-d",
        str(task.difficulty),
    ]
    if ctx.mode == "full" and ctx.model_arg:
        cmd.extend(["--model", ctx.model_arg])
    if ctx.args.note_speed is not None:
        cmd.extend(["--note-speed", str(ctx.args.note_speed)])
    if ctx.args.note_size is not None:
        cmd.extend(["--note-size", str(ctx.args.note_size)])
    if ctx.mode == "full":
        plan_in = plan_input_file(task, ctx, total)
        plan_out = plan_output_file(task, ctx, total)
        if plan_in is not None:
            cmd.extend(["--plan-in", str(plan_in)])
        if plan_out is not None:
            cmd.extend(["--plan-out", str(plan_out)])
        if ctx.args.max_attempts is not None:
            cmd.extend(["--max-attempts", str(ctx.args.max_attempts)])
    return cmd


def export_command(task: Task, ctx: Context) -> list[str]:
    if not task.sid:
        raise TaskError("尚未解析曲目 ID")
    if ctx.args.format == "video":
        output = task.outputs[0]
        cmd = [
            "uv",
            "run",
            "maimai",
            "video",
            task.sid,
            "-o",
            str(output),
            "--progress",
            ctx.args.progress,
        ]
    else:
        if task.prefix is None:
            raise TaskError("尚未解析输出前缀")
        cmd = [
            "uv",
            "run",
            "maimai",
            "alpha",
            task.sid,
            "--layer",
            ctx.layer,
            "--format",
            ctx.args.format,
            "-o",
            str(task.prefix),
            "--progress",
            ctx.args.progress,
        ]
    if ctx.args.native:
        cmd.append("--native")
    if ctx.args.start is not None:
        cmd.extend(["--start", str(ctx.args.start)])
    if ctx.args.seconds is not None:
        cmd.extend(["--seconds", str(ctx.args.seconds)])
    if ctx.args.keep_cache:
        cmd.append("--keep-cache")
    if ctx.args.render_jobs is not None:
        cmd.extend(["-j", str(ctx.args.render_jobs)])
    if ctx.args.chunk_seconds is not None:
        cmd.extend(["--chunk-seconds", str(ctx.args.chunk_seconds)])
    return cmd


def run_command(
    cmd: list[str],
    ctx: Context,
    log_path: Path,
    label: str,
    console: Console,
) -> tuple[int, str]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8", errors="replace") as log:
        log.write("$ " + shlex.join(cmd) + "\n")
        log.flush()
        try:
            process = subprocess.Popen(
                cmd,
                cwd=ROOT,
                env=ctx.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                bufsize=1,
            )
        except OSError as exc:
            raise TaskError(f"无法执行命令 {cmd[0]}: {exc}") from exc
        output: list[str] = []
        assert process.stdout is not None
        for line in process.stdout:
            output.append(line)
            log.write(line)
            log.flush()
            console.child(label, line)
        return process.wait(), "".join(output)


def task_label(task: Task) -> str:
    return f"{task.source.stem} d{task.difficulty}"


def task_entry(task: Task, ctx: Context) -> dict:
    return {
        "source": str(task.source),
        "difficulty": task.difficulty,
        "difficulty_name": task.difficulty_name,
        "chart_level": task.level_text,
        "sid": task.sid,
        "mode": ctx.mode,
        "format": ctx.args.format,
        "layer": ctx.layer,
        "start": ctx.args.start,
        "seconds": ctx.args.seconds,
        "native": ctx.args.native,
        "model": ctx.model_arg,
        "config": str(ctx.config_path),
        "status": task.status,
        "outputs": [str(path) for path in task.outputs],
        "log": str(task.log) if task.log else None,
        "error": task.error,
        "commands": task.commands,
    }


def generate_task(task: Task, ctx: Context, total: int, console: Console) -> None:
    if task.log is None:
        raise TaskError("缺少日志路径")
    task.commands = []
    cmd = generate_command(task, ctx, total)
    task.commands.append(shlex.join(cmd))
    if ctx.plan_out is not None and ctx.mode == "full":
        plan_out = plan_output_file(task, ctx, total)
        if plan_out is not None:
            plan_out.parent.mkdir(parents=True, exist_ok=True)
    rc, output = run_command(cmd, ctx, task.log, task_label(task), console)
    if rc != 0:
        raise TaskError(f"生成失败（退出码 {rc}），详见 {task.log}")
    matches = list(SID_RE.finditer(output))
    if not matches:
        raise TaskError(f"无法从生成输出解析曲目 ID，详见 {task.log}")
    task.sid = matches[-1].group(1)
    assign_outputs(task, ctx)


def render_task(task: Task, ctx: Context, console: Console) -> None:
    if task.log is None:
        raise TaskError("缺少日志路径")
    cmd = export_command(task, ctx)
    task.commands.append(shlex.join(cmd))
    rc, _output = run_command(cmd, ctx, task.log, task_label(task), console)
    if rc != 0:
        raise TaskError(f"导出失败（退出码 {rc}），详见 {task.log}")
    if not outputs_exist(task):
        raise TaskError(f"导出后找不到完整输出文件: {[str(p) for p in task.outputs]}")


def validate_options(args: argparse.Namespace) -> tuple[str, str | None]:
    if args.model_config is not None:
        raise ScriptError(
            "--model-config 尚未实现；当前请使用 --config 和 config.yml 中的 arm_profiles"
        )
    if args.mode == "full" and args.no_motion:
        raise ScriptError("--mode full 与 --no-motion 冲突")
    mode = args.mode or ("chart" if args.no_motion else "full")
    if args.format == "video" and args.layer is not None:
        raise ScriptError("--layer 仅在 --format mp4-pair/webm/both 时有效")
    if mode == "chart" and args.layer not in (None, "chart"):
        raise ScriptError("--mode chart 时 --layer 只能为 chart")
    layer = (
        None
        if args.format == "video"
        else (args.layer or ("chart" if mode == "chart" else "model"))
    )
    if mode == "chart" and (args.plan_in is not None or args.plan_out is not None):
        raise ScriptError("--mode chart 不支持 --plan-in/--plan-out")
    return mode, layer


def ensure_tools() -> None:
    for tool in ("uv", "node", "ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise ScriptError(f"缺少命令: {tool}")


def resolve_chrome_arg(value: str | None) -> Path | None:
    if value is None:
        return None
    path = Path(value).expanduser()
    candidate = path if path.is_absolute() else ORIG_CWD / path
    if candidate.is_file():
        return candidate.resolve()
    found = shutil.which(value)
    if found:
        return Path(found).resolve()
    raise ScriptError(f"找不到 Chrome 可执行文件: {value}")


def find_chrome_path() -> Path | None:
    env_chrome = os.environ.get("CHROME")
    if env_chrome:
        path = Path(env_chrome).expanduser()
        if path.is_file():
            return path.resolve()
        found = shutil.which(env_chrome)
        if found:
            return Path(found).resolve()
    candidates: list[Path] = []
    browsers = Path.home() / ".agent-browser" / "browsers"
    if browsers.is_dir():
        candidates.extend(sorted(browsers.glob("*/chrome"), reverse=True))
    candidates.extend([Path("/usr/bin/chromium"), Path("/usr/bin/google-chrome")])
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate.resolve()
    return None


@contextmanager
def launch_environment(args: argparse.Namespace):
    env = os.environ.copy()
    chrome = resolve_chrome_arg(args.chrome) if args.chrome else None
    if args.gpu == "auto":
        if chrome is not None:
            env["CHROME"] = str(chrome)
        yield env
        return
    base = chrome or find_chrome_path()
    if base is None:
        raise ScriptError(
            f"--gpu {args.gpu} 需要指定 Chrome 路径（--chrome 或 CHROME 环境变量）"
        )
    with tempfile.TemporaryDirectory(prefix="maimai-render-") as temp:
        wrapper = Path(temp) / "chrome-wrapper.sh"
        quoted = shlex.quote(str(base))
        if args.gpu == "off":
            content = (
                "#!/bin/sh\n"
                "export LIBGL_ALWAYS_SOFTWARE=1\n"
                "export GALLIUM_DRIVER=llvmpipe\n"
                f"exec {quoted} --use-gl=angle --use-angle=swiftshader "
                '--enable-unsafe-swiftshader "$@"\n'
            )
        else:
            content = (
                "#!/bin/sh\n"
                "export LIBGL_ALWAYS_SOFTWARE=0\n"
                f"exec {quoted} --ignore-gpu-blocklist "
                '--enable-gpu-rasterization "$@"\n'
            )
        wrapper.write_text(content, encoding="utf-8")
        wrapper.chmod(0o755)
        env["CHROME"] = str(wrapper)
        yield env


def dry_run(
    tasks: list[Task],
    errors: list[dict],
    ctx: Context,
    console: Console,
) -> int:
    for error in errors:
        console.err(f"源失败: {error['source']}: {error['error']}")
    for task in tasks:
        console.out(
            f"[任务 {task.index + 1}/{len(tasks)}] {task.source.name} "
            f"d{task.difficulty} ({task.difficulty_name}) "
            f"mode={ctx.mode} format={ctx.args.format}"
            + (f" layer={ctx.layer}" if ctx.layer else "")
        )
        if task.sid:
            assign_outputs(task, ctx)
            if outputs_exist(task) and not ctx.args.force:
                console.out(
                    f"  将跳过（输出已存在）: "
                    f"{', '.join(str(path) for path in task.outputs)}"
                )
                continue
        if task.sid:
            console.out(f"  sid: {task.sid}")
        if task.log is not None:
            console.out(f"  日志: {task.log}")
        try:
            cmd = generate_command(task, ctx, len(tasks))
            console.out("  生成: " + shlex.join(cmd))
        except TaskError as exc:
            console.err(f"  生成配置错误: {exc}")
        if task.sid:
            try:
                console.out("  导出: " + shlex.join(export_command(task, ctx)))
                console.out(f"  输出: {', '.join(str(path) for path in task.outputs)}")
            except TaskError as exc:
                console.err(f"  导出配置错误: {exc}")
        else:
            console.out("  导出: sid 在生成完成后解析")
    return 1 if errors else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "难度名称: easy/basic/advanced/expert/master/remaster，"
            "也可直接用 maidata 的数字难度键或 all/highest。\n"
            "输出文件名以曲目 ID 为基础；--start/--seconds 仅允许单任务。"
        ),
    )
    parser.add_argument(
        "sources",
        nargs="*",
        help=".zip/.adx 文件或含 maidata.txt 的目录；默认 maimai-assets/adx/*.zip",
    )
    parser.add_argument(
        "-d",
        "--difficulty",
        action="append",
        metavar="NAME|N",
        help="难度名称或数字难度键，可重复或逗号分隔；默认 highest",
    )
    parser.add_argument(
        "--all-difficulties",
        action="store_true",
        help="处理每个源的全部可玩难度",
    )
    parser.add_argument(
        "--model",
        metavar="PATH|PRESET",
        help="模型目录、model3.json 或 config.yml 中的预设名",
    )
    parser.add_argument("--config", type=Path, help="config.yml 路径")
    parser.add_argument(
        "--model-config",
        type=Path,
        help="TODO：模型专属配置接口，当前未实现",
    )
    parser.add_argument(
        "--native",
        action="store_true",
        help="透传 video/alpha 的 --native（原生模型视图）",
    )
    parser.add_argument("--mode", choices=["full", "chart"], help="默认 full")
    parser.add_argument(
        "--no-motion",
        action="store_true",
        help="仅谱面预览，等价于 --mode chart",
    )
    parser.add_argument(
        "--format",
        choices=["video", "mp4-pair", "webm", "both"],
        default="video",
        help="video=完整成片；mp4-pair=透明双 MP4；默认 video",
    )
    parser.add_argument(
        "--layer",
        choices=["model", "overlay", "chart"],
        help="alpha 图层；full 默认 model，chart 强制 chart",
    )
    parser.add_argument("--start", type=non_negative_float, help="片段起始秒")
    parser.add_argument("--seconds", type=positive_float, help="片段持续秒数")
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        help="导出目录；默认 artifacts/videos/render",
    )
    parser.add_argument("--force", action="store_true", help="输出已存在也重新导出")
    parser.add_argument("--keep-cache", action="store_true", help="保留编码分段缓存")
    parser.add_argument(
        "--chunk-seconds", type=positive_int, help="透传 video/alpha 的分段秒数"
    )
    parser.add_argument(
        "--render-jobs",
        type=positive_int,
        help="单个视频内部的分段并发（透传 -j）",
    )
    parser.add_argument(
        "-j",
        "--jobs",
        type=positive_int,
        default=1,
        help="脚本层并行导出任务数，默认 1",
    )
    parser.add_argument(
        "--progress",
        choices=["auto", "plain", "off"],
        default="plain",
        help="透传 video/alpha 的进度输出，默认 plain",
    )
    parser.add_argument("--plan-in", type=Path, help="导入手序文件或目录")
    parser.add_argument(
        "--plan-out",
        type=Path,
        help="保存手序文件（单任务）或目录（多任务）",
    )
    parser.add_argument("--max-attempts", type=positive_int, help="生成最大尝试次数")
    parser.add_argument("--chrome", metavar="PATH", help="Chrome 可执行文件或包装脚本")
    parser.add_argument(
        "--gpu",
        choices=["auto", "on", "off"],
        default="auto",
        help="auto 不改变现有行为；on/off 通过临时 wrapper 设置",
    )
    parser.add_argument("--note-speed", type=float, help="透传音符流速")
    parser.add_argument("--note-size", type=float, help="透传音符大小倍率")
    parser.add_argument("--dry-run", action="store_true", help="只打印任务与命令")
    parser.add_argument(
        "--fail-fast", action="store_true", help="首个失败后停止后续任务"
    )
    parser.add_argument("--manifest", type=Path, help="清单路径")
    parser.add_argument("--log-dir", type=Path, help="日志目录")
    return parser


def run(args: argparse.Namespace) -> int:
    console = Console()
    mode, layer = validate_options(args)

    config_path = user_path(args.config) if args.config else DEFAULT_CONFIG.resolve()
    if not config_path.is_file():
        raise ScriptError(f"找不到配置文件: {config_path}")
    output_dir = (
        user_path(args.output_dir) if args.output_dir else DEFAULT_OUTPUT_DIR.resolve()
    )
    log_dir = user_path(args.log_dir) if args.log_dir else output_dir / "logs"
    manifest_path = (
        user_path(args.manifest) if args.manifest else output_dir / "manifest.json"
    )
    assert_writable(output_dir, "--output-dir")
    assert_writable(log_dir, "--log-dir")
    assert_writable(manifest_path, "--manifest")
    if output_dir.exists() and not output_dir.is_dir():
        raise ScriptError(f"--output-dir 不是目录: {output_dir}")
    if log_dir.exists() and not log_dir.is_dir():
        raise ScriptError(f"--log-dir 不是目录: {log_dir}")
    if manifest_path.exists() and manifest_path.is_dir():
        raise ScriptError(f"--manifest 不是文件: {manifest_path}")

    model_arg = resolve_model_arg(args.model)
    specs = parse_difficulty_spec(args.difficulty, args.all_difficulties)
    sources = discover_sources(args.sources)
    tasks, source_errors = expand_tasks(sources, specs)

    plan_in = user_path(args.plan_in) if args.plan_in else None
    plan_out = user_path(args.plan_out) if args.plan_out else None
    if plan_in is not None and not plan_in.exists():
        raise ScriptError(f"找不到 --plan-in: {plan_in}")
    if plan_in is not None and plan_in.is_file() and len(tasks) != 1:
        raise ScriptError("多个任务时 --plan-in 必须是目录")
    if plan_out is not None:
        assert_writable(plan_out, "--plan-out")
        if plan_out.exists() and plan_out.is_file():
            if plan_out.suffix.lower() != ".json":
                raise ScriptError("--plan-out 必须是目录或单任务的 .json 文件")
            if len(tasks) != 1:
                raise ScriptError("多个任务时 --plan-out 必须是目录")
        elif len(tasks) != 1 and plan_out.suffix.lower() == ".json":
            raise ScriptError("多个任务时 --plan-out 必须是目录")

    if (args.start is not None or args.seconds is not None) and (
        len(tasks) != 1 or source_errors
    ):
        raise ScriptError(
            "--start/--seconds 仅支持解析后恰好一个导出任务；"
            f"当前有 {len(tasks)} 个任务、{len(source_errors)} 个源错误"
        )

    ctx = Context(
        args=args,
        mode=mode,
        layer=layer,
        config_path=config_path,
        model_arg=model_arg,
        output_dir=output_dir,
        log_dir=log_dir,
        manifest_path=manifest_path,
        plan_in=plan_in,
        plan_out=plan_out,
    )

    os.chdir(ROOT)
    predict_sids(tasks, mode, config_path, model_arg)
    for task in tasks:
        if task.sid:
            assign_outputs(task, ctx)
    if args.dry_run:
        for task in tasks:
            if task.log is None:
                task.log = log_dir / f"{task.index + 1:02d}-{log_slug(task)}.log"
        return dry_run(tasks, source_errors, ctx, console)

    if not tasks:
        for error in source_errors:
            console.err(f"源失败: {error['source']}: {error['error']}")
        console.err("没有可执行的导出任务")
        return 1

    ensure_tools()
    output_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    manifest = ManifestWriter(manifest_path)
    for index, error in enumerate(source_errors):
        manifest.set(("error", index), error)

    # 检查不同源/难度是否意外落到同一输出文件。
    seen_outputs: dict[Path, Task] = {}
    for task in tasks:
        for output in task.outputs:
            previous = seen_outputs.get(output)
            if previous is not None and previous is not task:
                raise ScriptError(
                    f"输出路径冲突: {output} 同时属于 {previous.source} 和 {task.source}"
                )
            seen_outputs[output] = task

    failures = 0
    skipped = 0
    succeeded = 0
    cancelled = 0
    pending_generate: list[Task] = []
    ready: list[Task] = []

    try:
        with launch_environment(args) as env:
            ctx.env = env
            for task in tasks:
                task.log = log_dir / f"{task.index + 1:02d}-{log_slug(task)}.log"
                if task.sid and outputs_exist(task) and not args.force:
                    task.status = "skipped"
                    skipped += 1
                    console.out(
                        f"跳过（已存在）: {', '.join(str(p) for p in task.outputs)}"
                    )
                    manifest.set(("task", task.index), task_entry(task, ctx))
                else:
                    pending_generate.append(task)

            stop = bool(source_errors and args.fail_fast)
            for task in pending_generate:
                if stop:
                    task.status = "cancelled"
                    cancelled += 1
                    manifest.set(("task", task.index), task_entry(task, ctx))
                    continue
                assert task.log is not None
                task.log.write_text("", encoding="utf-8")
                console.out(
                    f"[任务 {task.index + 1}/{len(tasks)}] "
                    f"{task.source.name} d{task.difficulty} "
                    f"生成 {ctx.mode}"
                )
                try:
                    generate_task(task, ctx, len(tasks), console)
                    if outputs_exist(task) and not args.force:
                        task.status = "skipped"
                        skipped += 1
                        console.out(
                            f"跳过（已存在）: {', '.join(str(p) for p in task.outputs)}"
                        )
                    else:
                        task.status = "ready"
                        ready.append(task)
                except (TaskError, ScriptError) as exc:
                    task.status = "failed"
                    task.error = str(exc)
                    failures += 1
                    console.err(f"失败: {task_label(task)}: {exc}")
                    if args.fail_fast:
                        stop = True
                manifest.set(("task", task.index), task_entry(task, ctx))

            jobs = 1 if args.fail_fast else args.jobs
            if jobs <= 1 or len(ready) <= 1:
                for task in ready:
                    if stop:
                        task.status = "cancelled"
                        cancelled += 1
                        manifest.set(("task", task.index), task_entry(task, ctx))
                        continue
                    console.out(
                        f"[任务 {task.index + 1}/{len(tasks)}] "
                        f"{task.source.name} d{task.difficulty} 导出 {args.format}"
                    )
                    try:
                        render_task(task, ctx, console)
                        task.status = "success"
                        succeeded += 1
                    except (TaskError, ScriptError) as exc:
                        task.status = "failed"
                        task.error = str(exc)
                        failures += 1
                        console.err(f"失败: {task_label(task)}: {exc}")
                        if args.fail_fast:
                            stop = True
                    manifest.set(("task", task.index), task_entry(task, ctx))
            else:
                with ThreadPoolExecutor(max_workers=jobs) as pool:
                    futures = {}
                    for task in ready:
                        console.out(
                            f"[任务 {task.index + 1}/{len(tasks)}] "
                            f"{task.source.name} d{task.difficulty} "
                            f"导出 {args.format}"
                        )
                        futures[pool.submit(render_task, task, ctx, console)] = task
                    for future in as_completed(futures):
                        task = futures[future]
                        try:
                            future.result()
                            task.status = "success"
                            succeeded += 1
                        except (TaskError, ScriptError) as exc:
                            task.status = "failed"
                            task.error = str(exc)
                            failures += 1
                            console.err(f"失败: {task_label(task)}: {exc}")
                        manifest.set(("task", task.index), task_entry(task, ctx))
    except KeyboardInterrupt:
        console.err("已中断导出；已生成分段缓存可在相同参数下复用。")
        return 130

    console.out(
        f"完成。成功: {succeeded}，跳过: {skipped}，失败: {failures}，"
        f"取消: {cancelled}；清单: {manifest_path}"
    )
    if failures or source_errors:
        failed_names = [
            str(task.source) for task in tasks if task.status == "failed"
        ] + [str(error["source"]) for error in source_errors]
        if failed_names:
            console.err("失败源/任务: " + ", ".join(failed_names))
        return 1
    return 0


def log_slug(task: Task) -> str:
    raw = f"{task.source.stem}-d{task.difficulty}"
    return re.sub(r"[^\w.-]+", "_", raw).strip("._") or "task"


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except ScriptError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
