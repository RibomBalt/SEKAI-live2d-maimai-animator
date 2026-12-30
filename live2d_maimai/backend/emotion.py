"""Read phrase effort and recovery without driving any joint or eye target."""

from bisect import bisect_left, bisect_right
from math import log2, sqrt

from .articulation import Linear, ease, smooth
from .dynamics import pulse
from .phrasing import beat


def rhythm_changes(notes):
    """Compare adjacent onset intervals, counting each chord only once.

    A fast, regular trill is dense but rhythmically simple. A change
    between triplets and sixteenths is distinct even at the same density.
    An isolated onset after a long pause is not a complex rhythm.
    """
    times = sorted({beat(n.start) for n in notes if n.kind not in ("slide", "wifi")})
    changes = []
    for a, b, c in zip(times, times[1:], times[2:]):
        short, long = sorted((b - a, c - b))
        if short < 0.025 or long > 0.56:
            continue
        size = ease((log2(long / short) - 0.06) / 0.78)
        if size:
            changes.append((b, size))
    return changes


def workload(stage, notes, paths, weights):
    """RMS mix at 30 Hz. No artist, BPM or difficulty-specific thresholds."""
    if not notes:
        return [r[4] for r in stage]
    times = [r[0] for r in stage]
    rhythm = [0.0] * len(stage)
    for t, change in rhythm_changes(notes):
        a = bisect_left(times, t - 0.53)
        b = bisect_right(times, t + 0.41)
        for i in range(a, b):
            rhythm[i] += 0.54 * change * pulse(times[i] - t, 0.53, 0.41)
    # Include the start of the moving rail, sustained holds and overlapping
    # strokes. Count the heads separately from their later slide launches.
    starts = sorted(n.start for n in notes)
    ends = sorted(n.end for n in notes)
    hands = [Linear(path) for path in paths]
    previous = [hand(times[0]) for hand in hands]
    raw = []
    factors = (weights.density, weights.rhythm, weights.coordination, weights.travel)
    total = sum(factors)
    for t, row, pattern in zip(times, stage, rhythm):
        active = bisect_right(starts, t + 0.052) - bisect_left(ends, t - 0.028)
        coordination = min(1, max(0, (active - 1) * 0.8))
        positions = [hand(t) for hand in hands]
        # Combined travel in ring radii per second, saturated at a fast run.
        speed = 30 * sum(abs(x - y) for x, y in zip(positions, previous))
        previous = positions
        features = (row[4], min(1, pattern), coordination, min(1, speed / 10))
        raw.append(sqrt(sum(w * v * v for w, v in zip(factors, features)) / total))
    return raw


def releases(effort, gap):
    """Reserve the largest smiles for a real pause following a busy passage."""
    n = len(effort)
    candidates = []
    for i in range(28, n - 24):
        before = sum(effort[i - 28 : i - 7]) / 21
        after = sum(effort[i + 5 : i + 24]) / 19
        drop = before - after
        if before < 0.53 or after > 0.51 or drop < 0.24:
            continue
        candidates.append((drop, i))
    # Prefer the strongest release in a phrase, not the first smaller one.
    taken = []
    relief = [0.0] * n
    for size, i in sorted(candidates, reverse=True):
        if any(abs(i - j) < gap * 30 for j in taken):
            continue
        taken.append(i)
        peak = 0.50 + 0.50 * ease((size - 0.24) / 0.36)
        for j in range(i, min(n, i + 57)):
            relief[j] = peak * pulse((j - i - 17) / 30, 0.48, 1.26)
    return relief


def smile_track(stage, style, notes, paths):
    """Ease into focus as demand rises and relax through a closed smile."""
    fast = smooth(workload(stage, notes, paths, style.weights), 12)
    baseline = smooth(fast, 50)
    relief = releases(fast, style.smile_gap_s)
    tension = []
    for level, local in zip(fast, baseline):
        rise = ease((level - local + 0.04) / 0.19)
        # A lighter phrase can still draw the eyebrows in slightly when
        # a new pattern starts. Only sustained high demand loses the smile.
        mild = 0.24 * ease((level - 0.19) / 0.33) * rise
        strong = ease((level - 0.52) / 0.26) * (0.22 + 0.78 * rise)
        tension.append(max(mild, strong))
    focus = smooth(tension, 17)
    for i, (effort, f, r) in enumerate(zip(fast, focus, relief)):
        # A gap on both sides lets brows and lips settle independently.
        bridge = max(relief[max(0, i - 11) : i + 12])
        yield effort, f * (1 - ease(bridge / 0.33)), r
