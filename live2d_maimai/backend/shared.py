"""Find slide branches that can keep one continuous contact on the glass."""

from collections import defaultdict
from dataclasses import replace

from .phrasing import RAILS, beat


def synchronous(group):
    return len({(beat(n.start), beat(n.end)) for n in group}) == 1


def compatible(a, b, radius):
    """Bound the *whole* simultaneous segment, not just its endpoints.

    Relative position is affine between consecutive knots from either
    polyline. Its maximum norm is attained on that union of knots. Require
    near coincidence at asynchronous joins, where averaging could jump.
    """
    lo, hi = max(a.start, b.start), min(a.end, b.end)
    if hi - lo < 0.30 * min(n.end - n.start for n in (a, b)):
        return False
    limit = 100 if synchronous((a, b)) else 6
    return all(
        abs(z - other.at(t)) * radius <= limit
        for n, other in ((a, b), (b, a))
        for t, z in n.path
        if lo <= t <= hi
    )


def bundles(notes, radius):
    """Group only mutually compatible branches with unambiguous launches."""
    launches = defaultdict(list)
    for n in notes:
        if n.kind in RAILS:
            launches[beat(n.start)].append(n)
    groups = []
    active = []
    for n in sorted((n for n in notes if n.kind == "slide"), key=lambda n: n.start):
        active = [g for g in active if all(q.end > n.start for q in g)]
        for group in active:
            if all(compatible(q, n, radius) for q in group):
                group.append(n)
                break
        else:
            groups.append([n])
            active.append(groups[-1])
    for group in groups:
        if len(group) < 2:
            continue
        ids = {id(n) for n in group}
        if any(id(r) not in ids for n in group for r in launches[beat(n.start)]):
            continue
        if len(group) > 2 and synchronous(group):
            # A pairwise bound alone does not bound deviation from the mean.
            center = guide(group)
            if any(
                abs(q.at(t) - z) * radius > 50 for t, z in center.path for q in group
            ):
                continue
        yield tuple(group)


def guide(group):
    """One uninterrupted drive, including all asynchronous joins and tails."""
    n = group[0]
    times = sorted({t for r in group for t, _ in r.path})
    if synchronous(group):
        path = [(t, sum(q.at(t) for q in group) / len(group)) for t in times]
    else:
        # Follow the longest available rail until a branch extends the
        # stroke. Include every branch endpoint as a motion sample.
        path = [
            (
                t,
                max(
                    (q for q in group if q.start <= t <= q.end), key=lambda q: q.end
                ).at(t),
            )
            for t in times
        ]
    return replace(n, path=path)


def compress(note, delay):
    """Use one affine clock for all members to preserve their separation."""
    scale = 1 - delay / (note.end - note.start)
    path = [(note.end - (note.end - t) * scale, z) for t, z in note.path]
    return replace(note, path=path)
