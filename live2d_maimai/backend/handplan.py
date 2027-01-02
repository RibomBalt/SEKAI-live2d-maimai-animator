"""Portable score decisions between the scheduler and the pose solver."""

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .phrasing import RAILS, beat, meeting, shift, windows
from .strokes import designs


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Selection(Strict):
    index: int = Field(ge=0)
    # Only hand and stroke_start are locks. The others identify the
    # score row, or describe automatically derived contacts.
    hand: Literal["R", "L", "both"] | None = None
    stroke_start: float | None = None
    time: float | None = None
    kind: str | None = None
    token: str | None = None
    end: float | None = None
    head: float | None = None
    branch: int | None = None
    lane: int | None = None
    info: dict | None = None


class HandPlan(Strict):
    version: Literal[1] = 1
    chart_sha256: str | None = None
    title: str | None = None
    difficulty: int | None = None
    notes: list[Selection]


@dataclass
class Locks:
    hands: dict[int, int] = field(default_factory=dict)
    starts: dict[float, float] = field(default_factory=dict)
    extra: list[tuple[float, float]] = field(default_factory=list)


def identity(notes):
    encoded = json.dumps(
        [n.export() for n in notes], ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def rows(notes):
    counts = Counter()
    for i, n in enumerate(notes):
        row = {"index": i, "time": round(n.start, 9), "token": n.token, "kind": n.kind}
        if n.end > n.start:
            row["end"] = round(n.end, 9)
        if n.kind in RAILS:
            group = n.token, beat(n.head), n.lane
            counts[group] += 1
            row.update(head=round(n.head, 9), branch=counts[group])
            if n.kind == "wifi":
                row["lane"] = n.lane
        yield row


def label(notes, i):
    n = notes[i]
    return f"#{i} {n.start:.6f}s {n.token} ({n.kind})"


def template(notes, meta):
    """Allow a first edit even when no complete automatic routing exists."""
    return {
        "version": 1,
        "chart_sha256": identity(notes),
        "title": meta.get("title", ""),
        "difficulty": meta["difficulty"],
        "notes": list(rows(notes)),
    }


def validate_delay(notes, t, delay, config, traces):
    group = [n for n in notes if n.kind in RAILS and beat(n.start) == t]
    if not group:
        raise ValueError(f"{t:.7f}s 没有启动的滑轨")
    if not delay:
        return
    if config.get("slide_mode") != "adaptive":
        raise ValueError("follow 模式下须在谱面启动时刻开始划动")
    if (
        not isfinite(delay)
        or delay < 0
        or any(n.start + delay >= n.end - 1e-7 for n in group)
    ):
        raise ValueError(
            f"实际起划须在 {t:.7f}s 至 {min(n.end for n in group):.7f}s 之间，且早于终点"
        )
    if any(
        t < beat(n.start) <= beat(t + delay) for n in notes if n.kind in RAILS
    ) and delay not in windows(notes, config.get("slide_mode")).get(t, ()):
        raise ValueError("起划时间越过下一组滑轨启动点")
    for n in group:
        if tr := traces.get(id(n)):
            if tr.relay:
                raise ValueError("分手接力的滑轨须保留起划时间和中途换手窗口")
            if tr.shared and tr.fixed_clock:
                raise ValueError("共用一只手的重合滑轨须保留各自的起点")
            if tr.sensors:
                raise ValueError("沿轨 TOUCH 的滑轨须保留传感器时钟")
            if tr.partner and beat(tr.partner.start) != t:
                raise ValueError("异时启动的配对滑轨须保留各自的起点")


def launches(notes, config, extra=()):
    """Only extend the verifier's search space. Never assume a hand or a hit."""
    variants = windows(notes, config.get("slide_mode", "follow"))
    if extra:
        traces = designs(notes, config)
        for t, delay in extra:
            validate_delay(notes, t, delay, config, traces)
            if delay and delay not in variants.get(t, ()):
                variants.setdefault(t, []).append(delay)
    return variants


def load(path, notes, meta, config):
    try:
        plan = HandPlan.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as error:
        raise ValueError(f"无法读取手序 {path}，{error}") from error
    if plan.difficulty is not None and plan.difficulty != meta["difficulty"]:
        raise ValueError(
            f"手序难度 {plan.difficulty} 与谱面难度 {meta['difficulty']} 不同"
        )
    if plan.chart_sha256 is not None and plan.chart_sha256 != identity(notes):
        raise ValueError("手序中的 chart_sha256 与当前谱面不符")
    keys = list(rows(notes))
    seen = set()
    owners = {}
    locks = Locks()
    for row in plan.notes:
        i = row.index
        if i >= len(notes):
            raise ValueError(f"手序 #{i} 超出谱面范围")
        tag = label(notes, i)
        if i in seen:
            raise ValueError(f"{tag} 重复的音符序号")
        seen.add(i)
        n = notes[i]
        for key in ("time", "kind", "token", "head", "end", "lane", "branch"):
            actual = getattr(row, key)
            expected = keys[i].get(key)
            if actual is not None and actual != expected:
                if isinstance(expected, float) and abs(actual - expected) < 1e-6:
                    continue
                raise ValueError(f"{tag} 的 {key} 与谱面不符，应为 {expected}")
        if row.hand:
            center = n.kind == "wifi" and not n.lane
            if center != (row.hand == "both"):
                raise ValueError(
                    f"{tag} 只有 WiFi 中线使用 both，外侧轨和普通音符使用 R 或 L"
                )
            if not center:
                locks.hands[i] = "RL".index(row.hand)
        if row.stroke_start is not None:
            if n.kind not in RAILS:
                raise ValueError(f"{tag} 只有 slide 和 wifi 可以指定 stroke_start")
            launch = beat(n.start)
            delay = beat(row.stroke_start - n.start)
            if launch in owners and locks.starts[launch] != delay:
                raise ValueError(
                    f"{tag} 与 {label(notes, owners[launch])} 同时启动，须使用同一划动延迟"
                )
            locks.starts[launch] = delay
            owners[launch] = i
    traces = designs(notes, config) if any(locks.starts.values()) else {}
    automatic = windows(notes, config.get("slide_mode", "follow"))
    for t, delay in locks.starts.items():
        try:
            validate_delay(notes, t, delay, config, traces)
        except ValueError as error:
            raise ValueError(f"{label(notes, owners[t])} {error}") from error
        if delay and delay not in automatic.get(t, ()):
            locks.extra.append((t, delay))
        if delay and locks.starts.get(beat(t + delay)):
            raise ValueError(
                f"{label(notes, owners[t])} 已与下一组同时起划，下一组须保留原时刻"
            )
    return locks


def write(path, plan):
    """One event per line for editing and diffs. Publish only complete files."""

    def encode(value):
        return json.dumps(value, ensure_ascii=False, allow_nan=False)

    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as folder:
        candidate = Path(folder) / "plan.json"
        with candidate.open("w", encoding="utf-8") as out:
            out.write("{\n")
            for key, value in plan.items():
                if key != "notes":
                    out.write(f"  {encode(key)}: {encode(value)},\n")
            out.write('  "notes": [\n    ')
            out.write(",\n    ".join(map(encode, plan["notes"])))
            out.write("\n  ]\n}\n")
        candidate.replace(path)


def describe(notes, meta, arms, timing):
    """Record decisions from actual routed source indices, before any IK."""
    owners = defaultdict(list)
    for h, tasks in zip("RL", arms):
        for q in tasks:
            for i in q.events:
                owners[i].append((h, q))

    delays = dict(timing)
    runs = defaultdict(list)
    for n in notes:
        if n.kind in RAILS and (n.kind != "wifi" or n.lane):
            t = beat(n.start)
            runs[t].append(shift(n, delays.get(t, 0)))
    meetings = {t: meeting(group) for t, group in runs.items()}
    plan = template(notes, meta)
    for i, (n, row) in enumerate(zip(notes, plan["notes"])):
        if n.kind in RAILS:
            start = n.start + delays.get(beat(n.start), 0)
            row["stroke_start"] = round(start, 9)
        if n.kind == "wifi" and not n.lane:
            row["hand"] = "both"
            continue
        if not owners[i]:
            raise ValueError(f"手序未覆盖 {label(notes, i)}")
        owners[i].sort(key=lambda item: item[1].start)
        side, q = owners[i][0]
        row["hand"] = side
        if n.kind in RAILS:
            spans = []
            hand = side
            for j, (owner, task) in enumerate(owners[i]):
                if task.relay:
                    hand = owner
                if task.exchange:
                    hand = "L" if hand == "R" else "R"
                cuts = [a for a, *_ in task.ownership[1:]]
                if not task.ownership and (swap := meetings.get(beat(n.start))):
                    cuts = [swap]
                # A branch can join or leave a longer shared stroke.
                begin = max(task.start, n.start)
                # After a crossing the starting hand may finish the other
                # branch. Keep this note's own release, down to simai
                # decimal precision, including a shorter shared prefix.
                release = n.end if j == len(owners[i]) - 1 else task.end
                for end in [*cuts, release]:
                    spans.append([round(begin, 9), round(end, 9), hand])
                    if end != task.end:
                        hand = "L" if hand == "R" else "R"
                    begin = end
            row["info"] = {"passes": spans}
            shared = [j for j in q.events if notes[j].kind in RAILS]
            if len(shared) > 1:
                row["info"]["shared"] = sorted(shared)
        else:
            # Individual hits in a fast sweep have their own clocks.
            # One continuous rail may cover several sensor times.
            hit = q.start if q.start == q.end else n.start
            row["info"] = {"hit": round(hit, 9)}
            for idx, tick, rail in q.sensor_hits:
                if i == idx:
                    row["info"] = {"hit": round(tick, 9)}
                    if rail is not None:
                        row["info"]["on_slide"] = rail
                    elif q.note.kind == "touch_group":
                        row["info"]["group"] = "full_panel"
            if n.kind == "hold" and q.end < n.end - 1e-6:
                row["info"]["release"] = round(q.end, 9)
            if q.pad or q.sweep_pad:
                row["info"]["pad"] = q.pad or q.sweep_pad
    return plan
