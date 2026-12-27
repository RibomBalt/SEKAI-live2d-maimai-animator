"""Diagnostics on projected 60 Hz joints. These do not decide note hits."""

from collections import defaultdict
from itertools import pairwise
from math import atan2, ceil, degrees, floor

from .contact_states import active_intervals
from .phrasing import RAILS


def frames(a, b):
    return range(ceil(60 * a), floor(60 * b) + 1)


def dot(a, b):
    return (a.conjugate() * b).real


def gap(a, b, point):
    edge = b - a
    along = min(1, max(0, dot(point - a, edge) / max(1e-16, dot(edge, edge))))
    return abs(a + edge * along - point)


def distance(a, b, c, d):
    """Euclidean distance between closed 2D segments, including point arms."""
    u, v = b - a, d - c
    cross = (u.conjugate() * v).imag
    if abs(cross) > 1e-10:
        s = ((c - a).conjugate() * v).imag / cross
        t = ((c - a).conjugate() * u).imag / cross
        if 0 <= s <= 1 and 0 <= t <= 1:
            return 0
    return min(gap(a, b, c), gap(a, b, d), gap(c, d, a), gap(c, d, b))


def joints(row):
    x, y, u, v, a, b = row
    return complex(x, y), complex(u, v), complex(a, b)


def arm_gap(right, left):
    """Closest upper- or forearm bone across sides. No inferred cloth depth."""
    return min(
        distance(a, b, c, d)
        for a, b in pairwise(joints(right))
        for c, d in pairwise(joints(left))
    )


def measure(records, poses):
    if not poses:
        return {}
    rails = defaultdict(dict)
    holds = []
    for idx, hit in enumerate(records):
        if hit["kind"] in RAILS:
            for h, a, b in active_intervals(hit):
                for k in frames(a, b):
                    rails[k][h] = idx
        elif hit["kind"] in ("hold", "touch-hold"):
            h = "RL".index(hit["hand"])
            angles, steps = [], []
            end = hit.get("release", hit["end"])
            arm = [joints(poses[k / 60][h]) for k in frames(hit["start"], end)]
            for (_, e, w), (_, f, v) in pairwise(arm):
                change = (w - e).conjugate() * (v - f)
                angles.append(abs(degrees(atan2(change.imag, change.real))))
                steps.append(abs(f - e))
            if steps:
                holds.append(
                    {
                        "token": hit["token"],
                        "hand": hit["hand"],
                        "start": hit["start"],
                        "end": end,
                        "frames": len(arm),
                        "turn_deg": sum(angles),
                        "peak_turn_deg": max(angles),
                        "peak_elbow_step_px": max(steps),
                    }
                )
    groups = defaultdict(list)
    for k, assigned in sorted(rails.items()):
        if len(assigned) != 2:
            continue
        ids = tuple(sorted(assigned.values()))
        groups[ids].append((k / 60, arm_gap(*poses[k / 60])))
    pairs = []
    for ids, rows in groups.items():
        time, closest = min(rows, key=lambda p: p[1])
        pairs.append(
            {
                "tokens": [records[i]["token"] for i in ids],
                "start": rows[0][0],
                "end": rows[-1][0],
                "frames": len(rows),
                "closest_s": time,
                "min_axis_distance_px": closest,
                "crossed_frames": sum(d < 1e-6 for _, d in rows),
            }
        )
    return {"holds": holds, "dual_slides": pairs}
