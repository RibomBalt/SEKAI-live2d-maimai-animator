"""Anticipate upcoming contacts with a smooth, coupled weight shift."""

from bisect import bisect_left, bisect_right
from itertools import pairwise
from math import ceil, cos, exp, pi

from .articulation import smooth
from .plan import frames


def low_reaches(paths, duration):
    """Anticipate a low strike or a slide passing below the waist.

    A short peak-hold includes very fast strokes in the 30 Hz posture signal.
    Use the lower hand, even when the other hand is reaching up at the same time.
    """
    height = [0.0] * (ceil(duration * 30) + 1)
    for path in paths:
        for t, p in path:
            k = round(t * 30)
            u = max(0.0, min(1.0, (p.imag - 0.28) / 0.5))
            height[k] = max(height[k], u * u * (3 - 2 * u))
    envelope = [max(height[max(0, k - 3) : k + 6]) for k in range(len(height))]
    return smooth(envelope, 8)


def stage_motion(notes, duration, paths=()):
    # Look ahead just under one beat. Each chord contributes its center of pressure.
    hits = [n for n in notes if n.kind not in ("slide", "wifi")]
    times = [n.start for n in hits]
    points = [n.path[0][1] for n in hits]
    down = low_reaches(paths, duration)
    pressure = 0j
    energy = 0
    lean = height = 0
    records = []
    for k in range(ceil(duration * 30) + 1):
        t = min(k / 30, duration)
        upcoming = t + 0.17
        a = bisect_left(times, upcoming - 0.43)
        b = bisect_right(times, upcoming + 0.43)
        weight = 0
        pos = 0j
        pulse = 0
        for i in range(a, b):
            w = 0.5 + 0.5 * cos((times[i] - upcoming) * pi / 0.43)
            pos += w * points[i]
            weight += w
            pulse = max(pulse, exp(-(((t - times[i] + 0.018) / 0.094) ** 2)))
        pressure += 0.30 * (pos / max(1, weight) - pressure)
        energy += 0.16 * (min(1, weight / 4.6) - energy)
        lean += 0.29 * (6.3 * pressure.real - lean)
        height += 0.38 * (
            -1.15 * energy - 3.35 * max(0, pressure.imag) - 0.8 * pulse - height
        )
        fade = max(0, min(1, t / 0.35, (duration - t) / 0.45))
        records.append(
            (t, fade * lean, fade * (height - 3.0 * down[k]), pressure, energy, pulse)
        )
    return records


def constraints(stage, paths, arms, *, check_speed=True):
    """Locate joint saturation and excessive speed before adding body motion."""
    for arm, path in zip(arms, paths):
        previous = None
        for t, z in path:
            target = arm.compensate(z, *at(stage, t))
            pose, error = arm.fit(target)
            if error > 0.05:
                yield t
            if not check_speed or abs(t * 60 - round(t * 60)) > 1e-5:
                continue
            if previous and any(
                abs(x - y) > 0.375 * width
                for x, y, width in zip(pose, previous, arm.spans)
            ):
                yield t
            previous = pose


def limit_crouch(stage, baseline, paths, arms):
    """Leave room for both arms while keeping every hand target fixed.

    Ease off extra crouch around high reaches. At a lateral joint stop,
    lifting the torso can make matters worse. Reduce the waist angle locally
    if the arm still cannot reach, then recheck the two hands together.
    """
    for axis, caps in ((2, (0.5, 0.25, 0.0)), (1, (0.875, 0.75, 0.5, 0.0))):
        full = stage
        weight = [1.0] * len(stage)
        for cap in caps:
            # Fast turns can require rapid joint motion without saturating
            # the arm. Keep lateral momentum unless we miss a target.
            affected = constraints(stage, paths, arms, check_speed=axis == 2)
            violations = {round(t * 30) for t in affected}
            if not violations:
                return stage
            for center in violations:
                for k in range(max(0, center - 10), min(center + 11, len(weight))):
                    s = max(0, abs(k - center) - 2) / 8
                    limit = cap + (1 - cap) * (1 - cos(s * pi)) / 2
                    weight[k] = min(weight[k], limit)
            stage = []
            for record, base, w in zip(full, baseline, weight, strict=True):
                neutral = base[2] if axis == 2 else 0.0
                value = neutral + w * (record[axis] - neutral)
                stage.append((*record[:axis], value, *record[axis + 1 :]))
    return stage


def at(records, t):
    if not records:
        return 0, 0
    i = min(int(t * 30), len(records) - 2)
    a, x, y, *_ = records[i]
    b, u, v, *_ = records[i + 1]
    f = (t - a) / (b - a)
    return x + f * (u - x), y + f * (v - y)


def dense(points):
    """When a hand is stationary it still has to counter the moving torso."""
    items = list(points)
    for (t, x), (s, y) in pairwise(items):
        yield t, x
        for u in frames(t, s):
            yield u, x + (y - x) * ((u - t) / (s - t))
    yield items[-1]
