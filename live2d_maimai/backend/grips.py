"""Fit simultaneous TOUCH and TOUCH-HOLD sensors to the stable regions of one glove."""

from cmath import rect
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import combinations, product
from math import radians


@dataclass(frozen=True, slots=True)
class Grip:
    center: complex
    angle: float
    # Signed distance to the closest conservative pad, in canvas pixels.
    gap: float
    join: tuple[float, complex] | None = None

    def path(self, guide):
        """Roll from a single held sensor onto the next without releasing."""
        a, b = guide.start, guide.end
        if a == b:
            return replace(guide, path=[(a, self.center)])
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
    preferred = -78 + 63 * min(1, max(0, (center.imag + 40) / 300))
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
                max(-12, gap)
                + 0.0015 * (angle - preferred) ** 2
                + 0.001 * abs(c - center) ** 2
            )
            if not best or score < best[0]:
                best = score, Grip(complex(c.real * sign, c.imag) / radius, angle, gap)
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
