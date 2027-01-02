"""Two-hand scheduling. All coordinates here are relative to the judgment ring."""

from cmath import phase, rect
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import combinations, groupby, pairwise, permutations
from math import ceil, floor, pi, sin

from .chart import Note
from .config import DEFAULT_SWEEP_MS, Movement
from .geometry import RADII, STEP, point
from .phrasing import (
    RAILS,
    alternation,
    beat,
    continuations,
    hold_release_options,
    jack_strikes,
    shift,
    stay_on_side,
    trill_bridges,
    windows,
)
from .sweeps import (
    accented_runs,
    continuity,
    full_turns,
    lap_entries,
    lap_pads,
    paired_launches,
    rim_links,
    rim_runs,
    solo_preferences,
)
from .touch import palm_offset, touch_jobs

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
    broad: bool = False
    action: str = "tap"
    wheel: bool = False
    accent: bool = False
    unison: bool = False
    ownership: tuple = ()
    co_owners: tuple = ()
    grips: tuple = ()
    palm_angle: float | None = None
    attack: float = 0
    rail: Note | None = None
    # For a relay the hand lock refers to the first pass. The second
    # pass uses the other hand and keeps the original event index.
    relay: int = 0
    # Paired slides can swap owners while both palms are off the glass.
    exchange: bool = False
    # Indices in the source chart, including any sensors sharing this contact.
    events: tuple[int, ...] = ()
    pair_start: float | None = None
    # TOUCH index, actual time and the rail being followed after any handoff.
    sensor_hits: tuple[tuple[int, float, int | None], ...] = ()
    # Keep the unit-circle direction for the angular sweep planner.
    # The A sensor determines the contact radius during sampling.
    sweep_pad: str | None = None

    @classmethod
    def from_note(cls, n, events=()):
        return cls(n.start, n.end, n.path[0][1], n.path[-1][1], n, events=events)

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
    # (next rail index, hand). A tap in the gap must not erase this.
    continuation: tuple[int, int] | None = None


def release_choices(states, options):
    """Keep a fully planted predecessor unless a later transfer justifies
    the extra cost. Copy the contact itself, not just the last busy time.
    """
    for hand in (0, 1):
        alternatives = []
        for state in states:
            part = state.added[hand]
            if not part or (option := options.get(id(part[-1].note))) is None:
                continue
            end, cost = option
            q = part[-1]
            shortened = replace(q.note, path=[(q.start, q.first), (end, q.last)])
            task = replace(q, end=end, note=shortened)
            last = list(state.last)
            added = list(state.added)
            last[hand] = task
            added[hand] = (*part[:-1], task)
            alternatives.append(
                replace(
                    state, cost=state.cost + cost, last=tuple(last), added=tuple(added)
                )
            )
        states = states + alternatives
    return states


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
    # A short launch delay must not make a cross-screen dash from a
    # touch pad cheaper than keeping the other palm on the star head.
    # A nearby radial push onto the rim is still a single easy stroke.
    rushed = (
        before.action == "touch"
        and after.note is not None
        and after.note.kind in RAILS
        and d > 0.5
    )
    return (
        d * d
        + (0.20 * max(0, speed - 15) ** 2 if rushed else 0)
        + 0.006 * speed**2
        + 0.004 * effort**2
        + 8 * cross**2
        + 0.02 * max(0, speed - 20) ** 2
        + 0.22 * max(0, speed - 36) ** 2
    )


def separate(items, hands=None):
    # Co-located tap and slide starts share one contact.
    sustained = [q for q in items if q.end > q.start]
    if len(sustained) > 2:
        raise ValueError("More than two sustained contacts")
    taps = []
    for q in items:
        if q.start != q.end:
            continue
        # One physical strike can take a duplicated head or launch a
        # rail. Attribute it to exactly one of the co-located tasks.
        matches = [p for p in taps + sustained if abs(p.first - q.first) < 1e-6]
        if not matches:
            taps.append(q)
            continue
        if hands and len(matches) > 1:
            # At a common branch origin either palm can take the single
            # tap. Prefer a compatible locked branch, then an open one.
            required = {hands[i] for i in q.events if i in hands}
            if required:

                def rank(p, required=required):
                    fixed = {hands[i] for i in p.events if i in hands}
                    return 0 if fixed == required else (2 if fixed else 1)

                matches.sort(key=rank)
        match = matches[0]
        match.events += q.events
        if match.end > match.start:
            first = match.stamp is None
            match.stamp = match.start
            if first and q.note and q.note.kind.startswith("touch"):
                match.action = "touch"
            if not q.note or not q.note.kind.startswith("touch"):
                match.action = "tap"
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


def crossing_cost(right, left):
    """Price crossed arms over the shared stroke, independently of the heads.

    R stands on screen left. Sample both rails on the same clock. Crossing
    near the bottom restricts the elbows most. A brief reach above the
    other hand can still be preferable to crossing for a whole phrase.
    """
    if any(n is None or n.kind not in RAILS for n in (right, left)):
        return 0
    a, b = max(right.start, left.start), min(right.end, left.end)
    if b <= a:
        return 0
    if b - a < 0.001 and abs(right.at(a) - left.at(a)) < 0.04:
        # Two arms sharing the same end sensor should yield to a relay.
        return 140
    steps = max(8, ceil((b - a) * 60))
    cost = 0
    for k in range(steps):
        t = a + (b - a) * (k + 0.5) / steps
        r, l = right.at(t), left.at(t)
        cross = max(0, r.real - l.real)
        cost += cross**2 * (1 + max(0, r.imag + l.imag))
    return 75 * min(1, (b - a) / 0.16) * cost / steps


def routes(
    items,
    t,
    states,
    duration,
    links,
    strike_pad=None,
    launches=(),
    offsets=(0j, 0j),
    turning=False,
    wheel=None,
    *,
    sweep_offsets=None,
    keep_arc=None,
    laps=None,
    opening=None,
    hands=None,
    beam=12,
    chains=None,
    wind_up=False,
):
    taps, sustained = separate(items, hands)

    costs = {}

    def shared(r, l):
        key = id(r), id(l)
        if key not in costs:
            costs[key] = crossing_cost(r, l)
        return costs[key]

    @lru_cache(None)
    def route(hand, order, anchor, prev):
        prior = states_by_last[prev]
        if not order and anchor is None:
            return 0, ()
        # A palm spread over several sensors must stay at the authored
        # time. It cannot be treated as a freely retimed sweep endpoint.
        grip = None
        for idx in order:
            if taps[idx].grips:
                grip = taps[idx].grips[hand]
                if grip is None or len(order) > 1 or anchor is not None:
                    return float("inf"), ()
        points = [
            grip.center
            if grip
            else strike_pad.position
            if strike_pad
            else taps[i].first
            + (
                offsets[hand]
                if taps[i].note and taps[i].note.kind == "touch_pad"
                else 0j
            )
            for i in order
        ]
        result = []
        if points:
            lo = max(0, t - SWEEP, prior.end + 0.0005)
            hi = t if anchor is not None else min(duration, t + SWEEP)
            if lo > hi or (grip and lo > t + 1e-6):
                return float("inf"), ()
            count = len(points) + (anchor is not None)
            if count == 1:
                times = [taps[order[0]].start if grip else max(t, lo)]
                if (
                    len(taps) > 1
                    and prior.note
                    and prior.note.kind == "touch-hold"
                    and abs(prior.end - t) < 1e-6
                    and taps[order[0]].note
                    and taps[order[0]].note.kind == "touch"
                ):
                    # A released palm may still take its side of the next
                    # chord. Include the transfer in the sweep window so
                    # it competes fairly with a one-hand diameter sprint.
                    times = [
                        min(hi, max(lo, prior.end + abs(points[0] - prior.last) / 39))
                    ]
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
            for when, z, idx in zip(times, points, order):
                # A decimal &first can place a display frame a few tens
                # of microseconds away. Keep the authored hit when it is
                # already inside that rounding tolerance.
                if 1e-6 < abs(when - t) < 0.00005 and lo <= t <= hi:
                    when = t
                job = Task.tap(when, z, t)
                job.events = taps[idx].events
                if grip:
                    job.palm_angle = grip.angle
                if taps[idx].note and taps[idx].note.kind.startswith("touch"):
                    job.action = "touch"
                if strike_pad:
                    job.pad = strike_pad.pad
                result.append(job)
        if anchor is not None:
            hold = sustained[anchor]
            if hold.grips:
                grip = hold.grips[hand]
                if grip is None:
                    return float("inf"), ()
                pad = grip.path(hold.note)
                hold = replace(
                    hold,
                    first=pad.path[0][1],
                    last=pad.path[-1][1],
                    note=pad,
                    palm_angle=grip.angle,
                )
            if hold.note.kind == "wide_arc":
                shift = (sweep_offsets or offsets)[hand]
                note = replace(
                    hold.note, path=[(u, p + shift) for u, p in hold.note.path]
                )
                hold = replace(
                    hold, note=note, first=note.path[0][1], last=note.path[-1][1]
                )
            result.append(hold)
        score = 70 * max(0, len(result) - 1) + 2.0 * max(0, len(points) - 2) ** 2
        # During a rotating pair, jumping across the diameter to keep
        # each arm on its own side costs more than a brief crossover.
        if turning and abs(prior.last - result[0].first) > 1.1:
            score += 145
        if wind_up and result[0].first.real * (1 - 2 * hand) < 0:
            score += 90
        # At a crossing both hands could reach the next button. Prefer
        # the one already sweeping through the previous key or slide end.
        # An occupied palm is still unavailable, whatever the preference.
        for job in result:
            if job.grips and job.end > job.start:
                # A spread held across the chest restricts the other
                # forearm much longer than a brief crossover for a tap.
                score += 28 * max(0, job.first.real * (1 - 2 * hand)) ** 2
            if wheel and job.first in wheel:
                time, location = wheel[job.first]
                if abs(prior.end - time) > 1e-6 or abs(prior.last - location) > 1e-6:
                    score += 165
            elif (
                keep_arc
                and job.first in keep_arc
                and (job.stamp is not None or job.note and job.note.kind == "hold")
            ):
                time, location = keep_arc[job.first]
                if abs(prior.end - time) > 1e-6 or abs(prior.last - location) > 1e-6:
                    score += 46
            # If this palm just pressed a split head, prefer the branch
            # that actually starts there. The free palm can open up.
            if (
                prior.stamp is not None
                and job.note
                and job.note.kind == "slide"
                and abs(prior.stamp - job.note.head) < 1e-6
                and job.note.token[0] in "12345678"
                and abs(prior.last - point(job.note.token[0])) < 1e-6
                and abs(prior.last - job.first) > 0.20
            ):
                score += 45
            # Charge once for changing the opening gesture. Keep the
            # other route available for later occupancy or manual locks.
            if opening and any(i in opening and opening[i] != hand for i in job.events):
                score += 240
            if laps and any(i in laps and laps[i] != hand for i in job.events):
                score += 95
            score += travel(prior, job, hand)
            prior = job
        return score, tuple(result)

    # Keep only the cheapest history for each endpoint pair.
    states_by_last = {(q.end, q.last): q for state in states for q in state.last}
    candidates = {}

    def allowed(hand, order, anchor):
        assigned = [taps[i] for i in order]
        if anchor is not None:
            assigned.append(sustained[anchor])
        return all(
            i not in hands or hands[i] == (hand ^ (q.relay == 2))
            for q in assigned
            for i in q.events
        )

    for plan in sequences(taps, sustained):
        if hands and not all(
            allowed(h, *route_spec) for h, route_spec in enumerate(plan)
        ):
            continue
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
                if min(q.end for q in last) > t and any(
                    part and part[-1].end > t for part in added
                ):
                    cost += shared(last[0].note, last[1].note)
                # Prefer a clear lane for the other forearm, especially during holds.
                at = [
                    q.note.at(t) if q.note and q.start - 1e-6 <= t <= q.end else q.last
                    for q in last
                ]
                recent = max(0, 1 - max(t - q.end for q in last) / 0.32)
                if any(
                    q.action == "touch" and abs(q.start - t) < 1e-6 for q in last
                ) and any(
                    q.note and q.note.kind in RAILS and q.start - 1e-6 <= t < q.end
                    for q in last
                ):
                    # A palm taking the nearby sensors should not have to
                    # reach through an arm starting its outward stroke.
                    cost += 30 * max(0, at[0].real - at[1].real) ** 2
                cost += recent * (
                    (1 if turning else 10) * max(0, at[0].real - at[1].real) ** 2
                    + 30 * max(0, 0.38 - abs(at[0] - at[1])) ** 2
                )
                # A typical ±1-frame contact window has two display frames.
                # Two short sweeps can expose all four targets if within reach.
                if all(len(part) == 2 for part in added):
                    cost -= 8
                # Once one lane of a rotating pair has ended, keep the
                # continuing hand on the rim instead of crossing the diameter
                # to land on a key reached earlier by the idle hand.
                if turning and len(items) == 1 and t not in links:
                    active = 0 if added[0] else 1
                    own, other = state.last[active], state.last[1 - active]
                    if (
                        own.end < other.end - 1e-6
                        and 0 < t - other.end < 0.081
                        and abs(other.last - last[active].first) < 1
                    ):
                        cost += 150
                # A second button stroke can arrive underneath a palm
                # waiting for the launch of a split star. Reuse the palm
                # over that key instead of threading the other glove
                # through it. This is a preference, never a hand lock.
                if (
                    len(sustained) == 2
                    and all(q.note and q.note.kind == "slide" for q in sustained)
                    and abs(sustained[0].first - sustained[1].first) > 0.20
                ):
                    for h, part in enumerate(added):
                        waiting = state.last[h]
                        tap = state.last[1 - h]
                        if (
                            part
                            and wait_for_slide(waiting, part[0])
                            and tap.action == "tap"
                            and tap.start == tap.end
                            and waiting.end + 0.15 < tap.start < t - 1e-6
                            and abs(tap.first - waiting.last) < 1e-6
                        ):
                            cost += 18
                strike = state.strike
                for hand, part in enumerate(added):
                    if any(
                        q.stamp is not None
                        or (t in links and q.note and q.note.kind == "hold")
                        for q in part
                    ):
                        if t in links and state.strike == (links[t][0], hand):
                            cost += links[t][1]
                        strike = (t, hand)
                continuation = state.continuation
                if chains or any(q.relay for q in sustained):
                    for hand, part in enumerate(added):
                        for q in part:
                            if not q.note or q.note.kind != "slide":
                                continue
                            idx = q.events[0]
                            if continuation and continuation[0] == idx:
                                if hand != continuation[1]:
                                    if q.relay == 2:
                                        cost = float("inf")
                                        break
                                    cost += 65
                                continuation = None
                            if q.relay == 1:
                                continuation = (idx, 1 - hand)
                            elif chains and idx in chains:
                                continuation = (chains[idx], hand)
                if cost == float("inf"):
                    continue
                key = tuple((q.end, q.last) for q in last), strike, continuation
                if key not in candidates or candidates[key].cost > cost:
                    candidates[key] = State(
                        cost,
                        last,
                        state,
                        tuple(added),
                        strike,
                        continuation=continuation,
                    )
    return sorted(candidates.values(), key=lambda s: s.cost)[:beam]


class PoseError(ValueError):
    """Only a specific bad arm pose can request rescheduling."""

    def __init__(self, side, time, reason):
        super().__init__(f"{'RL'[side]} 手在 {time:.6f}s 无法到达，{reason}")
        self.side = side
        self.time = time


class ScheduleError(ValueError):
    """An infeasible group, with enough score context for an edit."""

    def __init__(self, t, notes, jobs, states, hands, reason="Contact collision"):
        self.time = t

        def label(i):
            owner = "RL"[hands[i]] if hands and i in hands else "?"
            return f"#{i} {notes[i].token} ({notes[i].kind}, {owner})"

        ids = dict.fromkeys(i for q in jobs for i in q.events)
        context = ", ".join(map(label, ids))
        if states:
            for h, q in enumerate(states[0].last):
                if q.events and q.end > t - 0.001:
                    context += (
                        f" | {'RL'[h]} "
                        + ", ".join(map(label, q.events))
                        + f" 到 {q.end:.6f}s"
                    )
        super().__init__(f"{reason} at {t:.6f}s {context}")


def schedule(notes, duration, slide_mode="adaptive"):
    return arrange(notes, duration, slide_mode)[0]


def arrange(
    notes,
    duration,
    slide_mode="adaptive",
    *,
    radius=340,
    touch_offset_px=(0, 0),
    touch_sweep_offset_px=None,
    hand_scale=None,
    traces=None,
    opening=None,
    hands=None,
    starts=None,
    movement=None,
    beam=12,
):
    """Schedule hands and expose the selected stroke intervals to the preview."""
    if traces is None and slide_mode == "adaptive":
        from .strokes import designs

        # Direct callers use the default hand geometry. The generator
        # explicitly supplies {} for rigs without contact calibration.
        traces = designs(
            notes,
            {
                "slide_mode": slide_mode,
                "radius": radius,
                "cabinet": {"palm_slides": True, "hand_scale": hand_scale or 1830},
            },
        )
    sources = {id(n): (i,) for i, n in enumerate(notes)}
    chains = continuations(notes)
    connected = {
        beat(notes[i].start): notes[i].end - notes[i].start
        for i in chains.keys() | set(chains.values())
    }
    jobs = [n for n in notes if n.kind != "wifi" or n.lane]
    jobs.sort(key=lambda n: beat(n.start))
    movement = movement or Movement()
    trills = list(trill_bridges(jobs))
    links = alternation(jobs, trills, movement.alternation_interval)
    turns = continuity(jobs, movement.sweep_interval)
    revolutions = list(full_turns(jobs, movement.sweep_interval))
    wind_ups = {run.start for run in revolutions}
    # Two held buttons repeated at the entrance to a full turn already
    # define the lanes. Compare the cost of changing sides on release
    # with staying in those lanes, just as at the other steps in the turn.
    turns.update(run.start for run in revolutions if run.hold_start is not None)
    releases = (
        hold_release_options(notes, movement.sweep_interval)
        if hand_scale and slide_mode == "adaptive"
        else {}
    )
    runs = list(accented_runs(jobs, movement.sweep_interval))
    wheels = rim_links(jobs, runs, movement.sweep_interval)
    laps = lap_entries(notes, movement.sweep_interval)
    inside = lap_pads(notes, movement.sweep_interval)
    keep = {}
    if not movement.prefer_paging:
        keep, repeats = solo_preferences(jobs, movement.sweep_interval)
        for t, edge in repeats.items():
            links.setdefault(t, edge)
    bridges = {}
    for group in trills:
        for (ta, a), (tb, b) in pairwise(group):
            if a == b:
                bridges[ta] = bridges[tb] = a
    pads = jack_strikes(jobs, movement.jack_interval, bridges=trills)
    variants = windows(jobs, slide_mode)
    pickups = set(paired_launches(jobs, variants))
    # A sensor hit along a rail is not another state transition. Keep
    # it in the chart, and lock the carrying stroke to its sensor clock.
    carried = set()
    for trace in (traces or {}).values():
        if trace.fixed_clock:
            variants.pop(beat(trace.source.start), None)
        if trace.shared and trace.source is not trace.shared[0]:
            carried.add(id(trace.source))
            sources[id(trace.shared[0])] += sources[id(trace.source)]
        if trace.sensors:
            carried.update(id(n) for n in trace.sensors)
            sources[id(trace.source)] += tuple(
                i for n in trace.sensors for i in sources[id(n)]
            )
    placements = {}
    jobs = touch_jobs(
        [n for n in jobs if id(n) not in carried],
        radius,
        sources=sources,
        hand_scale=hand_scale,
        placements=placements,
    )
    # Schedule the two parts separately so the free hand can actually
    # reach the intervening chord. Keep both tied to the one source id.
    relays = {}
    for trace in (traces or {}).values():
        if trace.relay:
            jobs.remove(trace.source)
            for order, segment in enumerate(trace.guides, 1):
                sources[id(segment)] = sources[id(trace.source)]
                relays[id(segment)] = order
                jobs.append(segment)
    if relays:
        jobs.sort(key=lambda n: beat(n.start))
    # A free palm covers a run of compact chords while the other
    # strokes. Don't rush the slide to let a hand switch halfway
    # through the run. Delays remain available for locks and conflicts.
    spread_runs = set()
    if placements:
        for n in jobs:
            if n.kind != "slide" or n.end - n.start < 0.7:
                continue
            during = [
                m
                for m in jobs
                if n.start - 1e-6 < m.start < n.end - 1e-6 and m is not n
            ]
            if (
                any(id(m) in placements for m in during)
                and all(m.kind in ("touch", "touch_grip", "touch_pad") for m in during)
                and all(b.start - a.start > 0.15 for a, b in pairwise(during))
            ):
                spread_runs.add(beat(n.start))
    pieces = {}
    from .strokes import delayed

    shifts = tuple(palm_offset(h, touch_offset_px, radius) for h in (0, 1))
    # In a double-row sweep the changing forearm bearing exposes a
    # different part of the palm than a stationary two-point chord.
    sweep_shifts = tuple(
        palm_offset(h, touch_sweep_offset_px or touch_offset_px, radius) for h in (0, 1)
    )
    rests = rest_positions(radius)
    states = [State(0, tuple(Task.tap(-1, z) for z in READY))]
    i = 0
    while i < len(jobs):
        t = beat(jobs[i].start)
        offsets = [0, *variants.get(t, ())]
        if starts and len(offsets) > 1 and starts.get(beat(t + offsets[-1])):
            offsets = [0]
        if starts and t in starts:
            # Keep the same grouping window on a round trip, even when
            # the selected option launched immediately.
            window = max(max(offsets), starts[t])
            offsets = [starts[t]]
        else:
            window = max(offsets)
        end = beat(t + window)
        j = i + 1
        while j < len(jobs) and beat(jobs[j].start) <= end:
            j += 1
        options = []
        for delay in offsets:
            local = [
                shift(n, delay) if n.kind in RAILS and beat(n.start) == t else n
                for n in jobs[i:j]
            ]
            chosen = [k for k in range(i, j) if traces and id(jobs[k]) in traces]
            for launch, indices in groupby(chosen, key=lambda k: beat(jobs[k].start)):
                keys = list(indices)
                alternatives = delayed(
                    [traces[id(jobs[k])] for k in keys],
                    delay if launch == t else 0,
                    radius,
                    hand_scale=hand_scale or 1830,
                )
                for k, trace in zip(keys, alternatives):
                    guide = trace.combined(guide=True)
                    pieces[id(guide)] = (guide, trace)
                    local[k - i] = guide
            launches = [n for n in local if n.kind == "slide" and 0 < delay <= 0.025]
            if delay:
                # A free hand is often cheaper than a stop followed by a
                # sprint. Charge for increasing speed beyond 1.3 times the
                # authored rate, while still allowing a late trill pickup.
                remaining = min(n.end - n.start for n in local if n.kind in RAILS)
                compression = min(7, max(0, delay / remaining - 0.30))
                if (t, delay) in pickups:
                    compression = 0
                penalty = 1.2 * (delay / offsets[-1]) ** 2 + 10 * compression
                # A continuous stroke is easier than pausing after each
                # corner and sprinting to catch up with the next star.
                if t in spread_runs:
                    penalty += (
                        280
                        * delay
                        / min(n.end - n.start for n in local if n.kind in RAILS)
                    )
                if t in connected:
                    penalty += 32 * delay / connected[t]
            current = states
            origins = {
                id(target): sources[id(source)]
                for target, source in zip(local, jobs[i:j])
            }
            for time, group in groupby(
                sorted(local, key=lambda n: beat(n.start)), key=lambda n: beat(n.start)
            ):
                row = list(group)
                tasks = [
                    Task.from_note(n, origins[id(source)])
                    for n, source in zip(stay_on_side(row), row)
                ]
                for q in tasks:
                    q.relay = relays.get(id(q.note), 0)
                    if placement := placements.get(id(q.note)):
                        q.grips = placement.grips
                        if placement.sensor_times:
                            q.sensor_hits = tuple(
                                (k, tick, None)
                                for k, tick in zip(
                                    q.events, placement.sensor_times, strict=True
                                )
                            )
                previous = current
                if sum(q.end > q.start for q in tasks) > 2:
                    current = []
                    break
                current = routes(
                    tasks,
                    time,
                    current,
                    duration,
                    links,
                    pads.get(time),
                    launches if time == t else (),
                    shifts,
                    time in turns or time in wheels,
                    wheels.get(time),
                    sweep_offsets=sweep_shifts,
                    keep_arc=keep.get(time),
                    laps=laps,
                    opening=opening if not i else None,
                    hands=hands,
                    beam=beam,
                    chains=chains,
                    wind_up=time in wind_ups,
                )
                if any(id(q.note) in releases for q in tasks):
                    current = release_choices(current, releases)
                if not current:
                    break
            for state in current:
                if delay:
                    state.cost += penalty
                    state.stroke = (t, delay)
                options.append(state)
        if not options:
            reason = (
                "More than two sustained contacts"
                if sum(q.end > q.start for q in tasks) > 2
                else "Contact collision"
            )
            if strike := pads.get(time):
                reason += f" (纵连 {strike.pad} 要求 {'RL'[strike.side]} 手)"
            raise ScheduleError(time, notes, tasks, previous, hands, reason)
        # Don't let nearly identical start-time variations crowd out a hand.
        best = {}
        for state in sorted(options, key=lambda s: s.cost):
            key = (
                tuple((q.end, q.last) for q in state.last),
                state.strike,
                state.continuation,
            )
            best.setdefault(key, state)
        states = list(best.values())[:beam]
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
        for q in tasks:
            if q.stamp is None:
                continue
            if q.stamp in bridges:
                q.pad = bridges[q.stamp]
                q.unison = True
            if inside and q.start == q.end and len(q.events) == 1:
                q.sweep_pad = inside.get(q.events[0])
            q.wheel = q.first in wheels.get(q.stamp, ())
            if any(run[0][0] <= q.stamp <= run[-1][0] for run in runs):
                q.accent = not q.wheel
        if pieces:
            expanded = []
            for task in tasks:
                if id(task.note) not in pieces:
                    expanded.append(task)
                    continue
                _, trace = pieces[id(task.note)]
                authors = [trace.source, trace.partner]
                for j, guide in enumerate(trace.guides):
                    cuts = [
                        guide.start,
                        *(s for s in trace.folds if guide.start < s < guide.end),
                        guide.end,
                    ]
                    ownership = []
                    for a, b in pairwise(cuts):
                        original = authors[sum(a >= s for s in trace.folds) % 2]
                        ownership.append((a, b, original.head, original.token))
                    expanded.append(
                        replace(
                            Task.from_note(guide, task.events),
                            broad=trace.physical,
                            pair_start=trace.pair_start,
                            sensor_hits=tuple(
                                (sources[id(n)][0], tick, sources[id(rail)][0])
                                for n, tick, rail in trace.contacts()
                                if guide.start <= tick <= guide.end
                            ),
                            palm_angle=trace.palm_angle,
                            co_owners=tuple(
                                (n.head, n.token)
                                for n in trace.shared[1:]
                                if (n.head, n.token)
                                != (trace.source.head, trace.source.token)
                            ),
                            rail=trace.passes[j]
                            if trace.paired and guide.kind == "slide"
                            else None,
                            ownership=tuple(ownership),
                            exchange=bool(
                                j
                                and any(
                                    trace.guides[j - 1].end < s < guide.start
                                    for s in trace.folds
                                )
                            ),
                            stamp=task.stamp if j == 0 else None,
                            action=task.action,
                        )
                    )
            tasks[:] = expanded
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


def rim_step(a, b):
    """Successive presses on adjacent buttons, independent of the hand plan."""
    return (
        a.stamp is not None
        and b.stamp is not None
        and not (a.pad or b.pad)
        and a.action == b.action == "tap"
        and abs(abs(a.last) - 1) < 1e-6
        and abs(abs(b.first) - 1) < 1e-6
        and abs(abs(phase(b.first / a.last)) - STEP) < 1e-6
    )


def settling(gap, interval):
    """A wheel keeps full speed. At twice its period, land each note."""
    u = min(1.0, max(0.0, gap / interval - 1))
    return u * u * (3 - 2 * u)


def tangent(before, middle, after, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    if before is None or after is None or middle.end > middle.start:
        return 0j
    a, b = middle.start - before.end, after.start - middle.end
    if not 0.0001 < min(a, b) or max(a, b) > 0.36:
        return 0j
    incoming = (middle.first - before.last) / a
    outgoing = (after.first - middle.last) / b
    if min(abs(incoming), abs(outgoing)) < 0.1:
        return 0j
    # An even rhythm need not be a wheel. Brake before a discrete rim
    # strike and build speed again after it. On a continuous run keep
    # matching derivatives on both sides, including through the threshold.
    speed = min(abs(incoming), abs(outgoing))
    if rim_step(before, middle) or rim_step(middle, after):
        speed *= 1 - settling(min(a, b), sweep_interval)
    return (incoming / abs(incoming) + outgoing / abs(outgoing)) * 0.5 * speed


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


def launch_strike(task):
    """The button hit and the beginning of a stroke share one task."""
    return (
        task.stamp is not None
        and task.action == "tap"
        and task.note is not None
        and task.note.kind in RAILS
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
    if a.accent and b.accent and a.last == b.first:
        # A grace press on the same button needs a visible release even
        # when the other hand is busy sweeping a different lane.
        return 0.067 < b.start - a.end <= 0.134001
    # Each hand returns every other beat on an assigned pair of pads.
    return a.pad and a.pad == b.pad and b.start - a.end <= 0.25 + 1e-6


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
    if task.unison:
        # A sixteenth-note bridge stays on the original button. Fold
        # both arms back towards their own shoulder on the offbeat.
        return 0.36 * rest.real - 0.19j * radial.imag
    inner = task.pad.startswith("A")
    if radial.imag < -0.6:
        return 0.15 * rest.real + 0.12j if inner else 0.184 * rest.real + 0.072j
    return (-0.071 if inner else 0.071) * radial + 0.122 * rest.real


def edge_lift(task, z, rest, dt, gap, *, exit_to=None):
    """Prepare the first press and release the last without an extra stop."""
    span = min(0.24, 0.72 * gap)
    if gap < 0.12 or dt >= span:
        return z
    peak = min(0.05, 0.45 * span)
    u = min(dt / peak, (span - dt) / (span - peak))
    pulse = u * u * (3 - 2 * u)
    # An ordinary approach or departure can already clear the pad. A drop
    # from an upper button to the bottom half travels past the inner palm,
    # so only lateral movement clears the thumb on the way out.
    delta = z - task.first
    amount = max(0, 1 - abs(delta) / 0.26)
    offset = pad_offset(task, rest)
    if (
        exit_to is not None
        and task.first.imag < -0.6
        and exit_to.imag > 0
        and not task.pad.startswith("A")
    ):
        lateral = max(0, 1 - abs(delta.real) / 0.26)
        return z + pulse * complex(lateral * offset.real, amount * offset.imag)
    return z + pulse * amount * offset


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


def impact_offset(dt, gap, attack):
    """Velocity through an exact strike, then a short cushioned return.

    The approaching finger pads start inside the rim. The first lobe
    runs a little beyond it, the second relaxes back towards the body.
    Both sides have the same nonzero derivative at the strike.
    """
    if not attack or gap < 0.105:
        return 0
    strength = attack * min(1, (gap - 0.105) / 0.125)
    # Constrain the two lobes to their own side of the interval. With
    # quarter-second spacing the recovery peaks near 90 ms, the next
    # wind-up near 190 ms. Leave the middle of a long arc unperturbed.
    if dt < 0:
        u = min(1, -dt / min(gap * 0.54, 0.165))
        return strength * (
            1.28 * dt * (1 - u) ** 3 * (1 + 7 * u) - 0.024 * sin(pi * u) ** 2
        )
    u = min(1, dt / min(gap * 0.36, 0.094))
    release = min(1, max(0, dt - 0.024) / min(gap * 0.54, 0.20))
    return strength * (
        1.28 * dt * (1 - u) ** 3 * (1 + 2.6 * u) - 0.067 * sin(pi * release) ** 2
    )


def transition(a, b, rest, incoming=0j, outgoing=0j, feed=0j, *, movement=None):
    gap = b.start - a.end
    if gap <= 1e-6:
        return
    movement = movement or Movement()
    if wait_for_slide(a, b):
        # A second button hit needs a visible release and preparation.
        # A plain launch keeps its exact hover, releasing in depth alone.
        if launch_strike(b) and b.attack:
            size = min(0.16, 0.12 * movement.anticipation) * min(1, gap / 0.22)
            for t in frames(a.end, b.start):
                rise = min(1, (t - a.end) / min(0.19, gap * 0.57))
                fall = min(1, (b.start - t) / min(0.14, gap * 0.43))
                u = min(rise, fall)
                yield t, a.last * (1 - size * u * u * (3 - 2 * u))
        return
    if repeated_strike(a, b):
        offset = pad_offset(a, rest) if a.pad else -0.165 * a.last
        for t, level in rebound(a, b):
            yield t, a.last + level * offset
        return
    if span := rest_span(a, b):
        # Pin both ends of the pause. The approach and departure each
        # get their own easing curve, with zero velocity at the rim.
        arrive, leave = span
        if not a.idle:
            yield from transition(a, Task.tap(arrive, rest), rest, movement=movement)
            yield arrive, rest
        if not b.idle:
            yield leave, rest
            yield from transition(Task.tap(leave, rest), b, rest, movement=movement)
        return
    d = abs(a.last - b.first)
    if b.exchange:
        # Travel in two separate lanes, first drawing the elbows apart
        # and then closing onto the two paused sensors.
        for t in frames(a.end, b.start):
            u = (t - a.end) / gap
            z = a.last + (b.first - a.last) * u**2 * (3 - 2 * u)
            yield t, z + 0.45 * rest * sin(pi * u) ** 2
        return
    if a.relay == 1 or b.relay == 2:
        # Leave the shared point promptly. The two palms approach it
        # from their own sides of the cabinet, with zero endpoint speed.
        for t in frames(a.end, b.start):
            u = (t - a.end) / gap
            near = t - a.end if a.relay == 1 else b.start - t
            arc = min(1, near / min(gap, 0.285))
            z = a.last + (b.first - a.last) * u**2 * (3 - 2 * u)
            z += (0.28 * rest - 0.035j) * sin(pi * arc) ** 2
            yield t, z
        return
    if (
        (a.accent or b.accent)
        and (a.accent or a.wheel)
        and (b.accent or b.wheel)
        and 0.28 < gap < 0.82
    ):
        # Clear the moving hand's path between two sparse insertions.
        # Pass inside the wheel with a rounded path, even on a repeated
        # button. Pausing out on the rim would block the next rotation.
        for t in frames(a.end, b.start):
            u = (t - a.end) / gap
            enter = min(1, (t - a.end) / min(gap * 0.5, 0.29))
            leave = min(1, (b.start - t) / min(gap * 0.5, 0.29))
            weight = min(enter, leave)
            weight = weight * weight * (3 - 2 * weight)
            arc = a.last + (b.first - a.last) * u * u * (3 - 2 * u)
            yield t, arc * (1 - weight * 0.69) + 0.18 * rest * weight
        return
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
    punch = not (through or carry or a.pad or b.pad or a.wheel or b.wheel)
    # Don't leave a hand across the other hand's lane after a long reach.
    recovery = (
        a.last.real * rest.real < -0.04
        and (b.first.real - a.last.real) * rest.real > 0.16
    )
    release = 0 if incoming or recovery else min(0.054, max(0, gap - 0.13) * 0.195)
    approach = 0 if outgoing else min(0.018, max(0, gap - 0.22) * 0.055)
    if punch and b.attack:
        approach = 0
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
        if punch:
            # A same-key rebound already draws the palm in. Avoid a second
            # full pull on top of it, especially for a repeated BREAK.
            gain = 0.38 if d < 0.25 else 1
            follow = impact_offset(t - a.end, gap, a.attack) * movement.follow_through
            wind = impact_offset(t - b.start, gap, b.attack) * movement.anticipation
            z += gain * (
                a.last * max(-0.13, min(0.055, follow)) + b.first * max(-0.15, wind)
            )
        if a.pad:
            z = edge_lift(a, z, rest, t - a.end, gap, exit_to=b.first)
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


def exposures(tasks, *, stabilize_elbows=False, sweep_interval=DEFAULT_SWEEP_MS / 1000):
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
                    # A distant exposure in a steady wheel can stall the
                    # sweep for a frame just after an exact sub-frame tap.
                    if tasks[index].wheel:
                        value += 18 * max(0, offset - 0.49) ** 2 + 1.2 * offset**2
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
    if stabilize_elbows:
        balance_rolls(tasks, result, sweep_interval)
    return result


def balance_rolls(tasks, targets, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """Round the inner taps of a fast sweep together, around its midpoint.

    At about two frames per key, independent rounding can put two
    presentation frames only one frame apart. Keep the endpoints and
    discard the adjustment if it would evict any other target.
    """
    for begin, end, origin, rate in rim_runs(tasks, sweep_interval):
        period = 60 * STEP / abs(rate)
        count = round((end - begin) * 60 / period)
        if not 1.6 <= period <= 2.25 or count < 3:
            continue
        before = [
            round(t * 60)
            for t in frames(begin, end)
            if (z := targets.get(round(t * 60))) is not None
            and min(abs(z - origin), abs(z - origin * rect(1, (end - begin) * rate)))
            > 1e-6
        ]
        after = [round((begin + end) * 30) + 2 * j - count for j in range(1, count)]
        if len(before) != len(after) or any(
            (k in targets and k not in before)
            or abs(k - (begin * 60 + j * period)) > 0.8
            for j, k in enumerate(after, 1)
        ):
            continue
        points = [targets.pop(k) for k in before]
        targets.update(zip(after, points))


def roll_frames(tasks, targets, snap, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """Smooth the angular motion of a sweep without sliding off the rim.

    A fast sweep can pass a button between two video frames. On a chosen
    presentation frame allow a small angular hold near the key. Distribute
    that correction over neighbouring frames instead of braking abruptly.
    The separate, exact sub-frame contacts always remain pinned.
    """
    for begin, end, origin, rate in rim_runs(tasks, sweep_interval):
        grid = list(frames(begin, end))
        delta = [0.0] * len(grid)
        bounds = []
        for i, t in enumerate(grid):
            u = (t - begin) * rate
            angle = (u + STEP / 2) % STEP - STEP / 2
            # Never carry a hand past the key before its time.
            lo, hi = sorted((-angle, 0.72 * angle))
            lo, hi = max(-0.14, lo), min(0.14, hi)
            target = targets.get(round(t * 60))
            if target is not None:
                offset = phase(target / (origin * rect(1, u)))
                lo, hi = offset - snap, offset + snap
                if offset > 0:
                    hi = offset
                else:
                    lo = offset
            bounds.append((lo, hi))
            delta[i] = max(lo, min(0, hi))
        for iteration in range(14):
            for i in reversed(range(len(grid))) if iteration % 2 else range(len(grid)):
                derivative = 0.025 * delta[i]
                weight = 0.025
                for j, w in ((i - 1, 1), (i, -2), (i + 1, 1)):
                    if 1 <= j < len(grid) - 1:
                        derivative += w * (delta[j - 1] - 2 * delta[j] + delta[j + 1])
                        weight += w * w
                lo, hi = bounds[i]
                delta[i] = max(lo, min(hi, delta[i] - derivative / weight))
        for t, offset in zip(grid, delta):
            yield round(t * 60), origin * rect(1, (t - begin) * rate + offset)


def samples(tasks, side, radius=340, *, targets=None, stops=None, movement=None):
    movement = movement or Movement()
    interval = movement.sweep_interval
    snap = 20.5 / radius
    rest = rest_positions(radius)[side]
    if targets is None:
        targets = exposures(tasks, sweep_interval=interval)
    tangents = [
        tangent(a, b, c, interval)
        for a, b, c in zip([None, *tasks], tasks, [*tasks[1:], None])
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
                prev,
                q,
                park,
                tangents[i - 1],
                tangents[i],
                prepare(tasks, i),
                movement=movement,
            ):
                if not pulse and (not span or t not in span):
                    free[len(path)] = targets.get(round(t * 60))
                path.append((t, z))
        path.extend(contact(q))
    wheel = dict(roll_frames(tasks, targets, snap, interval))
    for i in list(free):
        t = path[i][0]
        if (k := round(t * 60)) in wheel:
            path[i] = (t, wheel[k])
            del free[i]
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
        if q.grips or q.note.kind in ("slide", "wifi", "touch_arc", "wide_arc"):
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
