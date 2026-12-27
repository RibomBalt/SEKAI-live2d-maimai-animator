"""Separate palms during free flight. Never move a strike, rail or hold."""

from bisect import bisect_left, bisect_right
from cmath import rect
from itertools import pairwise
from math import cos, exp, pi, sin

from .articulation import ease, smooth
from .geometry import key
from .plan import (
    exposures,
    repeated_strike,
    rest_positions,
    rest_span,
    samples,
    wait_for_slide,
)
from .posture import dense
from .sweeps import full_turns


def wind_up(notes, arms, paths):
    """Enter and leave a two-handed revolution on separate arcs.

    An underpass on entry becomes an overpass on exit. Never reshape a
    contact or override a manually assigned lane. Only change free flight.
    """
    for run in full_turns(notes):
        lanes = []
        for h, tasks in enumerate(arms):
            i = next((i for i, q in enumerate(tasks) if q.stamp == run.start), None)
            if i is None or not i or i + 9 >= len(tasks):
                break
            lane = tasks[i : i + 9]
            if lane[-1].stamp != run.end or any(
                q.start != q.end or abs(q.first - (1 - 2 * h) * key(k)) > 1e-5
                for q, k in zip(lane, run.keys)
            ):
                break
            lanes.append((tasks[i - 1], lane[0], lane[-1], tasks[i + 9]))
        if len(lanes) != 2:
            continue
        for path, (prev, first, last, after) in zip(paths, lanes):
            entry = first.start - prev.end
            free = min(0.34, after.start - last.end)
            width = 0.72 - abs(first.first + prev.last) / 2
            split = (first.first - prev.last) / 2
            arc_offset = 1j * run.direction * width * split
            for j, (t, z) in enumerate(path):
                if (
                    prev.end < t < first.start
                    and 0.12 < entry < 0.42
                    and abs(split) > 0.9
                ):
                    u = (t - prev.end) / entry
                    part = (1 - cos(pi * u)) / 2
                    path[j] = (
                        t,
                        (
                            prev.last * (1 - part)
                            + first.first * part
                            + arc_offset * sin(pi * u) ** 2
                        ),
                    )
                if last.end < t < last.end + free and free >= 0.24:
                    u = (t - last.end) / free
                    phase = min(1, u / 0.62) * pi
                    arc = last.last * (cos(phase) - 0.78j * run.direction * sin(phase))
                    blend = ease((u - 0.32) / 0.68)
                    path[j] = t, arc * (1 - blend) + z * blend
        yield run


def stagger_elbows(turns, bearings):
    """Guide the upper elbow over the opposite shoulder without bending
    the wrist back. A mirrored or time-reversed wheel swaps the overpass.
    """
    for run in turns:
        duration = (run.end - run.start) / 8
        wide = max(0.065, min(0.105, 1.66 * duration))
        direction = 1 if run.keys[0] == 3 else -1
        forward = run.direction == direction
        under, over = (run.start, run.end) if forward else (run.end, run.start)
        peak = over + (0.009 if not forward else -0.009)
        for h, (axes, _) in enumerate(bearings):
            for j, (t, v) in enumerate(axes[8]):
                if min(abs(under - t), abs(peak - t)) > 3 * wide:
                    continue
                weight = exp(-(((t - peak) / wide) ** 2))
                if (1 - 2 * h) == direction:
                    change = 78 * weight
                else:
                    change = 14 * exp(-(((t - under) / wide) ** 2)) - 9 * weight
                axes[8][j] = t, min(40, v + change / 2.5)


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


def change_places(arms, paths):
    """On a double star let one palm pass inside and one above the rim.

    Only a direct exchange of two adjacent heads is eligible. Both release
    the glass before they move and settle before the actual launches.
    """
    by_hand = []
    for tasks in arms:
        by_hand.append(
            {
                round(b.start, 7): (a, b)
                for a, b in pairwise(tasks)
                if b.note
                and b.note.kind == "slide"
                and a.stamp is not None
                and a.start == a.end
                and abs(a.stamp - b.note.head) < 1e-6
                and 0.16 < b.start - a.end < 0.68
                and 0.72 < abs(a.last - b.first) < 0.81
            }
        )
    for stamp in by_hand[0].keys() & by_hand[1].keys():
        (a, b), (c, d) = [arm[stamp] for arm in by_hand]
        if abs(a.last - d.first) + abs(c.last - b.first) > 1e-6:
            continue
        start = max(a.end, c.end) + 0.018
        end = min(b.start, d.start) - 0.010
        midpoint = (a.last + c.last) / 2
        # The player can release the outer button and sweep the other
        # hand in front of the body. Keep a short approach to the glass.
        direction = 1 if midpoint.real < 0 else -1
        for path, origin in zip(paths, (a.last, c.last)):
            for i, (t, _) in enumerate(path):
                if not start < t < end:
                    continue
                u = ease((t - start) / (end - start))
                z = midpoint * (1 - 0.21 * sin(pi * u) ** 2) + (
                    origin - midpoint
                ) * rect(1, direction * pi * u)
                r = abs(z)
                if r > 1:
                    z *= (1 + 0.07 * (r - 1) / (0.07 + r - 1)) / r
                path[i] = t, z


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
    if stabilize_elbows:
        change_places(arms, paths)
    for h, (tasks, path) in enumerate(zip(arms, paths)):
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
