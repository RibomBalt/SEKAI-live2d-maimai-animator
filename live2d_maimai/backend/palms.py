"""Place both unit gloves around coupled rails. No changes to the rail clock."""

from bisect import bisect_left, bisect_right
from cmath import rect
from dataclasses import dataclass, replace
from itertools import pairwise
from math import ceil, radians

from .articulation import Linear, finger_weight
from .hands import paired_rails

# Local pixels at the calibrated hand_scale, x towards the fingertips,
# y towards the thumb. Fit an outer envelope for separating the gloves and
# overlapping discs for contact. Score the hull of each rendered glove.
OUTLINE = (
    -53 - 10j,
    -49 - 21j,
    -24 - 30j,
    85 - 54j,
    126 - 31j,
    142 + 4j,
    142 + 8j,
    122 + 47j,
    41 + 80j,
    -27 + 52j,
    -42 + 36j,
    -53 + 12j,
)
PADS = (
    (-23 + 7j, 30),
    (3 + 12j, 43),
    (30 + 13j, 47),
    (8 + 37j, 20),
    (33 + 59j, 13),
    (40 + 69j, 6),
    # Round the support between thumb and index within the glove's
    # contact allowance. On a flat tangent, an infinitesimal change
    # in wrist angle can flip the supporting point by a finger length.
    *(
        (40 + 69j + (77 - 35j) * u, 6 + 2 * u + 12 * u * (1 - u))
        for u in (k / 6 for k in range(1, 6))
    ),
    (60 - 2j, 39),
    (80 - 4j, 41),
    (85 - 38j, 11),
    (110 + 4j, 29),
    (120 - 17j, 9),
    (117 + 34j, 8),
    (134 + 6j, 5),
)


def dot(a, b):
    return a.real * b.real + a.imag * b.imag


def outline(h, angle, scale):
    w = rect(scale, radians(angle))

    def turn(z):
        p = z * w
        return -p.conjugate() if h else p

    return [turn(v) for v in OUTLINE], [(turn(v), r * scale + 10) for v, r in PADS]


def separating_axis(shapes, d):
    """Closest separating half-plane of the two convex silhouettes."""
    left, right = shapes
    best = -float("inf")
    for chain in shapes:
        for a, b in pairwise([*chain, chain[0]]):
            n = (b - a) * 1j / abs(b - a)
            if dot(d, n) < 0:
                n = -n
            gap = (
                dot(d, n) + min(dot(n, p) for p in right) - max(dot(n, p) for p in left)
            )
            if gap > best:
                best, normal = gap, n
    return normal, 5 - best


def pull(v, pads):
    """Shortest translation bringing a target within a contact disc."""
    best = float("inf")
    for p, r in pads:
        v0 = v - p
        error = abs(v0) - r
        if error <= 0:
            return 0j
        if error < best:
            best = error
            move = v0 * (error / abs(v0))
    return move


def circle(v, u, minimum, target, pads, fallback):
    # Project onto each grip disk clipped by the separating plane
    best = float("inf")
    result = fallback
    for center, r in pads:
        c = target - center
        a = minimum - dot(c, u)
        if a > r:
            continue
        q = v - c
        w = abs(q)
        z = v if w <= r else c + q * (r / w)
        if dot(z, u) < minimum:
            side = dot(q, 1j * u)
            span = max(0, r * r - a * a) ** 0.5
            z = c + u * complex(a, max(-span, min(span, side)))
        cost = abs(z - v)
        if cost < best:
            result, best = z, cost
    return result


def constraints(base, z, angles, scale):
    """Build a small projection for one instant, with fixed arm bearings.

    The separating axis points from hand R to hand L. Reserve the sum of
    the two supports along that axis. The projections on each pad also
    bound how much separation each palm can provide without losing a rail.
    """
    shapes, pads = zip(*(outline(h, a, scale) for h, a in enumerate(angles)))
    n, need = separating_axis(shapes, base[1] - base[0])
    # Adjacent diagonal diameters exchange vertical order at C. The
    # nearest separating edge flips just before that instant, and
    # interpolating the two safe poses would pass through the other
    # glove. Maintain horizontal separation throughout the exchange.
    through_center = (
        max(map(abs, z)) < 96 * scale
        and abs((base[1] - base[0]).imag) < 92 * scale
        and abs(angles[0] - angles[1]) < 20
    )
    if through_center or (
        abs((base[1] - base[0]).imag) < 15 and abs(angles[0] - angles[1]) < 8
    ):
        n = 1 if base[1].real > base[0].real else -1
        need = (
            5
            + max(dot(p, n) for p in shapes[0])
            - min(dot(p, n) for p in shapes[1])
            - dot(n, base[1] - base[0])
        )
    if dot(z[1] - z[0], base[1] - base[0]) < 0:
        z = z[::-1]
    offsets = [q - p for p, q in zip(base, z)]
    cap = [
        max(dot(q - v, u) + r for v, r in discs)
        for q, u, discs in zip(offsets, (-n, n), pads)
    ]
    # The shared end of a split only needs a single palm near it.
    together = abs(z[1] - z[0]) < 145 and abs(abs(offsets[0]) - abs(offsets[1])) > 40

    def project(a, b):
        l, r = offsets
        if together:
            for q in z:
                x = pull(q - base[0] - a, pads[0])
                y = pull(q - base[1] - b, pads[1])
                if abs(x) <= abs(y):
                    a += x
                else:
                    b += y
        else:
            x = a + pull(l - a, pads[0])
            y = b + pull(r - b, pads[1])
            if dot(y - x, n) > need:
                return x, y
            budget = (need - dot(x + y, n)) / 2
            low = min(cap[0], max(need - cap[1], budget))
            a = circle(a, -n, low - 1e-8, l, pads[0], x)
            b = circle(b, n, min(cap[1], need - low) - 1e-8, r, pads[1], y)
        push = n * (max(0, need - dot(n, b - a)) / 2)
        return a - push, b + push

    return project


def fit(points, targets, angles, scale):
    if all(
        abs(z[0] + z[1].conjugate()) < 0.05 and p[0].real < 0
        for p, z in zip(points, targets)
    ):
        return mirrored(points, targets, angles, scale)
    rows = [constraints(p, z, a, scale) for p, z, a in zip(points, targets, angles)]
    shifts = [(0j, 0j)] * len(rows)
    for k in range(26):
        moved = [step(a, b) for (a, b), step in zip(shifts, rows)]
        moved[0] = moved[-1] = (0j, 0j)
        if k == 0 and not any(a or b for a, b in moved):
            return shifts
        # Spread the correction in time, with weak attraction to the
        # original path and a final short projection to maintain clearance.
        blend = 0.43 if k < 22 else 0.18
        shifts = (
            [(0j, 0j)]
            + [
                tuple(
                    (1 - 2 * blend - 0.009) * v + blend * (l + r)
                    for l, v, r in zip(before, mid, after)
                )
                for before, mid, after in zip(moved, moved[1:], moved[2:])
            ]
            + [(0j, 0j)]
        )
    return shifts


def mirrored(points, targets, angles, scale):
    """Keep left/right symmetry through the shared centre at a rail exchange."""
    result = []
    for p, z, a in zip(points, targets, angles):
        y = (a[0] + a[1]) / 2
        shape = outline(0, y, scale)[0]
        margin = max(v.real for v in shape) + 4
        edge = abs(p[0].real)
        distance = abs(z[0].real)
        gap = max(margin - distance, 0)
        sag = max(0, -(rect(scale, radians(y)) * (118 + 35j)).imag)
        u = min(1, max(0, (gap - 38) / 65))
        # Fingertips reach the middle of a steep diameter. At the
        # upper rim the thumb can take over earlier. Blend the depth
        # of the approach while keeping the two hands symmetric.
        upper = min(1, max(0, (-z[0].imag / scale - 205) / 75))
        thumb = min(1, max(0, (-y - 70 + 20 * upper) / 4))
        sag += (7 * scale - sag) * thumb * thumb * (3 - 2 * thumb)
        sag *= u * u * (3 - 2 * u)
        # A fresh strike spreads the fingers wider than a relaxed palm.
        # Reserve space on the high approach, tapering back to the
        # contact envelope before the rails actually meet.
        opening = min(1, max(0, (distance / scale - 5) / 25))
        clearance = min(1, max(0, (-z[0].imag / scale - 140) / 65))
        margin += (
            scale
            * clearance
            * (3 * upper + (10 - 3 * upper) * opening**2 * (3 - 2 * opening))
        )
        # At the lowest crossing the projected forearm points almost
        # through the glass. Its final bearing can be much shallower
        # than the unconstrained one. Reserve the finger length there.
        bottom = min(1, max(0, (z[0].imag / scale - 270) / 45))
        tight = min(1, max(0, (82 - distance / scale) / 52))
        load = bottom * tight
        # The bend can change by 30 degrees when the elbow folds. Blend
        # toward the pad's vertical reach at a neutral -36° approach,
        # so the reconstructed guide stays stable after projection.
        sag += (40 * scale - sag) * load * load * (3 - 2 * load)
        margin += max(0, 140 * scale + 4 - margin) * load
        growth = max(margin - edge, 0) - min(
            max(0, edge - margin), max(0, edge - distance - 72)
        )
        result.append((-growth + 1j * sag, growth + 1j * sag))
    return result


def adjust(guides, passes, headings, radius, hand_scale):
    """Reconstruct the paired guide purely from the two rails and hand directions."""

    first, last = max(q.start for q in guides), min(q.end for q in guides)
    if last - first < 0.01:
        return guides
    # Work on a uniform time base so extra corners in a curved rail
    # cannot change the smoothing weights. Pin both endpoints.
    count = ceil((last - first) * 480)
    times = [first + (last - first) * i / count for i in range(count + 1)]
    points = [tuple(q.at(t) * radius for q in guides) for t in times]
    targets = [tuple(q.at(t) * radius for q in passes) for t in times]
    angles = [tuple(a(t) for a in headings) for t in times]
    scale = hand_scale / 1830
    shifts = fit(points, targets, angles, scale)
    if abs(targets[0][0] - targets[0][1]) < 0.1:
        for h, a in enumerate(headings):
            grip = getattr(a, "grip", None)
            if not grip or grip(first) > -7.99 or abs(points[0][h] - targets[0][h]) > 1:
                continue
            for i, t in enumerate(times):
                w = finger_weight(grip(t))
                if not w and t > first + 0.034:
                    break
                shift = list(shifts[i])
                shift[h] += w * (targets[i][h] - points[i][h] - shift[h])
                shifts[i] = tuple(shift)
    shifts[0] = shifts[-1] = (0j, 0j)

    def move(t, h):
        if t <= first or t >= last:
            return 0j
        pos = count * (t - first) / (last - first)
        k = min(int(pos), count - 1)
        a, b = shifts[k][h], shifts[k + 1][h]
        return (a + (b - a) * (pos - k)) / radius

    return [
        replace(q, path=[(t, z + move(t, h)) for t, z in q.path])
        for h, q in enumerate(guides)
    ]


@dataclass(frozen=True, slots=True)
class Heading:
    axis: Linear
    wrist: Linear
    grip: Linear | None
    replay: bool = False

    def __call__(self, t):
        # After baking, Arm7 stores length and Arm3 stores -9 - bend.
        bend = -9 - self.wrist(t) if self.replay else self.wrist(t)
        return 2.5 * self.axis(t) - 45 + bend


def steer(arms, paths, axes, config, grips=None):
    """Offset palm centers inside their slide interval only, before native IK."""

    headings = [
        Heading(Linear(a[8]), Linear(a[7]), g)
        for a, g in zip(axes, grips or [None, None])
    ]
    for jobs in paired_rails(arms):
        guides = adjust(
            [q.note for q in jobs],
            [q.rail for q in jobs],
            headings,
            config.radius,
            config.cabinet.hand_scale,
        )
        for path, guide in zip(paths, guides):
            a = bisect_right(path, guide.start, key=lambda p: p[0])
            b = bisect_left(path, guide.end, key=lambda p: p[0])
            for j in range(a, b):
                t, _ = path[j]
                path[j] = t, guide.at(t)


def replay_angles(motion, middle=False):
    """Decode unit palm rotations without reading positions or plan metadata."""

    axes = {c["Id"]: c["Segments"] for c in motion["Curves"]}

    def channel(name):
        s = axes[name]
        return Linear(zip(s[::3], s[1::3]))

    return [
        Heading(
            channel(f"ParamArm{hand}8"),
            channel(f"ParamArm{hand}3"),
            channel(f"ParamFinger{hand}") if middle else None,
            replay=True,
        )
        for hand in "RL"
    ]
