"""Single-hand strokes through neighbouring touch sensors."""

from cmath import phase, rect
from dataclasses import dataclass, replace
from itertools import groupby, pairwise, permutations
from math import ceil, radians

from .chart import Note
from .geometry import STEP
from .grips import Grip, Roll, fit, layouts, short_sweep
from .phrasing import across_fan, beat


@dataclass(frozen=True)
class TouchStroke:
    guide: Note
    sensors: tuple[Note, ...]
    grips: tuple[Grip | None, ...] = ()
    sensor_times: tuple[float, ...] = ()


def full_panel(row):
    """The complete B, D, E and C panel is a single connected TOUCH group."""
    return (
        len(row) == 25
        and all(n.kind == "touch" and beat(n.start) == beat(row[0].start) for n in row)
        and {n.token[:2] for n in row if not n.token.startswith("C")}
        == {f"{ring}{i}" for i in range(1, 9) for ring in "BDE"}
        and any(n.token.startswith("C") for n in row)
    )


def brush(
    sensors, hand, start, end, angle, radius, scale, *, panel=False, interval=None
):
    """One planted gesture with a separate closest approach for each sensor."""
    from .palms import PADS

    half = 0.0158 if panel else max(0.0079, abs(end - start) / 15000)
    t = sensors[0].start
    a, b = interval or (t - half, t + half)
    kind = "touch_group" if panel else "touch_sweep"
    path = [(a, start / radius), (b, end / radius)]
    guide = Note(kind, sensors[0].token, "", path, t)
    grip = Grip(path[0][1], angle, 0)
    pads = [(z * rect(scale, radians(angle)), r * scale) for z, r in PADS]

    def proximity(u, n):
        delta = (n.path[0][1] - guide.at(u)) * radius
        if hand:
            delta = -delta.conjugate()
        gap = min(abs(delta - p) - r for p, r in pads)
        # Prefer the authored time once a pad comfortably covers the sensor.
        return max(-6, gap) + 800 * abs(n.start - u)

    choices = [a + (b - a) * i / 32 for i in range(33)]
    times = tuple(min(choices, key=lambda u: proximity(u, n)) for n in sensors)
    poses = (None, grip) if hand else (grip, None)
    return TouchStroke(guide, tuple(sensors), poses, times)


def reach(sensors, hand, radius, scale, *, towards=None, interval=None):
    """Orient a short sweep towards the next target when one is known."""

    def mirror(z):
        return -z.conjugate() if hand else z

    points = tuple(mirror(n.path[0][1]) * radius for n in sensors)
    if placement := short_sweep(points, scale):
        x, y, angle = placement
        a, b = mirror(x), mirror(y)
        if towards is not None and abs(a - towards) < abs(b - towards):
            a, b = b, a
        return brush(sensors, hand, a, b, angle, radius, scale, interval=interval)


def inner_ring(row, notes, radius, scale):
    """A single key and its diameter launch surrounded by seven B pads.

    Brush the two adjacent pads just before striking the outer key.
    The other palm continues across the remaining B pads and C.
    """
    if len(row) != 9:
        return ()
    rails = [n for n in row if n.kind == "slide"]
    keys = [n for n in row if n.kind in ("tap", "star")]
    pads = [n for n in row if n.kind == "touch" and n.token.startswith("B")]
    if len(rails) != 1 or len(keys) != 1 or len(pads) != 7:
        return ()
    rail = rails[0]
    t, axis = rail.path[0]
    if (
        t < 1 / 60
        or axis.imag > -0.85
        or len(rail.path) != 2
        or abs(rail.path[-1][1] + axis) > 1e-5
        or abs(keys[0].path[0][1] - axis) > 1e-5
        or {n.token[:2] for n in pads}
        != {f"B{i}" for i in range(1, 9)} - {"B" + keys[0].token[0]}
    ):
        return ()
    following = [
        n
        for n in notes
        if beat(n.start) != beat(t) and n.start < t + 1 / 60 and n.end > t - 1 / 60
    ]
    if (
        len(following) != 1
        or following[0].kind != "touch"
        or not following[0].token.startswith("C")
        or following[0].start < t
    ):
        return ()
    outer = int(axis.real > 0)
    near = sorted(pads, key=lambda n: abs(n.path[0][1] - axis))
    # The outer hand needs almost a frame to get from the B ring to
    # the key. Finish this short pass first, then let the longer sweep
    # span the downbeat and the slightly later C.
    lead = reach(
        near[:2],
        outer,
        radius,
        scale,
        towards=axis * radius,
        interval=(t - 0.0162, t - 0.0128),
    )
    sweep = reach(
        [*near[2:], *following],
        1 - outer,
        radius,
        scale,
        towards=axis * radius,
        interval=(t - 0.0075, t + 0.0125),
    )
    if (
        lead
        and sweep
        and all(
            abs(time - n.start) <= 1 / 60
            for n, time in zip(sweep.sensors, sweep.sensor_times, strict=True)
        )
    ):
        return lead, sweep
    return ()


def side_sweeps(sensors, radius, scale):
    """Sweep a half-panel in two downward strokes. Every pad is measured."""
    points = [n.path[0][1] for n in sensors]
    if not any(abs(z) < 1e-6 for z in points):
        return ()
    outer = int(sum(z.real for z in points) > 0)
    sign = 1 - 2 * outer
    if any(sign * z.real > 1e-6 for z in points):
        return ()
    # The near hand takes the outside and lower pads. A diagonal split
    # leaves the other hand an approach from above the centre.
    slope = 2**0.5 - 1
    ordered = sorted(
        sensors, key=lambda n: sign * n.path[0][1].real - slope * n.path[0][1].imag
    )
    middle = (len(sensors) + 1) // 2
    result = []
    for hand, part in ((outer, ordered[:middle]), (1 - outer, ordered[middle:])):
        pts = tuple(n.path[0][1] * radius for n in part)
        if hand:
            pts = tuple(-z.conjugate() for z in pts)
        pose = short_sweep(pts, scale, limit=260)
        if not pose:
            return ()
        a, b, angle = pose
        if hand:
            a, b = -a.conjugate(), -b.conjugate()
        if a.imag > b.imag:
            a, b = b, a
        t = part[0].start
        result.append(
            brush(
                part,
                hand,
                a,
                b,
                angle,
                radius,
                scale,
                interval=(t - 0.0158, t + 0.0158),
            )
        )
    return tuple(result)


def broad_chord(row, notes, radius, hand_scale):
    """Cover dense TOUCH clusters while reserving any simultaneous key."""
    if not hand_scale or len(row) < 5:
        return ()
    t = row[0].start
    if t < 1 / 60:
        return ()
    busy = [
        n
        for n in notes
        if beat(n.start) != beat(t) and n.start < t + 1 / 60 and n.end > t - 1 / 60
    ]
    scale = hand_scale / 1830
    if not busy and full_panel(row):
        # Two short downward strokes sweep the inside columns. Keep the
        # central sensors in the score for independent group verification.
        sides = [[], []]
        for n in row:
            z = n.path[0][1]
            side = z.real > 0 if abs(z.real) > 0.05 else z.imag >= 0
            sides[side].append(n)
        return tuple(
            brush(
                part,
                h,
                complex(sign * 169, -58),
                complex(sign * 176, 187),
                -45,
                radius,
                scale,
                panel=True,
            )
            for h, (part, sign) in enumerate(zip(sides, (-1, 1)))
        )
    sensors = [n for n in row if n.kind == "touch"]
    if not busy and len(sensors) == len(row) and len(sensors) > 8:
        return side_sweeps(sensors, radius, scale)
    strikes = [n for n in row if n.kind in ("tap", "star")]
    fan = [n for n in row if n.kind == "wifi" and n.lane]
    if not busy and across_fan(fan, [n for n in row if n.kind != "wifi"]):
        origin = fan[0].path[0][1]
        sides = [[], []]
        for n in sensors:
            z = n.path[0][1]
            # The returning hand takes C on its way back to the head.
            side = z.real > 0 if abs(z) > 1e-5 else origin.real < 0
            sides[side].append(n)
        pair = tuple(
            reach(nodes, h, radius, scale, towards=origin * radius)
            for h, nodes in enumerate(sides)
        )
        return pair if all(pair) else ()
    if not 4 <= len(sensors) <= 8:
        return ()
    center = midpoint(sensors)
    if not busy and len(strikes) == 1 and len(row) == len(sensors) + 1:
        if abs(center - strikes[0].path[0][1]) < 1.2 or abs(center.real) < 0.08:
            return ()
        hand = int(center.real > 0)
    elif (
        len(busy) == 1
        and len(sensors) == len(row)
        and busy[0].kind == "hold"
        and busy[0].start < t - 1 / 60
        and busy[0].end > t + 1 / 60
    ):
        # Keep the button depressed. Sweep across the inside row from
        # the opposite side, without routing the occupied hand off its key.
        hand = int(busy[0].path[0][1].real < 0)
    else:
        return ()

    if max(abs(m.path[0][1] - center) for m in sensors) > 0.54:
        return ()
    stroke = reach(sensors, hand, radius, scale)
    return (stroke,) if stroke else ()


def sections(group, radius):
    """Pair a B and its nearest E only when the whole chord fits two palms."""
    if not all(n.kind == "touch" for n in group):
        return []
    edge = [n for n in group if n.token.startswith("E")]
    inner = [n for n in group if n.token.startswith("B")]
    if len(group) == len(edge) == 1:
        return [(edge[0],)]
    if (
        len(group) != 2 * len(edge)
        or len(edge) != len(inner)
        or len(edge) not in (1, 2)
    ):
        return []
    for order in permutations(inner):
        pairs = list(zip(edge, order))
        # Half the separation must fit between palm centre and the
        # extended edge of the hand. Actual coverage uses rendered alpha.
        if all(abs(a.path[0][1] - b.path[0][1]) * radius <= 100 for a, b in pairs):
            return pairs
    return []


def midpoint(row):
    return sum(n.path[0][1] for n in row) / len(row)


def palm_offset(side, offset, radius):
    """Mirror the measured pad-to-vertex offset without bending the sweep."""
    x, y = offset
    return complex(x if side else -x, -y) / radius


def circle(run):
    """Fill each 45 degree interval at constant radius and angular speed."""
    if len(run) < 4:
        return None
    a, b = run[:2]
    dt = b[0].start - a[0].start
    if not 0.025 < dt < 0.16:
        return None
    rate = phase(b[0].path[0][1] / a[0].path[0][1])
    if abs(abs(rate) - STEP) > 1e-5:
        return None
    # A single E can lead directly into a double row. Take the same
    # radius and phase from the first pair, even on the pickup.
    origin = midpoint(b) * rect(1, -rate)
    if len(a) != 1 and abs(midpoint(a) - origin) > 1e-6:
        return None
    path = []
    sensors = []
    for i, row in enumerate(run):
        t = row[0].start
        z = origin * rect(1, rate * i)
        if i and (abs(t - a[0].start - dt * i) > 1e-6 or abs(midpoint(row) - z) > 1e-6):
            break
        if i:
            steps = ceil(dt * 240)
            for k in range(1, steps):
                u = i - 1 + k / steps
                path.append((a[0].start + dt * u, origin * rect(1, rate * u)))
        path.append((t, z))
        sensors.extend(row)
    if len(sensors) < 4 or path[-1][0] - path[0][0] < 3 * dt - 1e-6:
        return None
    return TouchStroke(
        Note(
            "wide_arc" if len(b) == 2 else "touch_arc", a[0].token, "", path, a[0].start
        ),
        tuple(sensors),
    )


def chord(row, radius, hand_scale, releases=()):
    """Place simultaneous touches with a single aim per free palm."""
    if (
        not hand_scale
        or len(row) < 2
        or any(n.kind not in ("touch", "touch-hold") for n in row)
    ):
        return ()
    held = [n for n in row if n.kind == "touch-hold"]
    if len(held) > 1:
        return ()
    if len(row) == 2:
        if held or {n.token[0] for n in row} != {"D", "E"}:
            return ()
        if abs(row[0].path[0][1] - row[1].path[0][1]) * radius > 100:
            return ()
        pts = tuple(n.path[0][1] for n in row)
        poses = tuple(fit(pts, h, radius, hand_scale) for h in (0, 1))
        layout = [(tuple(row), poses)]
    else:
        layout = layouts(row, radius, hand_scale)
    out = []
    # A single free TOUCH stays in the ordinary scheduling queue. It
    # must not invalidate the grip on the simultaneously held sensor.
    split = bool(
        held
        and any(len(group) == 1 and group[0].kind == "touch" for group, _ in layout)
    )
    for sensors, poses in layout:
        if split and len(sensors) == 1:
            continue
        if not poses or not any(poses):
            return ()
        t = sensors[0].start
        path = [(t, midpoint(sensors))]
        kind = "touch_grip"
        if held and held[0] in sensors:
            kind = "touch-hold"
            path.append((held[0].end, path[0][1]))
            if (split or beat(held[0].end) in releases) and held[0].end - t > 0.6:
                # Roll the pad back over the held sensor once the initial
                # TOUCHes clear. Its fingers can now aim for the next chord
                # without pulling the hand away from the held point.
                poses = tuple(
                    replace(
                        p,
                        center=held[0].path[0][1],
                        join=(t + 0.35, p.center),
                        aim_until=t + 0.35,
                    )
                    if p
                    else None
                    for p in poses
                )
        clocks = ()
        if not held and beat(t) in releases and len(layout) == 2:
            # Both palms are needed. Give the holding hand room to arrive
            # after (never before) the authored release.
            t += min(0.0158, max(0.0079, abs(path[0][1]) / 36))
            path = [(t, path[0][1])]
            clocks = (t,) * len(sensors)
        out.append(
            TouchStroke(
                Note(kind, sensors[0].token, "", path, t), sensors, poses, clocks
            )
        )
    return out


def spread_release(hold, tail, notes, radius, hand_scale):
    """Roll a central HOLD outwards into two short lateral TOUCH strokes.

    Use the fingers to sustain the centre until release, leaving at most
    one neighbouring key of travel for each palm. All sensors retain
    independent times, and neither sweep borrows time from the HOLD.
    """
    t = hold.end
    anchor = hold.path[0][1]
    if (
        abs(anchor) > 1e-6
        or t - hold.start < 0.60
        or any(t < q.start < t + 1 / 60 for q in notes)
    ):
        return ()
    parts = [[], []]
    for n in tail:
        x = n.path[0][1].real
        if abs(x) < 0.1:
            return ()
        parts[int(x > 0)].append(n)
    if min(map(len, parts)) < 3:
        return ()
    sweeps = []
    targets = []
    scale = hand_scale / 1830
    for h, part in enumerate(parts):
        sweep = reach(
            part,
            h,
            radius,
            scale,
            towards=(2 * h - 1) * radius,
            interval=(t + 0.010, t + 0.0162),
        )
        if not sweep:
            return ()
        grip = sweep.grips[h]
        # Contact on the middle finger side of the pad, in local pixels.
        offset = complex(106, 4) * rect(scale, radians(grip.angle))
        z = (offset.conjugate() if h else -offset) / radius
        if max(abs(z - v) for _, v in sweep.guide.path) > 0.76:
            return ()
        sweeps.append(sweep)
        targets.append(Grip(z, grip.angle, 0))
    return tuple(targets), sweeps


def held_turn(hold, notes, radius, hand_scale):
    """Match the two endpoint chords around one continuously held pad."""
    if hold.end - hold.start < 0.26:
        return ()
    tail = [n for n in notes if beat(n.start) == beat(hold.end)]
    if len(tail) < 2 or any(n.kind != "touch" for n in tail):
        return ()
    extra = []
    if len(tail) > 8:
        release = spread_release(hold, tail, notes, radius, hand_scale)
        if not release:
            return ()
        targets, extra = release
        closing, layout = (hold,), []
    else:
        layout = layouts([hold, *tail], radius, hand_scale)
        if not layout or not layout[0][1]:
            return ()
        closing, targets = layout[0]
    row = [n for n in notes if beat(n.start) == beat(hold.start)]
    if len(row) == 2 and any(n.kind in ("star", "tap") for n in row):
        # The opening button is an independent job for the free hand.
        row = [hold]
    anchor = hold.path[0][1]
    if len(row) > 1:
        parts = chord(row, radius, hand_scale)
        first = next((q for q in parts if hold in q.sensors), None)
        if not first:
            return ()
        initial = first.grips
        sensors = first.sensors
        other = [q for q in parts if q is not first]
    else:
        initial = tuple(Grip(anchor, p.angle, 0) if p else None for p in targets)
        sensors, other = (hold,), []
    poses = tuple(
        replace(p, roll=Roll(anchor, target.center, target.angle, h))
        if p and target
        else None
        for h, (p, target) in enumerate(zip(initial, targets))
    )
    if not any(poses):
        return ()
    out = [TouchStroke(hold, (*sensors, *closing[1:]), poses), *other, *extra]
    for group, free in layout[1:]:
        if free:
            end = Note(
                "touch_grip",
                group[0].token,
                "",
                [(hold.end, midpoint(group))],
                hold.end,
            )
            out.append(TouchStroke(end, group, free))
    return out


def close_touches(notes, radius, hand_scale):
    """Two distinct TOUCH clocks can fall inside a single video frame.

    Keep both times and cover the short interval with one grip. Exclude
    chords and longer sequences, which need the full group planner.
    """
    taps = sorted((n for n in notes if n.kind == "touch"), key=lambda n: n.start)
    for i, (a, b) in enumerate(pairwise(taps)):
        if (
            not 1e-6 < b.start - a.start <= 1 / 60
            or i
            and a.start - taps[i - 1].start <= 1 / 60
            or i + 2 < len(taps)
            and taps[i + 2].start - b.start <= 1 / 60
        ):
            continue
        points = (a.path[0][1], b.path[0][1])
        if not 1 < abs(points[0] - points[1]) * radius <= 100:
            continue
        grips = tuple(fit(points, h, radius, hand_scale) for h in (0, 1))
        if all(grips):
            z = midpoint((a, b))
            guide = Note(
                "touch_grip", a.token, "", [(a.start, z), (b.start, z)], a.head
            )
            yield TouchStroke(guide, (a, b), grips, (a.start, b.start))


def touch_strokes(notes, radius, *, hand_scale=None):
    """Recognize a run from geometry and timing, never the song name."""
    releases = set()
    claimed = set()
    if hand_scale:
        for stroke in close_touches(notes, radius, hand_scale):
            claimed.update(map(id, stroke.sensors))
            yield stroke
        holds = sorted(
            (n for n in notes if n.kind == "touch-hold" and n.start < n.end),
            key=lambda n: (beat(n.end), n.start),
        )
        for _, group in groupby(holds, key=lambda n: beat(n.end)):
            group = list(group)
            if len(group) == 1 and (
                turn := held_turn(group[0], notes, radius, hand_scale)
            ):
                for stroke in turn:
                    claimed.update(map(id, stroke.sensors))
                    yield stroke
                continue
            if (
                len(group) == 1
                and sum(
                    n.kind == "touch" and beat(n.start) == beat(group[0].end)
                    for n in notes
                )
                >= 4
            ):
                releases.add(beat(group[0].end))
            for sensors, grips in layouts(group, radius, hand_scale):
                if grips:
                    first = sensors[0]
                    z = midpoint(sensors)
                    yield TouchStroke(
                        Note(
                            "touch-hold",
                            first.token,
                            "",
                            [(first.start, z), (first.end, z)],
                            first.head,
                        ),
                        sensors,
                        grips,
                    )
    rows = []
    for _, group in groupby(
        sorted(notes, key=lambda n: n.start), lambda n: beat(n.start)
    ):
        row = [n for n in group if id(n) not in claimed]
        if not row:
            rows.append([])
            continue
        if hand_scale and (
            strokes := inner_ring(row, notes, radius, hand_scale / 1830)
        ):
            for stroke in strokes:
                claimed.update(map(id, stroke.sensors))
                yield stroke
            rows.append([])
            continue
        if strokes := broad_chord(row, notes, radius, hand_scale):
            yield from strokes
            rows.append([])
            continue
        rails = [
            n
            for n in row
            if n.kind in ("slide", "wifi") and (n.kind == "slide" or n.lane)
        ]
        if len(rails) == 1 and len(row) == 3:
            # A single palm can take a B/E pair even when the other palm
            # starts a slide at the very same instant.
            row = [n for n in row if n is not rails[0]]
        parts = sections(row, radius)
        if not parts and (placed := chord(row, radius, hand_scale, releases)):
            yield from placed
        rows.append(parts)
    i = 0
    while i < len(rows):
        j = i
        while j < len(rows) and len(rows[j]) == 1:
            j += 1
        if (arc := circle([parts[0] for parts in rows[i:j]])) is not None:
            yield arc
            i += len({beat(n.start) for n in arc.sensors})
            continue
        for pair in rows[i]:
            if len(pair) == 2:
                t = pair[0].start
                yield TouchStroke(
                    Note("touch_pad", pair[0].token, "", [(t, midpoint(pair))], t), pair
                )
        i += 1


def touch_jobs(notes, radius, *, sources=None, hand_scale=None, placements=None):
    strokes = list(touch_strokes(notes, radius, hand_scale=hand_scale))
    if placements is not None:
        placements.update({id(s.guide): s for s in strokes if s.grips})
    if sources is not None:
        for stroke in strokes:
            sources[id(stroke.guide)] = tuple(
                i for n in stroke.sensors for i in sources[id(n)]
            )
    covered = {id(n) for stroke in strokes for n in stroke.sensors}
    return sorted(
        [n for n in notes if id(n) not in covered] + [s.guide for s in strokes],
        key=lambda n: beat(n.start),
    )
