"""Recognise sensors swept directly by a travelling glove.

The guide star always keeps its authored path and clock. Only the physical
stroke can change, and the verifier samples the actual glove on both the
rail and each original TOUCH within its one-frame timing window.
"""

from cmath import exp
from collections import defaultdict
from dataclasses import replace
from itertools import pairwise
from math import ceil

from .geometry import RADII, STEP
from .grips import fit
from .phrasing import RAILS, beat, opening_chord
from .strokes import Trace, paired, wifi_tip


def ease(u):
    u = min(1, max(0, u))
    return u * u * (3 - 2 * u)


def fan(sides, sensors, radius):
    """Open a WiFi across the line of TOUCHes on its centre spoke."""
    a, b = sorted(sides, key=lambda n: n.path[-1][1].real)
    p = a.path[0][1]
    first, second = (a, b) if p.real < 0 else (b, a)
    direction = 1 if first is b else -1
    start, end = first.start, first.end
    span = end - start
    times = {start, end, *[n.start for n in sensors]}
    steps = ceil(span * 240)
    times.update(start + span * k / steps for k in range(1, steps))
    guide, other = [], []
    for t in sorted(times):
        u = (t - start) / span
        q = first.at(t)
        v = second.at(t)
        bias = ease(u / 0.79) * (1 - ease((u - 0.76) / 0.24))
        q += (
            (-direction * 58 + 1j * (12 + 13 * ease((0.75 - u) / 0.25))) * bias / radius
        )
        spacing = (204 + 46 * ease((u - 0.24) / 0.38)) / radius
        extra = spacing - direction * (q - v).real
        v -= direction * max(0, extra) * (1 - ease((u - 0.52) / 0.30))
        guide.append((t, q))
        other.append((t, v))
    return (
        Trace(
            first,
            (first,),
            (replace(first, path=guide),),
            paired=True,
            partner=second,
            sensors=tuple(sensors),
        ),
        Trace(
            second,
            (second,),
            (replace(second, path=other),),
            paired=True,
            partner=first,
        ),
    )


def flanks(mid, sensors, free, radius):
    """Recognize B, C, then a transverse row of three B sensors."""
    if len(sensors) != 3 or abs(mid.path[0][1].imag) < 0.85:
        return
    start, center, far = sensors
    axis = mid.path[0][1]
    if any(
        abs(q.path[0][1] - z) * radius > 1
        for q, z in zip(sensors, (axis * RADII["B"], 0j, -axis * RADII["B"]))
    ):
        return
    span = mid.end - mid.start
    if (
        abs((start.start - mid.start) / span - 1 / 3) > 0.04
        or abs((far.start - mid.start) / span - 2 / 3) > 0.04
        or abs(center.start - (mid.start + mid.end) / 2) > 1e-6
    ):
        return
    group = [
        n for n in free if beat(n.start) == beat(far.start) and n.token.startswith("B")
    ]
    targets = []
    for side in (-1, 1):
        z = far.path[0][1] * exp(1j * side * STEP)
        candidates = [n for n in group if abs(n.path[0][1] - z) < 1e-5]
        if len(candidates) == 1:
            targets.extend(candidates)
    if len(targets) == 2:
        yield from sorted(targets, key=lambda n: -n.path[0][1].real * axis.real)


def prepare_low(n, points, radius, *, inset=False):
    """Set up the free palm above the bottom edge instead of at full extension.

    Keep a lateral gap at the common button. Blend onto the rising
    guide within the first two frames, before the first touch row.
    """
    side = 1 if n.path[0][1].real < 0 else -1
    bias = complex(side * 14, -87) if inset else complex(side * 104, -132)
    return [
        (t, z + bias * (1 - ease((t - n.start) / 0.028)) / radius) for t, z in points
    ]


def upward(trace, near, radius):
    """Lead with both sets of fingertips when travelling up from a low key.

    The near hand stays close to the vertical rail, taking C with the
    thumb side. The other palm trails the diagonal below it for clearance
    before extending to take the two upper sensors with its fingers.
    """
    n = trace.source
    points = []
    side = 1 if n.path[0][1].real > 0 else -1
    for i in range(61):
        u = i / 60
        t = n.start + u * (n.end - n.start)
        if near:
            x = (
                20 * ease(u / 0.16)
                - 62 * ease((u - 0.20) / 0.30)
                + 36 * ease((u - 0.50) / 0.17)
            )
            offset = complex(side * x, 50 * ease(u / 0.36)) * (
                1 - ease((u - 0.73) / 0.27)
            )
        else:
            x = -55 - 55 * ease((0.30 - u) / 0.30)
            offset = complex(side * x, 104) * (1 - ease((u - 0.40) / 0.28))
            offset += (
                complex(side * 38, -17)
                * ease((u - 0.48) / 0.18)
                * (1 - ease((u - 0.69) / 0.30))
            )
        points.append((t, n.at(t) + offset / radius))
    if not near:
        points = prepare_low(n, points, radius)
    return replace(trace, guides=(replace(n, path=points),), palm_angle=-65)


def spread(pair, middle, sensors, extra, radius):
    """Give each flank to the nearer palm and keep one phase on all lanes."""
    near, far = pair
    a, b = extra
    if middle.path[0][1].imag > 0:
        return (
            replace(upward(near, True, radius), sensors=(*sensors[:-1], a)),
            replace(upward(far, False, radius), sensors=(b, sensors[-1])),
        )
    # Moving down, the fingers point back up the rail. Carry the heel
    # slightly beyond the B row before taking it. Keep both early strikes.
    along = (1 + RADII["B"]) / 2 + 0.05
    clock = [(q.start, q) for q in sensors[:-1]]
    clock.append((middle.start + along * (middle.end - middle.start), sensors[-1]))
    return tuple(
        replace(
            tr,
            passes=(through(tr.source, clock),),
            guides=(through(tr.guides[0], clock),),
            sensors=(*tr.sensors, q),
        )
        for tr, q in zip(pair, (a, b))
    )


def terminal_chord(group, free, radius):
    """A low head followed by a D/A/D chord across the open end of a fan.

    Play between adjacent WiFi lanes. The two palms reach the chord
    before their fingertips finish the fan. The moving stars and the
    clearance fronts stay on the three original authored spokes.
    """
    a, mid, b = sorted(group, key=lambda n: n.lane)
    start = mid.path[0][1]
    if start.imag < 0.85:
        return ()
    span = mid.end - mid.start
    row = [n for n in free if mid.start < n.start < mid.end]
    if len(row) != 3 or len({beat(n.start) for n in row}) != 1:
        return ()
    t = row[0].start
    if (
        not 0.33 <= (t - mid.start) / span <= 0.70
        or t - mid.start < 0.052
        or mid.end - t < 0.04
    ):
        return ()
    # From the two lower buttons the near lane is vertical. Mirror
    # locations, never the direction of gravity or finger extension.
    side = 1 if start.real < 0 else -1
    near, far = sorted((a, b), key=lambda n: abs(n.path[-1][1].real - start.real))
    hits = sorted(row, key=lambda n: side * n.path[0][1].real)
    ends = tuple(wifi_tip(n) for n in (near, far))
    targets = (ends[0] * RADII["D"], -start * RADII["A"], ends[1] * RADII["D"])
    if any(abs(n.path[0][1] - z) * radius > 1 for n, z in zip(hits, targets)):
        return ()
    out = []
    for lane, tip, other in ((near, ends[0], far), (far, ends[1], near)):
        second = lane is far
        # Aim the fingertips at the forward sensors while keeping
        # the heel of each glove over its own bisector.
        center = (
            targets[2 if second else 0]
            + (complex(-side * 19, 48) if second else complex(-side * 74, 120)) / radius
        )
        phase = 0.84
        shift = center - (start + phase * (tip - start))
        motion = []
        steps = ceil(480 * (t - mid.start))
        for j in range(steps + 1):
            k = j / steps
            u = k + 0.44 * k * k * (1 - k)
            offset = shift * ease(u)
            if second:
                # Open the free hand below the common start; the other
                # remains exactly on the button for a simultaneous tap.
                x = 221 - 136 * ease(u / 0.36)
                y = 45 + 51 * ease(u / 0.26)
                offset += complex(side * x, y) * (1 - ease((u - 0.31) / 0.58)) / radius
            motion.append((mid.start + (t - mid.start) * k, phase * u, offset))
        steps = ceil(480 * (mid.end - t))
        for j in range(1, steps + 1):
            k = j / steps
            motion.append(
                (t + (mid.end - t) * k, phase + (1 - phase) * k, shift * (1 - ease(k)))
            )
        scored = [
            (when, lane.at(lane.start + progress * span))
            for when, progress, _ in motion
        ]
        guide = [
            (when, start + progress * (tip - start) + offset)
            for when, progress, offset in motion
        ]
        if second:
            guide = prepare_low(lane, guide, radius, inset=True)
        out.append(
            Trace(
                lane,
                (replace(lane, path=scored),),
                (replace(lane, path=guide),),
                paired=True,
                partner=other,
                sensors=tuple(hits[1:] if second else hits[:1]),
                palm_angle=-65,
                inset=True,
            )
        )
    return out


def crossing(rail, sensor, radius):
    """Choose a nearby point on the *same* polyline, in path order.

    Only compensate for a small difference in phase. The intervening
    sensor still has to be hit at its authored instant.
    """
    t, target = sensor.path[0]
    distance = abs(rail.at(t) - target) * radius
    if distance <= 48:
        return distance, t
    if rail.kind != "slide":
        return None
    best = None
    span = rail.end - rail.start
    for (a, x), (b, y) in pairwise(rail.path):
        v = y - x
        u = max(
            0, min(1, ((target - x) * v.conjugate()).real / max(abs(v) ** 2, 1e-12))
        )
        phase = a + u * (b - a)
        mismatch = abs(phase - t) / span
        gap = abs(x + u * v - target) * radius
        if (
            gap > 38
            or mismatch > 0.28
            or min(phase - rail.start, rail.end - phase) < 1e-5
        ):
            continue
        candidate = gap + 110 * mismatch, phase
        if best is None or candidate < best:
            best = candidate
    return best


def through(rail, claims):
    """Retime hand progress with a monotone Hermite map between sensors.

    Map original path time to playing time. Include every original corner
    and both endpoints, so no change of pace can take a shortcut.
    """
    if all(abs(t - n.start) < 1e-7 for t, n in claims):
        return rail
    knots = [
        (rail.start, rail.start),
        *((t, n.start) for t, n in claims),
        (rail.end, rail.end),
    ]
    rates = [(v - u) / (b - a) for (a, u), (b, v) in pairwise(knots)]
    slopes = [rates[0], *(2 * a * b / (a + b) for a, b in pairwise(rates)), rates[-1]]
    path = [rail.path[0]]
    for i, ((a, u), (b, v)) in enumerate(pairwise(knots)):
        count = ceil(max(b - a, v - u) * 240)
        times = {t for t, _ in rail.path if a < t < b}
        times.update(a + k * (b - a) / count for k in range(1, count))
        for t in sorted(times):
            k = (t - a) / (b - a)
            dt = k * (1 - k) * (b - a) * ((1 - k) * slopes[i] - k * slopes[i + 1])
            path.append((u + (v - u) * ease(k) + dt, rail.at(t)))
        path.append((v, rail.at(b)))
    return replace(rail, path=path)


def outer_runs(rails, touches, radius):
    """Inner A sensors immediately below a stroke along the outer ring.

    Include both endpoints, but claim a shared sensor at the join only
    once. Isolated A taps preceding a second rail can be part of a D/A
    sweep, so require a run on a single, independently timed arc.
    """
    taken = set()
    for n in sorted(rails, key=lambda q: q.start):
        if n.kind != "slide" or any(abs(abs(z) - 1) > 0.001 for _, z in n.path):
            continue
        if any(
            q is not n and q.start < n.end - 1e-6 and q.end > n.start + 1e-6
            for q in rails
        ):
            continue
        hits = [
            s
            for s in touches
            if id(s) not in taken
            and n.start - 1e-7 <= s.start <= n.end + 1e-7
            and s.token.startswith("A")
            and abs(s.path[0][1] - n.at(s.start) * RADII["A"]) * radius < 1
            and abs(s.path[0][1] - n.at(s.start)) * radius <= 51
        ]
        if len(hits) > 1:
            taken.update(map(id, hits))
            yield n, hits


def between_chords(rails, sensor, radius):
    """A fingertip can take C between two separated, parallel strokes.

    Both original paths remain intact. Only try this in the forward
    quadrant of the lower hand. Replay must still find C under that
    particular glove, and check both rails and their mutual separation.
    """
    if len(rails) != 2 or not sensor.token.startswith("C"):
        return None
    a, b = rails
    if any(n.kind != "slide" or len(n.path) != 2 for n in rails):
        return None
    if abs(a.start - b.start) + abs(a.end - b.end) > 1e-6:
        return None
    if any(abs(u + v) > 1e-5 for (_, u), (_, v) in zip(a.path, b.path)):
        return None
    # Opposite synchronized chords have their narrowest gap at half
    # time. Reject intersecting rails and distant fingertips.
    if 2 * abs(a.at((a.start + a.end) / 2)) * radius < 205:
        return None
    p, q = sorted(rails, key=lambda r: -r.at(sensor.start).imag)
    z = (p.at(sensor.start) - sensor.path[0][1]) * radius
    if abs(z) > 140 or min(z.imag, abs(z.real)) < 0.42 * abs(z):
        return None
    return p, q


def chord_pass(n, nodes, cut, fraction):
    """One forward stroke: cross the chord, then follow the remaining line."""
    a, b = n.path[0][1], n.path[-1][1]
    times = {n.start, cut, n.end, *(q.start for q in nodes)}
    count = ceil((n.end - n.start) * 720)
    times.update(n.start + (n.end - n.start) * i / count for i in range(1, count))
    path = []
    for t in sorted(times):
        if t < cut:
            u = fraction * (t - n.start) / (cut - n.start)
        else:
            u = fraction + (1 - fraction) * (t - cut) / (n.end - cut)
        path.append((t, a + (b - a) * u))
    return replace(n, path=path)


def opening_diameters(rails, sensor, notes, radius, hand_scale):
    """Continue simultaneous key strikes through an isolated, early C.

    A single diameter leaves the other hand on its key, including any
    long hold. On opposed diameters, lead with the lower glove, taking
    C with the fingers just before the two hands exchange rails.
    """
    if len(rails) not in (1, 2) or abs(sensor.path[0][1]) > 1e-5:
        return ()
    first = rails[0]
    start = first.start
    if sensor.start - start > 1 / 60 or any(
        q.kind != "slide"
        or len(q.path) != 2
        or abs(q.start - start) + abs(q.end - first.end) > 1e-6
        for q in rails
    ):
        return ()
    # A concurrent off-centre chord keeps its own speed. Only the glove
    # actually passing through C needs an early approach to the sensor.
    diameters = [q for q in rails if abs(q.path[0][1] + q.path[-1][1]) <= 1e-5]
    if not diameters:
        return ()
    dual = len(diameters) == 2
    if dual and (
        abs(first.path[0][1].imag) < 0.85
        or abs(first.path[0][1] + rails[1].path[0][1]) > 1e-5
    ):
        return ()
    strikes = [
        q
        for q in notes
        if q.kind in {"tap", "star", "hold"} and beat(q.start) == beat(start)
    ]
    # A lone key across the screen also occupies the spare hand. Keep
    # the palm already at the head on its diameter and take C en route.
    remote = (
        len(rails) == len(strikes) == 1
        and abs(first.path[0][1] - strikes[0].path[0][1]) > 1.4
        and first.end - start >= 0.10
    )
    if not remote and (
        len(strikes) != 2
        or not all(
            any(
                n.kind != "hold" and abs(n.path[0][1] - q.path[0][1]) < 1e-5
                for n in strikes
            )
            for q in rails
        )
    ):
        return ()
    if any(
        n.kind == "touch" and n is not sensor and start <= n.start < first.end
        for n in notes
    ):
        return ()
    # Allow about 20 ms to reach C. Keep a little less longitudinal
    # slack when the fingers must also span the space between two palms.
    tick = min(sensor.start + 0.016, max(start + 0.020, sensor.start + 0.0078))
    if remote:
        tick = min(sensor.start + 0.016, start + 0.026)
    inset = (27 if dual else 56) * hand_scale / 1830
    fraction = 0.5 - inset / (2 * radius)
    if fraction <= 0 or tick >= start + fraction * (first.end - start):
        return ()
    traces = []
    for q in diameters:
        line = chord_pass(q, [sensor], tick, fraction)
        traces.append(Trace(q, (line,), (line,)))
    if not dual:
        return (replace(traces[0], sensors=(sensor,), sensor_times=(tick,)),)

    rising, falling = sorted(
        paired(traces, radius), key=lambda tr: -tr.source.path[0][1].imag
    )
    if len(rising.folds) != 1:
        return ()
    meeting = rising.folds[0]

    # Stretch the descending approach uniformly up to the handoff.
    # Pin C on the clearance path even when the crossing lies between
    # consecutive guide samples.
    def coast(t):
        if start < t < meeting:
            return meeting - (meeting - start) * abs(falling.passes[0].at(t))
        return t

    guide = falling.guides[0]
    return (
        replace(rising, pair_start=start, sensors=(sensor,), sensor_times=(tick,)),
        replace(
            falling,
            pair_start=start,
            passes=(chord_pass(falling.source, (), meeting, 0.5),),
            guides=(replace(guide, path=[(coast(t), z) for t, z in guide.path]),),
        ),
    )


def opening_sweep(rails, row, radius, hand_scale):
    """Take a dense TOUCH chord *during* two straight downward strokes.

    The steeper lane of a converging pair covers the central column,
    its neighbour the outside column. For a symmetric X, split the
    middle column between thumbs. Both tips remain on the glass and
    at the authored starting points until the launch.
    """
    if len(rails) != 2 or len(row) < 4 or any(len(q.path) != 2 for q in rails):
        return ()
    first, second = sorted(rails, key=lambda n: n.path[0][1].real)
    a, b = first.path[0][1], second.path[0][1]
    c, d = first.path[-1][1], second.path[-1][1]
    if not (min(c.imag, d.imag) > 0.85 and max(a.imag, b.imag) < -0.3):
        return ()
    opposed = (
        abs(a + b.conjugate()) < 1e-6
        and abs(c + d.conjugate()) < 1e-6
        and a.real < -0.85
        and c.real > 0
    )
    joined = abs(c - d) < 1e-6 and min(abs(a + c), abs(b + d)) < 1e-6
    if not (joined or opposed):
        return ()
    start = first.start
    span = first.end - start
    if not 0.105 <= span <= 0.18:
        return ()
    parts = []
    for h, n in enumerate((first, second)):
        z = n.path[0][1]
        vertical = z.imag < -0.8
        if opposed:
            # The outer edge E is reached last; leave a little arc
            # beyond the crossing for the two hands to complete.
            nodes = tuple(
                m
                for m in row
                if (
                    m.path[0][1].real < 0
                    if abs(m.path[0][1].real) > 0.05
                    else m.path[0][1].imag > 0.3
                )
                == (h == 0)
            )
            # Finish the row just inside its one-frame window. An earlier
            # chord needs a faster approach, even on the same pair of rails.
            cut = min(start + 0.038, min(m.start for m in row) + 0.0164)
            if cut - start < 0.026:
                return ()
            fraction = (RADII["E"] - 0.02 - z.imag) / (n.path[-1][1].imag - z.imag)
            target = None
        else:
            nodes = tuple(m for m in row if (abs(m.path[0][1].real) < 0.28) == vertical)
            if len(nodes) < 2:
                return ()
            pose = fit(tuple(m.path[0][1] for m in nodes), h, radius, hand_scale)
            if pose is None:
                return ()
            target = pose.center
            fraction = ((target - z) / (c - z)).real
            # Travel to the chord in about two frames on the long
            # lane and one and a half frames on the shorter one.
            cut = start + (0.036 if vertical else 0.023)
        if not nodes or not 0.15 < fraction < 0.9:
            return ()
        line = chord_pass(n, nodes, cut, fraction)
        hits = []
        for sensor in nodes:
            point = sensor.path[0][1]
            along = (point.imag - z.imag) / (line.at(cut).imag - z.imag)
            if opposed:
                phase = min(0.98, max(0.55, along - 0.1))
                if point.imag > 0.6:
                    phase = 0.98
            elif vertical:
                # Let the inner column reach the palm rather than
                # relying on the gap between two extended fingers.
                phase = min(1.01, max(0.58, along - 0.04))
            elif abs(point.imag) < 0.05:
                phase = 0.56
            else:
                phase = min(1.23, max(0.8, along))
            tick = max(sensor.start, start + (cut - start) * phase)
            if (
                tick - sensor.start > 1 / 60 - 1.0e-5
                or abs(point - line.at(tick)) * radius > 145
            ):
                return ()
            hits.append(tick)
        parts.append((n, line, nodes, tuple(hits), cut, target))
    raw = paired([Trace(q, (q,), (q,)) for _, q, *_ in parts], radius)
    result = []
    for h, ((n, line, nodes, hits, cut, target), trace) in enumerate(zip(parts, raw)):
        if not trace.paired:
            return ()
        guide = trace.guides[0]
        if target is not None:
            offset = target - guide.at(cut)
            # Carry the pad offset through the chord and release it
            # gradually as the hands fan out around the common end.
            path = []
            for t, z in guide.path:
                weight = (
                    (t - start) / (cut - start)
                    if t <= cut
                    else ((n.end - t) / (n.end - cut)) ** 2
                )
                path.append((t, z + weight * offset))
            guide = replace(guide, path=path)
        result.append(
            replace(
                trace,
                source=n,
                partner=parts[1 - h][0],
                sensors=nodes,
                sensor_times=hits,
                guides=(guide,),
            )
        )
    return tuple(result)


def fork_center(pair, row, radius, hand_scale):
    """Open a fork with one palm on the common head and one over C.

    On a pair of mirror hooks the head palm can cover both rails until
    they spread. The inside hand can then pick up its branch on the
    fingers, without rushing back from the simultaneous centre TOUCH.
    """
    if len(row) != 1 or abs(row[0].path[0][1]) > 0.01:
        return ()
    a, b = pair
    head = a.path[0][1]
    along = 1 if head.real > 0 else -1
    if (
        a.head != b.head
        or a.token != b.token
        or abs(head - b.path[0][1]) > 1e-5
        or head.imag > -0.8
        or any(abs(head + n.path[-1][1]) > 1e-5 for n in pair)
        or min(len(n.path) for n in pair) < 4
    ):
        return ()
    scale = hand_scale / 1830
    span = a.end - a.start
    at = a.start + 0.2 * span
    inside, outside = sorted(pair, key=lambda n: n.at(at).real * along)
    if (
        abs(inside.at(at).real) > 0.13
        or abs(outside.at(at).real - head.real) > 0.03
        or abs(outside.at(at) - inside.at(at)) * radius > 125 * scale
        or any(not 0.30 < abs(n.at(n.start + span / 2)) < 0.49 for n in pair)
    ):
        return ()
    traces = paired([Trace(n, (n,), (n,)) for n in (inside, outside)], radius)
    result = []
    for h, tr in enumerate(traces):
        if not tr.paired or tr.folds:
            return ()
        path = []
        for t, z in tr.guides[0].path:
            u = (t - a.start) / span
            if h == 0:
                lead = complex(
                    -along * (42 + 46 * ease(u / 0.30)), -42 - 78 * ease(u / 0.24)
                )
                lead *= scale / radius
                z += (lead - z) * (1 - ease((u - 0.25) / 0.24))
            else:
                anchor = complex(head.real, outside.at(t).imag) - along * (
                    16 * scale / radius
                ) * ease(u / 0.16)
                z += (anchor - z) * (1 - ease((u - 0.15) / 0.22))
            path.append((t, z))
        result.append(
            replace(
                tr,
                guides=(replace(tr.guides[0], path=path),),
                sensors=tuple(row) if not h else (),
            )
        )
    return result


def covering(notes, radius, hand_scale=1830):
    rails = [n for n in notes if n.kind in RAILS]
    claims = defaultdict(list)
    groups = defaultdict(list)
    for n in rails:
        if n.kind == "wifi":
            groups[(beat(n.start), n.head, n.token)].append(n)
    touches = sorted((m for m in notes if m.kind == "touch"), key=lambda q: q.start)
    outer = {id(rail): hits for rail, hits in outer_runs(rails, touches, radius)}
    taken = {id(s) for hits in outer.values() for s in hits}
    chords = {}
    pairs = defaultdict(list)
    for rail in rails:
        if rail.kind == "slide":
            pairs[beat(rail.start), beat(rail.end)].append(rail)
    for pair in pairs.values():
        if len(pair) == 2:
            at = beat(pair[0].start)
            start = [n for n in touches if beat(n.start) == at and id(n) not in taken]
            if fork := fork_center(pair, start, radius, hand_scale):
                chords.update((id(tr.source), tr) for tr in fork)
                taken.update(map(id, start))
                continue
        row = opening_chord(pair, touches)
        if not row or any(id(q) in taken for q in row):
            continue
        for tr in opening_sweep(pair, row, radius, hand_scale):
            chords[id(tr.source)] = tr
            taken.update(map(id, tr.sensors))
    for n in touches:
        if id(n) in taken:
            continue
        t = n.start
        options = []
        busy = [q for q in rails if q.start + 1e-6 < t < q.end - 1e-6]
        if n in opening_chord(busy, touches):
            continue
        if all(id(q) not in outer and id(q) not in chords for q in busy) and (
            straight := opening_diameters(busy, n, notes, radius, hand_scale)
        ):
            chords.update((id(tr.source), tr) for tr in straight)
            continue
        for q in busy:
            if q.lane or id(q) in outer or id(q) in chords:
                continue
            result = crossing(q, n, radius)
            if not result:
                continue
            cost, phase = result
            if len(busy) < 2 and abs(t - phase) > 1e-6:
                continue
            previous = claims[id(q)]
            a, u = (
                (previous[-1][0], previous[-1][1].start)
                if previous
                else (q.start, q.start)
            )
            # Keep both segments moving forwards. A same-time cluster
            # needs separate hands unless it shares an identical sensor.
            if (
                phase <= a + 1e-7
                or t <= u + 1e-7
                or not (
                    0.34 <= (phase - a) / (t - u) <= 2.05
                    and 0.34 <= (q.end - phase) / (q.end - t) <= 2.05
                )
            ):
                continue
            options.append((cost, phase, q))
        if options:
            _, phase, q = min(options, key=lambda item: item[0])
            claims[id(q)].append((phase, n))
        elif (pair := between_chords(busy, n, radius)) and all(
            not claims.get(id(r)) and id(r) not in chords for r in pair
        ):
            first, second = pair
            chords[id(first)] = Trace(
                first, (first,), (first,), paired=True, partner=second, sensors=(n,)
            )
            chords[id(second)] = Trace(
                second, (second,), (second,), paired=True, partner=first
            )

    yield from chords.values()
    taken.update(id(s) for row in claims.values() for _, s in row)
    taken.update(id(s) for tr in chords.values() for s in tr.sensors)
    for group in groups.values():
        if len(group) != 3:
            continue
        a, mid, b = sorted(group, key=lambda n: n.lane)
        if events := claims.get(id(mid)):
            sensors = [n for _, n in events]
            pair = fan((a, b), sensors, radius)
            extra = list(
                flanks(mid, sensors, (n for n in touches if id(n) not in taken), radius)
            )
            if extra:
                taken.update(map(id, extra))
                pair = spread(pair, mid, sensors, extra, radius)
            yield from pair
        else:
            for tr in terminal_chord(
                group, (n for n in touches if id(n) not in taken), radius
            ):
                taken.update(map(id, tr.sensors))
                yield tr
    for n in rails:
        if n.kind == "slide" and id(n) in outer:
            yield Trace(n, (n,), (n,), sensors=tuple(outer[id(n)]))
        elif n.kind == "slide" and (events := claims.get(id(n))):
            actual = through(n, events)
            yield Trace(n, (actual,), (actual,), sensors=tuple(q for _, q in events))
