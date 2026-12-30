"""Solve the forearm with a tilted hand at an outer button."""

from bisect import bisect_left
from cmath import phase, rect
from math import acos, degrees, radians, sqrt

from .articulation import Projection, ease, project_forearm
from .plan import PoseError


def reach(row: Projection, cam):
    """For projected forearm length s the contact is base + stride*s.

    Tilt shortens the hand as the forearm points inwards. This affine form
    lets the wrist and the palm reach the same plane in a single solve.
    """
    lift, bend, hand, weight = row.lift, row.bend, row.hand, row.weight
    # Project the wrist-to-contact vector along and across the fingers.
    # The hand turns towards the glass as the forearm points into it.
    length = cam.forearm_length
    depth = cam.reach_depth * (1 - 0.14 * lift)
    depth -= 0.16 * length * weight
    hand = hand * cam.hand_scale / (1 + 0.14 * lift * cam.reach_depth / 1150)
    scale = weight * 0.56
    axial = complex(hand.real, 0.18 * hand.imag) * scale
    base = (hand - axial) * rect(1, bend)
    stride = 1 + axial * rect(1, bend) / length
    return depth, base, stride


def lead(rows, geometry, cam):
    """Anticipate the angles that preserve space for the wrist at contact."""
    minimum = cam.forearm_length * 0.116
    forward = sqrt(cam.forearm_length**2 - minimum**2)
    bounds = []
    preferred = []
    for row, (depth, base, stride) in zip(rows, geometry):
        delta, angle, weight = row.delta, row.bearing, row.weight
        # The extra reach of a fingertip would otherwise throw the elbow
        # outwards. Aim further up on low keys directly below the shoulder.
        low = ease((delta.imag / cam.upper_length - 0.37) / 0.26)
        own = ease((0.41 - abs(delta.real / cam.upper_length)) / 0.26)
        preferred.append(angle - 12 * low * own * weight)
        limits = (-145, 55)
        if not weight:
            bounds.append((angle, angle))
            continue
        bound = cam.upper_length**2 - (depth - forward) ** 2
        offset = base + stride * minimum
        s, d = abs(offset), abs(delta)
        if (s + d) ** 2 > bound and d * d < bound and d > 0.01:
            half = degrees(acos(min(1, max(-1, (d * d + s * s - bound) / (2 * d * s)))))
            direction = degrees(phase(delta * offset.conjugate()))
            sectors = [
                (max(-145, direction - r - half), min(55, direction - r + half))
                for r in (-360, 0, 360)
            ]
            candidates = [v for v in sectors if v[0] <= v[1]]
            if candidates:
                limits = min(
                    candidates, key=lambda v: max(0, v[0] - angle, angle - v[1])
                )
        bounds.append(limits)
    for direction in (1, -1):
        for i in range(1, len(rows)) if direction > 0 else range(len(rows) - 2, -1, -1):
            t = rows[i].time
            j = i - direction
            speed = 16.3 * 60 * abs(t - rows[j].time)
            low, high = bounds[i]
            if high <= low:
                continue
            near, far = bounds[j]
            x, y = max(near - speed, low), min(far + speed, high)
            if x <= y:
                bounds[i] = (x, y)
    angles = [max(lo, min(hi, a)) for a, (lo, hi) in zip(preferred, bounds)]
    # Convert sharp corners into a soft approach and release. Sampling
    # motion in seconds keeps extra subframe strike times neutral.
    times = [row.time for row in rows]
    out = []
    for i, (t, row, (lo, hi)) in enumerate(zip(times, rows, bounds)):
        a = angles[i]
        if row.weight:
            shift = angles[i] - preferred[i]
            for sign in (-1, 1):
                for k in range(1, 7):
                    j = min(len(rows) - 1, bisect_left(times, t + sign * k / 60))
                    bias = (angles[j] - preferred[j]) * ease(1 - k / 6)
                    if abs(bias) > abs(shift):
                        shift = bias
            a = max(lo, min(hi, preferred[i] + shift))
        out.append(a - row.bearing)
    return out


def projected(row: Projection, geometry, cam, preferred):
    """Choose the largest feasible projection and only then turn the arm."""
    delta = row.delta
    if not row.weight:
        s, a = project_forearm(
            delta, row.lift, radians(preferred), row.bend, abs(row.hand), cam
        )
        return s, degrees(a)
    length = cam.forearm_length
    depth, base, stride = geometry
    shift = abs(stride) ** 2 - 1
    floor = length * 0.04

    def solve(angle):
        q = delta * rect(1, -angle) - base
        linear = (q * stride.conjugate()).real
        constant = abs(q) ** 2 + depth**2 + length**2 - cam.upper_length**2

        # Squared upper-arm error after unprojecting the lower arm in
        # depth. If the near endpoint is outside, bracket the minimum
        # first to avoid skipping a narrow feasible interval.
        def residual(s):
            return (
                constant
                + s * (s * shift - 2 * linear)
                - 2 * depth * sqrt(max(0, length**2 - s * s))
            )

        lo = floor
        hi = length
        if residual(hi) <= 0:
            return hi
        if residual(lo) > 0:
            if linear <= 0:
                return -1
            left, right = lo, hi
            for _ in range(14):
                s = (left + right) * 0.5
                if s * (shift + depth / sqrt(length**2 - s * s)) > linear:
                    right = s
                else:
                    left = s
            lo = (left + right) * 0.5
            if residual(lo) > 0:
                return -1
        for _ in range(19):
            mid = (lo + hi) * 0.5
            if residual(mid) > 0:
                hi = mid
            else:
                lo = mid
        return lo

    axis = radians(preferred)
    s = solve(axis)
    if s >= 0:
        return s, preferred
    lo = axis
    hi = axis + phase(delta * rect(1, -axis))
    if solve(hi) < floor:
        raise ValueError("Cannot reach the contact plane")
    for _ in range(18):
        mid = (lo + hi) * 0.5
        if solve(mid) > 0:
            hi = mid
        else:
            lo = mid
    return solve(hi), degrees(hi)


def project(rows, cam, side):
    geometry = [reach(row, cam) for row in rows]
    reserve = lead(rows, geometry, cam)

    def at(j, angle):
        try:
            return projected(rows[j], geometry[j], cam, angle)
        except ValueError as error:
            raise PoseError(side, rows[j].time, error) from error

    joints = [
        at(j, row.bearing + change)
        for j, (row, change) in enumerate(zip(rows, reserve))
    ]
    for _ in range(2):
        for sign in (1, -1):
            for j in range(1, len(rows)) if sign > 0 else range(len(rows) - 2, -1, -1):
                if not rows[j].weight:
                    continue
                previous = j - sign
                before = joints[previous][1]
                maximum = 16.6 * 60 * abs(rows[j].time - rows[previous].time)
                now = joints[j][1]
                if abs(now - before) > maximum + 0.0001:
                    joints[j] = at(j, max(before - maximum, min(before + maximum, now)))
    return joints
