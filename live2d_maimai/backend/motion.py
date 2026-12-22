from math import exp, sin

from . import posture
from .articulation import gesture
from .clearance import coordinate
from .ik import Arm
from .plan import arrange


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


def curve(name, values, duration, ranges, tolerance=0.0008):
    low, _, high = ranges[name]
    points = {}
    for t, v in values:
        if not low <= v <= high:
            raise ValueError(f"{name} exceeds [{low},{high}]")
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


class FollowThrough:
    """Damped response to a moving attachment point in screen coordinates."""

    def __init__(self, frequency):
        self.frequency = frequency
        self.position = self.velocity = 0j

    def step(self, target):
        # Two semi-implicit 60 Hz steps per 30 Hz body sample.
        w = self.frequency
        for _ in range(2):
            self.velocity += (
                w * w * (target - self.position) - 1.45 * w * self.velocity
            ) / 60
            self.position += self.velocity / 60
        return self.position


def costume_motion(stage, faces):
    """V2 bangs, side locks, back hair, headpiece, shoulder trim and bow.

    Only secondary channels that move visible parts of the supplied unit
    costume and leave both palm meshes in place are used here.
    """
    fringe, lock, tips, back, bow = [FollowThrough(w) for w in (25, 18, 13, 10, 19)]
    for (_, lean, height, *_), (t, params) in zip(stage, faces, strict=True):
        chest = complex(0.12 * lean, -0.14 * height)
        head = chest + complex(
            0.025 * params["ParamAngleX"] + 0.031 * params["ParamAngleZ"],
            -0.025 * params["ParamAngleY"],
        )
        top = fringe.step(head) - head
        side = lock.step(head) - head
        tip = tips.step(lock.position) - lock.position
        tail = back.step(head) - head
        ribbon = bow.step(chest) - chest
        values = {
            "ParamHairFront": 0.92 * top.real,
            "ParamHairFront2": 0.63 * side.real,
            "ParamHairSideA": 0.51 * side.real,
            "ParamHairSideA2": 0.43 * tip.real,
            "ParamHairBackA": 0.22 * tail.real,
            "ParamHairBackA2": 0.18 * tip.real,
            "ParamHairBackB": 0.22 * side.real,
            "ParamHairBackB2": 0.17 * tail.real,
            "ParamHairHuwa": -0.39 * side.imag,
            "ParamHairHuwa2": -0.35 * tip.imag,
            "ParamHeadSwingA": 0.83 * top.real,
            "ParamHeadSwingB": -0.73 * top.imag,
            "ParamBodySwingB": -0.67 * ribbon.imag,
            "ParamBodySwingC": 0.68 * ribbon.real,
            "ParamBodySwingE": 0.54 * ribbon.real,
            "ParamSkirtSwing": 0.33 * ribbon.real,
        }
        fade = min(1, t / 0.4, (faces[-1][0] - t) / 0.4)
        params.update({k: fade * max(-0.4, min(0.4, v)) for k, v in values.items()})


def expression(stage, duration):
    glance = 0j
    lag = 0.0
    for t, _, _, pressure, energy, pulse in stage:
        fade = max(0, min(1, t, duration - t))
        glance += 0.29 * (pressure - glance)
        lag += 0.16 * (glance.real - lag)
        blink = exp(-((((t + 1.35) % 3.77 - 1.885) / 0.062) ** 2))
        sway = fade * (0.56 * (lag - glance.real) + 0.06 * sin(3.5 * t))
        yield (
            t,
            {
                "ParamAngleZ": fade * (2.8 * sin(2.5 * t) - 4.8 * glance.real),
                "ParamAngleX": fade * (9.2 * glance.real + 2.7 * sin(1.67 * t)),
                "ParamAngleY": -fade
                * (2.4 + energy * 3.8 + 7.5 * glance.imag + 1.4 * pulse),
                "ParamMouthForm": fade * (0.38 + 0.30 * energy),
                "ParamMouthOpenY": fade
                * (0.04 + 0.2 * energy)
                * (0.5 + 0.5 * sin(6 * t)),
                "ParamEyeLOpen": 1 - fade * blink,
                "ParamEyeROpen": 1 - fade * blink,
                "ParamEyeballY": -fade * (0.26 + 0.44 * glance.imag),
                "ParamEyeballX": fade * 0.54 * glance.real,
                "ParamBrowLY": fade * (0.13 - 0.26 * energy),
                "ParamBrowRY": fade * (0.13 - 0.26 * energy),
                "ParamHairFront": sway * 0.8,
                "ParamHairSide": sway * 0.76,
                "ParamHairBack": sway * 0.4,
                "ParamSkirtSwing": -sway * 0.51,
            },
        )


def generate(notes, duration, rig, config):
    duration = round(duration, 7)
    if min(n.start for n in notes) < 0 or max(n.end for n in notes) > duration:
        raise ValueError("Chart exceeds decoded audio interval")
    curves = []
    ranges = rig["ranges"]
    depth = all(ranges.get(f"ParamArm{hand}9") == [-1, 0, 1] for hand in "RL")
    moving = bool(
        config.cabinet
        and config.cabinet.posture
        and rig.get("posture")
        and all(rig["posture"])
    )
    arms, timing = arrange(notes, duration, config.slide_mode, radius=config.radius)
    paths, lifts = coordinate(
        arms,
        config.radius,
        stabilize_elbows=bool(config.cabinet and config.cabinet.stabilize_elbows),
    )
    solvers = [Arm(rig, h, config) for h in range(2)]
    stage = posture.stage_motion(notes, duration)
    if moving:
        stage = posture.limit_crouch(
            posture.stage_motion(notes, duration, paths), stage, paths, solvers
        )
        for i, name in enumerate(("ParamBodyAngleZ", "ParamPositionY"), 1):
            curves.append(curve(name, ((p[0], p[i]) for p in stage), duration, ranges))
    for h, (tasks, points) in enumerate(zip(arms, paths)):
        arm = solvers[h]
        if config.cabinet and config.cabinet.articulation:
            body = (
                (lambda t, arm=arm: arm.body_transform(*posture.at(stage, t)))
                if moving
                else None
            )
            for axis, values in gesture(
                tasks, points, h, duration, config, body, lifts[h]
            ):
                name = f"ParamArm{'RL'[h]}{axis}"
                if axis == 9 and not depth:
                    continue
                tolerance = 0.001 if axis == 9 else 0.018
                if axis == 8 and ranges[name][2] == 1:
                    values = [(t, v / 40) for t, v in values]
                    tolerance /= 40
                curves.append(curve(name, values, duration, ranges, tolerance))
        poses = []
        for t, z in points:
            u = arm.compensate(z, *posture.at(stage, t)) if moving else z
            try:
                poses.append((t, *arm.solve(u)))
            except ValueError as error:
                raise ValueError(f"hand {h} at {t:.5f} {z} {error}") from error
        binding = config.arms[h]
        for j in [1, 2]:
            curves.append(
                curve(
                    binding.axes[j - 1].id,
                    ((p[0], p[j]) for p in poses),
                    duration,
                    ranges,
                    0.008,
                )
            )
        for name, value in binding.fixed.items():
            curves.append(curve(name, [(0, value)], duration, ranges))
    faces = list(expression(stage, duration)) if config.expressions else []
    if faces and "ParamHairSideA" in ranges and "ParamHairBackA" in ranges:
        costume_motion(stage, faces)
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
    return {"Version": 3, "Meta": meta, "Curves": curves, "UserData": []}, timing
