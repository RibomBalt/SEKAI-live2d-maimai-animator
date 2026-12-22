"""Two-hand scheduling. All coordinates here are relative to the judgment ring."""

from cmath import phase
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, groupby, pairwise, permutations
from math import ceil, floor, pi, sin

from .chart import Note
from .geometry import RADII
from .phrasing import (
    RAILS,
    alternation,
    beat,
    jack_strikes,
    shift,
    stay_on_side,
    windows,
)

FRAME = 1 / 60
SWEEP = FRAME - 0.0001
REST_GAP = 1.2
REST_TRAVEL = 0.48
# The relaxed playing stance anchors travel costs and free arcs. Choosing
# somewhere else to park between phrases must not break a later chord tie.
READY = (-0.61 + 0.19j, 0.61 + 0.19j)


# The button surround is drawn 18 px outside the judgment circle. Keep
# the hands between 6/7 and 2/3, away from the D sensors just inside it.
def rest_positions(radius):
    edge = 1 + 18 / radius
    return (complex(-edge, 0), complex(edge, 0))


REST = rest_positions(340)


@dataclass(slots=True)
class Task:
    start: float
    end: float
    first: complex
    last: complex
    note: Note | None = None
    stamp: float | None = None
    pad: str | None = None

    @classmethod
    def from_note(cls, n):
        return cls(n.start, n.end, n.path[0][1], n.path[-1][1], n)

    @classmethod
    def tap(cls, t, p, stamp=None):
        return cls(t, t, p, p, stamp=stamp)

    @property
    def idle(self):
        return self.note is None and self.stamp is None


@dataclass(slots=True)
class State:
    cost: float
    last: tuple
    prev: State | None = None
    added: tuple = ()
    strike: tuple | None = None
    stroke: tuple | None = None


def travel(before, after, side):
    dt = after.start - before.end
    d = abs(after.first - before.last)
    if dt < -0.000001 or (dt < 0.00001 and d > 0.0001):
        return float("inf")
    # Penalize high speed, long crossings, and playing on the opposite side.
    speed = d / max(dt, 0.001)
    cross = max(0, after.first.real * (1 if side == 0 else -1))
    # Across the upper arc a small distance can mean a large shoulder rotation.
    angular = abs(after.first.real - before.last.real) * max(
        0, -after.first.imag - before.last.imag
    )
    effort = angular / max(dt, 0.001)
    return (
        d * d
        + 0.006 * speed**2
        + 0.004 * effort**2
        + 8 * cross**2
        + 0.02 * max(0, speed - 20) ** 2
        + 0.22 * max(0, speed - 36) ** 2
    )


def separate(items):
    # Co-located tap and slide starts share one contact.
    sustained = [q for q in items if q.end > q.start]
    if len(sustained) > 2:
        raise ValueError("More than two sustained contacts")
    taps = []
    for q in items:
        if q.start == q.end and not any(
            abs(q.first - p.first) < 1e-6 for p in taps + sustained
        ):
            taps.append(q)
    for q in sustained:
        if any(z.start == z.end and abs(q.first - z.first) < 1e-6 for z in items):
            q.stamp = q.start
    return taps, sustained


def orders(taps):
    # Enumerate the complete search space for all bundled charts. For larger
    # synthetic touch groups limit growth by trying circular sweeps in both directions.
    if len(taps) <= 7:
        yield from permutations(range(len(taps)))
        return
    ring = sorted(range(len(taps)), key=lambda i: phase(taps[i].first))
    for k in range(len(ring)):
        order = tuple(ring[k:] + ring[:k])
        yield order
        yield order[::-1]


def sequences(taps, sustained):
    # A sustained task must be last in that arm's route.
    anchors = [[(None, None)], [(0, None), (None, 0)], [(0, 1), (1, 0)]][len(sustained)]
    for order in orders(taps):
        for k in range(len(taps) + 1):
            for a, b in anchors:
                yield (order[:k], a), (order[k:], b)


@lru_cache(maxsize=4096)
def sweep_times(lo, hi, count, anchored):
    # Place as many contacts as possible on presentation frames. Keep sub-frame
    # keys for dense groups that exceed the number of available exposures.
    n = count - int(anchored)
    frames = [
        j / 60
        for j in range(ceil(lo * 60), floor(hi * 60) + 1)
        if not anchored or hi - j / 60 > 0.001
    ]
    ideal = [lo + (hi - lo) * i / (count - 1) for i in range(n)]
    for size in range(min(n, len(frames)), 0, -1):
        choices = []
        for indices in combinations(range(n), size):
            for selected in combinations(frames, size):
                times = ideal.copy()
                for i, u in zip(indices, selected):
                    times[i] = u
                extended = times + ([hi] if anchored else [])
                dt = min(b - a for a, b in pairwise(extended))
                if dt < 0.002:
                    continue
                choices.append((sum((a - b) ** 2 for a, b in zip(ideal, times)), times))
        if choices:
            return min(choices)[1]
    return ideal


def routes(items, t, states, duration, links, strike_pad=None, launches=()):
    taps, sustained = separate(items)

    @lru_cache(None)
    def route(hand, order, anchor, prev):
        prior = states_by_last[prev]
        if not order and anchor is None:
            return 0, ()
        points = [strike_pad.position if strike_pad else taps[i].first for i in order]
        result = []
        if points:
            lo = max(0, t - SWEEP, prior.end + 0.0005)
            hi = t if anchor is not None else min(duration, t + SWEEP)
            if lo > hi:
                return float("inf"), ()
            count = len(points) + (anchor is not None)
            if count == 1:
                times = [max(t, lo)]
            else:
                times = sweep_times(lo, hi, count, anchor is not None)
                if count == 2 and anchor is None:
                    if (
                        abs(points[0] - points[1]) < 0.72
                        and lo < t + 0.0079
                        and hi > t - 0.0079
                    ):
                        times = [max(lo, t - 0.0079), min(hi, t + 0.0079)]
                        # D -> A -> outer arc is one continuous stroke.
                        # Share the available travel time by distance instead
                        # of leaving the final radial leg just a few ms.
                        for rail in launches:
                            origin = rail.path[0][1]
                            if (
                                abs(abs(points[0]) - RADII["D"]) > 1e-5
                                or abs(points[1] - origin * RADII["A"]) > 1e-5
                            ):
                                continue
                            first = abs(points[1] - points[0])
                            last = abs(origin - points[1])
                            middle = times[0] + (rail.start - times[0]) * first / (
                                first + last
                            )
                            times[1] = min(times[1], middle)
                    elif abs(t * 60 - round(t * 60)) < 1e-5:
                        times = [lo, hi]
            for when, z in zip(times, points):
                job = Task.tap(when, z, t)
                if strike_pad:
                    job.pad = strike_pad.pad
                result.append(job)
        if anchor is not None:
            result.append(sustained[anchor])
        score = 70 * max(0, len(result) - 1) + 2.0 * max(0, len(points) - 2) ** 2
        for job in result:
            score += travel(prior, job, hand)
            prior = job
        return score, tuple(result)

    # Keep only the cheapest history for each endpoint pair.
    states_by_last = {(q.end, q.last): q for state in states for q in state.last}
    candidates = {}
    for plan in sequences(taps, sustained):
        if strike_pad and not plan[strike_pad.side][0]:
            continue
        for state in states:
            cost = state.cost
            added = []
            for side, (order, anchor) in enumerate(plan):
                last = state.last[side]
                penalty, tasks = route(side, order, anchor, (last.end, last.last))
                cost += penalty
                if cost == float("inf"):
                    break
                added.append(tasks)
            else:
                last = tuple(q[-1] if q else state.last[i] for i, q in enumerate(added))
                # Prefer a clear lane for the other forearm, especially during holds.
                at = [
                    q.note.at(t) if q.note and q.start <= t <= q.end else q.last
                    for q in last
                ]
                recent = max(0, 1 - max(t - q.end for q in last) / 0.32)
                cost += recent * (
                    10 * max(0, at[0].real - at[1].real) ** 2
                    + 30 * max(0, 0.38 - abs(at[0] - at[1])) ** 2
                )
                # A typical ±1-frame contact window has two display frames.
                # Two short sweeps can expose all four targets if within reach.
                if all(len(part) == 2 for part in added):
                    cost -= 8
                strike = state.strike
                for hand, part in enumerate(added):
                    if any(q.stamp is not None for q in part):
                        if t in links and state.strike == (links[t][0], hand):
                            cost += links[t][1]
                        strike = (t, hand)
                key = tuple((q.end, q.last) for q in last), strike
                if key not in candidates or candidates[key].cost > cost:
                    candidates[key] = State(cost, last, state, tuple(added), strike)
    return sorted(candidates.values(), key=lambda s: s.cost)[:12]


def schedule(notes, duration, slide_mode="adaptive"):
    return arrange(notes, duration, slide_mode)[0]


def arrange(notes, duration, slide_mode="adaptive", *, radius=340):
    """Schedule hands and expose the selected stroke intervals to the preview."""
    jobs = [n for n in notes if n.kind != "wifi" or n.lane]
    jobs.sort(key=lambda n: beat(n.start))
    links = alternation(jobs)
    pads = jack_strikes(jobs)
    variants = windows(jobs, slide_mode)
    rests = rest_positions(radius)
    states = [State(0, tuple(Task.tap(-1, z) for z in READY))]
    i = 0
    while i < len(jobs):
        t = beat(jobs[i].start)
        offsets = [0, *variants.get(t, ())]
        end = beat(t + max(offsets))
        j = i + 1
        while j < len(jobs) and beat(jobs[j].start) <= end:
            j += 1
        options = []
        for delay in offsets:
            local = [shift(n, delay) if n.kind in RAILS else n for n in jobs[i:j]]
            launches = [n for n in local if n.kind == "slide" and 0 < delay <= 0.025]
            if delay:
                # A free hand is often cheaper than a stop followed by a
                # sprint. Charge for increasing speed beyond 1.3 times the
                # authored rate, while still allowing a late trill pickup.
                remaining = min(n.end - n.start for n in local if n.kind in RAILS)
                compression = min(7, max(0, delay / remaining - 0.30))
                penalty = 1.2 * (delay / offsets[-1]) ** 2 + 10 * compression
            current = states
            for time, group in groupby(
                sorted(local, key=lambda n: beat(n.start)), key=lambda n: beat(n.start)
            ):
                current = routes(
                    [Task.from_note(n) for n in stay_on_side(list(group))],
                    time,
                    current,
                    duration,
                    links,
                    pads.get(time),
                    launches if time == t else (),
                )
                if not current:
                    break
            for state in current:
                if delay:
                    state.cost += penalty
                    state.stroke = (t, delay)
                options.append(state)
        if not options:
            raise ValueError(f"Contact collision at {t:.6f}s")
        # Don't let nearly identical start-time variations crowd out a hand.
        best = {}
        for state in sorted(options, key=lambda s: s.cost):
            key = tuple((q.end, q.last) for q in state.last), state.strike
            best.setdefault(key, state)
        states = list(best.values())[:12]
        i = j
    arms = [[], []]
    timing = []
    state = states[0]
    while state.prev:
        if state.stroke:
            timing.append(state.stroke)
        for h, part in enumerate(state.added):
            arms[h].extend(reversed(part))
        state = state.prev
    for h, tasks in enumerate(arms):
        tasks.reverse()
        if not tasks or tasks[0].start > 0.3:
            tasks.insert(0, Task.tap(0, rests[h]))
        if duration - tasks[-1].end > 0.3:
            tasks.append(Task.tap(duration, rests[h]))
    return arms, list(reversed(timing))


def frames(a, b):
    return (
        i * FRAME
        for i in range(floor(a * 60) + 1, ceil(b * 60))
        if a + 1e-7 < i * FRAME < b - 1e-7
    )


def tangent(before, middle, after):
    if before is None or after is None or middle.end > middle.start:
        return 0j
    a, b = middle.start - before.end, after.start - middle.end
    if not 0.0001 < min(a, b) or max(a, b) > 0.36:
        return 0j
    incoming = (middle.first - before.last) / a
    outgoing = (after.first - middle.last) / b
    if min(abs(incoming), abs(outgoing)) < 0.1:
        return 0j
    # Rounded corners with continuous direction and no backwards overshoot.
    return (
        (incoming / abs(incoming) + outgoing / abs(outgoing))
        * 0.5
        * min(abs(incoming), abs(outgoing))
    )


def wait_for_slide(a, b):
    """The hand that just hit this star is free to hover above its key.

    A hand change or an intervening task needs a real transfer. A long
    delay (including intentional late play) can still allow a rim rest.
    """
    return (
        b.note is not None
        and b.note.kind in RAILS
        and a.stamp is not None
        and a.start == a.end
        and abs(a.stamp - b.note.head) < 1e-6
        and abs(a.last - b.first) < 1e-6
        and b.start - a.end <= REST_GAP
    )


def rest_span(a, b):
    """First and last time settled on the rim between two tasks."""
    if a.idle and b.idle and a.last == b.first:
        return a.end, b.start
    if b.start - a.end <= REST_GAP:
        return None
    return (
        a.end if a.idle else a.end + REST_TRAVEL,
        b.start if b.idle else b.start - REST_TRAVEL,
    )


def repeated_strike(a, b):
    return a.pad and a.pad == b.pad and b.start - a.end <= 0.134001


def rebound(a, b):
    """One smooth lift per hand cycle. Reach the apex on the other beat."""
    span = b.start - a.end
    times = set(frames(a.end, b.start))
    times.update(a.end + span * i / 16 for i in range(1, 16))
    for t in sorted(times):
        yield t, sin(pi * (t - a.end) / span) ** 2


def pad_offset(task, rest):
    """Lift back toward the shoulder while keeping the two lanes distinct."""
    radial = task.first / abs(task.first)
    inner = task.pad.startswith("A")
    if radial.imag < -0.6:
        return 0.15 * rest.real + 0.12j if inner else 0.184 * rest.real + 0.072j
    return (-0.071 if inner else 0.071) * radial + 0.122 * rest.real


def edge_lift(task, z, rest, dt, gap):
    """Prepare the first press and release the last without an extra stop."""
    span = min(0.24, 0.72 * gap)
    if gap < 0.12 or dt >= span:
        return z
    peak = min(0.05, 0.45 * span)
    u = min(dt / peak, (span - dt) / (span - peak))
    pulse = u * u * (3 - 2 * u)
    # A sizeable move to or from the next button already clears the pad.
    amount = max(0, 1 - abs(z - task.first) / 0.26)
    return z + pulse * amount * pad_offset(task, rest)


def fast_arc(rail, end=False):
    """Tangent and speed at the free end of a fast circular sweep."""
    if not rail.note or rail.note.kind != "slide":
        return 0j
    path = rail.note.path
    if len(path) < 3:
        return 0j
    (t, z), (s, w) = path[-2:] if end else path[:2]
    if abs(abs(z) - 1) > 1e-5 or abs(abs(w) - 1) > 1e-5 or s <= t:
        return 0j
    v = (w - z) / (s - t)
    return v if abs(v) > 10 else 0j


def prepare(tasks, i):
    """Lead an A/D touch into the opening of an adjacent circular rail."""
    before, touch = tasks[i - 1], tasks[i]
    if touch.stamp is None or not 0.16 < touch.start - before.end < 0.6:
        return 0j
    j = i + 1
    while j < len(tasks) and tasks[j].stamp == touch.stamp:
        j += 1
    if j == len(tasks) or not (v := fast_arc(tasks[j])):
        return 0j
    rail = tasks[j]
    if (
        abs(rail.start - touch.stamp) > 0.025
        or abs(before.last - rail.first) > 1e-5
        or abs(tasks[j - 1].first - rail.first * RADII["A"]) > 1e-5
    ):
        return 0j
    # Gather the two palms at the shared edge before opening outward.
    direction = touch.first + (0.45 * v / abs(v) if j == i + 1 else 0j)
    return direction / abs(direction) * min(7, abs(v) * 0.32)


def transition(a, b, rest, incoming=0j, outgoing=0j, feed=0j):
    gap = b.start - a.end
    if gap <= 1e-6 or wait_for_slide(a, b):
        # Dense sampling compensates the moving torso at this fixed x/y.
        # Only the depth channel releases the key during a star's wait.
        return
    if repeated_strike(a, b):
        offset = pad_offset(a, rest)
        for t, level in rebound(a, b):
            yield t, a.last + level * offset
        return
    if span := rest_span(a, b):
        # Pin both ends of the pause. The approach and departure each
        # get their own easing curve, with zero velocity at the rim.
        arrive, leave = span
        if not a.idle:
            yield from transition(a, Task.tap(arrive, rest), rest)
            yield arrive, rest
        if not b.idle:
            yield leave, rest
            yield from transition(Task.tap(leave, rest), b, rest)
        return
    d = abs(a.last - b.first)
    if feed:
        # Draw back above the glass, then roll through the touch. Only
        # free frames before its pinned time take part in the wind-up.
        for t in frames(a.end, b.start):
            u = (t - a.end) / gap
            z = a.last + (b.first - a.last) * u * u * (3 - 2 * u)
            z -= feed * gap * u**3 * (1 - u)
            z -= 0.07 * a.last * (4 * u * (1 - u)) ** 2
            yield t, z
        return
    carry = fast_arc(a, end=True) if gap > 0.13 else 0j
    # A coordinated run shares tangents. Single strikes have time for a
    # short settle, preparation, and a faster approach followed by braking.
    through = bool(incoming or outgoing)
    # Don't leave a hand across the other hand's lane after a long reach.
    recovery = (
        a.last.real * rest.real < -0.04
        and (b.first.real - a.last.real) * rest.real > 0.16
    )
    release = 0 if incoming or recovery else min(0.054, max(0, gap - 0.13) * 0.195)
    approach = 0 if outgoing else min(0.018, max(0, gap - 0.22) * 0.055)
    span = gap - release - approach
    ease = min(1, span / 0.118)
    bias = 0 if through else (-0.34 if recovery else 0.32) * min(1, span / 0.20)
    for t in frames(a.end, b.start):
        u = min(1, max(0, (t - a.end - release) / span))
        if d < 0.25 and gap > 0.044:
            # Rebound first, hover, and close on the second tap. Even a
            # trill played on two fixed keys needs visible finger clearance.
            normal = -a.last / abs(a.last) if abs(a.last) > 0.1 else rest
            lift = min(0.21, 1.14 * span)
            phase = min(1, u / 0.41 if u < 0.41 else (1 - u) / 0.41)
            z = a.last + (b.first - a.last) * u * u * (3 - 2 * u)
            z += normal * lift * phase * phase * (3 - 2 * phase)
        else:
            # Asymmetric time warp of a cubic Hermite arc. The time warp is
            # identity at a pass-through so consecutive spans share velocity.
            v = u - bias * u * (1 - u)
            mix = v + ease * v * (1 - v) * (2 * v - 1)
            z = a.last * (1 - mix) + b.first * mix
            z += ease * span * v * (1 - v) * ((1 - v) * incoming - v * outgoing)
            if d > 0.6 and gap > 0.12 and not through:
                # Keep the relaxed outward and downward arc between taps
                # independent of how far away the frame is.
                arc = READY[0 if rest.real < 0 else 1]
                z += arc * min(0.14, (gap - 0.12) * 0.61) * 16 * (v * (1 - v)) ** 2
        if a.pad:
            z = edge_lift(a, z, rest, t - a.end, gap)
        if b.pad:
            z = edge_lift(b, z, rest, b.start - t, gap)
        if carry:
            # Let momentum decay after the exact rail endpoint. Keep
            # the palm inside the rim as the wrist starts its return.
            dt = t - a.end
            speed = abs(carry)
            # The fastest arcs cross several keys in four frames. Keep
            # their exit velocity into the first free frame before braking.
            keep = min(1, 0.8 + max(0, speed - 20) / 50, 37 / speed)
            z += carry * keep * dt * max(0, 1 - dt / 0.11) ** 4
            z /= max(1, abs(z))
        yield t, z


def roll_cost(tasks, index, frame):
    """Predict a pause in a fast run of consecutive outer button strikes.

    Project the travel on the chosen side of the tap into the time from
    the tap to the displayed frame. A long hold there forces a catch-up
    motion on the next frame. Never move a tap to compensate for it.
    """
    q = tasks[index]
    offset = frame - q.start * 60
    j = index + (1 if offset > 0 else -1)
    if not 0 <= j < len(tasks):
        return 0.0
    neighbor = tasks[j]
    gap = abs(neighbor.start - q.start)
    if (
        neighbor.stamp is None
        or q.stamp == neighbor.stamp
        or q.start != q.end
        or neighbor.start != neighbor.end
        or gap <= 1e-6
        or min(abs(neighbor.first), abs(q.first)) <= 0.99
    ):
        return 0.0
    speed = abs(neighbor.first - q.first) / (gap * 60)
    if speed <= 0.35:
        return 0.0
    # A displayed palm already within 6% of the radius needs no extra hold.
    return 18 * max(0, abs(offset) * speed - 0.06) ** 2


def exposures(tasks, *, stabilize_elbows=False):
    """Choose at most one presentation frame per tap without retiming its key.

    Each tap's adjacent frame may lie on either side of the true contact.
    Minimize velocity over the full run instead of rounding each beat locally.
    A swept contact with no legal frame still retains its exact subframe key.
    """
    states = {-1: (0, None)}
    previous = None

    def advance(options, point, index=None):
        nonlocal states, previous
        following = {}
        for k in options:
            for prev, (cost, parent) in states.items():
                dt = k - prev
                if dt < 1e-6:
                    continue
                value, node = cost, parent
                if index is not None:
                    offset = abs(k - tasks[index].start * 60)
                    value += 0.045 * offset**2 + 0.095 * offset**4
                    if stabilize_elbows:
                        value += roll_cost(tasks, index, k)
                    node = k, index, parent
                if previous is not None:
                    d = abs(point - previous)
                    speed = d / max(0.5, dt)
                    value += d * speed + 12 * max(0, speed - 0.52) ** 2
                    # Across the top, the shoulder angle changes fastest.
                    value += 3 * max(0, -point.imag - previous.imag) * speed**2
                if k not in following or value < following[k][0]:
                    following[k] = value, node
        if following:
            states, previous = following, point

    for index, q in enumerate(tasks):
        a = q.start * 60
        options = []
        if q.stamp is not None:
            for k in sorted({floor(a + 1e-5), ceil(a - 1e-5)}):
                if k < 0 or abs(k - q.stamp * 60) > 1 + 1e-5:
                    continue
                if k < a - 1e-5 and (
                    not index or tasks[index - 1].end >= k / 60 - 1e-7
                ):
                    continue
                if k > a + 1e-5 and (
                    q.start != q.end
                    or index + 1 == len(tasks)
                    or tasks[index + 1].start <= k / 60 + 1e-7
                ):
                    continue
                options.append(k)
        if options:
            advance(options, q.first, index)
        else:
            advance([a], q.first)
        if q.end > q.start:
            advance([q.end * 60], q.last)
    result = {}
    _, node = min(states.values(), key=lambda x: x[0])
    while node:
        k, i, node = node
        result[k] = tasks[i].first
    return result


def samples(tasks, side, radius=340, *, targets=None, stops=None):
    snap = 20.5 / radius
    rest = rest_positions(radius)[side]
    if targets is None:
        targets = exposures(tasks)
    tangents = [
        tangent(a, b, c) for a, b, c in zip([None, *tasks], tasks, [*tasks[1:], None])
    ]
    path = []
    free = {}
    for i, q in enumerate(tasks):
        if i:
            prev = tasks[i - 1]
            park = stops.get(i, rest) if stops else rest
            span = rest_span(prev, q)
            pulse = repeated_strike(prev, q)
            for t, z in transition(
                prev, q, park, tangents[i - 1], tangents[i], prepare(tasks, i)
            ):
                if not pulse and (not span or t not in span):
                    free[len(path)] = targets.get(round(t * 60))
                path.append((t, z))
        path.extend(contact(q))
    yield from relax(path, free, snap)


def relax(path, free, snap):
    """Smooth free presentation frames only, without moving any contact keys."""
    # Express the cost as the sum of squared 60 Hz velocity changes and a
    # penalty for leaving the planned arc. Ignore all non-frame keys: those
    # are the exact touches, which must stay pinned.
    frames = {
        round(t * 60): i
        for i, (t, p) in enumerate(path)
        if abs(t * 60 - round(t * 60)) < 1e-5
    }
    z = [p for t, p in path]
    stiffness = 1.3
    points = []
    for k, i in frames.items():
        if i not in free:
            continue
        lo = path[i][0] - path[i - 1][0]
        hi = path[i + 1][0] - path[i][0]
        limit = min(0.12, min(lo, hi) * 60 * 0.24)
        rows = []
        for off, w in [(-1, 1), (0, -2), (1, 1)]:
            a, b, c = (frames.get(k + off + j) for j in (-1, 0, 1))
            if a is not None and b is not None and c is not None:
                rows.append((a, b, c, w))
        divisor = stiffness + sum(w * w for _, _, _, w in rows)
        points.append((i, free[i], limit, rows, divisor))
    for sweep in range(5):
        for i, target, limit, rows, divisor in (
            reversed(points) if sweep % 2 else points
        ):
            base = path[i][1]
            delta = stiffness * (z[i] - base)
            for a, b, c, w in rows:
                delta += w * (z[a] - 2 * z[b] + z[c])
            z[i] -= delta / divisor
            if abs(z[i] - base) > limit:
                z[i] = base + (z[i] - base) * limit / abs(z[i] - base)
            if target is not None and abs(z[i] - target) > snap:
                z[i] = target + (z[i] - target) * snap / abs(z[i] - target)
    for (t, _), p in zip(path, z):
        yield t, p


def contact(q):
    yield q.start, q.first
    if q.end > q.start:
        if q.note.kind in ("slide", "wifi"):
            # A straight sweep in pixels is generally curved in joint space.
            # Subdivide each frame so interpolating the two joint values cannot
            # cut corners during fast rail traversal.
            times = {
                i / 240
                for i in range(floor(q.start * 240) + 1, ceil(q.end * 240))
                if q.start + 1e-7 < i / 240 < q.end - 1e-7
            }
            times.update(t for t, _ in q.note.path[1:-1])
            for t in sorted(times):
                yield t, q.note.at(t)
        yield q.end, q.last
