"""Project the elbow behind a rigid glove for middle-finger presses."""

from bisect import bisect_left
from cmath import phase, rect
from itertools import pairwise
from math import acos, degrees, hypot, radians, sqrt

from .articulation import Projection, ease, project_forearm
from .plan import PoseError

# Arm8 encodes (degrees + 45) / 2.5. A visible part of the forearm
# should remain even when the elbow points almost straight at the glass.
MIN_ANGLE, MAX_ANGLE = -145.0, 55.0
TURN_RATE = 14.5 * 60
CROSSOVER_RATE = 17.4 * 60
MIN_PROJECTION = 0.085


def reach(row: Projection, cam):
    """Wrist depth and the wrist-to-marker vector in the forearm frame.

    A finger press puts the wrist further from the glass. Neither that
    depth nor elbow flexion changes the shape of the hand. Only a lift
    changes its uniform scale, as in the cabinet camera.
    """
    retreat = 0.14 * cam.reach_depth * row.lift
    depth = (
        cam.reach_depth
        + row.shoulder_shift
        - retreat
        - 0.16 * cam.forearm_length * row.weight
    )
    scale = cam.hand_scale / (1 + retreat / 1150)
    return depth, row.hand * rect(scale, row.bend)


def cone(row, geometry, cam, *, reserve=False, allowance=0.0):
    """Bearings that leave room for the wrist and the projected forearm.

    With the lower arm's projection held fixed, the other two sides
    of the shoulder-elbow-marker triangle are known. Intersect both
    sectors with the angle range, including a sector wrapping past 180°.
    """
    depth, hand = geometry
    length = cam.forearm_length
    projection = length * (0.125 if reserve else 0.092)
    radius = cam.upper_length + allowance
    limit = radius**2 - (depth - sqrt(length**2 - projection**2)) ** 2
    distance = abs(row.delta)
    lo, hi = MIN_ANGLE, MAX_ANGLE
    if not reserve:
        # Do not follow a disconnected sector around the far side of
        # the shoulder just to show a few more pixels of forearm.
        lo = max(lo, row.bearing - 40)
        hi = min(hi, row.bearing + 40)
    if distance < 0.01 or (distance + abs(hand + projection)) ** 2 <= limit:
        return [(lo, hi)]
    if distance**2 >= limit:
        if reserve:
            return [(lo, hi)]
        # Near full extension the ray can meet the sphere only at a
        # longer projection. Use the tangent rather than the short end.
        q = row.delta * rect(1, -radians(row.bearing)) - hand
        projection = max(projection, length * q.real / hypot(q.real, depth))
        forward = sqrt(max(0.0, length**2 - projection**2))
        limit = radius**2 - (depth - forward) ** 2
    offset = hand + projection
    s = abs(offset)
    cosine = (distance**2 + s**2 - limit) / (2 * distance * s)
    half = degrees(acos(min(1, max(-1, cosine))))
    axis = degrees(phase(row.delta * offset.conjugate()))
    return [
        (max(lo, a - half), min(hi, a + half))
        for a in (axis - 360, axis, axis + 360)
        if a + half >= lo and a - half <= hi
    ]


def nearest(sectors, angle):
    return min(
        (max(lo, min(hi, angle)) for lo, hi in sectors), key=lambda a: abs(a - angle)
    )


def aim(row, geometry, cam):
    """Relax the elbow under a low key. Keep existing open-palm grips."""
    # A coupled wind-up already aims both elbows together. Independent
    # low-key steering here would swing one through the other.
    if row.shoulder_shift:
        return row.bearing, 0.0, None
    if not row.weight:
        length, angle = project_forearm(
            row.delta,
            row.lift,
            radians(row.bearing),
            row.bend,
            abs(row.hand),
            cam,
            MIN_PROJECTION,
        )
        return degrees(angle), 0.0, length
    depth, hand = geometry
    if (
        hypot(max(0, abs(row.delta) - abs(hand)), depth)
        > cam.upper_length + cam.forearm_length
    ):
        raise ValueError("Cannot reach the contact plane")
    low = ease((row.delta.imag / cam.upper_length - 0.37) / 0.26)
    own = ease((0.41 - abs(row.delta.real / cam.upper_length)) / 0.26)
    angle = row.bearing - 9 * low * own * row.weight
    sectors = cone(row, geometry, cam, reserve=True)
    return angle, nearest(sectors, angle) - angle if sectors else 0, None


def guide(rows, steering):
    """Ease into the correction over 100 ms, including subframe strikes."""
    times = [row.time for row in rows]
    positive, negative = [0.0] * len(times), [0.0] * len(times)
    for t, (_, bias, _) in zip(times, steering):
        if not bias:
            continue
        for i in range(bisect_left(times, t - 0.1), bisect_left(times, t + 0.1)):
            correction = bias * ease(1 - abs(times[i] - t) / 0.1)
            positive[i] = max(positive[i], correction)
            negative[i] = min(negative[i], correction)
    return [
        max(MIN_ANGLE, min(MAX_ANGLE, angle + pos + neg)) if row.weight else angle
        for row, (angle, _, _), pos, neg in zip(rows, steering, positive, negative)
    ]


def intersect(sectors, previous, step):
    """Reachable angles at a sample, given one or two incoming sectors."""
    out = []
    for lo, hi in sectors:
        for a, b in previous:
            x, y = max(a - step, lo), min(b + step, hi)
            if x <= y:
                if out and out[-1][1] >= x:
                    out[-1] = (out[-1][0], max(y, out[-1][1]))
                else:
                    out.append((x, y))
    return out


def anticipate(rows, geometry, cam, angles):
    """Carry both possible turns through a sweep, then trace one way back.

    A greedy choice sometimes starts on a sector that disappears a few
    frames later. In a fast reversal, prefer continuity to an extra turn
    of the elbow. Only the conflicting neighbourhood may use a small
    perspective allowance. The final solve still tries the exact length.
    """
    times = [row.time for row in rows]
    step = [
        (CROSSOVER_RATE if a.shoulder_shift or b.shoulder_shift else TURN_RATE)
        * (b.time - a.time)
        for a, b in pairwise(rows)
    ]
    spans = [
        cone(row, g, cam) if row.weight else [(a, a)]
        for row, g, a in zip(rows, geometry, angles)
    ]
    permitted = spans.copy()
    slack = [0.0] * len(rows)
    j = 0
    while j < len(rows):
        choices = spans[j]
        if j and (rows[j].weight or rows[j - 1].weight):
            choices = intersect(choices, permitted[j - 1], step[j - 1])
        if not choices and slack[j] < 0.065 * cam.upper_length:
            # Spread a tight passage in seconds, independently of the
            # number of extra contact keys on either side of this time.
            start = bisect_left(times, times[j] - 0.16)
            end = bisect_left(times, times[j] + 0.12)
            for k in range(start, end):
                slack[k] = min(cam.upper_length / 15, slack[k] + cam.upper_length / 60)
                if rows[k].weight:
                    spans[k] = cone(rows[k], geometry[k], cam, allowance=slack[k])
            j = start
            continue
        permitted[j] = choices or spans[j] or [(angles[j], angles[j])]
        j += 1
    for j in reversed(range(len(rows))):
        if not rows[j].weight:
            continue
        parts = permitted[j]
        if j + 1 < len(rows):
            a = angles[j + 1]
            parts = intersect(parts, [(a, a)], step[j]) or parts
        angles[j] = nearest(parts, angles[j])


def settle(rows, angles, fixed):
    """Ease into a constrained palm reach without anticipating across a grip.

    At a low cross-body WiFi start the palm may need a much shallower
    bearing than the TOUCH sweep immediately before it. Keep all bearings
    used to cover a chord or to separate simultaneous rails.
    """
    peaks = [
        j
        for j, row in enumerate(rows)
        if not row.weight and abs(angles[j] - row.bearing) >= 20
    ]
    if not peaks:
        return
    protected = set()
    times = [row.time for row in rows]
    for start, end in fixed:
        protected.update(
            range(bisect_left(times, start - 1e-7), bisect_left(times, end + 1e-7))
        )
    for j in peaks:
        for step in (1, -1):
            rate = TURN_RATE
            stop = j + step
            while 0 <= stop < len(rows) and abs(times[stop] - times[j]) < 0.1:
                if stop in protected or rows[stop].weight:
                    rate = max(
                        rate,
                        abs(angles[stop] - angles[j])
                        / max(1e-7, abs(times[stop] - times[j])),
                    )
                    break
                stop += step
            for i in range(j + step, stop, step):
                previous = angles[i - step]
                limit = abs(times[i] - times[i - step]) * rate
                new = max(previous - limit, min(previous + limit, angles[i]))
                if abs(new - angles[i]) < 1e-4:
                    break
                angles[i] = new


def extent(row, geometry, cam, angle):
    """Intersect the fixed forearm ray with the upper-arm sphere.

    In the forearm frame x*s + depth*sqrt(L²-s²) = k. At a tangent
    or if a reversal misses the sphere slightly, take the nearest
    projection. Neither the bearing nor the contact marker moves.
    """
    depth, hand = geometry
    length = cam.forearm_length
    q = row.delta * rect(1, -radians(angle)) - hand
    x = q.real
    r = x * x + depth * depth
    k = (abs(q) ** 2 + depth**2 + length**2 - cam.upper_length**2) / 2
    if k <= x * length:
        return length
    disc = length**2 * r - k * k
    if disc >= 0:
        s = (x * k + depth * sqrt(disc)) / r
        if s >= MIN_PROJECTION * length:
            return s
    return max(MIN_PROJECTION * length, length * x / sqrt(r))


def project(rows, cam, side, fixed=()):
    geometry = [reach(row, cam) for row in rows]
    steering = []
    for row, g in zip(rows, geometry):
        try:
            steering.append(aim(row, g, cam))
        except ValueError as error:
            raise PoseError(side, row.time, error) from error
    angles = guide(rows, steering)
    anticipate(rows, geometry, cam, angles)
    settle(rows, angles, fixed)
    joints = []
    for row, g, angle, (initial, _, s) in zip(rows, geometry, angles, steering):
        if s is None or angle != initial:
            s = extent(row, g, cam, angle)
        joints.append((s, angle))
    return joints
