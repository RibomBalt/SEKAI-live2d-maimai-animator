"""Choose the contact marker on an open, palm-facing hand (unit I pose)."""

from bisect import bisect_left, bisect_right
from math import ceil, floor

from .articulation import Linear, ease
from .unit import sample


def grip(track, duration, drive, tasks=(), ready=()):
    """Keep the middle finger planted on buttons. Open for broad contacts.

    The unit model exposes one continuous spread axis. Its lower interval
    transfers the contact between the two calibrated vertices. During a
    normal succession of taps the pressure stays on the finger pad even
    when the hand is temporarily off the glass.
    """
    buttons = [(a, b) for a, b, mode, *_ in track if mode == "tap"]
    touches = [(a, b) for a, b, mode, *_ in track if mode == "touch"]
    count = ceil(duration * 60) + 1
    times = [min(i / 60, duration) for i in range(count)]
    closed = [0.0] * count
    wide = [0.0] * count

    def envelope(a, b, width):
        lo = max(0, floor(60 * (a - width)))
        hi = min(count, ceil(60 * (b + width)) + 1)
        for i in range(lo, hi):
            delta = max(a - times[i], times[i] - b, 0)
            yield i, ease(1 - delta / width)

    def close(a, b, width, gain=1.0):
        for i, w in envelope(a, b, width):
            closed[i] = max(closed[i], gain * w)

    for i, (a, b) in enumerate(buttons):
        close(a - 0.020, b + 0.020, 0.19)
        if i:
            previous = buttons[i - 1][1]
            if a - previous < 0.64:
                close(previous, a, 0.130, ease((0.64 - (a - previous)) / 0.30))
    for a, b in ready:
        close(a, b, 0.14)
    for a, b in touches:
        for i, w in envelope(a, b, 0.150):
            closed[i] *= 1 - w
    for a, b in buttons:
        close(a - 0.018, b + 0.018, 0.086)

    # Cover an array with splayed fingers. A pair of nearby rails uses
    # the narrower calibrated spread to preserve clearance between gloves.
    for q in tasks:
        if q.broad and not q.rail and not q.ownership:
            for i, w in envelope(q.start, q.end, 0.11):
                wide[i] = max(wide[i], w)

    def spread(t):
        return sample(drive.fingers, t) if drive else 0.0

    def ordinary():
        for t, w, fan in zip(times, closed, wide):
            g = spread(t)
            opened = max(-4, g)
            opened += fan * (9.5 - opened)
            held = -9.05 + 0.10 * g
            yield t, opened + (held - opened) * w

    relaxed = Linear(ordinary())
    if not buttons:
        return relaxed

    # During a simultaneous re-strike the old palm guide can already be
    # separating the hands 16 ms after contact. Use a local, faster roll
    # onto the palm, protecting the *next* button and every HOLD sample.
    urgent = set()
    for q in tasks:
        if not (
            q.rail
            or q.sensor_hits
            or q.broad
            or q.grips
            or (q.note and q.note.kind == "wifi")
        ):
            continue
        j = bisect_left(buttons, q.start - 0.10, key=lambda v: v[1])
        while j < len(buttons) and buttons[j][0] <= q.end + 0.10:
            a, b = buttons[j]
            if q.start < a:
                urgent.add((a, -1))
            if q.end > b:
                urgent.add((b, 1))
            j += 1
    if not urgent:
        return relaxed
    modified = dict(zip(relaxed.times, relaxed.values))
    for t, sign in sorted(urgent):
        lo = bisect_left(times, t - 0.125)
        hi = bisect_right(times, t + 0.125)
        grid = {t + sign * k / 120 for k in range(16)}
        grid.update(times[lo:hi])
        for u in grid:
            if u < 0 or u > duration or (u - t) * sign < 0:
                continue
            i = bisect_right(buttons, u, key=lambda v: v[0])
            gap = min(
                u - buttons[i - 1][1] if i else 0.13,
                buttons[i][0] - u if i < len(buttons) else 0.13,
            )
            if gap <= 1e-7:
                modified[u] = min(-8.15, relaxed(u))
                continue
            # A steeper rate on contact, a slower spread afterwards.
            opened = -4 + max(0, spread(u) + 4) * ease((gap - 0.016) / 0.042)
            limit = min(opened, -9.05 + spread(t) * 0.10 + 330 * gap)
            modified[u] = max(modified.get(u, relaxed(u)), limit)
    return Linear(sorted(modified.items()))
