"""Separate palms during free flight. Never move a strike, rail or hold."""

from bisect import bisect_left, bisect_right
from cmath import rect
from dataclasses import replace
from itertools import pairwise
from math import ceil, cos, exp, pi, radians, sin

from .articulation import Linear, ease, smooth
from .config import DEFAULT_SWEEP_MS, Movement
from .geometry import RADII, key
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


def wind_up(notes, arms, paths, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """Enter and leave a two-handed revolution on separate arcs.

    An underpass on entry becomes an overpass on exit. Never reshape a
    contact or override a manually assigned lane. Only change free flight.
    """
    for run in full_turns(notes, sweep_interval):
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
        if run.hold_start is not None and not all(
            prev.note
            and prev.note.kind == "hold"
            and abs(prev.last - first.first) < 1e-6
            for prev, first, *_ in lanes
        ):
            run = replace(run, hold_start=None)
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
                if run.hold_start is not None and prev.end < t < first.start:
                    # A short re-strike in depth, leaving the central
                    # lane clear instead of withdrawing both palms into it.
                    path[j] = t, prev.last + 0.42 * (z - prev.last)
                if last.end < t < last.end + free and free >= 0.24:
                    u = (t - last.end) / free
                    phase = min(1, u / 0.62) * pi
                    arc = last.last * (cos(phase) - 0.78j * run.direction * sin(phase))
                    blend = ease((u - 0.32) / 0.68)
                    path[j] = t, arc * (1 - blend) + z * blend
        yield run


def stagger_elbows(turns, bearings, paths, middle=False):
    """Fold the upper passing arm in front of the chest.

    Aim the forearm at the moving rim contact. The opposite elbow drops
    below that lane. A fixed angular kick here throws the elbow above
    the shoulder as the contact descends.
    """
    for run in turns:
        duration = (run.end - run.start) / 8
        wide = max(0.065, min(0.105, 1.66 * duration))
        direction = 1 if run.keys[0] == 3 else -1
        forward = run.direction == direction
        under, over = (run.start, run.end) if forward else (run.end, run.start)
        peak = over + (0.009 if not forward else -0.009)
        for h, (axes, _) in enumerate(bearings):
            position = Linear(paths[h])
            for j, (t, v) in enumerate(axes[8]):
                planted = (
                    ease((t - run.hold_start + 0.12) / 0.14)
                    * ease((run.start + 0.055 - t) / 0.085)
                    if run.hold_start is not None
                    else 0
                )
                if not planted and min(abs(under - t), abs(peak - t)) > 3 * wide:
                    continue
                high = (1 - 2 * h) == direction
                y = max(-1, min(1, position(t).imag))
                weight = ease((2 * wide - abs(t - peak)) / (1.45 * wide))
                aim = -4.5 + 52 * y if high else -47 + 24 * y
                target = (aim + 45) / 2.5
                if not high:
                    v += 10 * exp(-(((t - under) / wide) ** 2)) / 2.5
                v += weight * (target - v)
                if planted:
                    # Keep the forearms stacked from the HOLD through
                    # the re-strike. Lift the upper passing elbow first.
                    rest = (-18 if high else -26) if forward else aim
                    v += planted * ((rest + 45) / 2.5 - v)
                if middle:
                    # A rigid glove places each wrist closer to the chest.
                    # Stack the forearms through the re-strike, then keep
                    # the returning elbow down until both wrists are clear.
                    entry = ease((2 - abs(t - under) / duration) / 1.65)
                    if forward:
                        entry = max(entry, planted)
                    v += (-4 if high else 5) * entry / 2.5
                    if not high:
                        v -= 32 * ease((2 - abs(t - over) / duration) / 1.65) / 2.5
                axes[8][j] = t, min(40, v)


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


def apply_lap_pads(tasks, path):
    """Change radius once on entry and exit, never between the inner taps."""
    for j, task in enumerate(tasks):
        if not task.sweep_pad or j and tasks[j - 1].sweep_pad:
            continue
        a = max(tasks[j - 1].end, task.start - 0.12) if j else task.start
        k = j
        while k + 1 < len(tasks) and tasks[k + 1].sweep_pad:
            k += 1
        b = (
            min(tasks[k + 1].start, tasks[k].end + 0.12)
            if k + 1 < len(tasks)
            else tasks[k].end
        )
        lo = bisect_left(path, a, key=lambda row: row[0])
        hi = bisect_right(path, b, key=lambda row: row[0])
        for i in range(lo, hi):
            t, z = path[i]
            enter = ease((t - a) / (task.start - a)) if a < task.start else 1
            leave = ease((b - t) / (b - tasks[k].end)) if b > tasks[k].end else 1
            path[i] = t, z * (1 - (1 - RADII["A"]) * enter * leave)


def coordinate(arms, radius, *, stabilize_elbows=False, movement=None, wheels=()):
    movement = movement or Movement()
    targets = [
        exposures(
            tasks,
            stabilize_elbows=stabilize_elbows,
            sweep_interval=movement.sweep_interval,
        )
        for tasks in arms
    ]

    # Give both elbows the full opening beat to unwind. Present the
    # first two moving pairs on the following frame, never before the
    # exact strike. Subsequent frames still belong to the normal roll.
    for wheel in wheels:
        if not wheel.windup:
            continue
        for arm, frames in zip(arms, targets):
            delay_entry(arm, frames, wheel)

    def build(h, stops=None):
        path = list(
            dense(
                samples(
                    arms[h],
                    h,
                    radius,
                    targets=targets[h],
                    stops=stops,
                    movement=movement,
                )
            )
        )

        apply_lap_pads(arms[h], path)
        return path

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


def rim_transfers(arms, paths):
    """Leave an upper and a lower lane for a rim arc beside TOUCH chords.

    The two grips change sides only in open air. Derive the approach
    from the preceding pair of buttons and the exit from the next touch.
    """
    for h, tasks in enumerate(arms):
        side = 1 - 2 * h
        other = arms[1 - h]
        for i, q in enumerate(tasks):
            if not (
                i
                and i + 1 < len(tasks)
                and q.note
                and q.note.kind == "slide"
                and not q.broad
                and q.end - q.start > 1.0
                and all(abs(z) > 0.97 for _, z in q.note.path)
            ):
                continue
            row = [p for p in other if q.start - 1e-6 <= p.start <= q.end + 1e-6]
            if len(row) < 2 or not all(
                p.action == "touch" and p.start == p.end for p in row
            ):
                continue
            before = tasks[i - 1]
            if (
                q.first.imag < -0.8
                and q.first.real * side > 0.3
                and before.stamp is not None
                and abs(before.last + q.first.conjugate()) < 1e-5
                and row[0].palm_angle is not None
                and abs(row[0].first.real) < 0.2
                and row[0].first.imag < -0.32
                and row[1].start - row[0].start > 0.38
            ):
                a, b, c = before.end, q.start, row[0].start
                if (
                    0.24 < b - a < 0.55
                    and 0.24 < c - b < 0.55
                    and any(
                        abs(p.end - a) < 1e-6 and abs(p.last - q.first) < 1e-5
                        for p in other
                    )
                    and not any(a + 1e-6 < p.start < c - 1e-6 for p in other)
                ):
                    # Trade the neighbouring high buttons before launch.
                    # The tracing palm approaches from inside the ring.
                    high = complex(0.78 * before.last.real, before.last.imag)
                    for j, (t, z) in enumerate(paths[h]):
                        if a < t < b:
                            u = (t - a) / (b - a)
                            paths[h][j] = (
                                t,
                                before.last
                                + (q.first - before.last) * ease(u)
                                + 0.46j * sin(pi * u) ** 2,
                            )
                    for j, (t, z) in enumerate(paths[1 - h]):
                        if a < t <= b:
                            u = (t - a) / (b - a)
                            paths[1 - h][j] = (
                                t,
                                q.first
                                + (high - q.first) * ease(u)
                                - 0.075j * sin(pi * u) ** 2,
                            )
                        elif b < t < c:
                            paths[1 - h][j] = (
                                t,
                                high + (z - high) * ease((t - b) / (c - b)),
                            )
                    yield h, b, c - b, True, row[:1]
            if (
                abs(row[-1].start - q.end) < 1e-6
                and q.last.real * side > 0.85
                and q.last.imag < 0
                and all(
                    p.palm_angle is not None and p.first.real * side < -0.35
                    for p in row[-2:]
                )
                and row[-2].first.imag < -0.35
                and abs(row[-1].first.imag) < 0.15
                and tasks[i + 1].first.real * side < -0.2
            ):
                a, b = row[-2].start, q.end
                next_touch = next(
                    (p.start for p in other if p.start > b + 1e-6), float("inf")
                )
                c = min(tasks[i + 1].start, next_touch)
                if 0.24 < b - a < 0.55 and 0.25 < c - b < 0.53:
                    for path, sign in ((paths[h], 1), (paths[1 - h], -1)):
                        for j, (t, z) in enumerate(path):
                            if b < t < c:
                                path[j] = (
                                    t,
                                    z + 0.45j * sign * sin(pi * (t - b) / (c - b)) ** 2,
                                )
                    yield h, b, b - a, False, row[-2:]


def reach_over(transfers, bearings, notes, config):
    """Separate crossing elbows by lifting the hand over the rim.

    Apply the change only if the planned palm still covers every
    sensor. Keep the relative wrist bend and all palm centres fixed.
    """
    from .palms import PADS

    for h, t0, period, entry, grips in transfers:
        for hand in (1 - h, h) if entry else (1 - h,):
            axes = bearings[hand][0]
            proposed = axes[8].copy()
            for j, (t, v) in enumerate(proposed):
                u = (t - t0) / period
                # In units of one touch interval, lower the tracing
                # forearm on entry, then let it follow the wheel. The
                # opposite hand passes over it and opens onto the pads.
                if entry and h == hand:
                    weight = ease(min((u + 0.7) / 0.9, (2.2 - u) / 0.85))
                    target = -88 + 40 * (u - 0.14)
                elif entry:
                    weight = ease(min((u + 1) / 1.05, (1.72 - u) / 0.53))
                    target = 12 - 35 * ease((u - 0.47) / 0.74)
                else:
                    weight = ease(min((u + 1.58) / 0.5, (0.66 - u) / 0.56))
                    target = -39 + 85 * ease((u + 1) / 0.85)
                if weight:
                    proposed[j] = t, v + weight * ((target + 45) / 2.5 - v)
            if hand != h:
                heading, bend = Linear(proposed), Linear(axes[7])
                sign = 1 - 2 * hand
                scale = config.cabinet.hand_scale / 1830
                safe = True
                for grip in grips:
                    t = grip.start
                    angle = radians(heading(t) * 2.5 - 45 + bend(t))
                    for i in grip.events:
                        point = (notes[i].path[0][1] - grip.first) * config.radius
                        point = complex(point.real * sign, point.imag) * rect(
                            1 / scale, -angle
                        )
                        if min(abs(point - z) - r for z, r in PADS) * scale > 19:
                            safe = False
                if not safe:
                    break
            axes[8] = proposed


def delay_entry(arm, targets, wheel):
    i = next(i for i, q in enumerate(arm) if q.start >= wheel.start - 1e-6)
    shifts = {}
    for q in arm[i + 1 : i + 3]:
        k = ceil(60 * q.start - 1e-6)
        if targets.get(k) == q.first:
            continue
        if k in targets or targets.get(k - 1) != q.first:
            return
        shifts[k] = q.first
    for k, z in shifts.items():
        del targets[k - 1]
        targets[k] = z


def pickup_phase(wheel, t):
    """Progress along the diameter, then the free hand's arc to the rim."""
    rail = wheel.pickup
    return ease((t - rail.start) / (rail.end - rail.start)), ease(
        1 + (t - wheel.start) / 0.188
    )


def prepare_pickup(wheel, paths, middle=False):
    """Prepare the opposing sweep without moving the rail or either strike.

    For a finger press the free hand can wait on its own upper rim.
    Sending it down to the opposite hip and back flips the upper arm
    across the chest just before the sweep. The planted hand only needs
    a short rebound. Preserve the lower approach of the palm preset.
    """
    rail = wheel.pickup
    side = 1 - 2 * wheel.hand
    path = paths[wheel.hand]
    lo = bisect_right(path, rail.start - 0.12, key=lambda row: row[0])
    hi = bisect_left(path, wheel.start - 1e-6, key=lambda row: row[0])
    for j in range(lo, hi):
        t, z = path[j]
        if middle:
            advance = ease(1 + (t - wheel.start) / 0.34)
            arc = -1.25 * side * pi / 4 * (1 - advance)
            position = wheel.origin * rect(0.79 + 0.21 * advance, arc)
        else:
            progress, approach = pickup_phase(wheel, t)
            arc = (2.15 + 0.85 * progress) * (1 - approach) * side * pi / 4
            position = wheel.origin * rect(1 + 0.067 * progress * (1 - approach), arc)
        path[j] = t, z + ease((t - rail.start + 0.12) / 0.20) * (position - z)
    path = paths[1 - wheel.hand]
    lo = bisect_right(path, rail.end, key=lambda row: row[0])
    hi = bisect_left(path, wheel.start - 1 / 120, key=lambda row: row[0])
    for j in range(lo, hi):
        t, _ = path[j]
        offset = ease((t - rail.end) / 0.135) * ease(
            (wheel.start - 1 / 120 - t) / 0.076
        )
        shift = (
            complex(-0.05 * side, -0.108) if middle else complex(-0.30 * side, -0.16)
        )
        path[j] = t, rail.last + offset * shift


def clear_top(wheel, path):
    """Follow the outside edge until the sweep passes the released key."""
    hold = wheel.overhead
    leave = bisect_right(path, hold.end, key=lambda row: row[0])
    arrive = bisect_left(path, wheel.return_at, key=lambda row: row[0])
    for j in range(leave, arrive):
        t, z = path[j]
        u = (t - hold.end) / wheel.period
        angle = (1 - 2 * wheel.hand) * 0.91 * ease(u / 6.5)
        outer = hold.first * rect(1 + 0.168 * ease(u / 3.4), angle)
        mix = ease(u / 1.6) * ease((wheel.return_at - t) / (3.8 * wheel.period))
        path[j] = t, z + mix * (outer - z)


def tuck_elbow(wheel, bearings, depths):
    """Keep the holding elbow down while the free hand sweeps the inside.

    Lead the circle with the forearm, then vary its inclination once per
    revolution. The HOLD uses a stable diagonal and a small wrist bend.
    Depth offsets are fractions of a forearm and taper off in free flight.
    """
    hold = wheel.overhead
    for h, (axes, _) in enumerate(bearings):
        moving = h == wheel.hand
        start = wheel.start - (0.08 if moving else min(0.028, wheel.period))
        end = wheel.end + 0.075 if moving else hold.end + 0.245
        axis = axes[8]
        lo = bisect_left(axis, start, key=lambda row: row[0])
        hi = bisect_right(axis, end, key=lambda row: row[0])
        for j in range(max(0, lo - 1), min(len(axis), hi + 1)):
            t, v = axis[j]
            if moving:
                u = (t - wheel.start) / wheel.period
                # Upright at the far side, more horizontal on the return.
                bearing = -65 - 32 * cos(pi / 4 * (u - 1))
                aim = -91 + ease((u - 1) / 1.3) * (bearing + 91)
                mix = ease((t - start) / 0.085) * ease((end - t) / 0.1)
                depths[h][t] = -0.13 * mix
            else:
                settle = ease((t - hold.start + 0.008) / 0.055)
                release = ease((t - hold.end) / 0.15)
                aim = -37 + 6 * settle - 24 * release
                mix = ease((t - start) / (hold.start - start + 0.005))
                mix *= ease((end - t) / 0.12)
                depths[h][t] = 0.42 * mix
            axis[j] = t, v + mix * ((aim + 45) / 2.5 - v)

        if not moving and 7 in axes:
            for j, (t, bend) in enumerate(axes[7]):
                mix = ease((t - start) / 0.155) * ease((end - t) / 0.16)
                if mix:
                    axes[7][j] = t, bend + mix * (3 - bend)


def round_holds(wheels, paths, middle=False):
    """Cut inside a held neighbour on free frames between rim contacts."""
    for wheel in wheels:
        path = paths[wheel.hand]
        if wheel.pickup:
            prepare_pickup(wheel, paths, middle)
        elif wheel.windup:
            # Two opposing arcs replace the straight, colliding approach.
            # The first beat reverses this wind-up into the actual sweep.
            for h, curve in enumerate(paths):
                start = wheel.start - wheel.windup
                lo = bisect_right(curve, start, key=lambda row: row[0])
                hi = bisect_left(curve, wheel.start - 1e-6, key=lambda row: row[0])
                first = wheel.origin if h == wheel.hand else -wheel.origin
                for j in range(lo, hi):
                    t, z = curve[j]
                    u = (t - start) / wheel.windup
                    a = u**2
                    angle = -(1 - 2 * wheel.hand) * pi * a
                    goal = -first * rect(1 - 0.09 * sin(pi * a) ** 2, angle)
                    curve[j] = t, z + ease(u / 0.34) * (goal - z)
        if wheel.return_at:
            clear_top(wheel, paths[1 - wheel.hand])
        for a, b, hold in wheel.bypasses:
            first = bisect_right(path, a, key=lambda r: r[0])
            last = bisect_left(path, b, key=lambda r: r[0])
            for k in range(first, last):
                t, z = path[k]
                p = z / hold.first
                # The key on either side has |p.imag| = sin(45°).
                # Keep the contact and its nearest presentation frame.
                if abs(p.imag) < 0.64:
                    if hold is wheel.overhead:
                        # Cut a chord under the hand, clear of the fingertips.
                        cap = 0.365 + 0.5 * ease((abs(p.imag) - 0.12) / 0.55)
                    else:
                        cap = 0.495 + 0.51 * ease((abs(p.imag) - 0.1) / 0.55)
                    path[k] = t, complex(min(p.real, cap), p.imag) * hold.first


def guard_holds(wheels, bearings, middle=False):
    """Make room for a sweep around an occupied high key."""
    depths = [{}, {}]
    for wheel in wheels:
        other = 1 - wheel.hand
        holds = {hold.start: hold for _, _, hold in wheel.bypasses}
        for hold in holds.values():
            if hold is wheel.overhead:
                tuck_elbow(wheel, bearings, depths)
                continue
            held = hold.first
            if held.imag >= -0.85 or (1 - 2 * wheel.hand) * held.real <= 0:
                continue
            if wheel.windup and hold is wheel.bypasses[0][2]:
                if middle and wheel.pickup:
                    roll_entry(wheel, hold, bearings, depths)
                else:
                    release_entry(wheel, hold, bearings)
                continue
            axis = bearings[other][0][8]
            for j, (t, v) in enumerate(axis):
                if hold.start - 0.12 < t < hold.end + 0.12:
                    w = ease(
                        min(
                            (t - hold.start + 0.12) / 0.18, (hold.end + 0.11 - t) / 0.16
                        )
                    )
                    axis[j] = t, v + w * ((-40 + 45) / 2.5 - v)
    return [Linear(sorted(q.items())) if q else None for q in depths]


def roll_entry(wheel, hold, bearings, depths):
    """Open out of a high/low pickup without leading with a raised elbow.

    The free arm stays close to vertical during the diameter stroke.
    The opposite hand turns once, from the low key up to the high HOLD.
    A small depth offset (fractions of a forearm) separates the elbows
    as the shoulders turn, fading as the arms open on the far side.
    """
    rail = wheel.pickup
    period = wheel.period
    for h, (axes, _) in enumerate(bearings):
        curve = axes[8]
        sweeping = h == wheel.hand
        start = rail.start - 0.095
        lo = bisect_right(curve, start, key=lambda row: row[0])
        hi = bisect_left(curve, hold.end + 0.11, key=lambda row: row[0])
        for j in range(lo, hi):
            t, v = curve[j]
            d = t - wheel.start
            u = d / period
            mix = ease((t - start) / 0.12)
            progress = ease((t - rail.start) / (rail.end - rail.start))
            load = ease((d + 0.31) / 0.24) * ease((0.21 - d) / 0.115)
            depths[h][t] = (0.09 if sweeping else -0.17) * load
            if sweeping:
                if d < 0:
                    aim = -87 + 7 * ease(1 + d / 0.34)
                else:
                    aim = min(-41, -80 + min(810, 23 / period) * d)
                mix *= ease((5.5 - u) / 1.45)
            else:
                if d < 0:
                    aim = -69 + 55 * progress
                else:
                    aim = -min(88, 14 + min(920, 26 / period) * d)
                    aim += (-44 - aim) * ease((d - 3.5 * period) / 0.19)
                mix *= ease((hold.end + 0.11 - t) / 0.16)
            curve[j] = t, v + mix * ((aim + 45) / 2.5 - v)


def release_entry(wheel, hold, bearings):
    """Unfold the two forearms on opposite sides of the crossed reach.

    Bearings are in each arm's local coordinates. Lead with the lower
    elbow. Unwind both arms over three rim intervals, preserving the
    original relaxed wrist curves even on a two-frame key change.
    """
    lower, upper = -103.5, 48
    max_speed = 1040
    speed = min(max_speed, 29 / wheel.period)
    unwind = min(1050, 30 / wheel.period)
    start = wheel.pickup.start - 0.09 if wheel.pickup else wheel.start - wheel.windup
    for h, (axes, _) in enumerate(bearings):
        curve = axes[8]
        lo = bisect_right(curve, start, key=lambda row: row[0])
        hi = bisect_left(curve, hold.end + 0.11, key=lambda row: row[0])
        for j in range(lo, hi):
            t, v = curve[j]
            d = t - wheel.start
            u = max(0, d / wheel.period)
            mix = ease((t - start) / 0.12)
            if wheel.pickup:
                progress, approach = pickup_phase(wheel, t)
                phase = 3 * (1 - approach)
            else:
                phase = 4 * (1 - min(1, 1 + d / wheel.windup) ** 2)
            if h == wheel.hand:
                if u > 6.5:
                    break
                aim = (
                    min(-15 if wheel.pickup else 0, lower + 41 * phase)
                    if d < 0
                    else min(6, lower + speed * d)
                )
                mix *= ease((4.3 - max(phase, u)) / 1.15)
            else:
                if d >= 0:
                    aim = max(-44, upper - unwind * d)
                elif wheel.pickup:
                    aim = -71 + 96 * progress + (upper - 25) * ease(1 + d / 0.14)
                else:
                    aim = max(-58, upper - 40 * phase)
                mix *= ease((hold.end + 0.11 - t) / 0.16)
            value = v + mix * ((aim + 45) / 2.5 - v)
            if h == wheel.hand and u > 2.8:
                prev, angle = curve[j - 1]
                limit = max_speed * (t - prev) / 2.5
                value = min(angle + limit, max(angle - limit, value))
            curve[j] = t, value
