"""Separate palms during free flight. Never move a strike, rail or hold."""

from bisect import bisect_left, bisect_right
from cmath import rect
from itertools import pairwise
from math import pi

from .articulation import ease, smooth
from .plan import (
    exposures,
    repeated_strike,
    rest_positions,
    rest_span,
    samples,
    wait_for_slide,
)
from .posture import dense


def freedom(path, tasks, fixed):
    i = 0
    for t, _ in path:
        while i < len(tasks) and tasks[i].end < t:
            i += 1
        if not i or i == len(tasks) or t >= tasks[i].start or round(t * 60) in fixed:
            yield 0
            continue
        if wait_for_slide(tasks[i - 1], tasks[i]) or repeated_strike(
            tasks[i - 1], tasks[i]
        ):
            yield 0
            continue
        margin = min(t - tasks[i - 1].end, tasks[i].start - t)
        if span := rest_span(tasks[i - 1], tasks[i]):
            # Never push a planted hand along the rim. The other hand
            # can still steer around it during an uncommitted approach.
            margin = min(margin, max(span[0] - t, t - span[1]))
        yield ease((margin - 0.012) / 0.085)


def plan_stops(tasks, home, other):
    """Check the opposite path before settling on the frame."""
    stops, crossings = {}, []
    times = [t for t, _ in other]
    # Approximate palm width without the extended thumb. Adjacent buttons
    # are just outside this distance from the middle of a frame segment.
    gap = 0.37
    for i, (a, b) in enumerate(pairwise(tasks), 1):
        if not (span := rest_span(a, b)):
            continue
        start, end = span
        section = other[bisect_left(times, start) : bisect_right(times, end)]
        near = [t for t, p in section if abs(p - home) < gap]
        if not near:
            continue
        if not a.idle and not b.idle:
            choices = [home * rect(1, angle) for angle in (pi / 4, -pi / 4)]
            safe = [z for z in choices if all(abs(p - z) >= gap for _, p in section)]
            if safe:
                stops[i] = min(safe, key=lambda z: abs(a.last - z) + abs(b.first - z))
                continue
        # A full circle can pass through every alternative. Pull the idle
        # palm back and out, then plant it again after the moving hand passes.
        first = last = near[0]
        for t in near[1:]:
            if t - last > 0.5:
                crossings.append((start, first, last, end))
                first = t
            last = t
        crossings.append((start, first, last, end))
    return stops, crossings


def give_way(path, home, crossings):
    """Use the same easing for outward travel and lift off the glass."""
    if not crossings:
        return []
    times = [t for t, _ in path]
    lifts = {}
    for start, first, last, end in crossings:
        a, b = max(start, first - 0.25), min(end, last + 0.25)
        lifts[a] = 0
        for j in range(bisect_left(times, a), bisect_right(times, b)):
            t = times[j]
            strength = ease(
                min((t - a) / max(0.12, first - a), (b - t) / max(0.12, b - last))
            )
            lifts[t] = strength
            path[j] = t, home + 0.34 * strength * home / abs(home)
        lifts[b] = 0
    return list(lifts.items())


def coordinate(arms, radius, *, stabilize_elbows=False):
    targets = [exposures(tasks, stabilize_elbows=stabilize_elbows) for tasks in arms]

    def build(h, stops=None):
        return list(dense(samples(arms[h], h, radius, targets=targets[h], stops=stops)))

    initial = [build(h) for h in range(2)]
    paths, lifts, fields = [], [], []
    for h, tasks in enumerate(arms):
        home = rest_positions(radius)[h]
        stops, crossings = plan_stops(tasks, home, initial[1 - h])
        path = build(h, stops) if stops else initial[h].copy()
        lifts.append(give_way(path, home, crossings))
        paths.append(path)
        fixed = targets[h]
        fields.append(
            {
                round(t * 60): (i, z, w)
                for i, ((t, z), w) in enumerate(zip(path, freedom(path, tasks, fixed)))
                if abs(t * 60 - round(t * 60)) < 1e-5
            }
        )
    # The palm and thumb together span around 12 cm. Steer around the
    # other hand when one has room. Smooth the field before tapering it to
    # zero at the locked contact points.
    gap = 0.45
    if not all(fields):
        return paths, lifts
    offsets = [0j] * (max(max(field) for field in fields) + 1)
    for k in fields[0].keys() & fields[1].keys():
        _, a, wa = fields[0][k]
        _, b, wb = fields[1][k]
        v = a - b
        if wa + wb > 0 and abs(v) < gap:
            normal = v - 0.06
            offsets[k] = (
                (normal / max(0.07, abs(normal))) * (gap - abs(v)) / max(1, wa + wb)
            )
    moves = smooth(offsets, 4)
    for hand, field in enumerate(fields):
        path = paths[hand]
        for k, (i, z, w) in field.items():
            if not w or not moves[k]:
                continue
            delta = moves[k] * w * (1 if not hand else -1)
            z += delta / max(1, abs(delta) / 0.24)
            path[i] = path[i][0], z / max(1, abs(z) / 1.07)
    return paths, lifts
