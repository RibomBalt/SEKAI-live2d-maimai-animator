"""Single-hand strokes through neighbouring touch sensors."""

from cmath import phase, rect
from dataclasses import dataclass
from itertools import groupby, permutations
from math import ceil

from .chart import Note
from .geometry import STEP
from .grips import Grip, layouts
from .phrasing import beat


@dataclass(frozen=True)
class TouchStroke:
    guide: Note
    sensors: tuple[Note, ...]
    grips: tuple[Grip | None, ...] = ()


def sections(group, radius):
    """Pair a B and its nearest E only when the whole chord fits two palms."""
    if not all(n.kind == "touch" for n in group):
        return []
    edge = [n for n in group if n.token.startswith("E")]
    inner = [n for n in group if n.token.startswith("B")]
    if len(group) == len(edge) == 1:
        return [(edge[0],)]
    if (
        len(group) != 2 * len(edge)
        or len(edge) != len(inner)
        or len(edge) not in (1, 2)
    ):
        return []
    for order in permutations(inner):
        pairs = list(zip(edge, order))
        # Half the separation must fit between palm centre and the
        # extended edge of the hand. Actual coverage uses rendered alpha.
        if all(abs(a.path[0][1] - b.path[0][1]) * radius <= 100 for a, b in pairs):
            return pairs
    return []


def midpoint(row):
    return sum(n.path[0][1] for n in row) / len(row)


def palm_offset(side, offset, radius):
    """Mirror the measured pad-to-vertex offset without bending the sweep."""
    x, y = offset
    return complex(x if side else -x, -y) / radius


def circle(run):
    """Fill each 45 degree interval at constant radius and angular speed."""
    if len(run) < 4:
        return None
    a, b = run[:2]
    dt = b[0].start - a[0].start
    if not 0.025 < dt < 0.16:
        return None
    rate = phase(b[0].path[0][1] / a[0].path[0][1])
    if abs(abs(rate) - STEP) > 1e-5:
        return None
    # A single E can lead directly into a double row. Take the same
    # radius and phase from the first pair, even on the pickup.
    origin = midpoint(b) * rect(1, -rate)
    if len(a) != 1 and abs(midpoint(a) - origin) > 1e-6:
        return None
    path = []
    sensors = []
    for i, row in enumerate(run):
        t = row[0].start
        z = origin * rect(1, rate * i)
        if i and (abs(t - a[0].start - dt * i) > 1e-6 or abs(midpoint(row) - z) > 1e-6):
            break
        if i:
            steps = ceil(dt * 240)
            for k in range(1, steps):
                u = i - 1 + k / steps
                path.append((a[0].start + dt * u, origin * rect(1, rate * u)))
        path.append((t, z))
        sensors.extend(row)
    if len(sensors) < 4 or path[-1][0] - path[0][0] < 3 * dt - 1e-6:
        return None
    return TouchStroke(
        Note(
            "wide_arc" if len(b) == 2 else "touch_arc", a[0].token, "", path, a[0].start
        ),
        tuple(sensors),
    )


def touch_strokes(notes, radius, *, hand_scale=None):
    """Recognize a run from geometry and timing, never the song name."""
    if hand_scale:
        holds = sorted(
            (n for n in notes if n.kind == "touch-hold" and n.start < n.end),
            key=lambda n: (beat(n.end), n.start),
        )
        for _, group in groupby(holds, key=lambda n: beat(n.end)):
            for sensors, grips in layouts(list(group), radius, hand_scale):
                if grips:
                    first = sensors[0]
                    z = midpoint(sensors)
                    yield TouchStroke(
                        Note(
                            "touch-hold",
                            first.token,
                            "",
                            [(first.start, z), (first.end, z)],
                            first.head,
                        ),
                        sensors,
                        grips,
                    )
    rows = []
    for _, group in groupby(
        sorted(notes, key=lambda n: n.start), lambda n: beat(n.start)
    ):
        row = list(group)
        rails = [
            n
            for n in row
            if n.kind in ("slide", "wifi") and (n.kind == "slide" or n.lane)
        ]
        if len(rails) == 1 and len(row) == 3:
            # A single palm can take a B/E pair even when the other palm
            # starts a slide at the very same instant.
            row = [n for n in row if n is not rails[0]]
        rows.append(sections(row, radius))
    i = 0
    while i < len(rows):
        j = i
        while j < len(rows) and len(rows[j]) == 1:
            j += 1
        if (arc := circle([parts[0] for parts in rows[i:j]])) is not None:
            yield arc
            i += len({beat(n.start) for n in arc.sensors})
            continue
        for pair in rows[i]:
            if len(pair) == 2:
                t = pair[0].start
                yield TouchStroke(
                    Note("touch_pad", pair[0].token, "", [(t, midpoint(pair))], t), pair
                )
        i += 1


def touch_jobs(notes, radius, *, sources=None, hand_scale=None, grips=None):
    strokes = list(touch_strokes(notes, radius, hand_scale=hand_scale))
    if grips is not None:
        grips.update({id(s.guide): s.grips for s in strokes if s.grips})
    if sources is not None:
        for stroke in strokes:
            sources[id(stroke.guide)] = tuple(
                i for n in stroke.sensors for i in sources[id(n)]
            )
    covered = {id(n) for stroke in strokes for n in stroke.sensors}
    return sorted(
        [n for n in notes if id(n) not in covered] + [s.guide for s in strokes],
        key=lambda n: beat(n.start),
    )
