"""Rhythm and motion clocks. Chart timestamps are never edited in place."""

from collections import Counter
from dataclasses import dataclass, replace
from itertools import groupby, pairwise
from math import ceil, sqrt

from .config import DEFAULT_ALTERNATION_MS, DEFAULT_JACK_MS, DEFAULT_SWEEP_MS
from .geometry import RADII, point

RAILS = {"slide", "wifi"}


def beat(t):
    return round(t, 7)


def ring_groups(notes):
    timed = sorted(
        (n for n in notes if n.kind not in ("slide", "wifi")), key=lambda n: n.start
    )
    for time, group in groupby(timed, key=lambda n: beat(n.start)):
        group = list(group)
        if all(n.kind in ("tap", "star", "hold") for n in group):
            yield time, tuple(int(n.token[0]) for n in group)
        else:
            yield time, ()


def parallel_sweeps(notes, sweep_interval):
    """Trace two co-rotating lanes, independent of token order or a final HOLD.

    Two steps in the same direction distinguish a sweep from an isolated
    chord change. Diametric pairs have their own continuity and turn rules.
    """

    def direction(pair):
        (ta, a), (tb, b) = pair
        if (
            tb - ta <= sweep_interval + 1e-7
            and len(a) == len(b) == 2
            and abs(a[0] - a[1]) not in (0, 4)
        ):
            for step in (-1, 1):
                if {(k - 1 + step) % 8 + 1 for k in a} == set(b):
                    return step

    for step, rows in groupby(pairwise(ring_groups(notes)), key=direction):
        if not step:
            continue
        edges = list(rows)
        if len(edges) >= 2:
            for (ta, keys), (tb, _) in edges:
                for k in keys:
                    yield (ta, k), (tb, (k - 1 + step) % 8 + 1)


def hold_release_options(notes, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """Candidate release times and costs for crowded ordinary HOLD endings.

    Only offer the last quarter to an actual transfer. Preserve as
    much as possible of a longer hold; 90 ms suffices for a full reach.
    The original score and its displayed tail are immutable.
    """
    branches = Counter(
        (q.token, beat(q.head), beat(q.start)) for q in notes if q.kind == "slide"
    )
    forks = {(token, t) for (token, t, _), count in branches.items() if count == 2}
    approaches = {}
    strikes = {}
    for n in notes:
        if n.kind not in RAILS:
            strikes.setdefault(beat(n.start), []).append(n)
    options, transfers = {}, set()
    sweeping = {end for _, end in parallel_sweeps(notes, sweep_interval)}
    holds = (n for n in notes if n.kind == "hold")
    for n in sorted(holds, key=lambda q: -q.start):
        if n.end - n.start < 0.12:
            continue
        row = strikes.get(beat(n.end), ())
        cost = 3
        if len(row) >= 2 and (
            all(q.kind == "touch-hold" for q in row)
            or all(q.kind in {"tap", "star", "hold"} for q in row)
        ):
            transfers.add(id(n))
        elif (
            len(row) == 1
            and id(row[0]) in transfers
            and abs(n.path[-1][1] - row[0].path[0][1]) < 0.8
        ):
            # Look back along a connected run ending in the chord.
            # Leave isolated hold chains and cross-side changes intact.
            transfers.add(id(n))
            if row[0].path[0][1].real * n.path[-1][1].real < 0:
                continue
        elif (
            len(row) == 1
            and row[0].kind in {"tap", "star"}
            and (beat(n.start), int(n.token[0])) in sweeping
            and n.path[-1][1].real * row[0].path[0][1].real < 0
            and abs(n.path[-1][1] - row[0].path[0][1]) < 0.8
        ):
            # A paired sweep may end with a hold just across the axis.
            # Let that hand take the adjacent key at release, instead of
            # threading the other wrist under it to reach the same side.
            cost = 4
        elif len(row) == 1:
            # A single head can require both palms at its fork. Track the
            # key back through contiguous holds. The near hand can move
            # onto that key one hold earlier and stay on its own side.
            q = row[0]
            target = q.path[0][1]
            key = (
                target
                if q.kind == "star" and (q.token, beat(q.start)) in forks
                else approaches.get(id(q))
            )
            if key is None:
                continue
            approaches[id(n)] = key
            if (
                abs(target - key) > 1e-6
                or target.real * n.path[-1][1].real <= 0
                or abs(target - n.path[-1][1]) > 1.5
            ):
                continue
            # Save this fallback for a real obstruction (e.g. both arms
            # exchanging sides in the wait), not a minor travel saving.
            cost = 25
        else:
            continue
        distance = min(abs(n.path[-1][1] - q.path[0][1]) for q in row)
        if distance < 0.15:
            continue
        until = n.end - min((n.end - n.start) / 4, 0.090, distance / 14)
        options[id(n)] = until, cost
    return options


def hold_releases(notes, sweep_interval=DEFAULT_SWEEP_MS / 1000):
    """The measurement clock is independent of the scheduler's choice."""
    return {
        key: t for key, (t, _) in hold_release_options(notes, sweep_interval).items()
    }


def continuations(notes):
    """Unambiguous joins between consecutive solo slides in chart order.

    Often the next star has already been pressed when its stroke starts.
    A tail meeting the next *head* has the same useful resting position.
    A fan or a concurrent branch must stay available to both hands.
    """

    rails = [(i, n) for i, n in enumerate(notes) if n.kind in RAILS]
    launches = Counter(beat(n.start) for _, n in rails)
    heads = Counter(beat(n.head) for _, n in rails)
    return {
        i: j
        for (i, a), (j, b) in pairwise(rails)
        if a.kind == b.kind == "slide"
        and all(launches[beat(n.start)] == heads[beat(n.head)] == 1 for n in (a, b))
        and min(abs(a.end - b.start), abs(a.end - b.head)) < 1e-6
        and abs(a.path[-1][1] - b.path[0][1]) < 1e-5
    }


@dataclass(frozen=True, slots=True)
class Strike:
    """One physical surface of a numbered button, in chart coordinates."""

    side: int
    pad: str
    index: int
    count: int

    @property
    def position(self):
        return point(self.pad)


def jacks(notes, interval=DEFAULT_JACK_MS / 1000, *, bridges=None):
    """Split an unaccompanied run of fast repeated taps across two surfaces.

    Reserve the outer button for the near arm and A for the other arm.
    Keep a phrase on one pair of pads. Ending inside frees the outer hand
    one strike earlier to pick up a following circular sweep.
    """

    def complete(run):
        if len(run) < 4:
            return
        # A star can bridge two sets of taps if it falls on an outer
        # strike. Never move a star head to an inner A sensor.
        if all(
            n.kind == "tap" or (i > 0 and (len(run) - i) % 2 == 0)
            for i, n in enumerate(run)
        ):
            yield run
        else:
            for kind, hits in groupby(run, key=lambda n: n.kind):
                part = list(hits)
                if kind == "tap" and len(part) >= 4:
                    yield part

    # When an alternating phrase meets on one key and then splits
    # again, keep both hands on the rim throughout the unison.
    if bridges is None:
        bridges = trill_bridges(notes)
    linked = {t for group in bridges for t, _ in group}
    run = []
    occupied = -1
    for t, rows in groupby(notes, lambda n: beat(n.start)):
        group = list(rows)
        tap = (
            group[0]
            if len(group) == 1
            and group[0].kind in ("tap", "star")
            and t > occupied
            and t not in linked
            else None
        )
        if run and (
            tap is None
            or tap.token[0] != run[-1].token[0]
            or t - run[-1].start > interval + 1e-7
        ):
            yield from complete(run)
            run = []
        if tap:
            run.append(tap)
        occupied = max(occupied, *(beat(n.end) for n in group))
    yield from complete(run)


def jack_strikes(notes, interval=DEFAULT_JACK_MS / 1000, *, bridges=None):
    strikes = {}
    for run in jacks(notes, interval, bridges=bridges):
        key = run[0].token[0]
        outer = int(int(key) <= 4)
        for i, n in enumerate(run):
            inner = (len(run) - i) % 2
            strikes[beat(n.start)] = Strike(
                outer ^ inner, ("A" if inner else "") + key, i + 1, len(run)
            )
    return strikes


def jack_pads(notes, interval=DEFAULT_JACK_MS / 1000):
    """Optional overlay metadata. The preview keeps the original tap path."""
    pads = jack_strikes(notes, interval)
    return {
        str(i): {
            "pad": s.pad,
            "side": s.side,
            "xy": [s.position.real, s.position.imag],
            "index": s.index,
            "count": s.count,
        }
        for i, n in enumerate(notes)
        if n.kind in ("tap", "star") and (s := pads.get(beat(n.start)))
    }


def turns(notes, interval=DEFAULT_ALTERNATION_MS / 1000):
    """Yield consecutive solo taps whose direction reverses, including trills.

    A HOLD head can complete a reversal, but the held hand cannot start
    another one. Ignore slide launches and keep circular sweeps intact.
    """
    groups = groupby((n for n in notes if n.kind not in RAILS), lambda n: beat(n.start))
    stream = []
    for _, group in groups:
        values = list(group)
        if len(values) != 1 or values[0].kind not in ("tap", "star", "hold"):
            stream.clear()
            continue
        n = values[0]
        if stream and (
            stream[-1].kind == "hold" or n.start - stream[-1].start > interval + 1e-7
        ):
            stream.clear()
        stream.append(n)
        if len(stream) < 3:
            continue
        a, b, c = stream[-3:]
        x, y, z = (p.path[0][1] for p in (a, b, c))
        u, v = y - x, z - y
        if min(abs(u), abs(v)) < 0.01:
            continue
        if (u.conjugate() * v).real < -0.2 * abs(u) * abs(v):
            yield a, b, c, abs(x - z) < 1e-5


def trill_bridges(notes):
    """An ostinato continues when the moving voice reaches the same key.

    Require a steady grid, one tap per subdivision and the same button on
    alternate beats to both sides of the unison. A plain jack is independent.
    """
    rows = []
    busy = -1
    for t, group in groupby(notes, lambda n: beat(n.start)):
        group = list(group)
        solo = len(group) == 1 and group[0].kind == "tap" and t > busy
        rows.append((t, group[0].token[0] if solo else None))
        busy = max(busy, *(beat(n.end) for n in group))
    for i, (t, key) in enumerate(rows):
        if not key or i < 3 or rows[i - 1][1] == key:
            continue
        step = t - rows[i - 1][0]
        if not 0.067 < step <= 0.125 or rows[i - 2][1] != key:
            continue
        end = i
        while end < len(rows) and rows[end][1] == key:
            end += 1
        if (
            end - i < 3
            or (end - i) % 2 == 0
            or end + 1 >= len(rows)
            or rows[end + 1][1] != key
            or any(
                abs(rows[j][0] - t - (j - i) * step) > 1e-5 for j in range(i + 1, end)
            )
        ):
            continue
        lo, hi = i, end - 1
        for direction in (-1, 1):
            k = lo if direction < 0 else hi
            while 0 <= k + direction < len(rows):
                stamp, tap = rows[k + direction]
                if (
                    tap is None
                    or abs(abs(stamp - rows[k][0]) - step) > 1e-5
                    or ((k + direction - i) % 2 == 0 and tap != key)
                ):
                    break
                k += direction
            if direction < 0:
                lo = k
            else:
                hi = k
        if lo <= i - 3 and hi >= end + 1:
            yield rows[lo : hi + 1]


def alternation(notes, bridges=None, interval=DEFAULT_ALTERNATION_MS / 1000):
    """Cost of playing successive taps with the same hand."""
    links = {}
    for a, b, c, repeat in turns(notes, interval):
        for before, after in ((a, b), (b, c)):
            t = beat(after.start)
            weight = 32 if repeat else 8
            if t not in links or links[t][1] < weight:
                links[t] = (beat(before.start), weight)
    for group in trill_bridges(notes) if bridges is None else bridges:
        for (a, _), (b, _) in pairwise(group):
            links[b] = (a, 120)
    return links


def shift(note, delay):
    """Map the *complete* original geometry into a shorter stroke ending on time."""
    if not delay:
        return note
    if note.kind not in RAILS or not 0 < delay < note.end - note.start:
        raise ValueError("Invalid slide delay")
    length = sum(abs(a[1] - b[1]) for a, b in pairwise(note.path))
    duration = note.end - note.start
    span = duration - delay
    # Ease into and out of longer strokes. Reduce the easing weight first
    # when a compressed rail leaves little speed margin.
    ease = max(0, min(0.78, (span - 0.12) * 4, (16 * span / length - 1) / 0.65))
    # A tiny transfer from a nearby touch should leave most of the
    # original constant speed intact, especially on a long circular arc.
    ease *= min(1, 4 * delay / duration)
    launch = note.start + delay
    # At a very short outer arc the preceding A touch is radial. Blend
    # into the tangent over the first 5% of the stroke, then coast. This
    # spends at most one 240 Hz interval on acceleration and never raises
    # the cruise speed past the short-stroke budget.
    speed = length / span
    if (
        note.kind == "slide"
        and span < 1 / 12
        and 25 < speed < 37
        and len(note.path) > 2
        and all(abs(abs(z) - 1) < 1e-5 for _, z in note.path)
    ):
        ramp = min(0.05, 2 * (1 - speed / 37))
        area = 1 - ramp / 2
        # Invert integrated velocity to retime the original vertices.
        path = [(launch, note.path[0][1])]
        for t, z in note.path[1:-1]:
            x = area * (t - note.start) / duration
            u = sqrt(2 * ramp * x) if x < ramp / 2 else x + ramp / 2
            path.append((launch + span * u, z))
        path.append(note.path[-1])
        return replace(note, path=path)
    if not ease:
        return replace(
            note,
            path=[(t + (note.end - t) * delay / duration, z) for t, z in note.path],
        )

    def progress(u):
        v = u - 0.16 * u * (1 - u)
        return u + ease * (v * v * (3 - 2 * v) - u)

    def inverse(s):
        lo, hi = 0.0, 1.0
        for _ in range(32):
            mid = (lo + hi) / 2
            if progress(mid) < s:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    # Preserve the exact original vertices (especially corners) and add
    # temporal samples only along the same path between those vertices.
    count = ceil(span * 120)
    path = [(launch, note.path[0][1]), (note.end, note.path[-1][1])]
    for t, z in note.path[1:-1]:
        path.append((launch + span * inverse((t - note.start) / duration), z))
    for i in range(1, count):
        path.append(
            (
                launch + span * i / count,
                note.at(note.start + duration * progress(i / count)),
            )
        )
    return replace(note, path=sorted(path, key=lambda p: p[0]))


def opening_chord(group, notes):
    """Keep a dense sensor row intact while selecting its carrying rails.

    Rows may be written as a chord or staggered within one frame.
    When the row cannot travel with both strokes, keep the option of
    taking it before the pair. Never claim only one of its sensors.
    """
    if len(group) != 2 or any(n.kind != "slide" for n in group):
        return ()
    a, b = group
    if abs(a.start - b.start) > 1e-6 or abs(a.end - b.end) > 1e-6:
        return ()
    limit = min(0.050, 0.25 * (a.end - a.start))
    row = [
        n
        for n in notes
        if a.start + 1e-6 < n.start < a.start + limit and n.kind == "touch"
    ]
    if len(row) >= 4 and max(n.start for n in row) - min(n.start for n in row) < 1 / 60:
        return row
    return ()


def across_fan(rails, strikes):
    """Five simultaneous A/B/C/B/A sensors straddling a WiFi launch."""
    if len(rails) != 2 or any(q.kind != "wifi" for q in rails):
        return ()
    a, b = rails
    axis = a.path[0][1]
    if (
        a.head != b.head
        or a.token != b.token
        or abs(axis.imag) < 0.85
        or a.end - a.start < 0.115
    ):
        return ()
    row = [n for n in strikes if beat(n.start) == beat(a.start)]
    if len(row) != 5 or any(n.kind != "touch" for n in row):
        return ()
    radii = [RADII["A"], RADII["B"], 0, -RADII["B"], -RADII["A"]]
    if all(any(abs(n.path[0][1] - axis * r) < 1e-5 for n in row) for r in radii):
        return row
    return ()


def windows(notes, mode):
    """Enumerate alternative hand launches only near competing contacts.

    Coupled rails, in particular both sides of a WiFi, use the same offset.
    Finish times, relative segment lengths and vertex order are invariant.
    Stop before the next launch, so these small local searches never overlap.
    """
    if mode == "follow":
        return {}
    launches = {}
    strikes = []
    for n in notes:
        if n.kind == "wifi" and not n.lane:
            continue
        if n.kind in RAILS:
            launches.setdefault(beat(n.start), []).append(n)
        else:
            strikes.append(n)
    variants = {}
    stamps = list(launches)
    for t, next_t in pairwise([*stamps, float("inf")]):
        group = launches[t]
        # Simai waits written to four decimal places can launch one
        # branch a few microseconds before the matching two-key press.
        # Offer that press as an exact common launch. Do not retime
        # either chart rail or move the other branch past its own key.
        if (
            0 < next_t - t <= 0.0000501
            and len(group) == len(launches[next_t]) == 1
            and "##" in group[0].token
            and all(
                q.kind == "slide"
                and q.end - q.start < 1.9
                and any(
                    s.kind in ("star", "tap")
                    and beat(s.start) == next_t
                    and abs(s.path[0][1] - q.path[0][1]) < 1e-6
                    for s in strikes
                )
                for q in (group[0], launches[next_t][0])
            )
        ):
            variants[t] = [beat(next_t - t)]
            continue
        chord = opening_chord(group, strikes)
        diameter = across_fan(group, strikes)
        limit = next_t - t - 0.001
        for n in group:
            span = n.end - n.start
            length = sum(abs(a[1] - b[1]) for a, b in pairwise(n.path))
            # Don't turn a long rail into an instantaneous end touch, or
            # accelerate an already very fast rail beyond the speed budget.
            budget = min(37, max(16, 1.3 * length / span))
            # A slow star can be left until the intervening trill is played.
            # Reserve a minimum stroke duration even for a very short chord.
            minimum = max(min(0.22, 0.52 * span), 0.065, length / budget)
            if chord or diameter:
                # Allow an ordinary rapid sweep after taking the chord.
                # Preserve at least 65 ms and the existing hard speed cap.
                minimum = min(minimum, max(0.065, length / 37))
            limit = min(limit, span - minimum)
        if limit < 0.012:
            continue
        nearby = [n for n in strikes if t - 0.000001 <= n.start < t + limit + 0.000001]
        if not nearby:
            # If the incoming hand finishes away from both branches, a
            # shared head does not magically supply a second hand at launch.
            # Offer a short transfer, within the same stroke speed budget.
            if len(group) == 2:
                release = max(
                    (
                        min(abs(q.path[-1][1] - r.path[0][1]) for r in group)
                        for q in notes
                        if q.start < t - 1e-6
                        and abs(q.end - t) < 1e-6
                        and (q.kind != "wifi" or q.lane)
                    ),
                    default=None,
                )
                if release is not None and release > 1e-5:
                    variants[t] = [round(min(limit, max(0.024, release / 18)), 7)]
                elif (
                    release is not None
                    and group[0].kind == group[1].kind == "slide"
                    and group[0].head == group[1].head
                    # An arc and a Bezier can reconstruct the same
                    # numbered button a few ulps apart.
                    and abs(group[0].path[0][1] - group[1].path[0][1]) < 1e-6
                ):
                    # A previous slide may end right on the new shared
                    # head. One palm stays on that key through the wait.
                    # Let the arriving hand move to the outside of the fork.
                    variants[t] = [beat(min(limit, 0.075))]
            # Explicit decimal waits can put the next stroke a few
            # microseconds before its predecessor releases the very same
            # key. Offer a short recovery so a single arm can join them.
            if len(group) == 1 and any(
                q.kind == "slide"
                and q.start < t
                and 1e-6 < q.end - t < 0.001
                and abs(q.path[-1][1] - group[0].path[0][1]) < 1e-6
                for q in notes
            ):
                variants[t] = [round(min(0.018, limit), 7)]
            continue
        occupied = any(n.start < t - 1e-6 and n.end > t + 1e-6 for n in notes)
        if (
            not occupied
            and len(group) == 1
            and all(n.kind == "touch" for n in nearby)
            and all(b.start - a.start > 0.30 for a, b in pairwise(nearby))
        ):
            # A free hand has time for the isolated touches. Do not hold
            # up an entire revolution for them.
            continue
        if all(n.kind == "touch" and beat(n.start) == t for n in nearby):
            if diameter:
                # The far glove must come back from the opposite radius
                # before both hands can open out from the common key.
                variants[t] = [beat(min(0.050, limit))]
                continue
            # A touch on the two starting A pads and their shared edge
            # feeds directly into the double slide. Allow just enough time
            # for the second 60 Hz exposure, never a separate waiting pose.
            if len(group) == 2 and all(
                any(
                    abs(q.path[0][1] - rail.path[0][1] * RADII["A"]) < 1e-5
                    for q in nearby
                )
                for rail in group
            ):
                next_frame = ceil(t * 60) / 60 - t
                # Leave room for the radial transfer after the last
                # displayed A contact. A nearly coincident launch can
                # otherwise hide a large sub-frame velocity spike.
                rate = min(
                    31,
                    max(
                        16,
                        1.30
                        * min(
                            sum(abs(x - y) for (_, x), (_, y) in pairwise(n.path))
                            / (n.end - n.start)
                            for n in group
                        ),
                    ),
                )
                transfer = 0.60 * (1 - RADII["A"]) / rate
                variants[t] = [round(min(limit, max(0.0125, next_frame + transfer)), 7)]
                continue
            limit = min(limit, 0.04)
        offsets = {min(0.04, limit), limit}
        # Bound the number of replays for a very slow star. Include the
        # last competing tap: it can coincide with the stroke origin.
        for strike in nearby[-3:]:
            wait = strike.start - t
            if wait > 0.012:
                offsets.add(wait)
                offsets.add(min(limit, wait + 0.068))
        variants[t] = sorted({round(x, 7) for x in offsets})
    return variants


def clearing_paths(notes, timing):
    """Only overridden rows of the chart. Geometry and eased clock stay in Python."""
    delays = dict(timing)
    return {
        str(i): shift(n, delays[beat(n.start)]).export()["path"]
        for i, n in enumerate(notes)
        if n.kind in RAILS and beat(n.start) in delays
    }


def meeting(rails):
    """A unique shared vertex on synchronized, mirrored outer arcs.

    At this instant either palm can continue along the other branch. A
    spatial crossing at two different times, a near miss or a common end
    is insufficient. WiFi and ordinary straight/chained rails stay intact.
    """
    if len(rails) != 2 or any(n.kind != "slide" for n in rails):
        return None
    a, b = rails
    if (
        abs(a.start - b.start) > 1e-7
        or abs(a.end - b.end) > 1e-7
        or a.path[0][1].real * a.path[-1][1].real >= 0
        or len(a.path) != len(b.path)
    ):
        return None
    shared = []
    for (t, z), (u, w) in zip(a.path, b.path):
        if (
            abs(t - u) > 1e-7
            or abs(z + w.conjugate()) > 1e-6
            or abs(abs(z) - 1) > 0.001
        ):
            return None
        if abs(z - w) < 1e-7:
            shared.append(t)
    if len(shared) != 1 or not a.start < shared[0] < a.end:
        return None
    return shared[0]


def stay_on_side(group):
    """Keep the *pair* of contacts unchanged at every instant."""
    rails = [n for n in group if n.kind in RAILS]
    at = meeting(rails)
    if at is None:
        return group
    result = []
    for n in group:
        if n.kind not in RAILS:
            result.append(n)
            continue
        other = rails[1] if n is rails[0] else rails[0]
        path = [(t, z) for t, z in n.path if t < at - 1e-7]
        path.append((at, n.at(at)))
        path.extend((t, z) for t, z in other.path if t > at + 1e-7)
        result.append(replace(n, path=path))
    return result
