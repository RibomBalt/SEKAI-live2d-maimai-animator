"""Separate the guide's authored clock, the covered rail and its hand path."""

from dataclasses import dataclass, replace
from itertools import pairwise
from math import ceil

from . import shared
from .chart import Note
from .phrasing import beat, opening_chord


def wifi_tip(lane):
    """Rim endpoint on the angle bisector between an outer spoke and the diameter."""
    v = lane.path[-1][1] - lane.path[0][1]
    return v / abs(v)


@dataclass(frozen=True)
class Trace:
    source: Note
    # The complete scored path, cut once at a shared point if the player rests.
    passes: tuple[Note, ...]
    # Actual trajectories, one side of a crossing at a time.
    guides: tuple[Note, ...]
    paired: bool = False
    folds: tuple[float, ...] = ()
    partner: Note | None = None
    sensors: tuple[Note, ...] = ()
    # Each member retains its own scored path and uses the same physical
    # guide. Only the first member owns a task in the hand schedule.
    shared: tuple[Note, ...] = ()
    palm_angle: float | None = None
    inset: bool = False
    # Different launches, but the two hands play the loop together.
    pair_start: float | None = None
    sensor_times: tuple[float, ...] = ()

    def contacts(self):
        """Original TOUCH, actual contact time and rail under this hand."""
        times = self.sensor_times or tuple(n.start for n in self.sensors)
        for n, t in zip(self.sensors, times, strict=True):
            swapped = sum(t >= u for u in self.folds) % 2
            yield n, t, self.partner if swapped else self.source

    def target(self, z):
        if not self.inset:
            return z
        n = self.source
        a, b = n.path[0][1], n.path[-1][1]
        return a + (wifi_tip(n) - a) * ((z - a) / (b - a)).real

    def combined(self, *, guide=False):
        parts = self.guides if guide else self.passes
        return replace(self.source, path=[p for part in parts for p in part.path])

    @property
    def rest(self):
        if len(self.passes) == 2:
            return self.passes[0].end, self.passes[1].start

    @property
    def relay(self):
        """A single rail changes palms while neither hand is sliding."""
        return self.partner is None and bool(self.folds)

    @property
    def fixed_clock(self):
        return bool(
            self.pair_start is not None
            or self.relay
            or self.sensors
            or (self.shared and not shared.synchronous(self.shared))
        )

    @property
    def physical(self):
        return self.paired or bool(self.shared)


def piece(n, first, last, begin, end):
    """Ease only the ends of a stroke. Keep the exact original polyline."""

    def progress(u):
        # A short, smooth acceleration, a long coast, then deceleration.
        a = 0.18
        if u < a:
            return u * u / (2 * a * (1 - a))
        if u > 1 - a:
            return 1 - (1 - u) ** 2 / (2 * a * (1 - a))
        return (u - a / 2) / (1 - a)

    def inverse(s):
        a = 0.18
        if s < a / 2 / (1 - a):
            return (s * 2 * a * (1 - a)) ** 0.5
        if s > 1 - a / 2 / (1 - a):
            return 1 - ((1 - s) * 2 * a * (1 - a)) ** 0.5
        return s * (1 - a) + a / 2

    path = [(begin, n.at(first)), (end, n.at(last))]
    for t, z in n.path:
        if first < t < last:
            path.append(
                (begin + (end - begin) * inverse((t - first) / (last - first)), z)
            )
    count = ceil((end - begin) * 160)
    for i in range(1, count):
        u = i / count
        path.append(
            (begin + (end - begin) * u, n.at(first + (last - first) * progress(u)))
        )
    return replace(n, path=sorted(path, key=lambda p: p[0]))


def split(n, reference=None, *, tail_limit=1.02):
    """Leave about one key's arc on the cabinet until the final stroke."""
    span = n.end - n.start
    length = sum(abs(x - y) for (_, x), (_, y) in pairwise((reference or n).path))
    tail = min(0.34 * length, max(0.68, min(tail_limit, 0.23 * length)))
    early = max(0.42, (length - tail) / 4.9)
    late = max(0.29, tail / 2.65)
    if span < 1.90 or length < 1.0 or span - early - late < 1.05:
        return (n,)
    cut = n.end - span * tail / length
    return (
        piece(n, n.start, cut, n.start, n.start + early),
        piece(n, cut, n.end, n.end - late, n.end),
    )


def rim_relay(n, notes):
    """Trade a long arc under a TOUCH pattern moving the other way.

    The first palm can leave the lower rim for the next chord while
    the second comes down from the top. They reach the same point at
    *different* instants. Both passes preserve the entire source path.
    """
    span = n.end - n.start
    if (
        span < 1.2
        or n.path[0][1].imag > -0.30
        or n.path[-1][1].imag > -0.30
        or any(abs(z) < 0.98 for _, z in n.path)
    ):
        return
    low, bottom = max(n.path, key=lambda p: p[1].imag)
    if bottom.imag < 0.98 or not 0.33 < (low - n.start) / span < 0.72:
        return
    side = 1 if n.at((n.start + low) / 2).real > 0 else -1
    if n.path[-1][1].real * side > -0.30:
        return
    rows = {}
    touch = False
    for m in notes:
        if m is n or m.start > n.end + 1e-6 or m.end < n.start - 1e-6:
            continue
        if m.kind not in ("tap", "touch"):
            return
        touch |= m.kind == "touch"
        rows.setdefault(beat(m.start), []).append(m.path[0][1])
    if not touch:
        return
    for (t, chord), (u, row) in pairwise(sorted(rows.items())):
        center = sum(chord) / len(chord)
        through_center = abs(center) < 0.1 and all(
            z.imag > 0.32 and z.real * side > 0.1 for z in row
        )
        if (
            center.real * side > 0.16
            or (
                not through_center
                and (center.imag > -0.38 or min(z.real * side for z in row) < 0.32)
            )
            or not t - 0.16 < low < u + 0.16
            or u - t < 0.30
        ):
            continue
        # Trade near the bottom, edging towards the approaching palm
        # if the high contact would otherwise leave too little room.
        # A quarter second permits a smooth transfer of a full diameter.
        cut = min(low + 0.18, max(low, t + 0.10))
        stop = min(cut - 0.102, u - 0.245)
        start = max(cut + 0.102, t + 0.25)
        if (
            n.at(cut).imag < 0.75
            or stop < t - 0.1
            or start > u + 0.1
            or min((stop - n.start) / (cut - n.start), (n.end - start) / (n.end - cut))
            < 0.64
        ):
            continue
        parts = (
            piece(n, n.start, cut, n.start, stop),
            piece(n, cut, n.end, start, n.end),
        )
        return Trace(n, parts, parts, folds=((stop + start) / 2,))


def changes(a, b):
    """Roots of x on two mirrored paths, including off-vertex meetings."""
    times = sorted({t for n in (a, b) for t, z in n.path})
    roots = []
    for t, u in pairwise(times):
        x, y = a.at(t).real, a.at(u).real
        if abs(x) < 1e-8 and a.start < t and (not roots or abs(t - roots[-1]) > 1e-6):
            roots.append(t)
        elif x * y < 0 and min(abs(x), abs(y)) > 1e-8:
            roots.append(t + (u - t) * x / (x - y))
    return roots


def crossings(a, b, *, gap=1e-5):
    """Crossings with reversed lateral order, including inside a segment."""
    times = sorted({t for n in (a, b) for t, _ in n.path})
    roots = []
    for t, u in pairwise(times):
        z = a.at(t) - b.at(t)
        w = a.at(u) - b.at(u)
        if abs(z.real) < 1e-8:
            # Two tessellations of a shared vertex can differ by a
            # single rounding step, with no well-conditioned span.
            r = t
        elif z.real * w.real > 0 or abs(z.real - w.real) < 1e-9:
            continue
        else:
            r = t + (u - t) * z.real / (z.real - w.real)
        if (
            a.start + 1e-6 < r < a.end - 1e-6
            and abs(a.at(r) - b.at(r)) < gap
            and (a.at(r - 1e-6) - b.at(r - 1e-6)).real
            * (a.at(r + 1e-6) - b.at(r + 1e-6)).real
            < 0
            and (not roots or r - roots[-1] > 1e-6)
        ):
            roots.append(r)
    return roots


def loop_returns(p, roots, centers, radius):
    """Small excursions across the vertical axis don't change hands.

    A loop with opposite arms can pass C then return to the original
    side, or graze the other side on its way back to C. Look at the full
    excursion between reversals. Only a shallow lobe between C and an
    off-centre reversal can be covered by the same open glove.
    """
    turns = {}
    for a, b in pairwise(roots):
        if (a in centers) == (b in centers):
            continue
        if max(abs(p.at(a)), abs(p.at(b))) < 0.35:
            continue
        depth = max((abs(z.real) for t, z in p.path if a < t < b), default=0)
        if depth * radius <= 52:
            turns[a if a in centers else b] = a, b
    return turns


def opposed_guide(p, t, x, centers, swaps, returns, first, radius):
    """Keep palms apart on opposite rails, including a shallow pass through C."""
    turn = returns.get(min(centers, key=lambda c: abs(c - t))) if returns else None
    single = len(centers) == 1
    high = single or first
    margin = (100 if turn else 127 if high else 54) / radius
    edge = abs(x.real)
    outside = max(margin, edge) + max(0, 0.09 - abs(edge - margin)) ** 2 / 0.36
    # At C use the incoming side. On a shallow excursion keep this side
    # until the rail comes back; the fingers can reach over the midline.
    inside = turn and turn[0] <= t <= turn[1]
    if inside or edge < 1e-5:
        before = (turn[0] if inside else t) - 1e-5
        sign = (1 if p.at(before).real > 0 else -1) * (-1) ** sum(
            before > u for u in swaps
        )
    else:
        sign = 1 if x.real > 0 else -1
    limit, width = (0.68, 0.46) if turn else (0.54, 0.26)
    fade = max(0, min(1, (limit - abs(x.imag)) / width))
    x = complex(x.real + (sign * outside - x.real) * fade, x.imag)
    distance = abs(p.at(t))
    if turn:
        # Lead with the higher hand and dip the lower one *before*
        # convergence. The two wrists then pass without a sudden
        # horizontal jump when the shorter lobe leaves the centre.
        mid = sum(turn) / 2
        height = p.at(mid).imag * (-1) ** sum(mid > u for u in swaps)
        bow = max(0, 1 - (distance / 0.52) ** 2) ** 2
        x += (78j if height > 0 else -78j) * bow / radius
    sag = 0j
    if high or turn:
        sag = (
            (42j if turn else 65j if single else 38j)
            / radius
            * max(0, 1 - (distance / 0.54) ** 2) ** 2
        )
    return x + sag, -x + sag


def loop_exchange(one, two):
    """Return to the near sides after two opposed loops.

    The first crossing is a shared sensor at C. At the next reversal
    the palms are on opposite arcs, too far apart to trade on glass.
    Split both arcs there, leaving a short airborne transfer. The
    successor palm resumes at the very same point on each rail.
    """
    span = one.end - one.start
    if span < 1.20:
        return
    roots = [
        t
        for t in changes(one, two)
        if one.at(t - 1e-5).real * one.at(t + 1e-5).real < 0
    ]
    if (
        len(roots) != 2
        or abs(one.at(roots[0])) > 0.04
        or abs(one.at(roots[1]).imag) < 0.55
        or one.path[0][1].real * one.path[-1][1].real < 0.18
    ):
        return
    cut = roots[1]
    transfer = 0.18 + 0.20 * abs(one.at(cut))
    ratio = (span - transfer) / span
    stop = one.start + (cut - one.start) * ratio
    start = stop + transfer
    if min(stop - one.start, one.end - start) < 0.24:
        return

    def split_loop(n):
        parts = (
            piece(n, n.start, cut, n.start, stop),
            piece(n, cut, n.end, start, n.end),
        )
        return Trace(n, parts, parts)

    return split_loop(one), split_loop(two)


def paired(g, radius, *, meetings=(), hand_scale=1830):
    """Give each hand the nearest branch of symmetric, overlapping rails."""
    a, b = g
    one, two = a.source, b.source
    shared = abs(one.path[0][1] - two.path[0][1]) < 1e-5
    joined = abs(one.path[-1][1] - two.path[-1][1]) < 1e-5
    # Two straight approaches to an outside bend can meet just before
    # the turn. Unequal final legs put them a few pixels apart at the
    # exchange. Keep both scored rails intact, including each corner.
    bends = (
        not meetings
        and joined
        and not shared
        and abs(one.start - two.start) + abs(one.end - two.end) < 1e-6
        and max(len(n.path) for n in (one, two)) == 3
        and all(abs(z) > 0.99 for n in (one, two) for _, z in n.path)
    )
    outside_crossing = bends and crossings(one, two, gap=12 / radius)
    align_rest = (
        joined
        and a.rest
        and b.rest
        and not meetings
        and not bends
        and abs(a.rest[0] - b.rest[0]) + abs(a.rest[1] - b.rest[1]) > 1e-5
    )
    if outside_crossing or align_rest:
        if a.rest and b.rest:
            # Both arms leave and replant together. Use equal fractional
            # progress, preserving the corners of both scored curves.
            reference = (
                one
                if outside_crossing
                else max(
                    (one, two),
                    key=lambda n: sum(
                        abs(u - v) for (_, u), (_, v) in pairwise(n.path)
                    ),
                )
            )

            def align(trace):
                parts = split(trace.source, reference)
                return replace(trace, passes=parts, guides=parts)

            a, b = g = align(a), align(b)
        meetings = tuple(
            t
            for p, q in zip(a.passes, b.passes)
            for t in crossings(p, q, gap=12 / radius)
        )
    if len(a.passes) != len(b.passes) or any(
        abs(p.start - q.start) + abs(p.end - q.end) > 1e-5
        for p, q in zip(a.passes, b.passes)
    ):
        return g
    # A straight diameter has just two vertices, both on the rim.
    # Opposite traversals therefore also pass the tilted reflection
    # test below. Use the centre rule exclusively, including its one
    # ownership exchange. Applying both rules would swap back again.
    opposed = all(
        abs(one.at(t) + two.at(t)) < 1e-5
        for path in (one.path, two.path)
        for t, _ in path
    ) and any(abs(one.at(t)) < 0.04 for t in changes(one, two))
    exchange = opposed and not a.rest and loop_exchange(one, two)
    if exchange:
        a, b = g = exchange
    # A tilted pair of final diameters can also meet very close to C.
    # Finish crossing before both hands lift. Their next pass should
    # start with enough room to replant the palms separately.
    tight_stop = (
        a.rest
        and b.rest
        and all(
            len(q.path) > 2
            and abs(q.path[-2][1] + q.path[-1][1]) < 1e-5
            and abs(r.passes[0].path[-1][1]) < 0.20
            for q, r in ((one, a), (two, b))
        )
    )
    if tight_stop or (opposed and a.rest and abs(a.passes[0].path[-1][1]) < 0.20):
        # Pausing at C can split two successive rail exchanges across
        # a rest. Complete the return crossing and leave a shorter tail.
        def finish_loop(trace):
            parts = split(trace.source, tail_limit=0.68)
            return replace(trace, passes=parts, guides=parts)

        a, b = g = finish_loop(a), finish_loop(b)
        if meetings:
            meetings = tuple(
                t
                for p, q in zip(a.passes, b.passes)
                for t in crossings(p, q, gap=12 / radius)
            )
    # Tilted reflection symmetry can continue through a chained
    # arc and loop. Only exchange at a simultaneous meeting. A pair
    # with a common head and tail follows its rotating chord instead.
    reflection = one.path[0][1] * two.path[0][1]
    radial = (
        not opposed
        and abs(reflection.imag) > 1e-5
        and all(
            (abs(abs(z) - 1) < 0.001 or (shared and not joined))
            and abs(one.at(t) - reflection * two.at(t).conjugate()) < 1e-5
            for path in (one.path, two.path)
            for t, z in path
        )
        and bool(crossings(one, two))
    )
    mirrored = (
        not opposed
        and abs(one.path[0][1].real) > 0.1
        and all(abs(z + two.at(t).conjugate()) < 1e-5 for t, z in one.path)
    )
    # A reflected p/q loop can also cross away from the rim. Exchange
    # at the common point, not at the next shared end button.
    converging = joined and not (shared or mirrored or opposed or radial)
    if converging and not meetings:
        meetings = tuple(t for p, q in zip(a.passes, b.passes) for t in crossings(p, q))
    if not (mirrored or opposed or shared or joined or radial):
        return g
    if mirrored and not changes(one, two):
        return g
    # Pick one lateral order for the entire phrase. Vertical sections
    # and tiny deviations at a shared sensor cannot flip the two hands.
    span = max(
        (
            x.real - two.at(t).real
            for t, x in one.path + [(t, one.at(t)) for t, z in two.path]
        ),
        key=abs,
    )
    sign0 = 1 if span >= 0 else -1
    # Start on the side of the outgoing arc, including shared heads.
    if radial or meetings or (converging and a.rest):
        sign0 = next(
            (
                1 if z.real > two.at(t).real else -1
                for t, z in one.path
                if abs((z - two.at(t)).real) > 1e-5
            ),
            sign0,
        )
    # Concentric arcs can reverse their lateral order with more than
    # a palm of vertical space. Follow the rotating separation vector
    # instead of exchanging arms across that open space.
    chord_arc = min(len(n.path) for n in (one, two)) == 2 and any(
        len(n.path) > 3 and all(abs(z) > 0.99 for _, z in n.path) for n in (one, two)
    )
    nested = (
        shared
        and joined
        and (
            chord_arc or min((z - two.at(t)).real * sign0 for t, z in one.path) < -0.22
        )
        and all(
            abs(z - two.at(t)) > 0.12
            for t, z in one.path
            if 0.12 < (t - one.start) / (one.end - one.start) < 0.88
        )
    )
    paths = [[], []]
    swaps = []
    # A final diameter can converge with another incoming lane
    # at a steep angle. At a low common key the inside fingertips
    # otherwise clear the other lane before the two strokes finish.
    diameter_finish = any(
        len(q.path) >= 2 and abs(q.path[-2][1] + q.path[-1][1]) < 1e-5
        for q in (one, two)
    )
    low_clearance = 4
    low_sag = 20
    high_inset = min(15, max(0, 0.15 * (1830 - hand_scale)))
    loss = max(0, round(120 * (1 - hand_scale / 1830)))
    if (
        joined
        and not shared
        and all(len(q.path) == 2 for q in (one, two))
        and all(
            q.path[-1][1].imag > 0.85
            and q.path[0][1].imag < 0
            and q.path[0][1].real * q.path[-1][1].real > 0
            for q in (one, two)
        )
    ):
        # Both straight strokes arrive from above on the same side.
        # At the low button the fingertips point up and in. Move down
        # the remaining pad depth and close the gap by one loss per hand.
        low_clearance -= 2 * min(6, loss)
        low_sag += 25 * min(1, loss / 6)
    elif diameter_finish:
        # The outer finger pads lie about 120 px from the palm at the
        # reference scale. Share the loss of reach between the two
        # incoming hands. Keep at least the ordinary low-key clearance.
        low_clearance = max(4, 16 - loss)
    for p, q in zip(a.passes, b.passes):
        # Preserve corners and densely sample bends at the meeting.
        steps = ceil((p.end - p.start) * 240)
        times = {p.start + (p.end - p.start) * i / steps for i in range(1, steps)}
        times.update(t for r in (p, q) for t, _ in r.path)
        if converging and a.rest and p is a.passes[-1]:
            # The branches may have passed on opposite sides of the
            # cabinet without ever touching. Pick up the nearer path
            # during the lift, without skipping a single scored point.
            direction = (p.path[0][1] - q.path[0][1]).real
            if direction * sign0 * (-1) ** len(swaps) < -1e-5:
                swaps.append(sum(a.rest) / 2)
        if opposed:
            if exchange and p is a.passes[1]:
                swaps.append(sum(a.rest) / 2)
            # Opposite V shapes can touch C and rebound. Only trade
            # rails if their lateral order actually changes across C.
            turns = changes(p, q)
            centers = [t for t in turns if abs(p.at(t)) < 0.04]
            roots = [t for t in turns if p.at(t - 1e-5).real * p.at(t + 1e-5).real < 0]
            returns = loop_returns(p, roots, centers, radius) if not a.rest else {}
            swaps.extend(t for t in roots if t in centers and t not in returns)
            times.update(t for t in roots if t in centers)
        elif meetings or mirrored or radial:
            # The tips of two V-shaped rails may meet at C and return
            # to their original sides. Keep their contact and ownership.
            roots = (
                [t for t in meetings if p.start < t < p.end]
                if meetings
                else crossings(p, q)
            )
            swaps.extend(roots)
            times.update(roots)
        work = [[], []]
        if nested:
            outer = sum(abs(z - w) for (_, z), (_, w) in pairwise(p.path)) > sum(
                abs(z - w) for (_, z), (_, w) in pairwise(q.path)
            )
        for t in sorted(times):
            x, y = p.at(t), q.at(t)
            # The vertical mirror case already fixes the absolute side.
            # All other paths must follow ownership through each exchange.
            if not mirrored and sum(t > u for u in swaps) % 2:
                x, y = y, x
            if opposed:
                # A rest must not restart the first approach to C.
                first = p is a.passes[0] and t < 0.5 * (p.start + p.end)
                x, y = opposed_guide(p, t, x, centers, swaps, returns, first, radius)
            elif nested:
                v = x - y
                u = (t - p.start) / (p.end - p.start)
                k = p.start + max(0.006, min(0.994, u)) * (p.end - p.start)
                chord = p.at(k) - q.at(k)
                direction = chord / abs(chord) if abs(chord) > 1e-8 else sign0
                width = (
                    210
                    + 74
                    * abs(direction.real) ** 4
                    * max(0, min(1, 0.46 + (x + y).imag * 0.48))
                ) / radius
                # When the common head is at the bottom the thumbs
                # face each other. Open the inside glove a little further
                # before the trajectories start to diverge.
                low = max(0, min(1, (one.path[0][1].imag - 0.70) / 0.20))
                width += 32 / radius * low * max(0, 1 - u / 0.20) ** 2
                amount = max(0, width - abs(v))
                taper = min(1, 5 * min(u, 1 - u))
                alpha = 0.5 * taper * taper * (3 - 2 * taper)
                share = alpha if outer else 1 - alpha
                x += amount * direction * share
                y -= amount * direction * (1 - share)
                x /= max(1, abs(x))
                y /= max(1, abs(y))
                # Clamping to the rim can consume most of the separation
                # on an oblique approach. Recover the missing distance in
                # the chord direction without moving the planted palm.
                span = abs(x - y)
                if 1e-6 < span < 198 / radius:
                    edge = max(0, 1 - min(u, 1 - u) / 0.15)
                    extra = (198 / radius - span) * edge**2 * (3 - 2 * edge)
                    spread = extra * (x - y) / span
                    x += spread * share
                    y -= spread * (1 - share)
                    x /= max(1, abs(x))
                    y /= max(1, abs(y))
                if u < 0.20 and one.path[0][1].imag > 0.7:
                    # At the bottom the inside fingertips need to lead
                    # the wrist as the pair starts to rotate.
                    dip = 14j / radius * min(1, u / 0.03) * (1 - u / 0.20)
                    x += dip
                    y += dip
            elif mirrored:
                # Round off the approach rather than reversing at a cusp.
                sign = 1 if one.path[0][1].real > 0 else -1
                bottom = max(0, min(1, (x.imag + 0.12) / 0.42))
                margin = (101 + 44 * bottom) / radius
                distance = abs(x.real)
                width = 0.13
                edge = max(margin, distance) + max(
                    0, width - abs(distance - margin)
                ) ** 2 / (4 * width)
                if p is a.passes[0]:
                    # Even a subpixel offset at launch breaks the stationary
                    # wait between a star tap and the same hand's slide.
                    blend = min(0.10, 0.16 * (p.end - p.start))
                    approach = min(1, (t - p.start) / blend)
                    launch = distance
                    # After a TOUCH sweep there is no planted button to
                    # preserve. Give both index fingers clearance on a
                    # delayed, low launch into diverging mirrored arcs.
                    if p.start > one.start + 1e-6 and x.imag > 0.85:
                        launch = max(launch, 126 / radius)
                    edge = launch + (edge - launch) * approach**2 * (3 - 2 * approach)
                x = complex(sign * edge, x.imag)
                y = complex(-sign * edge, y.imag)
            else:
                sign = sign0
                middle = (x + y) / 2
                height = max(0, min(1, (middle.imag + 0.20) / 0.45))
                upper = min(1, max(0, (-middle.imag - 0.16) / 0.17))
                upper *= min(1, max(0, (abs((x - y).imag) - abs((x - y).real)) / 0.058))
                margin = (
                    209
                    - 10 * upper
                    + 71 * height
                    + 15 * max(0, 1 - (middle.imag / 0.19) ** 2) ** 2
                ) / radius
                if joined and not shared:
                    # At a far-side finish, the fingertips can clear the
                    # other rail a few milliseconds before the common
                    # endpoint. Open a little further during convergence.
                    spread = max(0, min(1, (abs(middle.real) - 0.65) / 0.24))
                    # At a low finish the two hands lie almost flat.
                    # Keep the two outer fingertip pixels apart there too.
                    margin += (
                        low_clearance
                        / radius
                        * max(0, min(1, (middle.imag - 0.72) / 0.16))
                    )
                    # At a high meeting the thumb sides come together. A
                    # smaller glove has less reach across that final gap.
                    high = min(1, max(0, (-middle.imag - 0.72) / 0.16))
                    margin -= high_inset / radius * high
                    margin += 8 / radius * spread * spread * (3 - 2 * spread)
                if shared and joined:
                    # At the low outside edge both forearms point across
                    # the instrument. The same lateral spread opens a gap
                    # between the fingers there. Ease the two palms inward.
                    u = min(1, max(0, (abs(middle.real) - 0.62) / 0.20))
                    margin += 5 / radius * max(0, min(1, (middle.imag - 0.75) / 0.15))
                    margin -= 20 / radius * height * u * u * (3 - 2 * u)
                    # Reserve room to unfold the inside hand at launch,
                    # while keeping the outside palm over the only head.
                    margin += (
                        22
                        / radius
                        * height
                        * u**2
                        * max(0, 1 - (t - p.start) / 0.055) ** 2
                    )
                vertical = abs((x - y).imag)
                u = max(0, min(1, (vertical - 0.34) / 0.47))
                margin *= 1 - u * u * (3 - 2 * u)
                size = margin - sign * (x - y).real
                amount = max(0, size) + max(0, 0.08 - abs(size)) ** 2 / 0.32
                if not shared and p is a.passes[0]:
                    # Distinct heads can be held through the entire wait.
                    # Blend into the spread only after the guide launches.
                    u = min(1, (t - p.start) / 0.018)
                    amount *= u * u * (3 - 2 * u)
                # Keep the shared origin exact, including its height.
                # It can be the last point of the preceding rail, even
                # when these two new branches diverge immediately.
                # Balance the offsets as the two branches diverge.
                share = 0.5
                if shared and p is a.passes[0]:
                    share = 0.5 * min(
                        1.0, max(abs(x - y) * radius / 64, (t - p.start) / 0.11)
                    )
                left = 1 - share if one.path[0][1].real * sign < 0 else share
                x += sign * amount * left
                y -= sign * amount * (1 - left)
                # Near the centre the two sets of fingertips face one
                # another. Place the shared sensor under the fingertips.
                cover = max(0, 1 - (abs(p.at(t) - q.at(t)) / 0.36) ** 2) ** 2
                sag = (
                    38j
                    / radius
                    * max(0, 1 - ((middle.imag - 0.04) / 0.35) ** 2) ** 2
                    * cover
                    * (2 * share if shared and p is a.passes[0] else 1)
                )
                if joined:
                    # Bring the finger pads over a common low endpoint.
                    inward = min(1, (t - p.start) / 0.06)
                    sag += low_sag * 1j / radius * cover * height * inward * (2 * share)
                    if not shared:
                        # On a common diagonal to the upper side buttons,
                        # the inside glove approaches with its fingers
                        # pointing out. Carry both palms a little farther
                        # along the rail without narrowing their clearance.
                        side = min(1, max(0, (abs(middle.real) - 0.60) / 0.30))
                        high = min(1, max(0, -middle.imag / 0.35))
                        sag += (
                            14
                            * middle.real
                            / radius
                            * cover
                            * inward
                            * high
                            * side**2
                            * (3 - 2 * side)
                        )
                elif shared and radial:
                    # On tilted mirror loops the next meeting can be
                    # above C. Keep it on the fingers of both gloves.
                    above = max(0, 1 - ((middle.imag + 0.36) / 0.23) ** 2)
                    sag += 60j / radius * cover * above**2 * (2 * share)
                x += sag
                y += sag
                # A thumb covers less of the sensor below it than a
                # fingertip does above it. Aim the higher hand slightly
                # down and in as the two sensors diverge vertically.
                dy = x.imag - y.imag
                weight = min(1, amount * radius / 100) * min(1, abs(dy) * radius / 45)
                # Keep the lateral separation: translate the pair instead
                # of driving the higher palm into the opposing fingers.
                width = abs((p.at(t) - q.at(t)).real)
                fade = max(0, min(1, (0.235 - width) / 0.128)) if shared else 0
                thumb = fade**2 * (3 - 2 * fade) * weight / radius
                push = (1 if dy > 0 else -1) * sign * 8 * thumb
                x += push + (14j * thumb if dy < 0 else 0)
                y += push + (14j * thumb if dy > 0 else 0)
            work[0].append((t, x))
            work[1].append((t, y))
        for i, n in enumerate((p, q)):
            paths[i].append(replace(n, path=work[i]))
    return tuple(
        replace(
            r,
            guides=tuple(paths[i]),
            paired=True,
            folds=tuple(swaps),
            partner=g[1 - i].source,
        )
        for i, r in enumerate(g)
    )


def delayed(traces, delay, radius, *, hand_scale=1830):
    # Apply a launch delay to the original geometry before offsetting the
    # hands: the offset curve and the source rail have different lengths.
    from .phrasing import shift

    if not delay:
        return traces
    if traces[0].shared:
        group = traces[0].shared
        if not shared.synchronous(group):
            raise ValueError("Staggered branches require their original clocks")
        drive = shared.compress(shared.guide(group), delay)
        guides = split(drive) if traces[0].rest else (drive,)
        return [
            replace(tr, passes=split(n, drive) if tr.rest else (n,), guides=guides)
            for tr in traces
            for n in [shared.compress(tr.source, delay)]
        ]
    fresh = []
    for trace in traces:
        n = shift(trace.source, delay)
        parts = split(n) if trace.rest else (n,)
        fresh.append(Trace(trace.source, parts, parts))
    return paired(fresh, radius, hand_scale=hand_scale) if len(fresh) == 2 else fresh


def staggered(a, b, radius):
    """Very long mirrored stars can have slightly different BPM clocks.

    Synchronize the main stroke on the intersection of the two windows.
    Preserve the two authored lead-ins and releases in the contact data.
    """
    begin, end = max(a.start, b.start), min(a.end, b.end)
    aligned = []
    for n in (a, b):
        factor = (end - begin) / (n.end - n.start)
        line = replace(n, path=[(begin + (t - n.start) * factor, z) for t, z in n.path])
        parts = split(line)
        if len(parts) != 2:
            return ()
        aligned.append(Trace(line, parts, parts))
    if any(
        abs(z + aligned[1].source.at(t).conjugate()) > 1e-5
        for t, z in aligned[0].source.path
    ):
        return ()
    coupled = paired(aligned, radius)
    result = []
    for original, partner, trace in zip((a, b), (b, a), coupled):
        if not trace.paired:
            return ()

        def extend(strokes, n=original, finish=original.end):
            head, tail = strokes
            if head.start - n.start > 1e-7:
                head = replace(head, path=[(n.start, head.path[0][1]), *head.path])
            if finish - tail.end > 1e-7:
                tail = replace(tail, path=[*tail.path, (finish, tail.path[-1][1])])
            return head, tail

        result.append(
            replace(
                trace,
                source=original,
                partner=partner,
                passes=extend(trace.passes),
                guides=extend(
                    trace.guides,
                    finish=partner.end if len(trace.folds) % 2 else original.end,
                ),
            )
        )
    return result


def joined_bends(a, b, radius):
    """Two different launches converging along the same final ray."""
    if not (
        a.start < b.start < b.end
        and abs(a.end - b.end) < 1e-6
        and len(a.path) == len(b.path) == 3
        and abs(a.path[-1][1] - b.path[-1][1]) < 1e-5
        and b.start < a.path[1][0]
        and abs(a.at(b.start) - b.path[0][1]) * radius > 236
    ):
        return ()
    x, y = a.path[-1][1] - a.path[-2][1], b.path[-1][1] - b.path[-2][1]
    if min(abs(x), abs(y)) < 1e-6 or abs(x / abs(x) - y / abs(y)) > 1e-5:
        return ()
    cut = replace(a, path=[(b.start, a.at(b.start)), *a.path[1:]])
    p, q = paired([Trace(n, (n,), (n,)) for n in (cut, b)], radius)
    if not p.paired or p.folds:
        return ()
    guide = replace(a, path=[a.path[0], *p.guides[0].path])
    return (
        replace(p, source=a, passes=(a,), guides=(guide,), pair_start=b.start),
        replace(q, partner=a, pair_start=b.start),
    )


def joined_loops(a, b, radius):
    """Synchronize opposed loops with two common crossings and a shared end.

    Approach the first crossing gradually with the earlier hand. Match
    speeds there, exchange sides at both meetings and fan out at the
    finish. The stars still run on their two original clocks.
    """
    if not (
        a.start < b.start < b.end
        and abs(a.end - b.end) < 1e-6
        and abs(a.path[-1][1] - b.path[-1][1]) < 1e-5
        and abs(a.path[0][1] + b.path[0][1].conjugate()) < 1e-5
    ):
        return ()
    early, late = changes(a, a), changes(b, b)
    if min(len(early), len(late)) < 2:
        return ()
    x, y = early[:2]
    u, v = late[:2]
    if (
        abs(a.at(x) - b.at(u)) * radius > 0.1
        or abs(a.at(y) - b.at(v)) * radius > 0.1
        or abs(a.at(x) - a.at(y)) < 0.7
        or min(x - a.start, u - b.start, y - x, v - u, a.end - y, b.end - v) < 0.06
    ):
        return ()
    # Require the intervening arcs to be reflections, not just visits
    # to the same two sensors on otherwise unrelated paths.
    if any(
        abs(a.at(x + (y - x) * k / 32) + b.at(u + (v - u) * k / 32).conjugate())
        * radius
        > 1
        for k in range(33)
    ):
        return ()
    power = (u - a.start) / (x - a.start) * (y - x) / (v - u)
    if not 1 <= power <= 4:
        return ()

    def clock(t):
        if t < x:
            return a.start + (u - a.start) * ((t - a.start) / (x - a.start)) ** (
                1 / power
            )
        if t < y:
            return u + (v - u) * (t - x) / (y - x)
        return v + (a.end - v) * (t - y) / (a.end - y)

    # Retain every vertex, including the two cut points inside edges.
    path = {clock(t): z for t, z in a.path}
    path[u], path[v] = a.at(x), a.at(y)
    count = ceil(240 * (u - a.start))
    for j in range(1, count):
        phase = j / count
        path[a.start + (u - a.start) * phase] = a.at(
            a.start + (x - a.start) * phase**power
        )
    full = replace(a, path=sorted(path.items()))
    start = b.start
    cut = replace(
        a, path=[(start, full.at(start)), *((t, z) for t, z in full.path if t > start)]
    )
    p, q = paired([Trace(n, (n,), (n,)) for n in (cut, b)], radius, meetings=(u, v))
    guide = replace(
        a, path=[*((t, z) for t, z in full.path if t < start), *p.guides[0].path]
    )
    return (
        replace(p, source=a, passes=(full,), guides=(guide,), pair_start=start),
        replace(q, partner=a, pair_start=start),
    )


def common_strokes(notes, radius):
    """A single guide may cover multiple independently scored branches."""
    for group in shared.bundles(notes, radius):
        drive = shared.guide(group)
        # Leave a tail only if every rail has the same active interval
        # and nothing else falls inside. No star can be paused past its end.
        can_rest = (
            drive.end - drive.start >= 1.9
            and shared.synchronous(group)
            and not any(
                n.start < drive.end - 1e-6
                and n.end > drive.start + 1e-6
                and all(n is not r for r in group)
                for n in notes
            )
        )
        guides = split(drive) if can_rest else (drive,)
        for n in group:
            passes = split(n, drive) if can_rest else (n,)
            yield Trace(n, passes, guides, shared=group)


def designs(notes, config):
    """Enable palm play only for calibrated rigs and adaptive playback."""
    if config.get("slide_mode") != "adaptive" or not (config.get("cabinet") or {}).get(
        "palm_slides"
    ):
        return {}
    grouped = {}
    endings = {}
    for n in notes:
        if n.kind == "slide":
            grouped.setdefault((beat(n.start), beat(n.end)), []).append(n)
            endings.setdefault(beat(n.end), []).append(n)
    result = {}
    for (start, end), group in grouped.items():
        if len(group) == 1 and (relay := rim_relay(group[0], notes)):
            result[id(group[0])] = relay
            continue
        if end - start < 1.9 and len(group) != 2 and len(endings[end]) != 2:
            continue
        overlaps = [
            n
            for n in notes
            if n not in group and n.start < end - 1e-6 and n.end > start + 1e-6
        ]
        if chord := opening_chord(group, overlaps):
            overlaps = [q for q in overlaps if q not in chord]
        if overlaps:
            if len(group) != 1:
                continue
            if len(overlaps) == 1 and overlaps[0].kind == "slide":
                alt = overlaps[0]
                if (
                    0 < alt.start - group[0].start < 0.05
                    and abs(alt.end - group[0].end) < 0.001
                ):
                    for trace in staggered(group[0], alt, config["radius"]):
                        result[id(trace.source)] = trace
                if group[0].start < alt.start and id(alt) not in result:
                    args = group[0], alt, config["radius"]
                    for trace in joined_loops(*args) or joined_bends(*args):
                        result[id(trace.source)] = trace
                continue
            # A few isolated Touches can be covered by the free hand.
            if (
                any(n.kind != "touch" for n in overlaps)
                or min(n.start for n in overlaps) - start < 0.6
            ):
                continue
        traces = []
        for n in group:
            parts = split(n)
            traces.append(Trace(n, parts, parts))
        if len(traces) == 2:
            traces = paired(
                traces,
                config["radius"],
                hand_scale=config["cabinet"].get("hand_scale", 1830),
            )
        for trace in traces:
            if trace.rest or trace.paired:
                result[id(trace.source)] = trace
    from .rail_contacts import covering

    carrying = {
        id(tr.source): tr
        for tr in covering(
            notes, config["radius"], config["cabinet"].get("hand_scale", 1830)
        )
    }
    for trace in common_strokes(notes, config["radius"]):
        # A rail with a retimed sensor has a different progress clock.
        # Never substitute only part of a shared group.
        if not any(id(n) in carrying for n in trace.shared):
            result[id(trace.source)] = trace
    result.update(carrying)
    return result


def scheduled_paths(notes, timing, cfg):
    from .phrasing import clearing_paths

    delays = dict(timing)
    selected = {
        id(trace.source): trace
        for t, choices in alternatives(notes, cfg, {t: [delay] for t, delay in timing})
        for trace in choices[delays.get(t, 0)]
    }
    result = clearing_paths(notes, timing) | {
        str(i): selected[id(n)].combined().export()["path"]
        for i, n in enumerate(notes)
        if id(n) in selected
        and (
            selected[id(n)].rest
            or (
                (
                    selected[id(n)].sensors
                    or selected[id(n)].shared
                    or selected[id(n)].pair_start is not None
                )
                and selected[id(n)].passes[0] is not n
            )
        )
    }

    # A WiFi has only two hands but all three clearance fronts advance
    # together. Project the retimed outer lane onto its straight middle.
    mids = {
        (n.head, n.token): (str(i), n)
        for i, n in enumerate(notes)
        if n.kind == "wifi" and not n.lane
    }
    for q in selected.values():
        n = q.source
        if n.kind == "wifi" and n.lane == -1 and q.sensors and q.passes[0] is not n:
            key, mid = mids[n.head, n.token]
            a, b = n.path[0][1], n.path[-1][1]
            start, end = mid.path[0][1], mid.path[-1][1]
            points = [
                (t, start + ((z - a) / (b - a)).real * (end - start))
                for t, z in q.combined().path
            ]
            result[key] = replace(mid, path=points).export()["path"]
    return result


def alternatives(notes, config, windows):
    """Build the independent verifier's legal stroke clocks from maidata."""
    grouped = {}
    for trace in designs(notes, config).values():
        start = trace.pair_start if trace.pair_start is not None else trace.source.start
        grouped.setdefault(beat(start), []).append(trace)
    for t, group in grouped.items():
        allowed = () if any(q.fixed_clock for q in group) else windows.get(t, ())
        yield (
            t,
            {
                offset: delayed(
                    group,
                    offset,
                    config["radius"],
                    hand_scale=config["cabinet"].get("hand_scale", 1830),
                )
                for offset in (0, *allowed)
            },
        )
