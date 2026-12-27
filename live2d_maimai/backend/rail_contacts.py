"""Recognise sensors swept directly by a travelling glove.

The guide star always keeps its authored path and clock. Only the physical
stroke can change, and the verifier samples the actual glove on both the
rail and the original TOUCH at the original sensor time.
"""

from collections import defaultdict
from dataclasses import replace
from itertools import pairwise
from math import ceil

from .geometry import RADII
from .phrasing import RAILS, beat
from .strokes import Trace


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


def covering(notes, radius):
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
    for n in touches:
        if id(n) in taken:
            continue
        t = n.start
        options = []
        busy = [q for q in rails if q.start + 1e-6 < t < q.end - 1e-6]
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
    for group in groups.values():
        if len(group) != 3:
            continue
        a, mid, b = sorted(group, key=lambda n: n.lane)
        if events := claims.get(id(mid)):
            yield from fan((a, b), [n for _, n in events], radius)
    for n in rails:
        if n.kind == "slide" and id(n) in outer:
            yield Trace(n, (n,), (n,), sensors=tuple(outer[id(n)]))
        elif n.kind == "slide" and (events := claims.get(id(n))):
            actual = through(n, events)
            yield Trace(n, (actual,), (actual,), sensors=tuple(q for _, q in events))
