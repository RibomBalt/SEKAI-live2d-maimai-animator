"""Anticipate upcoming contacts with a smooth, coupled weight shift."""

from bisect import bisect_left, bisect_right
from itertools import pairwise
from math import ceil, cos, exp, pi

from .articulation import ease, smooth
from .config import DEFAULT_SWEEP_MS
from .plan import frames
from .sweeps import accents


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


def low_landings(notes, paths, length):
    """Lean towards the midpoint when both palms finish at the lower rim.

    Two rails ending on one sensor have separate palm centres. Their
    midpoint is a better guide for the shoulders than the next tap.
    When a slide ends beside the other hand, centre the torso between
    them instead of already leaning away towards a future note.
    """
    support = [(0, 0)] * length
    if len(paths) != 2 or not all(paths):
        return support

    def at(path, t):
        j = bisect_left(path, t, key=lambda pair: pair[0])
        if j == 0 or j == len(path):
            return path[0 if not j else -1][1]
        a, x = path[j - 1]
        b, y = path[j]
        return x + (y - x) * ((t - a) / (b - a))

    ends = {n.end for n in notes if n.kind == "slide" and n.path[-1][1].imag > 0.85}
    for t in sorted(ends):
        a, b = (at(path, t) for path in paths)
        if min(a.imag, b.imag) < 0.82 or abs(a.real - b.real) < 0.55:
            continue
        tilt = min(5.5, max(-5.5, 7 * (a.real + b.real)))
        for i in range(max(0, int(t * 30) - 11), min(length, ceil(t * 30) + 11)):
            dt = i / 30 - t
            u = min(1, max(0, (abs(dt) - 0.03) / (0.33 if dt < 0 else 0.29)))
            w = (1 + cos(pi * u)) / 2
            if w > support[i][0]:
                support[i] = w, tilt
    return support


def stage_motion(
    notes, duration, paths=(), *, turn=False, sweep_interval=DEFAULT_SWEEP_MS / 1000
):
    # Look ahead just under one beat. Each chord contributes its center of pressure.
    hits = [n for n in notes if n.kind not in ("slide", "wifi")]
    times = [n.start for n in hits]
    points = [n.path[0][1] for n in hits]
    down = low_reaches(paths, duration)
    drive = accents(notes, duration, sweep_interval) if turn else None
    support = low_landings(notes, paths, len(down)) if turn else None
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
        shift = lean
        rise = height - 3.0 * down[k]
        extra = ()
        if drive:
            tilt, descent, yaw = drive[k]
            shift = max(-7, min(7, lean + tilt))
            weight, aim = support[k]
            shift += weight * (aim - shift)
            rise = max(-9.65, min(0, rise - descent))
            extra = (fade * max(-9.5, min(9.5, yaw)),)
        records.append((t, fade * shift, fade * rise, pressure, energy, pulse, *extra))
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
    axes = [(2, (0.5, 0.25, 0.0)), (1, (0.875, 0.75, 0.5, 0.0))]
    if len(stage[0]) > 6:
        axes.append((6, (0.5, 0.0)))
    for axis, caps in axes:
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
    torso = x + f * (u - x), y + f * (v - y)
    if len(records[i]) > 6:
        return (
            *torso,
            *(a + f * (b - a) for a, b in zip(records[i][6:], records[i + 1][6:])),
        )
    return torso


def dense(points):
    """When a hand is stationary it still has to counter the moving torso."""
    items = list(points)
    for (t, x), (s, y) in pairwise(items):
        yield t, x
        for u in frames(t, s):
            yield u, x + (y - x) * ((u - t) / (s - t))
    yield items[-1]


def limit_reach(stage, paths, arms, grips=None):
    """Ease back from a native cross-body limit for the whole phrase.

    Use a single weight for both sides so a reach cannot pull one shoulder
    away from the body. Evaluate subframe contact keys as well.
    """
    weights = [1.0] * len(stage)
    for h, (arm, points) in enumerate(zip(arms, paths)):
        grip = grips[h] if grips else None
        for t, point in points:
            k = min(len(stage) - 2, int(t * 30))
            pose = at(stage, t)
            spread = grip(t) if grip else 0.0
            hi = max(weights[k], weights[k + 1])

            def fits(weight, arm=arm, point=point, pose=pose, spread=spread):
                q = arm.compensate(point, *(x * weight for x in pose))
                return arm.can_reach(q, spread)

            if fits(hi):
                continue
            lo = 0.0
            for _ in range(9):
                mid = (lo + hi) / 2
                if fits(mid):
                    lo = mid
                else:
                    hi = mid
            for i in range(max(0, k - 12), min(len(stage), k + 13)):
                s = max(0, abs(i - 30 * t) - 2) / 10
                w = lo + (1 - lo) * (1 - cos(pi * min(1, s))) / 2
                weights[i] = min(weights[i], w)
    return [
        (t, w * x, w * y, p, e, a, *(w * z for z in extra))
        for (t, x, y, p, e, a, *extra), w in zip(stage, weights)
    ]


def paired_positions(arms):
    """Read the line between two simultaneous contacts in screen space.

    A held key can support several taps. Sample sustained pairs as well,
    but don't infer an axis from the position of an idle or lifted hand.
    """
    first, second = ([q for q in arm if not q.idle] for arm in arms)
    j = 0
    for a in first:
        while j < len(second) and second[j].end < a.start - 1e-6:
            j += 1
        for i in range(j, len(second)):
            b = second[i]
            if b.start > a.end + 1e-6:
                break
            start = max(a.start, b.start)
            end = min(a.end, b.end)
            count = max(1, ceil((end - start) * 5))
            for step in range(count + 1 if end > start + 0.1 else 1):
                t = start + (end - start) * step / count
                x, y = (
                    q.note.at(t) if q.note and q.end > q.start else q.first
                    for q in (a, b)
                )
                yield t, x, y


def paired_contacts(arms):
    for t, x, y in paired_positions(arms):
        line = y - x
        size = abs(line)
        if size < 0.28:
            continue
        # sin(2θ) is signed and invariant under hand exchange.
        incline = 2 * line.real * line.imag / size**2
        yield t, incline * ease((size - 0.28) / 0.36)


def release_opposite_lean(stage, arms, target):
    """Follow both hands out to the rim when a diagonal collapses.

    On a one-sided unison the previous line between the hands has lost
    its leverage. Keeping the high shoulder raised on that side can force
    the forearm past its limit. Ease back to the underlying reach in time
    for the contact, then rejoin the phrase on the next separate pair.
    """
    release = [0.0] * len(stage)
    for t, x, y in paired_positions(arms):
        centre = (x.real + y.real) / 2
        effort = ease((abs(centre) - 0.41) / 0.32)
        if not effort:
            continue
        for i in range(
            max(0, int((t - 0.38) * 30)), min(len(stage), ceil((t + 0.42) * 30))
        ):
            if centre * target[i] >= 0:
                continue
            dt = stage[i][0] - t
            strength = effort * ease((dt + 0.38) / 0.28) * ease((0.42 - dt) / 0.29)
            release[i] = max(release[i], strength)
    return [w * (1 - amount) for w, amount in zip(target, release)]


def diagonal_phrases(arms):
    """Pool a repeated diagonal into one stance, including delayed slides."""
    group = []
    for t, v in paired_contacts(arms):
        # A slide tail level with the intervening tap carries no tilt
        # information. In particular its signed round-off must not
        # split one of two otherwise mirrored runs.
        if abs(v) < 0.45:
            continue
        if group and (t - group[-1][0] > 0.68 or v * group[-1][1] < 0):
            yield from stance(group)
            group = []
        if not group or t - group[-1][0] > 0.055:
            group.append((t, v))
    yield from stance(group)


def stance(group):
    if len(group) < 3:
        return
    a, b = group[0][0], group[-1][0]
    strength = ease((b - a - 0.36) / 0.60)
    if strength:
        yield a, b, strength * sum(x for _, x in group) / len(group)


def align_shoulders(stage, arms, gain):
    """Hold the average shoulder line across a diagonal phrase.

    Cross-fade opposing stances before the next pair lands. Wheel and
    full-turn choreography can take over this pose further downstream.
    """
    if not gain:
        return
    target = [0.0] * len(stage)
    for start, end, amount in diagonal_phrases(arms):
        for i in range(
            max(0, int((start - 0.52) * 30)), min(len(stage), ceil((end + 0.45) * 30))
        ):
            t = stage[i][0]
            influence = ease((t - start + 0.52) / 0.47) * ease((end + 0.45 - t) / 0.4)
            target[i] += gain * influence * amount
    target = release_opposite_lean(stage, arms, target)
    for i, w in enumerate(smooth(target, 4)):
        if not w:
            continue
        t, lean, y, pressure, energy, pulse, yaw, x, breath, right, left = stage[i]
        weight = min(1, abs(w)) * ease(t / 0.4) * ease((stage[-1][0] - t) / 0.48)
        side = 1 if w > 0 else -1
        # Keep the feet planted. The spine inclines toward the low
        # shoulder, with the hips partway back under the centre of mass.
        lean += weight * (side * 5.4 - 0.78 * lean)
        yaw += weight * (side * 4.5 - 0.70 * yaw)
        x += weight * (-side * 0.85 - 0.60 * x)
        y -= weight * 0.84
        shoulders = side * 3.15 * weight
        stage[i] = (
            t,
            max(-7, min(7, lean)),
            max(-9.65, y),
            pressure,
            energy,
            pulse,
            max(-9.5, min(9.5, yaw)),
            x,
            breath,
            max(-9.5, min(9.5, right + shoulders)),
            max(-9.5, min(9.5, left - shoulders)),
        )
