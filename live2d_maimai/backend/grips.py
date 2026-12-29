"""Fit simultaneous TOUCH and TOUCH-HOLD sensors to the stable regions of one glove."""

from cmath import rect
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import combinations, product
from math import ceil, radians, sqrt


@dataclass(frozen=True, slots=True)
class Roll:
    anchor: complex
    destination: complex
    angle: float
    side: int

    def progress(self, a, b, t):
        start, stop = max(a + 0.035, b - 0.43), b - 0.022
        u = min(1, max(0, (t - start) / (stop - start)))
        return u * u * (3 - 2 * u)


@dataclass(frozen=True, slots=True)
class Grip:
    center: complex
    angle: float
    # Signed distance to the closest conservative pad, in canvas pixels.
    gap: float
    join: tuple[float, complex] | None = None
    roll: Roll | None = None
    # An opening chord may stop constraining the bearing before release.
    aim_until: float | None = None

    def heading(self, a, b, t):
        if not self.roll:
            return self.angle
        return self.angle + (self.roll.angle - self.angle) * self.roll.progress(a, b, t)

    def path(self, guide):
        """Roll from a single held sensor onto the next without releasing."""
        if guide.kind in {"touch_sweep", "touch_group"}:
            return guide
        a, b = guide.start, guide.end
        if a == b:
            return replace(guide, path=[(a, self.center)])
        if roll := self.roll:
            # Interpolate where the held point lies *on the glove*. A
            # straight line in screen space can lift it out of the palm
            # halfway through a quarter-turn.
            def direction(angle):
                return rect(1, radians(angle) * (1 - 2 * roll.side))

            start = (self.center - roll.anchor) / direction(self.angle)
            end = (roll.destination - roll.anchor) / direction(roll.angle)
            begin = max(a, b - 0.43)
            steps = ceil((b - begin) * 120)
            path = [(a, self.center)] if begin > a else []
            for i in range(steps + 1):
                t = begin + (b - begin) * i / steps
                local = start + (end - start) * roll.progress(a, b, t)
                path.append((t, roll.anchor + direction(self.heading(a, b, t)) * local))
            return replace(guide, path=path)
        if not self.join:
            return replace(guide, path=[(a, self.center), (b, self.center)])
        t, z = self.join
        begin = max(a, t - 0.25)
        path = [(a, z)]
        if begin > a:
            path.append((begin, z))
        for k in range(1, 31):
            u = k / 30
            path.append(
                (begin + u * (t - begin), z + (self.center - z) * u * u * (3 - 2 * u))
            )
        path.append((b, self.center))
        return replace(guide, path=path)


@lru_cache(maxsize=512)
def fit(points, side, radius, hand_scale):
    """Use two extreme sensors to place a palm, then test every sensor."""
    from .palms import PADS

    sign = -1 if side else 1
    pts = [complex(z.real * sign, z.imag) * radius for z in points]
    center = sum(pts) / len(pts)
    a, b = max(combinations(pts, 2), key=lambda pair: abs(pair[0] - pair[1]))
    scale = hand_scale / 1830
    if abs(a - b) > 197 * scale + 38:
        return None
    # Favour a lowered elbow under the contact, especially for a grip
    # above the shoulder. A few more pixels inside a pad are not worth
    # turning the arm horizontal. Both hands use mirrored coordinates.
    high = min(1, max(0, (200 - center.imag) / 200))
    outside = min(1, max(-1, -center.real / 200))
    preferred = -49 - 31 * high - 15 * outside
    best = None
    for angle in range(-120, 26, 5):
        w = rect(scale, radians(angle))
        pads = [(w * p, r * scale) for p, r in PADS]
        for (i, r), (j, s) in product(pads, repeat=2):
            u, v = a - i, b - j
            d = abs(v - u)
            # Leave five pixels within the 24 px limit for rig and
            # texture variation. The replay uses the actual alpha mask.
            if d > r + s + 38:
                continue
            c = u + (v - u) * min(1, max(0, 0.5 + 0.5 * (r - s) / max(1e-5, d)))
            gap = max(min(abs(z - c - p) - pad for p, pad in pads) for z in pts)
            if gap > 19:
                continue
            score = (
                max(-6, gap)
                + 0.25 * max(0, gap - 10) ** 2
                + 0.008 * (angle - preferred) ** 2
                + 0.065 * max(0, -103 - angle) ** 2
                + 0.001 * abs(c - center) ** 2
            )
            if not best or score < best[0]:
                best = score, Grip(complex(c.real * sign, c.imag) / radius, angle, gap)
    return best[1] if best else None


@lru_cache(maxsize=128)
def short_sweep(points, scale, limit=185):
    """Find a short straight stroke meeting every pad, in R-hand coordinates.

    Project the inscribed circles of the glove onto a candidate line. Each
    sensor allows a union of intervals on that line. The first interval
    to expire bounds the start. Stop as soon as every sensor is reached.
    """
    from .palms import PADS

    center = sum(points) / len(points)
    preferred = -56 if center.imag > 0 else -90
    best = None
    for angle in range(-105, 16, 5):
        glove = [(z * rect(scale, radians(angle)), r * scale + 12) for z, r in PADS]
        for aim in range(0, 180, 10):
            unit = rect(1, radians(aim))
            targets = [z * unit.conjugate() for z in points]
            pads = [(z * unit.conjugate(), r) for z, r in glove]
            bias = (center * unit.conjugate()).imag - sum(
                p.imag for p, _ in pads
            ) / len(pads)
            for j in range(-10, 11):
                offset = bias + j * 7
                spans = []
                for z in targets:
                    choices = []
                    for p, r in pads:
                        dy = z.imag - offset - p.imag
                        if abs(dy) <= r:
                            x = z.real - p.real
                            dx = sqrt(r * r - dy * dy)
                            choices.append((x - dx, x + dx))
                    if not choices:
                        break
                    spans.append(choices)
                else:
                    a = min(max(end for _, end in s) for s in spans)
                    b = max(min(start for start, end in s if end >= a) for s in spans)
                    cost = b - a + 0.016 * (angle - preferred) ** 2
                    if 1 < b - a < limit and (best is None or cost < best[0]):
                        x, y = (complex(v, offset) * unit for v in (a, b))
                        if x.real > y.real:
                            x, y = y, x
                        best = cost, (x, y, angle)
    return best[1] if best else None


def layouts(row, radius, hand_scale):
    """Prefer a free hand, then the most compact feasible two-palm split."""
    if not 3 <= len(row) <= 8:
        return []
    groups = []
    for j in range(len(row), 0, -1):
        for rest in combinations(range(1, len(row)), j - 1):
            ids = (0, *rest)
            cost = 0
            layout = []
            for subset in (ids, tuple(i for i in range(len(row)) if i not in ids)):
                if not subset:
                    continue
                notes = tuple(row[i] for i in subset)
                points = tuple(n.path[0][1] for n in notes)
                poses = ()
                if len(notes) > 1:
                    poses = tuple(fit(points, h, radius, hand_scale) for h in (0, 1))
                    if len(notes) == 2 and notes[1].start - notes[0].start > 0.1:
                        poses = tuple(
                            replace(p, join=(notes[1].start, points[0])) if p else None
                            for p in poses
                        )
                    if not any(poses):
                        break
                    cost += max(abs(z - u) * radius for z, u in combinations(points, 2))
                layout.append((notes, poses))
            else:
                if len(layout) == 1:
                    return layout
                if all(
                    not poses or poses[h] for h, (_, poses) in enumerate(layout)
                ) or all(
                    not poses or poses[1 - h] for h, (_, poses) in enumerate(layout)
                ):
                    groups.append((cost, layout))
    return min(groups, key=lambda v: v[0])[1] if groups else []
