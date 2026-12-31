"""Build a reader-facing summary only from measured playback and video data."""

import csv
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import median

from .config import Config, model_folder


def digest(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def measured(root):
    for path in sorted((root / "evidence").glob("*/report.json")):
        row = json.loads(path.read_text())
        song = row["song"]
        motion = root / f"{song}.motion3.json"
        chart = root / f"{song}.chart.json"
        if (
            song == path.parent.name
            and motion.is_file()
            and digest(motion) == row["motion_sha256"]
            and (not chart.exists() or digest(chart) == row["chart_sha256"])
        ):
            yield row


def samples(root, song):
    folder = f"evidence/{song}"
    images = []
    for shot in ("wifi", "slide", "hold", "end"):
        if (root / folder / f"{shot}.jpg").exists():
            images.append(f"[叠加]({folder}/{shot}.jpg)")
            break
    if (root / folder / "chart.jpg").exists():
        images.append(f"[谱面]({folder}/chart.jpg)")
    return " · ".join(images)


def playback(rows, root):
    total = sum(r["contacts"] for r in rows)
    misses = sum(len(r["misses"]) for r in rows)
    credits = sum(len(r.get("group_credits", [])) for r in rows)
    releases = [h for r in rows for h in r.get("early_releases", [])]
    over = sum(r["over_8ms"] for r in rows)
    fixed = sum(len(r["frame60_misses"]) for r in rows)
    bound = sum(b["min_misses"] for r in rows for b in r["frame60_bounds"])
    guarded = [
        b.get("min_misses_preserving_buttons")
        for r in rows
        for b in r["frame60_bounds"]
    ]
    fixed_note = ""
    if (
        guarded
        and None not in guarded
        and sum(guarded) > bound
        and not any(
            d["kind"] in ("tap", "star") for r in rows for d in r["frame60_misses"]
        )
    ):
        fixed_note = f"若要求远离触摸组的实体按键也都在固定帧上命中，漏采下限为 {sum(guarded)} 个。"
    outer_only = sum(g["outer_only_misses"] for r in rows for g in r.get("jacks", []))
    retimed = sum(len(r["retimed"]) for r in rows)
    follow = sum(len(r["follow_misses"]) for r in rows)
    trills = sum(len(r["trills"]) for r in rows)
    alternated = sum(r["alternated"] for r in rows)
    passed = sum(r["passed"] for r in rows)
    peak = max(r["position_px"]["maximum"] for r in rows)
    late = max(r["timing_ms"]["maximum"] for r in rows)
    if credits:
        position = (
            f"其中 {total - misses - credits:,} 个直接命中，{credits:,} 个由同组触点计入。"
            "组判保留原始掌面间隙，表中的 25 px 表示超出 24 px 搜索范围。"
        )
    else:
        position = f"全部直接测量，最大位置误差 **{peak:.3f} px**。"
    yield from [
        (
            f"Chrome 运行 Cubism Core 并用 WebGL 2 回放。{passed} / {len(rows)} 份动作通过默认检查。"
            f"计入帧间扫键、掌面覆盖、内外键纵连、WiFi 双手展开、错位、留尾和交汇处换手后，**{total - misses:,} / {total:,} 个接触命中**。"
            f"{position}最大时间偏差 **{late:.3f} ms**，其中 {over} 个接触超过 8 ms 的目标。"
        ),
        "",
        *(
            [
                (
                    "- **整屏 TOUCH**　同拍的 B、D、E 各八点和中央 C 组成完整的 25 点阵。"
                    "两掌都完成规划的扫动、每点都有实测样本且至少 13 点直接命中时，才计入其余点。"
                    "固定帧漏采仍逐个触点统计。"
                )
            ]
            if credits
            else []
        ),
        *(
            [
                (
                    f"- **提前松手**　{len(releases)} 条普通 HOLD 使用尾段候补，最短保持比例 "
                    f"{min(h['retained_fraction'] for h in releases):.2%}，"
                    f"最多提前 {max(h['end'] - h['release'] for h in releases) * 1000:.2f} ms。"
                    "TOUCH-HOLD 全程检查。"
                )
            ]
            if releases
            else []
        ),
        *(
            [
                f"- **内外键纵连**　同号内屏 A 区和外键均可计分。若固定要求外键中心，{outer_only} 次内屏击打超出 24 px。"
            ]
            if outer_only
            else []
        ),
        f"- **快速交互**　共识别 {trills} 个快速往返三连击，其中 {alternated} 个使用左右手交替。长交互中的三连击允许重叠。",
        f"- **星星错位**　{retimed} 条轨迹推迟起划，保留完整路径和终点时刻。若按原谱滑轨时钟逐时检查，{follow} 条轨迹超出 24 px。起划延迟单列，未并入击打时间误差。",
        f"- **帧间扫键**　仅看 60 FPS 视频帧会漏采 {fixed} 个接触。单独按两处手部触点、24 px 容差和单帧最多移动一个相邻键弦长估算，至少 {bound} 个接触无法在固定帧上同时满足条件。{fixed_note}",
        "",
        (
            "以上是本工具的判定结果。目标轨迹与时间窗取自谱面，实际手序和误差从磁盘动作回放测得。街机未参与计分。"
            "详见[方法与复现命令](../README.md)。"
        ),
        "",
        "## 命中与覆盖",
        "",
        (
            "瞬时击打允许偏差 ±1 帧。保持按 240 Hz 检查，滑轨按 480 Hz 检查，另含每个折点及首尾。"
            "保持和每段滑轨固定用手，分掌交汇处可换手，长星休息段保留原断点。WiFi 两边各计一条，中线误差仅作诊断。位置按采样点统计，时间按接触统计。"
        ),
        "",
        "| 动作 | 接触 | 命中率 | 位置 P95 / 最大 (px) | 最大时间偏差 (ms) | 超过 8 ms | 固定帧漏采 | 报告 | 截图 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for r in rows:
        s = r["song"]
        yield (
            f"| [{s}]({s}.motion3.json) | {r['contacts']:,} | {r['coverage']:.2%} | "
            f"{r['position_px']['p95']:.3f} / {r['position_px']['maximum']:.3f} | "
            f"{r['timing_ms']['maximum']:.3f} | {r['over_8ms']} | {len(r['frame60_misses'])} | "
            f"[{'通过' if r['passed'] else '未通过'}](evidence/{s}/report.json) | {samples(root, s)} |"
        )

    if all(r.get("by_kind") for r in rows):
        yield from breakdown(rows)


def button_markers(rows):
    """Summarize the final mesh check, separately from the chart error."""
    groups = defaultdict(list)
    for row in rows:
        if check := row.get("buttons"):
            groups[check["mode"]].append(check)
    for mode, checks in sorted(groups.items()):
        hands = [h for check in checks for h in check["hands"]]
        vertices = "、".join(map(str, sorted({h["vertex"] for h in hands})))
        label = "中指指腹" if mode == "middle" else "掌心"
        yield (
            f"- {label}触键（顶点 {vertices}）共 {len(checks)} 份动作，"
            f"复查 {sum(h['checked'] for h in hands):,} / {sum(h['presses'] for h in hands):,} 段按键。"
            f"最终渲染顶点与控制点的最大差值为 {max(c['maximum_px'] for c in checks):.4f} px，"
            f"隐藏采样 {sum(c['hidden'] for c in checks):,} 个。"
        )
        spans = [p for h in hands if (p := h.get("palm_to_finger")) and p["samples"]]
        if spans:
            change = max(
                abs(p[key] / p["neutral_px"] - 1)
                for p in spans
                for key in ("minimum_px", "maximum_px")
            )
            yield (
                f"- 按键及触屏期间共 {sum(p['samples'] for p in spans):,} 个单手采样，"
                f"掌心至指腹间距 {min(p['minimum_px'] for p in spans):.2f}–"
                f"{max(p['maximum_px'] for p in spans):.2f} px。"
                f"相对各手放松时的最大变化为 {change:.2%}，验收上限为 4%。"
            )


def handplay(rows, root):
    """Explain physical contact and retain the centre-only diagnostics."""
    scores = [r for r in rows if "hand_states" in r]
    if not scores:
        return
    hits = [
        h for r in scores for g in r["touch_strokes"] if g["wide"] for h in g["hits"]
    ]
    pairs = [r["rail_overlap"] for r in scores if r["rail_overlap"].get("samples")]
    traces = [q for r in scores for q in r["palm_slides"]]
    gestures = [e for r in scores for e in r["hand_states"]["gestures"]]
    brushes = [q for r in scores for q in r.get("brushes", [])]
    on_slide = [h for h in hits if "on_slide" in h]
    yield from [
        "",
        "## 掌面覆盖与离屏动作",
        "",
        (
            "每只手在音频时间轴上单独记录离屏、触屏与敲击。用回放识别的触点反查手的状态，"
            "再检查休息手势的抬手深度、手型混合和恢复。星头和滑轨可由不同的手完成。"
        ),
        "",
        (
            "TAP、星头和 HOLD 按选定的指腹或掌心判定。宽 TOUCH 和分掌滑轨按每只手单独测量。"
            "在 1080p 画面取不透明度至少 50% 的手套像素，计算包住这些像素的凸包。"
            "同一只手的指缝计入掌面，内部记 0 px，外部量到边界。"
            "两手同时触屏时按原始像素检查重叠。另用当前控制点复测规划轨迹。"
        ),
        "",
        *button_markers(scores),
        (
            f"- 控制点偏差最大为 {max(r['control_px']['maximum'] for r in scores):.3f} px。"
            f"共检查 {len(hits)} 个宽 Touch 感应点，其中 {sum(h['center_px'] > 24 for h in hits)} 个距指定掌心超过 24 px。"
        ),
        *(
            [
                (
                    f"- {len(on_slide)} 个 TOUCH 由划轨手沿途处理。"
                    f"该手的最大掌面间隙为 {max(h['gap_px'] for h in on_slide):.3f} px，"
                    f"最大时间偏差为 {max(abs(h['hit'] - h['time']) for h in on_slide) * 1000:.3f} ms。"
                )
            ]
            if on_slide
            else []
        ),
        (
            f"- 分掌滑轨共检查 {sum(q['samples'] for q in pairs):,} 个时刻，"
            f"其中 {sum(q['overlap'] for q in pairs)} 个时刻两掌纹理重叠。此项限于分掌轨迹的实际划动区间。"
        ),
        (
            f"- {sum(bool(q['rest']) for q in traces)} 条长轨分为前划和补尾，双手空闲时插入 {len(gestures)} 次整理手套或擦汗动作。"
            f"{len(brushes)} 条已启动轨道被其他触屏动作提前划去一段。"
            f"越界或整条提前清除的记录有 {sum(len(r['hand_states']['early_clears']) for r in scores)} 条。"
        ),
        "",
        "| 动作 | 控制点最大偏差 (px) | 宽 Touch 数 | 分掌轨迹 | 留尾轨迹 | 提前消轨 | 双手状态 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for r in scores:
        wide = sum(len(t["hits"]) for t in r["touch_strokes"] if t["wide"])
        count = sum(t["paired"] for t in r["palm_slides"])
        split = sum(bool(t["rest"]) for t in r["palm_slides"])
        label = "通过" if r["hand_states"]["passed"] else "需复核"
        yield (
            f"| {r['song']} | {r['control_px']['maximum']:.3f} | {wide} | {count} | {split} | "
            f"{len(r.get('brushes', []))} | [{label}](evidence/{r['song']}/report.json) |"
        )
    for r in scores:
        song = r["song"]
        folder = root / "evidence" / song

        def current(name, row=r, path=folder):
            f = path / (name + ".json")
            if f.is_file():
                proof = json.loads(f.read_text())
                if proof.get("passed") and all(
                    proof.get(k) == row[k]
                    for k in ("chart_sha256", "motion_sha256", "song")
                ):
                    return proof

        if h := current("handplay"):
            pause = h["pause"]
            kind = "整理手套" if pause["gesture"] == "glove" else "擦汗"
            url = (
                f"http://127.0.0.1:4173/?song={song}&inspect=tail&t={pause['release']}"
            )
            yield ""
            yield f"### {song} 的长星"
            yield ""
            yield (
                f"[前划结束]({url})在 {pause['release']:.3f} 秒，补尾从 {pause['resume']:.3f} 秒开始。"
                f"两次划动间隔 {pause['resting_seconds']:.2f} 秒，断点相隔 {pause['restart_gap_px']:.3f} px。"
                f"[{kind}与补尾](evidence/{song}/tail.jpg) · [逐段实测](evidence/{song}/handplay.json)"
            )
            if h.get("transfers"):
                yield ""
                yield f"[双 V 换手与 Touch 分工](evidence/{song}/roles.jpg)　对离屏换位和接轨另取 {h['separation']['samples']} 个样本，掌面重叠 {h['separation']['overlap']} 次。"
                for t in h["transfers"]:
                    yield ""
                    yield (
                        f"- {t['head']:.2f} 秒双 V 的 {t['touch_frames']} 个触屏画面中，"
                        f"掌心横坐标反序 {t['crossed_frames']} 帧。随后 {t['touch_hand']} 接 Touch，"
                        f"星星起划附近单帧最大位移 {t['approach_peak_px_per_frame']:.2f} px。"
                    )
        if proof := current("wonders"):
            if not (folder / "wide-touch.jpg").is_file():
                continue
            yield ""
            yield (
                f"[宽 Touch](evidence/{song}/wide-touch.jpg) · [双扫与腰部动作](evidence/{song}/wheel.jpg) · "
                f"[机台投影记录](evidence/{song}/wonders.json)"
            )
            if proof.get("sleeve_drop") and (folder / "sleeves.jpg").is_file():
                yield ""
                yield f"[短投影下的袖子对照](evidence/{song}/sleeves.jpg)"


def breakdown(rows):
    yield from [
        "",
        "## 各类音符的实测误差",
        "",
        "| 判定类型 | 接触数 | 漏判 | 位置最大 (px) | 时间最大 (ms) | 超过 8 ms | 固定帧漏采 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for kind, title in (
        ("tap", "Tap"),
        ("hold", "Hold"),
        ("star", "星头"),
        ("slide", "滑轨"),
        ("wifi", "WiFi 两侧"),
        ("touch", "Touch"),
        ("touch-hold", "Touch Hold"),
    ):
        items = [r["by_kind"][kind] for r in rows if kind in r["by_kind"]]
        if not items:
            continue
        yield (
            f"| {title} | {sum(t['contacts'] for t in items):,} | {sum(t['misses'] for t in items)} | "
            f"{max(t['maximum_px'] for t in items):.3f} | {max(t['maximum_ms'] for t in items):.3f} | "
            f"{sum(t['over_8ms'] for t in items)} | {sum(t['frame60_misses'] for t in items)} |"
        )
    outliers = [(r["song"], t) for r in rows for t in r["outside_target"]]
    if outliers and all(t["group_size"] > 2 for _, t in outliers):
        groups = {(song, t["start"]) for song, t in outliers}
        yield ""
        yield (
            f"超过 8 ms 的 {len(outliers)} 个接触都来自同时要求三个或更多点的 {len(groups)} 组扫键。"
            "每组的用手、谱面时刻、命中时刻和固定帧误差见对应报告的 `outside_target`。"
        )


def motion(rows):
    yield from [
        "",
        "## 手序与手腕",
        "",
        (
            "腕角取肘至腕和腕至掌心两条向量的夹角。帧差取相邻展示帧的有符号角度变化绝对值。"
            "快速移动指该手单帧位移超过 40 px。掌向转动是手掌在画面中的绝对转角。单位均为度。"
        ),
        "",
        "| 动作 | 交替 / 三连击 | 错位轨迹 | 错位尾点最大误差 (px) | 腕角 P95 / 最大 | 快移腕角帧差 P95 | 最大腕角帧差 | 最大掌向转动 / 帧 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in rows:
        wrist = r["wrist"]
        delayed = r["retimed"]
        end = f"{max(k['end_px'] for k in delayed):.3f}" if delayed else "—"
        angles = "— | — | — | —"
        if wrist:
            fast = wrist["fast_bend_step_deg"]
            p95 = f"{fast['p95']:.3f}" if fast["count"] else "—"
            angles = (
                f"{wrist['bend_deg']['p95']:.2f} / {wrist['max_sampled_bend_deg']:.2f} | {p95} | "
                f"{wrist['bend_step_deg']['maximum']:.3f} | {r['wrist_turn_deg']:.2f}"
            )
        yield (
            f"| {r['song']} | {r['alternated']} / {len(r['trills'])} | {len(delayed)} | {end} | {angles} |"
        )
    if all(r.get("direction_changes") for r in rows):
        changes = [r["direction_changes"] for r in rows]
        total = sum(c["total"] for c in changes)
        if total:
            yield ""
            yield (
                f"将快速折返的检查扩大到不同起止按键，含上表的 A–B–A 回击，共 {total:,} 组三连。"
                f"其中 {sum(c['alternating'] for c in changes):,} 组连续换手两次，"
                f"{sum(c['one_switch'] for c in changes):,} 组换手一次，"
                f"{sum(c['same_hand'] for c in changes):,} 组全程同一只手。"
            )
    depth = [r for r in rows if r["wrist"] and "min_elbow_clearance_px" in r["wrist"]]
    if depth:
        yield from [
            "",
            "## 快速转臂与景深",
            "",
            (
                "快速转臂指小臂朝向单帧变化超过 8°。肘部帧差取画面平面位移。最小投影长度和离屏深度还计入帧间采样。"
                "离屏深度按相机模型的像素尺度计算，正值表示肘部关节位于玩家一侧。"
            ),
            "",
            "| 动作 | 快速转臂次数 | 转臂时腕角帧差 P95 (°) | 肘部帧差 P95 (px) | 最短小臂投影 (px) | 最小离屏深度 (px) |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for r in depth:
            w = r["wrist"]
            fast = w["turning_bend_step_deg"]
            p95 = f"{fast['p95']:.3f}" if fast["count"] else "—"
            yield (
                f"| {r['song']} | {fast['count']:,} | {p95} | {w['elbow_step_px']['p95']:.1f} | "
                f"{w['min_sampled_forearm_px']:.1f} | {w['min_elbow_clearance_px']:.1f} |"
            )
    lifts = [r["contact_lift_px"] for r in rows if r.get("contact_lift_px")]
    if lifts:
        count = sum(v["count"] for v in lifts)
        peak = max(v["maximum"] for v in lifts)
        yield ""
        yield (
            f"按动作文件的离面曲线单独复核 {count:,} 个接触，触点到机台平面的最大距离为 {peak:.6f} px。"
            "击打按实际命中时刻取值，保持和滑轨各段检查首尾及区间内所有离面关键点，长星中途允许抬手。"
        )
    yield from [
        "",
        "## 连续性与判定点稳定性",
        "",
        (
            "每帧检查参数全幅变化与控制点位移。投影误差比较 Core 控制点和送往 WebGL 的对应顶点。"
            "附加动作影响取同一帧关闭表情和腕部姿态等通道后，控制点坐标变化的最大绝对值。腰部和下蹲保留配套的手臂补偿。"
        ),
        "",
        "| 动作 | 时长 (s) | 采样时刻数 | 最大参数帧差 | 最大控制点帧差 (px) | 投影误差 (px) | 附加动作影响 (px) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in rows:
        delta = max(d["normalized"] for d in r["deltas"].values())
        yield (
            f"| {r['song']} | {r['decoded_seconds']:.6f} | {r['runtime_samples']:,} | "
            f"{delta:.2%} | {r['step']:.2f} | {r['projection_error_px']:.6f} | {r['drift']:.4f} |"
        )


def media(root, rows):
    for r in rows:
        song = r["song"]
        audit = root / "evidence" / song / "video.json"
        video = root / "videos" / f"{song}.mp4"
        if not audit.exists() or not video.exists():
            continue
        data = json.loads(audit.read_text())
        if (
            data["song"] == song
            and data.get("reference_motion_sha256") == r["motion_sha256"]
            and data.get("reference_chart_sha256") == r["chart_sha256"]
            and video.stat().st_size == data["bytes"]
            and digest(video) == data["video_sha256"]
        ):
            yield data


def slide_study(root, hashes):
    study = root / "evidence/slide-clock-comparison-v2.json"
    if not study.exists():
        return
    data = json.loads(study.read_text())
    changed = data["changed"]
    expected = data["identical"] | {
        song: versions["adaptive"]["motion_sha256"]
        for song, versions in changed.items()
    }
    if not changed or not expected.items() <= hashes.items():
        return
    yield from [
        "",
        "## 起划时间对照",
        "",
        (
            f"按原谱时钟重新生成后，{len(data['identical'])} 张谱面的动作文件完全相同，"
            f"另有 {len(changed)} 张分别回放了两种手序。下表均按原谱跟随 → 允许错位排列。"
            "两次回放使用相同的单帧位移上限。"
            f"[对照数据](evidence/{study.name})"
        ),
        "",
        "| 动作 | 交替回击组数 | 固定帧漏采 | 最大控制点帧差 (px) | 回放验收 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for song, versions in changed.items():
        old, new = versions["follow"], versions["adaptive"]
        status = ["通过" if r["passed"] else "未通过" for r in (old, new)]
        yield (
            f"| {song} | {old['alternated']} / {old['trills']} → {new['alternated']} / {new['trills']} | "
            f"{old['frame60_misses']} → {new['frame60_misses']} | "
            f"{old['step']:.2f} → {new['step']:.2f} | {status[0]} → {status[1]} |"
        )
    study_case = changed.get("7-wonders-d5-v2", {}).get("follow")
    if study_case and study_case["step"] > study_case["step_limit_px"]:
        yield ""
        yield (
            f"《7 Wonders》按原谱起划时，{study_case['stepTime']:.3f} 秒处控制点单帧位移"
            f"超过 {study_case['step_limit_px']:.2f} px 上限，因此该对照动作未通过。"
        )


def launches(root, rows):
    """Separate the star clock, release of the tap and actual hand launch."""
    info = [r["slide_timing"] for r in rows if r.get("slide_timing")]
    count = sum(q["wait_ms"]["count"] for q in info)
    if not count:
        return
    explicit = sum(q["explicit_waits"] for q in info)
    hover_count = sum(len(q["hovers"]) for q in info)
    early = sum(q["early_strokes"] for q in info)
    yield from [
        "",
        "## 星星启动",
        "",
        (
            f"共 {count:,} 组滑轨，其中 {explicit} 组用 `##` 指明等待秒数。"
            "WiFi 的三条线共用一个启动时刻，双掌各负责一侧。"
            f"按实际用手检查 {sum(q['rails'] for q in info):,} 条轨迹，提前起划 {early} 条。"
            "错位延迟从谱面启动时刻算起。"
        ),
    ]
    if hover_count:
        yield from [
            "",
            (
                f"同手击打星头后，空闲不超过 1.2 秒且无需再次拍键就可起划的情况共 {hover_count} 次。"
                f"回放时按 60 Hz 取 {sum(q['hover_px']['count'] for q in info):,} 个控制点位置，"
                f"距原键中心最多 {max(q['hover_px']['maximum'] for q in info):.3f} px。"
                "另有击打、另一条轨迹占手或换手时，允许手离开原键。"
            ),
        ]
    restrikes = [v for q in info for v in q.get("restrikes", [])]
    if restrikes:
        yield ""
        yield (
            f"另有 {len(restrikes)} 次同手拍划。星头和起划处的 TAP 分别验收，"
            f"两次击打之间触点离键最远 {max(v['maximum_px'] for v in restrikes):.1f} px。"
        )
    renderer = digest(Path(__file__).resolve().parents[1] / "frontend/chart.js")
    draws = []
    for row in rows:
        path = root / "evidence" / row["song"] / "launches.json"
        if not path.is_file():
            continue
        draw = json.loads(path.read_text())
        if (
            draw.get("passed")
            and draw.get("renderer_sha256") == renderer
            and all(
                draw.get(k) == row[k] for k in ("song", "chart_sha256", "motion_sha256")
            )
        ):
            draws.append(draw)
    if not draws:
        return
    if all("palettes" in d for d in draws):
        counts = [
            sum(d["palettes"][tone] for d in draws)
            for tone in ("normal", "each", "break")
        ]
        yield ""
        yield (
            f"星头、轨道和移动星标逐条核对。普通蓝色 {counts[0]} 条、双押金色 {counts[1]} 条、绝赞橙红色 {counts[2]} 条，含 WiFi 各分轨。"
            f"轨道被提前擦过的时段另查 {sum(d['brush_samples'] for d in draws)} 次绘制，移动星标始终使用谱面时钟。"
        )
        for d in draws:
            caption = f"evidence/{d['song']}/star-colors.jpg"
            if (root / caption).exists():
                yield ""
                yield f"[三种星星配色对照]({caption})"
    yield from [
        "",
        (
            f"浏览器分别绘制独立谱面和叠加画面，逐条检查 {sum(q['lanes'] for q in draws):,} 条可见轨迹（含 WiFi 中线）。"
            f"共抽查 {sum(q['samples'] for q in draws):,} 次，其中 {sum(q['waiting_samples'] for q in draws):,} 次在启动前。"
            f"另有 {sum(q.get('before_head_samples', 0) for q in draws):,} 次回退到星头前 1 ms，检查击打图标与沿轨星星的切换。"
            f"等待中星星最大转角为 {max(q['maximum_wait_rotation_rad'] for q in draws):.6f} rad。"
            f"与独立插值相比，星星绘制中心最大偏差为 {max(q['maximum_star_error_px'] for q in draws):.6f} px，"
            f"剩余轨迹起点最大偏差为 {max(q['maximum_track_error_px'] for q in draws):.6f} px。"
            "这里比较 Canvas 绘制坐标，手部误差单独统计。"
        ),
        "",
        "逐谱绘制记录　"
        + " · ".join(
            f"[{q['song']}](evidence/{q['song']}/launches.json)" for q in draws
        ),
    ]


def slide_index(root, rows, filename):
    """Publish measured start/finish times even when tmp/ has been removed."""
    entries = [
        {"song": r["song"], **stroke}
        for r in rows
        for stroke in r.get("slide_timing", {}).get("strokes", [])
    ]
    if not entries:
        return
    with (root / filename).open("w", encoding="utf-8-sig", newline="") as fp:
        table = csv.DictWriter(fp, fieldnames=list(entries[0]), lineterminator="\n")
        table.writeheader()
        for row in entries:
            table.writerow(
                {
                    key: round(value, 8) if isinstance(value, float) else value
                    for key, value in row.items()
                }
            )
    yield ""
    yield (
        f"[逐条起划记录（CSV）]({filename})含 {len(entries):,} 条计分轨迹。"
        "等待从谱面星头时刻算起，错位延迟从星星启动时刻算起。`passes` 记录实际触屏区间，`handoffs` 列出分支交换时刻。"
        "R、L 分别表示角色右手和左手，起止时刻以音频起点为零。"
    )
    explicit = [r for r in entries if r["explicit_wait"]]
    if not explicit:
        return
    yield from [
        "",
        "### 谱面指定的等待秒数",
        "",
        "启动 `pnpm preview` 后，点击曲目可定位星头。",
        "",
        "| 曲目 | 谱面记号 | 星头 (s) | 等待 (ms) | 星星启动 (s) | 手起划 (s) | 终点 (s) | 击打 → 起划 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for r in explicit:
        song = r["song"]
        url = f"http://127.0.0.1:4173/?song={song}&inspect=launch&t={r['head_s']}"
        yield (
            f"| [{song}]({url}) | `{r['token']}` | {r['head_s']:.4f} | "
            f"{r['wait_ms']:.1f} | {r['guide_start_s']:.4f} | {r['stroke_start_s']:.4f} | "
            f"{r['end_s']:.4f} | {r['tap_hand'] or '—'} → {r['stroke_hand']} |"
        )


def output_suffix(song):
    match = re.search(r"-d[0-9]+(?P<suffix>-[a-zA-Z0-9_-]+)?$", song)
    return (match["suffix"] or "") if match else ""


def compare_technique(root, rows):
    suffix = output_suffix(rows[0]["song"])
    summary = root / f"evidence/technique{suffix}.json"
    if not summary.exists():
        return
    songs = json.loads(summary.read_text())["songs"]
    current = {r["song"]: r for r in rows}
    if not songs or not all(
        song in current
        and all(
            versions.get(k) and current[song].get(k) == versions[k]
            for k in ("motion_sha256", "chart_sha256", "moc_sha256")
        )
        for song, versions in songs.items()
    ):
        return
    yield from [
        "",
        "## 手法调整前后",
        "",
        (
            "用相同模型和相机分别回放调整前后的动作。按各版实际手序统计同侧 4、5 键，"
            "因此两版纳入的接触数可能不同。大臂偏角与小臂投影取中位数。"
            f"[逐曲对照数据](evidence/{summary.name})"
        ),
        "",
        "| 最高难度 | 同侧接触次数 | 大臂偏角 | 小臂投影 (px) |",
        "| --- | ---: | ---: | ---: |",
    ]
    for song, versions in songs.items():
        a, b = (versions[v]["reach"]["both"] for v in ("before", "after"))
        yield (
            f"| {song} | {a['count']} → {b['count']} | "
            f"{a['median_upper_deg']:.1f}° → {b['median_upper_deg']:.1f}° | "
            f"{a['median_forearm_px']:.1f} → {b['median_forearm_px']:.1f} |"
        )
    if not (sample := songs.get("tsunagite-d6" + suffix)):
        return
    before, after = (sample[v] for v in ("before", "after"))
    if not all(d.get("short") and d.get("long_ms") for d in (before, after)):
        return
    yield from [
        "",
        (
            f"《系ぎて》49.77 秒的双弧，实划从 {min(before['long_ms']):.1f} ms 延长到 "
            f"{min(after['long_ms']):.1f} ms。下表只看 120.72–123.51 秒的五组短双星。"
            "每档重新采样掌心和肘部，取触摸前 50 ms 到滑轨结束后 50 ms 内的峰值。"
            "速率变化只比较相邻帧的移动距离，加速度还计入移动方向的变化。各行以该档的帧间隔计算。"
        ),
        "",
        "| 60 FPS 播放速度 | 原曲采样频率 | 掌心单帧移动 (px) | 掌心速率变化 (px/帧) | 掌心加速度 (px/帧²) | 肘部加速度 (px/帧²) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for hz in (60, 120, 240):
        pair = []
        for field in (
            "peak_movement_px",
            "peak_change_px",
            "peak_palm_acceleration_px_per_frame2",
            "peak_elbow_acceleration_px_per_frame2",
        ):
            if any(
                field not in s["step"][str(hz)]
                for v in (before, after)
                for s in v["short"]
            ):
                pair.append("—")
                continue
            pair.append(
                " → ".join(
                    f"{max(s['step'][str(hz)][field] for s in v['short']):.1f}"
                    for v in (before, after)
                )
            )
        yield f"| {60 / hz:g}× | {hz} Hz | " + " | ".join(pair) + " |"


def technique(rows):
    """Show the assigned surface and the actual gesture separately."""
    jacks = [(r["song"], j) for r in rows for j in r.get("jacks", [])]
    if jacks:
        count = sum(len(j["strikes"]) for _, j in jacks)
        misses = sum(j["outer_only_misses"] for _, j in jacks)
        yield from [
            "",
            "## 内外键纵连",
            "",
            (
                f"{len(jacks)} 组共 {count} 击，按原谱时刻交替击打同号内屏 A 区和外键。"
                f"若仅接受原外键中心 24 px 内的落点，{misses} 击会超界。"
                "中间各拍同时检查上一只手相对前一击的平面位移和离开屏幕的深度，首尾不计回弹。"
                "R、L 分别指角色右手和左手。点击起点可在本地预览逐击查看。"
            ),
            "",
            "| 动作 | 起点 → 终点 (s) | 手序 | 落点 | 最大误差 (px) | 最近显示帧最大误差 (px) | 最小回弹 平面 / 深度 (px) | 最小掌距 (px) | 60 FPS 可辨 |",
            "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
        ]
        for song, group in jacks:
            hits = group["strikes"]
            t = group["start"]
            url = f"http://127.0.0.1:4173/?song={song}&inspect=jack&t={t}&rate=0.25"
            release = min(m["release_px"] for m in hits[1:-1])
            lift = [m["lift_px"] for m in hits[1:-1] if "lift_px" in m]
            z = f"{min(lift):.1f}" if lift else "—"
            nearest = (
                f"{max(m['nearest_px'] for m in hits):.2f}"
                if all("nearest_px" in m for m in hits)
                else "—"
            )
            visible = {True: "是", False: "否", None: "—"}[
                group.get("visible_at_60fps")
            ]
            yield (
                f"| {song} | [{t:.4f}]({url}) → {group['end']:.4f} | `{group['hands']}` | "
                f"{hits[0]['pad']} / {hits[1]['pad']} | {max(m['px'] for m in hits):.2f} | "
                f"{nearest} | {release:.1f} / {z} | "
                f"{min(m['spacing_px'] for m in hits):.1f} | {visible} |"
            )
        for song, group in jacks:
            if group.get("visible_at_60fps") is None or len(group["strikes"]) < 8:
                continue
            hits = group["strikes"]
            yield ""
            if not group["visible_at_60fps"]:
                yield f"{song} 的 {len(hits)} 连在最近显示帧上有击打或离键不清晰。"
                continue
            lift = [h["frame_lift_px"] for h in hits[1:-1] if "frame_lift_px" in h]
            depth = f"，离面至少 {min(lift):.1f} px" if lift else ""
            yield (
                f"在 {song} 第 {hits[0]['nearest_frame']}–{hits[-1]['nearest_frame']} 帧（从 0 开始），"
                f"{len(hits)} 击各自落在不同的最近显示帧。最大触键误差 {max(h['nearest_px'] for h in hits):.2f} px。"
                f"中间每拍，另一手相对上一次击打画面至少移开 {min(h['frame_release_px'] for h in hits[1:-1]):.1f} px{depth}。"
            )
    feeds = defaultdict(list)
    swaps = {}
    for r in rows:
        for track in r.get("touch_slides", []):
            feeds[r["song"], track["start"], track["end"]].append(track)
        for stroke in r.get("slide_timing", {}).get("strokes", []):
            if (t := stroke.get("handoff_s")) is not None:
                swaps[r["song"], t] = stroke
    if feeds:
        yield from [
            "",
            "## 触摸接滑轨",
            "",
            (
                "按同一组触摸与滑轨的起止时刻汇总。谱面时长从星星启动算起，实际时长从手起划算起，保留谱面终点。"
                "速度倍数按同一路程的平均速度计算。峰值取起止前后各延伸 50 ms 的 60 FPS 画面，"
                "追踪起划手，计算每帧移动距离和相邻两帧移动距离之差的绝对值。加速度取二维位置的二阶差分长度。"
            ),
            "",
            "| 动作 | 星星启动 (s) | 轨迹 | 谱面时长 (ms) | 最短实划 (ms) | 最高倍速 | 掌心位移 / 变化 (px) | 掌心 / 肘部加速度 (px/帧²) |",
            "| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for (song, time, end), tracks in sorted(feeds.items()):
            url = f"http://127.0.0.1:4173/?song={song}&inspect=feed&t={time}&rate=0.25"
            tokens = " / ".join(f"`{q['token']}`" for q in tracks)
            acceleration = []
            for joint in ("palm", "elbow"):
                peaks = [
                    q.get(f"peak_{joint}_acceleration_px_per_frame2") for q in tracks
                ]
                acceleration.append("—" if None in peaks else f"{max(peaks):.1f}")
            yield (
                f"| {song} | [{time:.4f}]({url}) | {tokens} | {1000 * (end - time):.2f} | "
                f"{min(q['stroke_ms'] for q in tracks):.2f} | {max(q['speed_factor'] for q in tracks):.2f}× | "
                f"{max(q['peak_step_px'] for q in tracks):.1f} / {max(q['peak_speed_change_px'] for q in tracks):.1f} | "
                f"{' / '.join(acceleration)} |"
            )
    if swaps:
        yield ""
        for (song, time), stroke in sorted(swaps.items()):
            url = f"http://127.0.0.1:4173/?song={song}&inspect=feed&t={time}&rate=0.25"
            yield (
                f"- [{song} · {time:.4f} s]({url})　镜像双弧同时经过一个公共折点，双手在此交换后半段。"
                f"起划 {stroke['stroke_start_s']:.4f} s，收尾 {stroke['end_s']:.4f} s。"
            )
    if any(r.get("low_reaches") for r in rows):
        yield from [
            "",
            "## 4、5 键的肩肘姿势",
            "",
            (
                "统计实测落掌、长按起点和滑轨终点。大臂相对竖直向下的绝对偏角和肘至腕投影长度均取中位数。"
                "同侧为角色左手打 4、右手打 5，跨身击打单列。点击动作名从第一次低键开始逐拍查看。"
                "每个接触的时间、键号、手别和测量值见逐谱报告的 `low_reaches`。"
            ),
            "",
            "| 动作 | 同侧 4 键 次数 / 角度 / 小臂 | 同侧 5 键 次数 / 角度 / 小臂 | 跨身 次数 / 角度 / 小臂 |",
            "| --- | ---: | ---: | ---: |",
        ]
        by_side = defaultdict(list)
        labels = {"4": "同侧 4 键", "5": "同侧 5 键", "cross": "跨身 4、5 键"}
        for r in rows:
            reaches = r.get("low_reaches", [])
            groups = defaultdict(list)
            for k in reaches:
                side = k["key"] if k["own_side"] else "cross"
                groups[side].append(k)
                by_side[side].append(k["upper_deg"])
            if groups:
                t = min(m["at"] for m in reaches)
                url = f"http://127.0.0.1:4173/?song={r['song']}&inspect=low&t={t}&wrists=1&rate=0.25"
                yield (
                    f"| [{r['song']}]({url}) | "
                    + " | ".join(
                        (
                            f"{len(g)} / {median(m['upper_deg'] for m in g):.1f}° / "
                            f"{median(m['forearm_px'] for m in g):.1f} px"
                        )
                        if (g := groups[key])
                        else "—"
                        for key in labels
                    )
                    + " |"
                )
        yield ""
        for key, label in labels.items():
            angles = sorted(by_side[key])
            if angles:
                yield (
                    f"- {label}共 {len(angles):,} 次，大臂偏角中位数 {median(angles):.1f}°，"
                    f"P95 为 {angles[int(len(angles) * 0.95)]:.1f}°，最大 {angles[-1]:.1f}°。"
                )


def native_playback(root, rows):
    """Only compare the original model when the motion and both views match."""
    web = Path(__file__).resolve().parents[1] / "frontend"
    hashes = {
        "renderer_sha256": digest(web / "renderer.js"),
        "camera_sha256": digest(web / "camera.js"),
    }
    verified = []
    for r in rows:
        path = root / "evidence" / r["song"] / "native.json"
        if not path.is_file():
            continue
        data = json.loads(path.read_text())
        if all(
            r.get(k) and r[k] == data.get(k)
            for k in ("song", "motion_sha256", "chart_sha256", "moc_sha256")
        ) and all(data.get(k) == v for k, v in hashes.items()):
            verified.append(data)
    if not verified:
        return
    frames = sum(d["frames"] for d in verified)
    shots = [shot for d in verified for shot in d["pixels"]]
    yield from [
        "",
        "## 原生模型回放对照",
        "",
        (
            f"有 {len(verified)} 份当前版本的对照记录，{sum(d['passed'] for d in verified)} 份通过。"
            f"独立的 Cubism Core 实例按时间顺序读取动作参数，逐帧比较 {frames:,} 帧的可见顶点和蒙版，"
            f"另选 {len(shots)} 帧做整图比较，差异像素共 {sum(p['mismatch'] for p in shots):,} 个。"
        ),
        "",
        (
            "对照的是原生模式，关闭物理、自动眨眼及其他叠加动作。"
            "机台模式另做尺寸投影。这里未运行第三方播放器。"
        ),
        "",
        "| 动作 | 帧数 | 触点采样时刻 | 触点最大偏差 (px) | 顶点最大偏差 (px) | 原生对照 |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for d in verified:
        name = d["song"]
        status = "通过" if d["passed"] else "未通过"
        yield (
            f"| {name} | {d['frames']:,} | {d['samples']:,} | "
            f"{d['palm_error_px']:.5f} | {d['vertex_error_px']:.5f} | "
            f"[{status}](evidence/{name}/native.json) |"
        )


def joints(root, rows):
    measured = [r["rest"] for r in rows if r.get("rest", {}).get("intervals")]
    if measured:
        pauses = [p for rest in measured for p in rest["intervals"]]
        middle = sum(p["between"] in ("6–7", "2–3") for p in pauses)
        settled = sum(r["settled_px"]["count"] for r in measured)
        raised = sum(r["raised_px"]["count"] for r in measured)
        yield from [
            "",
            "## 待机与避让",
            "",
            (
                f"按单手统计，超过 1.2 秒的空档共 {len(pauses)} 段。"
                f"其中 {middle} 段停在 6–7 或 2–3 键之间，{len(pauses) - middle} 段选用相邻的框中点。"
                f"从实测击打和滑轨时钟恢复空档，去掉回框、出手各 0.48 秒的行程后按 60 Hz 取样。"
            ),
            "",
            (
                f"落掌 {settled:,} 帧，偏离停靠点最多 {max(r['settled_px']['maximum'] for r in measured):.3f} px。"
                f"另有 {raised:,} 帧抬手，包括避让和休息手势。计入抬手帧，"
                f"待机掌心到最近按键或触摸中心的最小距离为 {min(r['nearest_sensor_px'] for r in measured):.2f} px，"
                f"两掌最小间距为 {min(r['minimum_palm_spacing_px'] for r in measured):.2f} px。"
            ),
        ]

    camera = digest(Path(__file__).resolve().parents[1] / "frontend/camera.js")
    seams = []
    for r in rows:
        path = root / "evidence" / r["song"] / "shoulders.json"
        if not path.is_file():
            continue
        item = json.loads(path.read_text())
        if item.get("camera_sha256") == camera and all(
            item.get(k) == r.get(k)
            for k in ("song", "chart_sha256", "motion_sha256", "moc_sha256")
        ):
            seams.append(item)
    if not seams:
        return
    yield from [
        "",
        "## 肩袖连接",
        "",
        (
            f"逐帧检查 {sum(q['frames'] for q in seams):,} 帧。"
            "在关节周围 240 × 240 px 范围内，以半分辨率分别绘制肩盖与袖面。"
            "两层不透明度同时达到 128/255 的像素记为重叠，重叠数为零时记为分离。"
            "左右以观众看到的画面为准。该检查仅评估两块衣料的连接。"
        ),
        "",
        "| 动作 | 帧数 | 分离帧数 左 / 右 | 最少重叠像素 左 / 右 | 报告 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for q in seams:
        left, right = q["R"], q["L"]
        yield (
            f"| {q['song']} | {q['frames']:,} | {left['disconnected_frames']} / {right['disconnected_frames']} | "
            f"{left['minimum_shared_pixels']} / {right['minimum_shared_pixels']} | "
            f"[{'通过' if q['passed'] else '未通过'}](evidence/{q['song']}/shoulders.json) |"
        )


def evidence(root, rows):
    hashes = {r["song"]: r["motion_sha256"] for r in rows}
    suffix = output_suffix(rows[0]["song"])
    links = []
    for song, name, caption in [
        ("tsunagite-d6", "jacks", "17 连内外键"),
        ("tsunagite-d6", "touch-feed", "触摸接双星"),
        ("tsunagite-d6", "crossing", "7 键到 4 键连续六帧"),
        ("tsunagite-d6", "handoff", "双弧交点"),
        ("umiyuri-d5", "low-keys", "4、5 键肩肘姿势"),
        ("umiyuri-d5", "low-guide", "双押定位"),
        ("7-wonders-d5", "launch", "一拍启动"),
        ("7-wonders-d5", "launch-guide", "WiFi 错位标时"),
        ("tsunagite-d6", "launch", "显式等待"),
        ("tsunagite-d6", "launch-guide", "独立谱面等待"),
        ("tsunagite-d6", "wrist", "肘、腕与掌心"),
        ("tsunagite-d6", "posture", "重心与掌心"),
        ("tsunagite-d6", "rest", "回框与避让"),
        ("7-wonders-d5", "shoulder-pilot", "早期肩袖对照"),
        ("7-wonders-d5", "trill", "快速交互"),
        ("7-wonders-d5", "fan", "WiFi 双手展开"),
        ("7-wonders-d5", "clock", "中心扫键与双滑起划"),
        ("tsunagite-d6", "late-slide", "星星错位"),
        ("7-wonders-d5", "contacts", "七点扫键"),
        ("tsunagite-d6", "contacts", "五点扫键"),
    ]:
        song += suffix
        path = f"evidence/{song}/{name}.jpg"
        if song in hashes and (root / path).exists():
            links.append(f"[{caption}]({path})")
    if links:
        yield from ["", "## 画面抽查", "", " · ".join(links)]
    contacts_study = root / f"evidence/contacts-comparison{suffix}.json"
    if contacts_study.is_file():
        songs = json.loads(contacts_study.read_text())["songs"]
        if songs and all(hashes.get(s) == t["motion_sha256"] for s, t in songs.items()):
            count = sum(t["matched_contacts"] for t in songs.values())
            samples = [t["hit_and_path_difference_px"] for t in songs.values()]
            changed = sum(
                t["motion_sha256"] != t.get("reference_motion_sha256")
                for t in songs.values()
            )
            yield from [
                "",
                (
                    f"与上一轮回放对照，{len(songs)} 份动作中有 {changed} 份更新。"
                    f"{count:,} 个接触的用手、击打时刻和滑轨起止时间均一致。"
                    f"共对齐 {sum(d['count'] for d in samples):,} 个击打、保持和滑轨采样点，"
                    f"掌心位置最大差值为 {max(d['maximum'] for d in samples):.3f} px。"
                    f"[判定点对照](evidence/{contacts_study.name})"
                ),
            ]
            if (
                songs
                and set(hashes) == set(songs)
                and all(
                    "reference_hover_px" in t
                    and t["reference_hover_px"]["count"] == t["hover_px"]["count"]
                    for t in songs.values()
                )
            ):
                original, current = (
                    max(t[k]["maximum"] for t in songs.values())
                    for k in ("reference_hover_px", "hover_px")
                )
                if original or current:
                    yield from [
                        "",
                        f"在相同的同手等待区间内，掌心距原键中心的最大偏差由 {original:.3f} px 变为 {current:.3f} px。",
                    ]
    elbow = root / "evidence/v2-elbow-comparison.json"
    if elbow.exists():
        data = json.loads(elbow.read_text())
        if all(hashes.get(s) == t["motion_sha256"] for s, t in data["songs"].items()):
            old, new = [data["pooled"][k] for k in ("initial", "final")]
            paired = data["pooled"]["paired_before_roll"]["palm_distance_px"]
            fast = new["turning_bend_step_deg"]
            yield from [
                "",
                (
                    f"在三首最高难度的 {paired['count']:,} 个单手姿势上，对比 V2 初次试播和定稿，"
                    f"肘部帧差 P95 由 {old['elbow_step_px']['p95']:.2f} px 降至 {new['elbow_step_px']['p95']:.2f} px，"
                    f"最大掌向帧差由 {old['palm_turn_deg']['maximum']:.2f}° 降至 {new['palm_turn_deg']['maximum']:.2f}°。"
                    f"定稿中小臂转动超过 8° 的 {fast['count']:,} 个样本，腕角帧差 P95 为 {fast['p95']:.3f}°。"
                    f"单独调整肘部的中间版与初版相比，同手同帧掌心位置差最大为 {paired['maximum']:.4f} px。"
                    f"[逐曲对照](evidence/{elbow.name})"
                ),
            ]
    rolls = root / "evidence/v2-roll-comparison.json"
    if rolls.exists():
        songs = json.loads(rolls.read_text())["songs"]
        if "7-wonders-d5-v2" in songs and all(
            hashes.get(s) == t["motion_sha256"] for s, t in songs.items()
        ):
            study = songs["7-wonders-d5-v2"]
            pairs = sum(r["matched_contacts"] for r in songs.values())
            checkpoints = [r["hit_and_path_difference_px"] for r in songs.values()]
            yield from [
                "",
                (
                    "定稿进一步调整了高速扫圈时两次击打之间的展示帧。"
                    f"《7 Wonders》肘部最大帧差从 {study['prior']['elbow_step_px']:.2f} px "
                    f"降至 {study['final']['elbow_step_px']:.2f} px。"
                    f"两张有变化的谱面共 {pairs:,} 个接触，手序及时间均一致。"
                    f"对比 {sum(c['count'] for c in checkpoints):,} 个击打、保持和滑轨采样点，"
                    f"掌心位置最大差值为 {max(c['maximum'] for c in checkpoints):.3f} px。"
                    f"[扫圈对照](evidence/{rolls.name})"
                ),
            ]
    posture = root / f"evidence/posture-comparison{suffix}.json"
    if posture.exists():
        songs = json.loads(posture.read_text())["songs"]
        if songs and all(hashes.get(s) == t["motion_sha256"] for s, t in songs.items()):
            contacts = sum(t["matched_contacts"] for t in songs.values())
            difference = max(
                t["instant_hits_and_endpoints_difference_px"]["maximum"]
                for t in songs.values()
            )
            peak = max(
                t["hit_and_path_difference_px"]["maximum"] for t in songs.values()
            )
            yield from [
                "",
                (
                    f"关闭身体动作和表情后独立重算，{contacts:,} 个接触的手序及时间一致，"
                    f"击打和持续段首尾的掌心位置最大差值为 {difference:.3f} px。"
                    f"计入所有实际保持与滑动采样，最大差值为 {peak:.3f} px。"
                    f"[身体联动对照](evidence/{posture.name})"
                ),
            ]
    depth = root / "evidence/unit-depth-comparison.json"
    if depth.exists():
        songs = json.loads(depth.read_text())["songs"]
        if songs and all(hashes.get(s) == t["motion_sha256"] for s, t in songs.items()):
            contacts = sum(t["matched_contacts"] for t in songs.values())
            old, new = (
                min(t[version]["min_elbow_clearance_px"] for t in songs.values())
                for version in ("prior", "final")
            )
            difference = max(
                t["instant_hits_and_endpoints_difference_px"]["maximum"]
                for t in songs.values()
            )
            yield from [
                "",
                (
                    f"调整站位和手臂长度后，{len(songs)} 张谱面中手肘离机台的最小距离由 {old:.2f} px 变为 {new:.2f} px。"
                    f"负值表示肘部越过机台平面。{contacts:,} 个接触的手序及时间一致，"
                    f"击打和持续段首尾的掌心位置最大差值为 {difference:.4f} px。"
                    f"[站位调整前后对照](evidence/{depth.name})"
                ),
            ]
    compare = root / "evidence/wrist-comparison.json"
    if compare.exists():
        data = json.loads(compare.read_text())
        if all(
            hashes.get(s) == t["motion_sha256"]["v5"] for s, t in data["songs"].items()
        ):
            old, new = [
                data["pooled"][k]["paired_fast_bend_step_deg"] for k in ("v4", "v5")
            ]
            yield from [
                "",
                (
                    f"在三首最高难度的 {old['count']:,} 个配对样本中，同一只手在同一帧两版都移动超过 40 px。"
                    f"腕角帧差 P95 从 {old['p95']:.2f}° 降至 {new['p95']:.2f}°。"
                    "[两版回放统计](evidence/wrist-comparison.json)保留了旧版测量结果和双方的动作摘要。"
                ),
            ]
    yield from slide_study(root, hashes)
    videos = list(media(root, rows))
    if not videos:
        return
    yield from [
        "",
        "## 整曲导出",
        "",
        (
            "本地视频为 1920×1080、60 FPS 的 H.264 和 AAC。逐片完整解码，逐帧核对时间戳，"
            "另外检查开头、中段、末段各一个音频窗口。视频文件不入库，详见[导出命令](../README.md)。"
        ),
        "",
        "| 本地视频 | 帧数 | 大小 (MiB) | 时间戳最大误差 (ms) | 音频偏移 (ms) | 最小相关系数 | 报告 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for v in videos:
        s = v["song"]
        checks = v["audio_alignment"]
        times = " / ".join(f"{a['lag_ms']:.3f}" for a in checks)
        minimum = min((a["correlation"] for a in checks), default=0)
        yield (
            f"| [{s}](videos/{s}.mp4) | {v['frames']:,} | {v['bytes'] / 2**20:.1f} | "
            f"{v['max_pts_error_ms']:.6f} | {times} | {minimum:.5f} | "
            f"[{'通过' if v['passed'] else '未通过'}](evidence/{s}/video.json) |"
        )

    yield from pictures(root, videos)


def pictures(root, videos):
    rows, colors = [], []
    for video in videos:
        song = video["song"]
        path = f"evidence/{song}/pictures.json"
        if not (root / path).is_file():
            continue
        data = json.loads((root / path).read_text())
        if (
            data["song"] != song
            or data["video_sha256"] != video["video_sha256"]
            or data["motion_sha256"] != video["reference_motion_sha256"]
            or data["chart_sha256"] != video["reference_chart_sha256"]
        ):
            continue
        colors.extend(data.get("touch_hold_colors", []))
        elbow = data.get("max_elbow_rgb_mae")
        elbow_text = f"{elbow:.2f}" if elbow is not None else "—"
        rows.append(
            f"| {song} | {len(data['checks'])} | {data['moving_neighbors']} | "
            f"{data['max_rgb_mae']:.2f} | {data['max_hand_rgb_mae']:.2f} | {elbow_text} | "
            f"[{'通过' if data['passed'] else '未通过'}]({path}) |"
        )
    if rows:
        yield from [
            "",
            "### 成片画面对照",
            "",
            (
                "直接从 MP4 取出首尾、每个拼接点前后和快速动作的画面，与同一时刻重新绘制的 WebGL 画面对照。"
                "下表给出各次抽查中最大的 RGB 平均绝对误差，按 0 至 255 计算。肘部左右分开测量，取较大值。"
                "若相邻帧触点移动至少 36 px，要求当前帧的手部误差低于相邻帧。"
            ),
            "",
            "| 动作 | 抽查帧数 | 快移相邻帧对照次数 | 前景误差 | 触点周围误差 | 肘部周围误差 | 报告 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
            *rows,
        ]
        if colors:
            matched = sum(bool(c["passed"]) for c in colors)
            yield ""
            yield (
                f"在长按中点或零时长触摸的最近帧，从 MP4 解码画面读取上红、右黄、左蓝、下绿四个色块。"
                f"共 {matched} / {len(colors)} 个 Touch Hold 的四色区分通过检查。"
            )
            ref = "evidence/7-wonders-d5-v2/touch-holds.jpg"
            if (root / ref).exists() and any(v["song"].endswith("-v2") for v in videos):
                yield ""
                yield f"[独立谱面和手元的四色触摸长按]({ref})"


def report(root=Path("artifacts"), config=None):
    # Never count a chart twice in a model's accuracy totals.
    groups = defaultdict(list)
    for r in measured(root):
        groups[Path(r["model"]).stem].append(r)
    if not groups:
        raise ValueError("No matching reports")
    profiles = (config or Config.read()).arm_profiles
    first = [
        model_folder(p.path).name if p.path else name for name, p in profiles.items()
    ]
    order = [m for m in first if m in groups] + sorted(groups.keys() - set(first))
    files = {
        m: ("RESULTS.md" if i == 0 else f"RESULTS-{m}.md") for i, m in enumerate(order)
    }
    for model in order:
        rows = groups[model]
        lines = [f"# 手元验收记录 · {model}", ""]
        others = [f"[{m}]({files[m]})" for m in order if m != model]
        if others:
            lines += ["切换模型　" + " · ".join(others), ""]
        lines += [
            *playback(rows, root),
            *handplay(rows, root),
            *compare_technique(root, rows),
            *technique(rows),
            *motion(rows),
            *native_playback(root, rows),
            *launches(root, rows),
            *slide_index(
                root,
                rows,
                files[model].replace("RESULTS", "SLIDES", 1).removesuffix(".md")
                + ".csv",
            ),
            *joints(root, rows),
            *evidence(root, rows),
        ]
        (root / files[model]).write_text("\n".join(lines) + "\n")
