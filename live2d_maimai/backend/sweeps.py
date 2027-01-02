"""Find wheel gestures and drive the torso over whole phrases."""

from bisect import bisect_left, bisect_right
from cmath import phase, rect
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import pairwise
from math import ceil, cos, pi, sin
from typing import TYPE_CHECKING

from .config import DEFAULT_SWEEP_MS
from .geometry import STEP, key, point
from .phrasing import beat, parallel_sweeps, ring_groups

if TYPE_CHECKING:
    from .plan import Task


@dataclass(frozen=True)
class Sweep:
    start: float
    end: float
    keys: tuple[int, ...]
    direction: int
    hold_start: float | None = None

    @property
    def travel(self):
        return key(self.keys[-1]) - key(self.keys[0])


def full_turns(notes, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """Opposite horizontal lanes returning to their start after one revolution.

    Cross *before* hitting the first pair. Starting on the near side
    would require changing the order of two crossed arms mid-sweep.
    Keep the R hand's sequence, including the closing pair.
    """
    groups = list(ring_groups(notes))
    holds = defaultdict(list)
    for note in notes:
        if note.kind == "hold":
            holds[beat(note.start)].append(note)
    for i in range(len(groups) - 8):
        start, keys = groups[i]
        if len(keys) != 2 or abs(keys[0] - keys[1]) != 4:
            continue
        first = min(keys)
        if first not in (2, 3):
            continue
        if i and start - groups[i - 1][0] < 0.12:
            continue
        span = groups[i : i + 9]
        if any(
            not 0.026 - 1e-7 <= b[0] - a[0] <= sweep_interval + 1e-7
            for a, b in pairwise(span)
        ):
            continue
        if i + 9 < len(groups) and groups[i + 9][0] - span[-1][0] < 0.12:
            continue
        for direction in (1, -1):
            lane = tuple((first - 1 + direction * j) % 8 + 1 for j in range(9))
            if all(
                len(pair) == 2 and abs(pair[0] - pair[1]) == 4 and k in pair
                for k, (_, pair) in zip(lane, span)
            ):
                planted = None
                if i:
                    t, previous = groups[i - 1]
                    if (
                        sorted(previous) == sorted(keys)
                        and len(holds[t]) == 2
                        and all(0 <= start - q.end <= 0.4 for q in holds[t])
                    ):
                        planted = t
                yield Sweep(start, span[-1][0], lane, direction, planted)


def rim_runs(tasks, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """One hand, consecutive outer keys and one constant angular rate."""
    i = 0
    while i + 2 < len(tasks):
        a = tasks[i]
        if a.idle or abs(abs(a.last) - 1) > 1e-6 or a.pad:
            i += 1
            continue
        dt = tasks[i + 1].start - a.end
        angle = phase(tasks[i + 1].first / a.last)
        if (
            not 0.024 - 1e-7 <= dt <= sweep_interval + 1e-7
            or abs(abs(angle) - STEP) > 1e-6
        ):
            i += 1
            continue
        j = i
        for k in range(i + 1, len(tasks)):
            b = tasks[k]
            if b.idle or b.pad or abs(b.start - a.end - dt * (k - i)) > 1e-6:
                break
            if abs(b.first - a.last * rect(1, angle * (k - i))) > 1e-6:
                break
            j = k
            if b.start != b.end:
                break
        if j - i >= 2:
            yield a.end, tasks[j].start, a.last, angle / dt
        i = max(i + 1, j)


@dataclass(frozen=True)
class SoloWheel:
    """A phrase owned by one hand, including passes around a held key."""

    hand: int
    start: float
    end: float
    origin: complex
    destination: complex
    rate: float
    bypasses: tuple[tuple[float, float, Task], ...] = ()
    windup: float = 0
    pickup: Task | None = None
    overhead: Task | None = None
    return_at: float = 0

    @property
    def period(self):
        return STEP / abs(self.rate)


def split_laps(notes, interval):
    """Prefer an open stance for a double sweep splitting into HOLD + laps.

    One lane runs from the high key down the near side, the other comes
    up from the low key to hold the high key. Check the missing beat and
    the continuation beyond it to distinguish this from a double turn.
    """
    groups = list(ring_groups(notes))
    for hold in notes:
        if hold.kind != "hold" or hold.token[0] not in "18":
            continue
        high = int(hold.token[0])
        direction = 1 if high == 1 else -1
        start = bisect_left(groups, (beat(hold.start),)) - 4
        if start < 0 or start + 10 > len(groups):
            continue
        t = groups[start][0]
        dt = (hold.start - t) / 4
        if not 0.024 - 1e-7 <= dt <= interval + 1e-7 or hold.end < t + 8 * dt - 1e-6:
            continue
        lane = int(direction > 0)
        run = []
        step = 0
        for time, keys in groups[start:]:
            k = (high - 1 + direction * step) % 8 + 1
            opposite = (k + 3) % 8 + 1
            expected = (k, opposite) if step <= 4 else (k,)
            if abs(time - t - step * dt) > 1e-6 or sorted(keys) != sorted(expected):
                break
            run.append((time, k))
            step += 1
            if step % 8 == 0 and t + step * dt <= hold.end + 1e-6:
                step += 1
        if len(run) < 10:
            continue
        yield lane, run, groups[start - 1] if start else None


def lap_entries(notes, interval):
    """Allocate the continuous lane and its approach."""
    roles = {}
    for lane, run, previous in split_laps(notes, interval):
        t, high = run[0]
        roles.update(dict.fromkeys(run, lane))
        if previous:
            hit, keys = previous
            # If the last strike picks up a diameter rail, leave its
            # palm over the low key. The other hand can wait up high.
            if keys == (high,) and any(
                n.kind == "slide"
                and n.start <= hit + 1e-6 < n.end
                and 0 <= t - n.end <= 0.42
                and abs(n.path[0][1] - key(high)) < 1e-6
                and abs(n.path[-1][1] + key(high)) < 1e-6
                and all(abs((z / key(high)).imag) < 1e-5 for _, z in n.path)
                for n in notes
            ):
                roles[hit, high] = 1 - lane
    if not roles:
        return {}
    return {
        i: roles[beat(n.start), int(n.token[0])]
        for i, n in enumerate(notes)
        if n.kind in ("tap", "star", "hold")
        and (beat(n.start), int(n.token[0])) in roles
    }


def lap_pads(notes, interval):
    """Use the inner A sensors along a sweep that circles a held key.

    Keep one radius from the opening double through the exit. Choose
    the surface by source index so that the other lane stays on the
    physical buttons, including the HOLD itself.
    """
    spans = {hit for _, run, _ in split_laps(notes, interval) for hit in run}
    if not spans:
        return {}
    return {
        i: "A" + n.token[0]
        for i, n in enumerate(notes)
        if n.kind == "tap" and (beat(n.start), int(n.token[0])) in spans
    }


def lap_overlay(notes, interval):
    hint = {}
    for i, pad in lap_pads(notes, interval).items():
        z = point(pad)
        hint[str(i)] = {"pad": pad, "xy": [z.real, z.imag]}
    return hint


def paired_entry(arms, h, start, origin, rate, hold):
    """Room to wind both hands back before a split into a lap and HOLD.

    Only use this entry for a crossed high start with four opposing pairs.
    A different manual assignment, or an occupied approach, takes precedence.
    """
    side = 1 - 2 * h
    step = STEP / abs(rate)
    if (
        rate * side < 0
        or origin.imag > -0.85
        or origin.real * side < 0
        or abs(hold.first - origin) > 1e-5
        or abs(hold.start - start - 4 * step) > 1e-6
    ):
        return 0, None
    lead = 0.33
    previous = []
    for hand, arm in enumerate(arms):
        first = origin if hand == h else -origin
        i = next((i for i, q in enumerate(arm) if q.start >= start - 1e-6), None)
        if not i or i + 4 >= len(arm):
            return 0, None
        previous.append(arm[i - 1])
        lead = min(lead, start - arm[i - 1].end - 1 / 60)
        for j, task in enumerate(arm[i : i + 5]):
            if (
                abs(task.start - start - j * step) > 1e-6
                or abs(task.first - first * rect(1, side * STEP * j)) > 1e-6
                or (j < 4 and (task.start != task.end or task.stamp is None))
            ):
                return 0, None
    if lead < 0.26:
        return 0, None
    moving, planted = previous[h], previous[1 - h]
    if abs(moving.last + origin) <= 0.12 and abs(planted.last - origin) <= 0.12:
        return lead, None
    # A single tap into a straight diameter stroke can leave one hand
    # already on the low button. The free hand waits two keys ahead.
    # Don't move the approach through a rest, relay or locked contact.
    if (
        planted.note
        and planted.note.kind == "slide"
        and planted.action == "tap"
        and planted.stamp is not None
        and not (planted.relay or planted.exchange)
        and start - planted.end <= 0.42
        and all(abs((z / origin).imag) < 1e-5 for _, z in planted.note.path)
        and abs(planted.last + origin) < 1e-5
        and abs(planted.first - origin) < 1e-5
        and 0.22 <= planted.end - planted.start <= 0.55
        and 0.12 <= planted.start - moving.end <= 0.5
        and moving.stamp is not None
        and abs(moving.last - origin * rect(1, side * STEP * 2)) < 1e-5
    ):
        return lead, planted
    return 0, None


def held_gap(arm, holds, first, second):
    """Bridge exactly one occupied button, never jump an intervening action.

    If the next lap accelerates a beat after the gap, the exposed button
    before the tempo change doesn't belong to either constant-rate arc.
    Validate its time and position explicitly.
    """
    _, end, _, rate = first
    start, _, z, speed = second
    step = STEP / abs(rate)
    count = round((start - end) / step)
    if (
        rate * speed < 0
        or count not in (2, 3)
        or abs(start - end - count * step) > 1e-6
    ):
        return None
    i = bisect_right(arm, end, key=lambda q: q.start)
    j = bisect_left(arm, start, key=lambda q: q.start)
    before = arm[i - 1]
    turn = rect(1, step * rate)
    if (
        before.end > end
        or j - i != count - 2
        or abs(z - before.last * turn**count) > 1e-6
    ):
        return None
    after = arm[i]
    if count == 3 and (
        after.start != after.end
        or after.stamp is None
        or abs(after.start - end - 2 * step) > 1e-6
        or abs(after.first - before.last * turn**2) > 1e-6
    ):
        return None
    for hold in holds:
        if (
            hold.start <= end
            # The last missing beat can be the HOLD release itself.
            and end + step <= hold.end + 1e-6
            and abs(hold.first - before.last * turn) < 1e-6
        ):
            return end, after.start, hold
    return None


def solo_wheels(arms, interval=DEFAULT_SWEEP_MS / 1000):
    """One weight transfer for a sweep continuing past an occupied key."""
    rolls = [list(rim_runs(arm, interval)) for arm in arms]
    for h, own in enumerate(rolls):
        other = arms[1 - h]
        holds = [q for q in other if q.note and q.note.kind == "hold"]
        i = 0
        while i < len(own):
            start, end, origin, rate = own[i]
            i += 1
            bypasses = []
            while holds and i < len(own):
                gap = held_gap(arms[h], holds, own[i - 1], own[i])
                if gap is None:
                    break
                bypasses.append(gap)
                end = own[i][1]
                i += 1
            if not bypasses and round((end - start) * abs(rate) / STEP) <= 4:
                continue
            # Leave a coupled turn to its own wind-up and release.
            if any(
                min(end, b) - max(start, a) >= 0.6 * (end - start)
                for a, b, _, _ in rolls[1 - h]
            ):
                continue
            lead, pickup = (
                paired_entry(arms, h, start, origin, rate, bypasses[0][2])
                if bypasses
                else (0, None)
            )
            last = bisect_left(arms[h], end, key=lambda q: q.start)
            destination = arms[h][last].first
            overhead = None
            return_at = 0
            if bypasses:
                hold = bypasses[0][2]
                step = STEP / abs(rate)
                side = 1 - 2 * h
                if (
                    origin.imag < -0.85
                    and origin.real * side < 0
                    and rate * side < 0
                    and abs(hold.first - origin) < 1e-6
                    and abs(hold.start - start - 4 * step) < 1e-6
                ):
                    overhead = hold
                    # Follow the rim only if the released hand has time
                    # to do so before its next assignment.
                    j = bisect_right(other, hold.start, key=lambda q: q.start)
                    free = other[j].start - hold.end if j < len(other) else 12 * step
                    if free >= 10 * step and end >= hold.end + 8 * step - 1e-6:
                        return_at = hold.end + min(11.7 * step, free)
            yield SoloWheel(
                h,
                start,
                end,
                origin,
                destination,
                rate,
                tuple(bypasses),
                lead,
                pickup,
                overhead,
                return_at,
            )


def counterbalance(stage, wheels, movement):
    """Transfer weight once over a large sweep, irrespective of lap count."""
    for wheel in sorted(wheels, key=lambda w: w.start):
        a, b = wheel.start, wheel.end
        span = b - a
        travel = wheel.destination - wheel.origin
        # The hips oppose the lateral throw. On repeated laps turn the
        # shoulders towards the far half of the ring. The legs absorb the
        # load gradually instead of swaying at the rotation frequency.
        hand = 1 - 2 * wheel.hand
        side = (
            hand
            if abs(span * wheel.rate) > 1.9 * pi
            else max(-1, min(1, travel.real / 1.4))
        )
        if abs(side) < 0.3:
            side = hand * 0.65
        drive = min(1, abs(wheel.rate) / 16)
        for k in range(
            max(1, int((a - 0.4) * 30)), min(len(stage) - 1, ceil((b + 0.4) * 30))
        ):
            t, lean, y, pressure, energy, pulse, yaw, x, *rest = stage[k]
            mix = wave(t, min(b, max(a, t)), 0.4, 0.4)
            pre = wave(t, a - 0.105, 0.28, 0.22)
            follow = wave(t, min(b + 0.02, max(a + min(0.19, span), t)), 0.28, 0.36)
            progress = min(1, max(0, (t - a) / span))
            load = min(1, max(0, span - 0.7)) * sin(pi * progress) ** 2
            weight = (
                side
                * drive
                * (
                    movement.follow_through * follow * (1 - 0.28 * load)
                    - movement.anticipation * pre * 0.79
                )
            )
            lean += mix * (max(-6.2, min(6.2, 3.75 * weight)) - lean)
            yaw += mix * (max(-9.4, min(9.4, 6.35 * weight)) - yaw)
            x += mix * (-(0.50 if wheel.windup else 0.69) * lean - x)
            height = (-2 if wheel.bypasses else -1.35) - 1.4 * pre - 1.85 * load
            if wheel.overhead:
                # Stand to the holding side and keep that shoulder forward.
                # The free shoulder drops to accommodate the bottom keys.
                shift = wave(t, min(b - 0.12, max(a + 0.125, t)), 0.30, 0.31)
                x += shift * (8.5 * hand - x)
                lean += shift * (-0.5 * hand - lean)
                yaw += shift * (-hand - yaw)
                height += 3.5 * shift
                if len(rest) == 3:
                    held, moving = 2 - wheel.hand, 1 + wheel.hand
                    rest[held] += shift * (10 - rest[held])
                    rest[moving] += shift * (-8 - rest[moving])
            if wheel.windup:
                # Lead with the sweeping shoulder and let the opposite
                # shoulder rise into the HOLD. Keep the feet planted
                # during the preload as well as the outward throw.
                d = t - a
                step = wheel.period
                w = wave(d, min(2.5 * step, max(-0.09, d)), 0.23, 0.15)
                target = -5.8 * hand
                lean += w * (target - lean)
                yaw += w * (-9.15 * hand - yaw)
                x += w * (
                    -(0.88 - 0.22 * wave(d, 2.9 * step, 2.6 * step, 0.13)) * target - x
                )
                if len(rest) == 3:
                    rest[1 + wheel.hand] += w * (2.2 - rest[1 + wheel.hand])
                    rest[2 - wheel.hand] += mix * (9.4 - rest[2 - wheel.hand])
                height = -1.35 - brace(lean, yaw) - 1.65 * load
            y += mix * (height - y)
            stage[k] = t, lean, y, pressure, energy, pulse, yaw, x, *rest


def wheel_runs(groups, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """Trace adjacent keys in each direction. A hold on the opposite hand
    can accompany a run. A direction change starts a new phrase.
    """
    candidates = []
    for i, (t, keys) in enumerate(groups):
        for k in keys:
            for direction in (1, -1):
                chain = [k]
                while (j := i + len(chain)) < len(groups):
                    stamp, group = groups[j]
                    if stamp - groups[j - 1][0] > sweep_interval + 1e-7:
                        break
                    next_key = (chain[-1] - 1 + direction) % 8 + 1
                    if next_key not in group:
                        break
                    chain.append(next_key)
                if len(chain) >= 3:
                    candidates.append((i, tuple(chain), direction))
    used = set()
    runs = []
    for i, chain, direction in sorted(candidates, key=lambda c: -len(c[1])):
        # Two descending lanes can converge onto one final button.
        while chain and (i + len(chain) - 1, chain[-1]) in used:
            chain = chain[:-1]
        if len(chain) < 3:
            continue
        positions = set(enumerate(chain, i))
        if positions & used:
            continue
        used |= positions
        runs.append(
            Sweep(groups[i][0], groups[i + len(chain) - 1][0], chain, direction)
        )
    return sorted(runs, key=lambda a: a.start)


def solo_preferences(notes, interval):
    """Prices for keeping an arc together and changing hands between repeats.

    A long adjacent run may contain a sparse counter-beat. Leave parallel
    sweeps and busy paired passages to the existing two-lane rules.
    """
    rows = list(ring_groups(notes))
    index = {t: i for i, (t, _) in enumerate(rows)}
    candidates = []
    for run in wheel_runs(rows, interval):
        if len(run.keys) < 4:
            continue
        i, j = index[run.start], index[run.end]
        span = rows[i : j + 1]
        if sum(len(keys) > 1 for _, keys in span) * 4 > len(span):
            continue
        candidates.append((i, j, run))
    repeats = {}
    repeated = set()
    for (_, j, a), (k, _, b) in pairwise(candidates):
        if (
            k == j + 1
            and a.direction == b.direction
            and b.start - a.end <= 0.40
            and len(rows[j][1]) == len(rows[k][1]) == 1
        ):
            repeats[b.start] = (a.end, 42)
            repeated.update((a.start, b.start))
    keep = defaultdict(dict)
    for i, j, run in candidates:
        if len(run.keys) < 5 and run.start not in repeated:
            continue
        for (ta, a), (tb, b) in pairwise(
            zip((t for t, _ in rows[i : j + 1]), run.keys)
        ):
            keep[tb][key(b)] = (ta, key(a))
    return keep, repeats


def accented_runs(notes, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """Separate sparse counter-rhythms from a steady, one-hand wheel.

    A grace tap on the extra button can fall *between* two rim steps.
    Remove it from the wheel search only. It stays in the assignment queue.
    """
    rows = list(ring_groups(notes))
    groups = []
    for i, (t, keys) in enumerate(rows):
        if i >= 2 and i + 1 < len(rows) and len(keys) == 1:
            prev, other = rows[i - 2]
            a, _ = rows[i - 1]
            b, _ = rows[i + 1]
            if (
                len(other) == 2
                and keys[0] in other
                and 0 < t - a < b - a
                and abs((a - prev) - (b - a)) < 1e-5
            ):
                continue
        groups.append((t, keys))
    # A group of Touches may occupy the other hand at the final tap.
    # Only consider the outer key there when extending an existing arc.
    mixed = {beat(n.start): int(n.token[0]) for n in notes if n.kind == "tap"}
    index = {t: i for i, (t, _) in enumerate(groups)}
    last = None
    for run in wheel_runs(groups, sweep_interval):
        i = index[run.start]
        arc = groups[i : i + len(run.keys)]
        doubles = sum(len(g) == 2 for _, g in arc)
        # The last counter-beat often starts a short reverse sweep.
        reverse = (
            last
            and run.start == last.end
            and run.direction == -last.direction
            and run.keys[0] != last.keys[-1]
        )
        if not reverse and (len(arc) < 9 or doubles < 2 or doubles * 3 > len(arc)):
            continue
        period = (run.end - run.start) / (len(arc) - 1)
        if not 0.024 <= period <= sweep_interval + 1e-7 or any(
            len(g) > 2 or abs(t - run.start - j * period) > 1e-5
            for j, (t, g) in enumerate(arc)
        ):
            continue
        row = [(t, k) for (t, _), k in zip(arc, run.keys)]
        if i + len(arc) < len(groups):
            t, group = groups[i + len(arc)]
            end_key = (run.keys[-1] - 1 + run.direction) % 8 + 1
            if (
                not group
                and mixed.get(t) == end_key
                and abs(t - run.end - period) < 1e-5
            ):
                row.append((t, end_key))
        last = run
        yield row


def paired_launches(notes, variants):
    """A tap at the origin can start a complete stroke and leave the hand
    on one of the two buttons of the following pair. Price the actual
    stroke speed instead of penalizing the length of the wait twice.
    """
    if not variants:
        return
    groups = list(ring_groups(notes))
    launches = Counter(beat(n.start) for n in notes if n.kind in ("slide", "wifi"))
    hits = {beat(n.start) for n in notes if n.kind in ("tap", "star")}
    for slide in notes:
        t = beat(slide.start)
        if slide.kind != "slide" or t not in variants or launches[t] != 1:
            continue
        i = bisect_left(groups, (t,))
        j = bisect_left(groups, (beat(slide.end),))
        if not i < j < len(groups):
            continue
        hit, taps = groups[j - 1]
        next_time, pair = groups[j]
        if (
            hit not in hits
            or len(taps) != 1
            or len(set(pair)) != 2
            or len(pair) != 2
            or next_time - slide.end > 0.42
            or abs(slide.path[0][1] - key(taps[0])) > 1e-5
            or taps[0] not in pair
            or abs(slide.path[-1][1] - key(sum(pair) - taps[0])) > 1e-5
        ):
            continue
        length = sum(abs(a[1] - b[1]) for a, b in pairwise(slide.path))
        if length <= 8 * (slide.end - hit):
            for delay in variants[t]:
                if abs(t + delay - hit) < 1e-6:
                    yield t, delay


def rail_pickups(notes, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """Connect a rim slide to a repeated half-circle on its next beat."""
    groups = list(ring_groups(notes))
    index = {t: i for i, (t, _) in enumerate(groups)}
    for n in notes:
        if n.kind != "slide" or beat(n.start) not in index or len(n.path) < 3:
            continue
        if any(abs(abs(z) - 1) > 1e-5 for _, z in n.path):
            continue
        i = index[beat(n.start)]
        arc = groups[i : i + 8]
        if len(arc) < 8 or any(len(g) != 1 for _, g in arc):
            continue
        keys = [g[0] for _, g in arc]
        step = (n.end - n.start) / 3
        direction = 1 if (keys[1] - keys[0]) % 8 == 1 else -1
        if (
            not 0.024 <= step <= sweep_interval + 1e-7
            or keys[:4] != keys[4:]
            or any(abs(t - n.start - j * step) > 1e-5 for j, (t, g) in enumerate(arc))
            or any(
                abs(n.at(n.start + j * step) + key(k)) > 0.005
                for j, k in enumerate(keys[:4])
            )
            or any((b - a - direction) % 8 for a, b in pairwise(keys[:4]))
        ):
            continue
        # Keep moving through a final chord on the following beat.
        if i + 8 < len(groups):
            t, chord = groups[i + 8]
            opposite = (keys[0] + 3) % 8 + 1
            if abs(t - n.start - 8 * step) < 1e-5 and set(chord) == {keys[0], opposite}:
                arc.append((t, (opposite,)))
        yield n, [(t, g[0]) for t, g in arc]


def rim_links(notes, runs, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """Destination -> preceding endpoint. Ownership stays a solver choice."""
    links = defaultdict(dict)

    def connect(rows):
        for (ta, a), (tb, b) in pairwise(rows):
            links[tb][key(b)] = ta, key(a)

    for run in runs:
        connect(run)
    for edge in parallel_sweeps(notes, sweep_interval):
        connect(edge)
    for rail, arc in rail_pickups(notes, sweep_interval):
        connect(arc[:4])
        connect(arc[4:])
        t, k = arc[4]
        links[t][key(k)] = beat(rail.end), rail.path[-1][1]
    return links


def opposing(groups):
    """Long ABAB sequences on two opposite buttons, including moving pairs."""
    chains = []
    for i in range(len(groups) - 2):
        t, a = groups[i]
        _, b = groups[i + 1]
        end, c = groups[i + 2]
        if (
            len(a) == len(b) == 1
            and a == c
            and abs(a[0] - b[0]) == 4
            and end - t < 0.26
        ):
            if chains and chains[-1][-1][0] >= t:
                chains[-1].append(groups[i + 2])
            else:
                chains.append(list(groups[i : i + 3]))
    return [run for run in chains if len(run) >= 4]


def continuity(notes, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """Keep a sweep in its lane when it goes through the vertical axis."""
    groups = list(ring_groups(notes))
    links = set()
    for (ta, a), (tb, b) in pairwise(groups):
        if (
            tb - ta <= sweep_interval + 1e-7
            and len(a) == len(b) == 2
            and abs(a[0] - a[1]) == abs(b[0] - b[1]) == 4
            and min(abs(key(a[0]) - key(k)) for k in b) < 1
        ):
            links.add(tb)
    chains = opposing(groups)
    for run in chains:
        links.update(t for t, _ in run[2:])
    for a, b in pairwise(chains):
        if (
            b[0][0] - a[-1][0] < 0.1
            and min(abs(key(a[-1][1][0]) - key(k[1][0])) for k in b[:2]) < 1
        ):
            links.update(t for t, _ in b[:2])
    # Keep each hand on its arc through a closing two-key hold, and
    # through a one-handed continuation after the other lane ends.
    final = {r[-1][0] for r in chains}
    for i, ((ta, a), (tb, b)) in enumerate(pairwise(groups)):
        if (
            ta in final
            and tb - ta < 0.1
            and len(b) == 2
            and abs(b[0] - b[1]) == 4
            and min(abs(key(a[0]) - key(k)) for k in b) < 1
        ):
            links.add(tb)
            if (
                i + 2 < len(groups)
                and groups[i + 2][0] - tb < 0.4
                and set(groups[i + 2][1]) == set(b)
            ):
                links.add(groups[i + 2][0])
        if (
            ta in links
            and len(b) == 1
            and tb - ta <= sweep_interval + 1e-7
            and any(abs(key(b[0]) - key(k)) < 1 for k in a)
        ):
            links.add(tb)
    return links


def wave(t, peak, lead, tail):
    phase = (t - peak) / (lead if t < peak else tail)
    return (1 + cos(pi * phase)) / 2 if abs(phase) < 1 else 0.0


def brace(lean, yaw):
    """Sink into the supporting leg with the turn, evenly on either side."""
    return 0.65 * (lean / 6) ** 2 + 1.15 * (yaw / 9.5) ** 2


def turn_body(stage, turns, movement):
    """Preload the waist, unwind through neutral and brake with the legs.

    Stay over the supporting leg. Let the shoulders reach up separately
    when the arms cross at either end. The base height is the bent-knee
    stance at the middle of the turn.
    """
    for run in turns:
        start, end = run.start, run.end
        span = end - start
        forward = run.direction == (1 if run.keys[0] == 3 else -1)
        for k in range(
            max(0, int((start - 0.4) * 30)), min(len(stage), ceil((end + 0.42) * 30))
        ):
            t, lean, y, pressure, energy, pulse, yaw, x, *rest = stage[k]
            mask = wave(t, min(end, max(start, t)), 0.4, 0.42)
            if not mask or t == 0 or k == len(stage) - 1:
                continue
            pre = wave(t, start - 0.045, 0.31, 0.10 + span * 0.58)
            post = wave(t, end + 0.025, 0.08 + span * 0.62, 0.35)
            twist = run.direction * (
                movement.follow_through * post - movement.anticipation * pre
            )
            yaw += mask * (max(-9.5, min(9.5, 7.3 * twist)) - yaw)
            lean += mask * (max(-6.5, min(6.5, 4.7 * twist)) - lean)
            load = brace(lean, yaw)
            # Let the pelvis travel farther under the upper arm as it
            # passes over the other one. Time this in rim intervals.
            unwind = (end - t if forward else t - start) / (span / 8)
            shift = wave(unwind, -0.55, 3.0, 1.45)
            x += mask * (-(0.57 + 0.32 * shift) * lean - x)
            y += mask * (-2.55 - load - y)
            if len(rest) == 3:
                for h in (1, 2):
                    rest[h] += mask * (min(8.5, 5.15 * load) - rest[h])
            stage[k] = t, lean, y, pressure, energy, pulse, yaw, x, *rest


def accents(notes, duration, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """Wind up, transfer weight through the sweep and release beyond it.
    Return torso lean, additional descent and axial twist at 30 Hz.
    """
    count = ceil(duration * 30) + 1
    lean = [0.0] * count
    down = [0.0] * count
    yaw = [0.0] * count
    groups = list(ring_groups(notes))
    coupled = defaultdict(list)
    for run in wheel_runs(groups, sweep_interval):
        coupled[run.start].append(run)

    for start, runs in coupled.items():
        end = max(r.end for r in runs)
        duration_s = end - start
        pair = len(runs) == 2
        total = sum(r.direction for r in runs)
        fall = sum(r.travel for r in runs) / len(runs)
        drop = pair and not total and fall.imag > 0.6
        if not pair and len(runs[0].keys) < 4:
            continue
        for i in range(
            max(0, int((start - 0.35) * 30)), min(count, ceil((end + 0.38) * 30))
        ):
            t = i / 30
            if drop:
                # Tilt the shoulder line parallel to the line joining the
                # two hands, towards the high end of the common stroke.
                axis = -fall.real / abs(fall)
                w = wave(t, start + 0.4 * duration_s, 0.27, 0.32)
                lean[i] += 6.8 * axis * w
                yaw[i] -= 4.7 * axis * w
                down[i] += 4.4 * wave(t, end + 0.032, 0.174, 0.225) - 1.25 * wave(
                    t, start - 0.073, 0.154, 0.11
                )
            elif total:
                sign = 1 if total > 0 else -1
                strength = 1 if pair else 0.82
                peak = wave(t, end + 0.016, 0.145 + duration_s * 0.5, 0.246)
                wind = wave(t, start - 0.085, 0.21, 0.11 + duration_s * 0.46)
                twist = sign * strength * (peak - 0.64 * wind)
                lean[i] += 3.5 * twist
                yaw[i] += 8.4 * twist
                down[i] += max(0, fall.imag) * 1.36 * peak
    for run in opposing(groups):
        start, end = run[0][0], run[-1][0]
        q = key(run[0][1][0])
        # The high and low sides approach vertical, then cross. Repeating
        # strikes stay on one body pulse rather than shaking every beat.
        tilt = 2 * q.real * q.imag
        for i in range(
            max(0, int((start - 0.25) * 30)), min(count, ceil((end + 0.25) * 30))
        ):
            t = i / 30
            w = wave(
                t,
                (start + end) / 2 - 0.035,
                0.19 + (end - start) / 2,
                0.19 + (end - start) / 2,
            )
            lean[i] += 4.6 * tilt * w
            yaw[i] += 6.5 * tilt * w
            down[i] += 1.0 * abs(q.imag) * w
    return list(zip(lean, down, yaw))
