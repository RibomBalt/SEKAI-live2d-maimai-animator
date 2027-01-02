import sys

from . import dynamics, handplan, palms, posture, sweeps
from .articulation import bake_projection, ease, gesture
from .clearance import (
    coordinate,
    guard_holds,
    reach_over,
    rim_transfers,
    round_holds,
    stagger_elbows,
    wind_up,
)
from .config import FaceStyle
from .contact_point import grip
from .emotion import smile_track
from .hands import flourishes, look_down, timeline
from .ik import Arm
from .plan import PoseError, ScheduleError, arrange
from .secondary import costume_motion
from .strokes import designs
from .unit import UnitArm, sample


def simplify(points, tolerance):
    """Bound deviation from linear interpolation in parameter units."""
    stack = [(0, len(points) - 1)]
    keep = {0, len(points) - 1}
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        t, x = points[a]
        u, y = points[b]
        slope = (y - x) / (u - t)
        delta, i = max(
            (abs(points[i][1] - x - (points[i][0] - t) * slope), i)
            for i in range(a + 1, b)
        )
        if delta > tolerance:
            keep.add(i)
            stack.extend(((a, i), (i, b)))
    return [points[i] for i in sorted(keep)]


def curve(name, values, duration, ranges, tolerance=0.00015):
    low, _, high = ranges[name]
    points = {}
    for t, v in values:
        if not low <= v <= high:
            reason = f"{name}={v} at {t} exceeds [{low},{high}]"
            if name.startswith(("ParamArmR", "ParamArmL")):
                raise PoseError("RL".index(name[len("ParamArm")]), t, reason)
            raise ValueError(reason)
        points[round(t, 7)] = round(v, 6)
    first, last = min(points), max(points)
    if first < 0 or last > duration + 1e-6:
        raise ValueError("Note outside audio")
    points.setdefault(0, points[first])
    points[duration] = points[last]
    keys = simplify(sorted(points.items()), tolerance)
    segments = list(keys[0])
    for t, v in keys[1:]:
        segments.extend([0, t, v])
    return {"Target": "Parameter", "Id": name, "Segments": segments}


def smile_pose(poses, level, blink, opening, fade):
    """Interpolate the actor's expression poses, with an independent blink."""
    i = int(level > 1)
    weight = ease(level - i)

    def sample_pose(values):
        return fade * (values[i] + (values[i + 1] - values[i]) * weight)

    channels = {
        "ParamMouthForm": sample_pose(poses.mouth_form),
        "ParamMouthOpenY": fade * opening,
        "ParamCheek02": sample_pose(poses.cheek02),
    }
    for side in "LR":
        channels[f"ParamEye{side}Open"] = 1 - fade * blink
        channels[f"ParamEye{side}Form"] = sample_pose(poses.eye_form)
        channels[f"ParamEye{side}Smile"] = sample_pose(poses.eye_smile)
        channels[f"ParamBrow{side}Form"] = sample_pose(poses.brow_form)
    return channels


def expression(stage, duration, style=None, *, notes=(), paths=()):
    """Fixate before the reach and relax the face as the phrase resolves."""
    lag = 0.0
    style = style or FaceStyle()
    for row, (gaze, head, blink), (effort, focus, relief) in zip(
        stage,
        dynamics.focus_track(stage),
        smile_track(stage, style, notes, paths),
        strict=True,
    ):
        t, lean, _, pressure, energy, pulse, *turn = row
        yaw = turn[0] if turn else 0
        breath = turn[2] if len(turn) > 2 else 0.5
        fade = max(0, min(1, t, duration - t))
        lag += 0.16 * (head.real - lag)
        sway = fade * 0.59 * (lag - head.real)
        tension = 0.58 * effort + 0.42 * focus
        # Lift the corners across a phrase, not once per note. Keep a
        # small smile even during steady work. The peak of the smile is
        # inside the MouthForm range on many rigs; the maximum is an O.
        warmth = min(
            1, 0.94 - 0.11 * effort - 0.60 * focus + 0.065 * breath + 0.35 * relief
        )
        face = {
            "ParamAngleZ": fade
            * (-4.1 * head.real - 0.39 * lean + 1.25 * (0.5 - breath)),
            "ParamAngleX": fade * (11.4 * head.real + 2.2 * lag - 0.33 * yaw),
            "ParamAngleY": -fade
            * (
                2.15
                + 4.6 * energy
                + 8.4 * head.imag
                + 1.45 * pulse
                + 1.6 * (0.5 - breath)
            ),
            "ParamEyeballY": -fade * (0.23 + 0.47 * gaze.imag),
            "ParamEyeballX": fade * (0.59 * gaze.real - 0.15 * lag),
            "ParamHairFront": sway * 0.8,
            "ParamHairSide": sway * 0.76,
            "ParamHairBack": sway * 0.4,
            "ParamSkirtSwing": -sway * 0.51,
        }
        if style.poses and style.smile:
            # The authored poses already set the expression of the whole
            # face. Leave lip scale, brow offsets and extra blush at rest.
            level = style.smile * (min(1, (warmth - 0.18) / 0.76) + relief)
            opening = style.opening * style.smile * relief**2
            face.update(smile_pose(style.poses, level, blink, opening, fade))
            yield t, face
            continue

        smile = fade * style.smile * warmth
        brighten = fade * style.smile * relief
        brow = (
            fade * (0.1 - 0.33 * tension)
            + smile * (0.23 + 0.09 * effort)
            + 0.10 * brighten
        )
        angle = fade * (0.08 - 0.29 * energy) + 0.23 * smile * effort
        lids = 1 - fade * (0.99 * blink + 0.085 * tension * (1 - blink))
        lids += (1 - blink) * (0.075 * smile + 0.018 * brighten)
        old_form = fade * (0.31 + 0.14 * breath - 0.37 * energy)
        exhale = (1 - breath) ** 2
        opening = (0.032 + 0.14 * energy) * (0.24 + 0.54 * (1 - breath) + 0.21 * pulse)
        # Most of the phrase is a closed, lightly smiling mouth. Widen
        # and part the lips together only *after* the brow has relaxed.
        happy = (
            0.008 + 0.026 * exhale + 0.008 * effort + 0.34 * relief
        ) * style.opening
        face.update(
            {
                "ParamMouthForm": (1 - style.smile) * old_form
                + style.smile_form * smile,
                "ParamMouthOpenY": fade
                * ((1 - style.smile) * opening + style.smile * happy),
                "ParamMouthScaleX": 0.09 * smile + 0.65 * brighten,
                "ParamMouthScaleY": 0.05 * smile + 0.34 * brighten,
                "ParamCheek": 0.16 * smile + 0.22 * brighten,
                "ParamEyeLOpen": lids,
                "ParamEyeROpen": lids,
                "ParamEyeLSmile": 0.76 * smile + 0.22 * brighten,
                "ParamEyeRSmile": 0.76 * smile + 0.22 * brighten,
                "ParamBrowLY": brow + 0.065 * fade * pressure.real,
                "ParamBrowRY": brow - 0.065 * fade * pressure.real,
                "ParamBrowLForm": 0.84 * smile,
                "ParamBrowRForm": 0.84 * smile,
                "ParamBrowLAngle": angle,
                "ParamBrowRAngle": angle,
            }
        )
        yield t, face


def joint_keys(points, tasks, solve):
    """Refine joint interpolation inside contact intervals only.

    Every rail corner and every change of the 30 Hz torso curves is
    already present in points. The target in between is a straight
    segment in screen space, even with the hands resting on a hold.
    """

    def insert(t, a, x, u, b, y, depth=0):
        if depth >= 7 or u - t < 2e-6:
            return
        mid = (t + u) / 2
        z = (a + b) / 2
        pose = solve(mid, z)
        if max(abs(r - (p + q) / 2) for p, q, r in zip(x, y, pose)) <= 0.0006:
            return
        yield from insert(t, a, x, mid, z, pose, depth + 1)
        yield mid, *pose
        yield from insert(mid, z, pose, u, b, y, depth + 1)

    spans = iter((q.start, q.end) for q in tasks if not q.idle and q.end > q.start)
    span = next(spans, None)
    last = None
    for t, z in points:
        pose = solve(t, z)
        while span and t > span[1] + 1e-7:
            span = next(spans, None)
        if span and last and last[0] >= span[0] - 1e-7:
            yield from insert(*last, t, z, pose)
        yield t, *pose
        last = t, z, pose


def schedule_score(notes, duration, config, locks=None, *, beam=12):
    """Complete the chart decomposition without requiring a pose solver."""
    if (
        min(n.start for n in notes) < 0
        or max(n.end for n in notes) > round(duration, 7) + 1e-7
    ):
        raise ValueError("Chart exceeds decoded audio interval")

    def solve(score, hands, opening=None):
        return arrange(
            score,
            round(duration, 7),
            config.slide_mode,
            movement=config.movement,
            traces=designs(score, config.model_dump()),
            radius=config.radius,
            touch_offset_px=config.cabinet.touch_offset_px
            if config.cabinet
            else (0, 0),
            touch_sweep_offset_px=config.cabinet.touch_sweep_offset_px
            if config.cabinet
            else None,
            hand_scale=config.cabinet.hand_scale
            if config.cabinet and config.cabinet.palm_slides
            else None,
            hands=hands,
            starts=locks.starts if locks else None,
            opening=opening,
            beam=beam,
        )

    # Match chart.js: a head first appears 1.28 radii before its hit.
    # Give the player three frames to read the incoming pattern. A long
    # HOLD and a visible star reveal their entire tails at that point.
    first = min(n.start for n in notes)
    until = first + 1.28 / config.preview.note_speed + 3 / 60
    visible = [i for i, n in enumerate(notes) if n.head <= until + 1e-7]
    hands = locks.hands if locks else {}
    opening = {}
    if len(visible) < len(notes) and any(
        notes[i].start <= first + 1e-7 and i not in hands for i in visible
    ):
        local = {j: hands[i] for j, i in enumerate(visible) if i in hands}
        try:
            arms, _ = solve([notes[i] for i in visible], local)
        except ScheduleError:
            # An isolated prefix can lack a shared contact or a relay.
            # Report errors only from the complete chart.
            pass
        else:
            opening = {
                visible[j]: h
                for h, tasks in enumerate(arms)
                for task in tasks
                for j in task.events
                if notes[visible[j]].start <= first + 1e-7
            }
    return solve(notes, hands, opening)


def alternatives(arms, failure):
    """Try the owner of the failed pose, then its closest neighbours."""
    jobs = [q for q in arms[failure.side] if q.events]
    t = failure.time
    closest = sorted(jobs, key=lambda q: max(0, q.start - t, t - q.end))
    for job in closest[:4]:
        if job is not closest[0] and max(0, job.start - t, t - job.end) > 0.50:
            break
        yield job.events


def generate(
    notes,
    duration,
    rig,
    config,
    *,
    performance=None,
    locks=None,
    on_plan=None,
    max_attempts=3,
):
    """Resolve a schedule first. Never retry or override a supplied plan."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive")
    manual = locks is not None
    limit = 1 if manual else max_attempts
    candidates = []
    seen = set()
    beam = 12
    pose_failure = None
    for attempt in range(1, limit + 1):
        try:
            arms, timing = schedule_score(notes, duration, config, locks, beam=beam)
        except ScheduleError as error:
            if manual:
                raise
            failure = str(error)
        else:
            if on_plan:
                on_plan(arms, timing)
            try:
                motion = animate(
                    notes, round(duration, 7), rig, config, arms, performance
                )
                if performance is not None and locks and locks.extra:
                    performance["manual_starts"] = locks.extra
                return motion, timing
            except PoseError as error:
                nearby = list(alternatives(arms, error))
                labels = ", ".join(
                    handplan.label(notes, i) for group in nearby[:2] for i in group
                )
                failure = f"{error}。附近音符 {labels}"
                if manual:
                    raise ValueError(f"手动手序冲突，{failure}") from error
                pose_failure = failure
                fixes = []
                for group in nearby:
                    # Alternative constraints are local. Never swap every
                    # hit in the song, or silently shift the chart clock.
                    forced = dict(locks.hands) if locks else {}
                    forced.update(dict.fromkeys(group, 1 - error.side))
                    key = tuple(sorted(forced.items()))
                    if key not in seen:
                        seen.add(key)
                        fixes.append(handplan.Locks(hands=forced))
                # A later failure can be a different passage. Keep the
                # earlier repair while trying to fix this one first.
                candidates[:0] = fixes
        if attempt < limit:
            if candidates:
                locks = candidates.pop(0)
                change = "，".join(f"#{i} → {'RL'[h]}" for i, h in locks.hands.items())
            else:
                # A narrow beam may have discarded an earlier free hand.
                if beam >= 96:
                    break
                beam *= 2
                locks = None
                change = f"保留 {beam} 条候选手序"
            print(
                f"手序重试 {attempt + 1}/{limit}，{failure}。尝试{change}",
                file=sys.stderr,
                flush=True,
            )
    raise ValueError(f"自动手序尝试 {attempt} 次仍有冲突，{pose_failure or failure}")


def animate(notes, duration, rig, config, arms, performance=None):
    curves = []
    ranges = rig["ranges"]
    depth = all(ranges.get(f"ParamArm{hand}9") == [-1, 0, 1] for hand in "RL")
    moving = bool(
        config.cabinet
        and config.cabinet.posture
        and rig.get("posture")
        and all(rig["posture"])
    )
    native = bool(config.cabinet and config.cabinet.native)
    if native and config.dynamics:
        dynamics.attacks(arms, notes, config.movement)
    wheels = (
        list(sweeps.solo_wheels(arms, config.movement.sweep_interval))
        if native and config.dynamics
        else []
    )
    paths, lifts = coordinate(
        arms,
        config.radius,
        wheels=wheels,
        stabilize_elbows=bool(config.cabinet and config.cabinet.stabilize_elbows),
        movement=config.movement,
    )
    turns = (
        list(wind_up(notes, arms, paths, config.movement.sweep_interval))
        if native
        else []
    )
    round_holds(wheels, paths, config.button_contact == "middle")
    transfers = list(rim_transfers(arms, paths)) if native else []
    tracks = timeline(arms, duration, config.radius)
    gestures_enabled = bool(
        depth
        and config.cabinet
        and config.cabinet.articulation
        and config.cabinet.palm_slides
        and config.slide_mode == "adaptive"
        and all(f"ParamHand{h}{f}" in ranges for h in "RL" for f in "FGIJ")
    )
    forms, breaks = flourishes(tracks, paths, lifts, duration, gestures_enabled)
    if performance is not None:
        performance.update(hand_states=tracks, rest_gestures=breaks)
        if inner := sweeps.lap_overlay(notes, config.movement.sweep_interval):
            performance["lap_pads"] = inner
    drives = (
        [
            dynamics.drive(tasks, paths[h], h, duration, config.movement)
            for h, tasks in enumerate(arms)
        ]
        if native and config.dynamics
        else None
    )
    solver = UnitArm if native else Arm
    solvers = [solver(rig, h, config) for h in range(2)]
    # Keep the finger as the grip reference through the free return
    # across the top of the rim. Blending straight to a palm target
    # would raise the whole hand by a finger length in mid-flight.
    ready = [[], []]
    for wheel in wheels:
        if wheel.pickup:
            ready[wheel.hand].append((wheel.pickup.start, wheel.start))
        if wheel.return_at:
            end = wheel.overhead.end
            ready[1 - wheel.hand].append((end, min(end + 0.16, wheel.return_at)))
    grips = [
        grip(
            tracks["RL"[h]],
            duration,
            drives[h] if drives else None,
            arms[h],
            ready[h],
        )
        if native and config.button_contact == "middle"
        else None
        for h in range(2)
    ]
    stage = posture.stage_motion(notes, duration)
    if moving:
        turning = (
            all(arm.posture.get("turns") for arm in solvers)
            and ranges["ParamPositionY"][0] <= -9.65
        )
        candidate = posture.stage_motion(
            notes,
            duration,
            paths,
            turn=turning,
            sweep_interval=config.movement.sweep_interval,
        )
        if drives and turning:
            support = posture.low_landings(notes, paths, len(candidate))
            candidate = list(
                dynamics.weight_shift(candidate, drives, duration, support)
            )
            dynamics.shoulder_chain(
                candidate, paths, support, config.movement.shoulder_follow
            )
            posture.align_shoulders(candidate, arms, config.movement.axis_alignment)
            sweeps.counterbalance(candidate, wheels, config.movement)
            if config.button_contact == "middle":
                dynamics.support_buttons(
                    candidate,
                    (tracks["R"], tracks["L"]),
                    paths,
                    config.movement.shoulder_follow,
                )
            sweeps.turn_body(candidate, turns, config.movement)
        stage = (
            posture.limit_reach(candidate, paths, solvers, grips)
            if native
            else posture.limit_crouch(candidate, stage, paths, solvers)
        )
        if drives and turning:
            for i, name in enumerate(
                ("ParamPositionX", "ParamBreath", "ParamShoulderR", "ParamShoulderL"), 7
            ):
                curves.append(
                    curve(name, ((p[0], p[i]) for p in stage), duration, ranges)
                )
        if turning:
            curves.append(
                curve(
                    "ParamBodyAngleX", ((p[0], p[6]) for p in stage), duration, ranges
                )
            )
        for i, name in enumerate(("ParamBodyAngleZ", "ParamPositionY"), 1):
            curves.append(curve(name, ((p[0], p[i]) for p in stage), duration, ranges))
    articulated = config.cabinet and config.cabinet.articulation
    bearings = []
    if articulated:
        for h, (tasks, points) in enumerate(zip(arms, paths)):
            arm = solvers[h]
            body = (
                (lambda t, arm=arm: arm.body_transform(*posture.at(stage, t)))
                if moving
                else None
            )
            axes = dict(
                gesture(
                    tasks,
                    points,
                    h,
                    duration,
                    config,
                    body,
                    lifts[h],
                    drives[h] if drives else None,
                )
            )
            bearings.append((axes, body))
        if native:
            palms.steer(arms, paths, [a for a, _ in bearings], config, grips)
            twists = guard_holds(wheels, bearings, config.button_contact == "middle")
            stagger_elbows(turns, bearings, paths, config.button_contact == "middle")
            reach_over(transfers, bearings, notes, config)
    for h, (tasks, points) in enumerate(zip(arms, paths)):
        arm = solvers[h]
        controls = None
        spread = grips[h]
        if articulated:
            axes, body = bearings[h]
            if native:
                axes[7], axes[8], controls = bake_projection(
                    points, arm, config, body, axes, spread, tasks, twists[h]
                )
            for axis, values in axes.items():
                name = f"ParamArm{'RL'[h]}{axis}"
                if axis == 9 and not depth:
                    continue
                tolerance = 0.001 if axis == 9 or (native and axis == 7) else 0.018
                if axis == 8 and ranges[name][2] == 1:
                    values = [(t, v / 40) for t, v in values]
                    tolerance /= 40
                curves.append(curve(name, values, duration, ranges, tolerance))

        def local(t, z, arm=arm):
            return arm.compensate(z, *posture.at(stage, t)) if moving else z

        if native:
            arm.prepare(
                ((t, local(t, z)) for t, z in points),
                duration,
                (
                    lambda t, arm=arm, controls=controls, spread=spread: arm.lower(
                        -9 - controls[7](t), spread(t)
                    )
                )
                if spread
                else None,
            )

        def solve(t, z, arm=arm, h=h, controls=controls, local=local, spread=spread):
            u = local(t, z)
            try:
                if native:
                    fingers = (
                        spread(t)
                        if spread
                        else sample(drives[h].fingers, t)
                        if drives
                        else 0
                    )
                    pose = arm.pose(u, t, -9 - controls[7](t), fingers, controls[9](t))
                    return (*pose, fingers) if drives or spread else pose
                return arm.solve(u)
            except ValueError as error:
                raise PoseError(h, t, error) from error

        poses = list(joint_keys(points, tasks, solve))
        binding = config.arms[h]
        names = [a.id for a in binding.axes]
        if native:
            names.extend(f"ParamArm{'RL'[h]}{j}" for j in (3, 4, 5))
            if drives or spread:
                names.append(f"ParamFinger{'RL'[h]}")
        for j, name in enumerate(names, 1):
            curves.append(
                curve(
                    name,
                    ((p[0], p[j]) for p in poses),
                    duration,
                    ranges,
                    0.00025,
                )
            )
        changed = set(names)
        for form, keys in forms[h].items():
            name = f"ParamHand{'RL'[h]}{form}"
            base = float(form == "I")
            curves.append(
                curve(name, [(0, base), *keys, (duration, base)], duration, ranges)
            )
            changed.add(name)
        for name, value in binding.fixed.items():
            if name in changed:
                continue
            curves.append(curve(name, [(0, value)], duration, ranges))
    faces = (
        list(expression(stage, duration, config.face, notes=notes, paths=paths))
        if config.expressions
        else []
    )
    look_down(faces, breaks)
    if faces and ("ParamHairBackA" in ranges or "ParamHairBack" in ranges):
        costume_motion(stage, faces, config.movement, ranges)
    for name in faces[0][1] if faces else ():
        if name not in ranges or any(c["Id"] == name for c in curves):
            continue
        curves.append(
            curve(
                name,
                [(t, f[name]) for t, f in faces] + [(duration, ranges[name][1])],
                duration,
                ranges,
                0.055 if "Angle" in name else 0.006,
            )
        )
    segments = sum((len(c["Segments"]) - 2) // 3 for c in curves)
    meta = {
        "Duration": duration,
        "Fps": config.fps,
        "Loop": False,
        "AreBeziersRestricted": True,
        "CurveCount": len(curves),
        "TotalSegmentCount": segments,
        "TotalPointCount": segments + len(curves),
        "UserDataCount": 0,
        "TotalUserDataSize": 0,
        "FadeInTime": 0,
        "FadeOutTime": 0,
    }
    return {"Version": 3, "Meta": meta, "Curves": curves, "UserData": []}
