"""Anticipation and release on the audio clock.

The planner owns contact times and positions. These signals set the effort
of free travel and drive independent channels before the final arm solve.
"""

from collections import Counter
from dataclasses import dataclass
from math import ceil, cos, floor, pi, tanh

from .articulation import Linear, ease, smooth
from .config import Movement
from .phrasing import beat
from .plan import launch_strike, rim_step, settling


def attacks(arms, notes, movement=None):
    """Mark independent attacks. An uninterrupted wheel has one gesture."""
    movement = movement or Movement()
    starts = Counter(beat(n.start) for n in notes if n.kind in ("star", "tap", "hold"))
    strong = {beat(n.start) for n in notes if "b" in n.flags}
    for tasks in arms:
        for i, q in enumerate(tasks):
            q.attack = 0
            if (
                q.stamp is None
                or (q.start != q.end and not launch_strike(q))
                or q.action != "tap"
                or q.pad
                or q.wheel
                or (q.broad and not launch_strike(q))
            ):
                continue
            prev = tasks[i - 1] if i else None
            following = tasks[i + 1] if i + 1 < len(tasks) else None
            if (prev and prev.stamp == q.stamp) or (
                following and following.stamp == q.stamp
            ):
                continue
            since = q.start - prev.end if prev else 0.5
            until = following.start - q.end if following else 0.5
            if launch_strike(q):
                # Room for the slap depends on the approach. The far end
                # of the slide has its own release, often another beat away.
                until = since
            size = min(1, abs(q.first - prev.last)) if prev else 1
            room = ease((min(since, until) - 0.07) / 0.23)
            stamp = beat(q.stamp)
            q.attack = (
                0.48
                + 0.35 * size
                + 0.19 * (starts[stamp] > 1)
                + 0.32 * (stamp in strong)
                + 0.14 * q.accent
            ) * (0.48 + 0.52 * room)
            if (
                prev
                and following
                and not launch_strike(q)
                and rim_step(prev, q)
                and rim_step(q, following)
                and abs(prev.last - following.first) > 1e-6
            ):
                q.attack *= settling(min(since, until), movement.sweep_interval)


def pulse(t, early, late):
    """Compact raised cosine with different rise and recovery durations."""
    u = abs(t) / (early if t < 0 else late)
    return 0 if u >= 1 else 0.5 + 0.5 * cos(pi * u)


@dataclass
class Drive:
    arm: list[float]
    shoulder: list[float]
    wrist: list[float]
    fingers: list[float]


def drive(tasks, points, side, duration, movement=None):
    """Load the shoulder, open the fingers, then let the wrist recover."""
    movement = movement or Movement()
    wind, finish = movement.anticipation, movement.follow_through
    count = ceil(duration * 60) + 1
    ticks = [min(k / 60, duration) for k in range(count)]
    position = Linear(points)
    y = smooth([position(t).imag for t in ticks], 9)
    shoulder = [0.0] * count
    wrist = [0.0] * count
    fingers = [0.0] * count
    elbow = [0.0] * count
    for q in tasks:
        if not q.attack:
            continue
        # The launch of a mirrored pair on neighbouring low buttons
        # needs the full slap but less finger spread. Keep the fingertips
        # facing up until the palms have separated along the rails.
        narrow = q.rail is not None and q.first.imag > 0.85 and abs(q.first.real) < 0.4
        lead = 0.078 + 0.03 * q.attack + 0.009 * side
        for k in range(
            max(0, floor((q.start - 0.29) * 60)),
            min(count, ceil((q.start + 0.29) * 60)),
        ):
            dt = ticks[k] - q.start
            load = wind * pulse(dt + lead, 0.162, 0.125)
            release = finish * pulse(dt - 0.058, 0.102, 0.19)
            shoulder[k] += q.attack * (3.5 * load - 2.4 * release)
            elbow[k] += q.attack * (
                (1.2 if narrow else 5.2) * wind * pulse(dt + 0.073, 0.146, 0.116)
                - 3.0 * release
            )
            wrist[k] += q.attack * (
                1.25 * wind * pulse(dt - 0.018, 0.102, 0.09)
                - 0.97 * finish * pulse(dt - 0.12, 0.088, 0.135)
            )
            fingers[k] += q.attack * (
                (2.8 if narrow else 6.8) * wind * pulse(dt + 0.009, 0.1, 0.075)
                - 4.0 * finish * pulse(dt - 0.108, 0.082, 0.138)
            )
    for k, t in enumerate(ticks):
        look = y[min(k + 5, count - 1)]
        rise = y[max(0, k - 4)] - look
        # A hand coming over the top lifts its own shoulder. The two
        # sides use slightly different timing, including on chords.
        # Leave the neutral bookends longer than the smoothing support.
        fade = ease((t - 0.48) / 0.5) * ease((duration - t - 0.48) / 0.5)
        shoulder[k] = (
            fade
            * 8.6
            * tanh((-1.9 - 6.5 * min(0.35, look) + 1.9 * rise + shoulder[k]) / 8.6)
        )
        wrist[k] = fade * (wrist[k] + 0.64 * rise)
        fingers[k] = fade * 8.6 * tanh((fingers[k] - 2.35 - abs(rise) * 1.8) / 8.6)
        elbow[k] *= fade
    return Drive(
        smooth(elbow, 4), smooth(shoulder, 5), smooth(wrist, 4), smooth(fingers, 3)
    )


def weight_shift(stage, drives, duration, support):
    """A little lateral travel before a reach, then a slower return."""
    phase = 0.0
    for k, row in enumerate(stage):
        t, lean, dy, pressure, energy, pulse_level, yaw = row
        fade = ease((t - 0.48) / 0.6) * ease((duration - t - 0.48) / 0.6)
        # Integrate a changing breath rate instead of repeating a clip.
        phase += (0.24 + 0.14 * energy) / 30
        breath = fade * (0.5 - 0.47 * cos(2 * pi * phase))
        next_pos = stage[min(len(stage) - 1, k + 3)][3]
        past = stage[max(0, k - 5)][3]
        # When both hands have to land at the bottom, keep the shoulders
        # over the two palms even if the next notes are far to one side.
        anchored = support[k][0]
        shift = (1.95 * next_pos.real + 0.5 * (pressure.real - past.real)) * (
            1 - anchored
        )
        turn = 1.8 * (next_pos.real - past.real)
        # A paired sweep already owns the large torso turn.
        yaw += fade * turn * max(0, 1 - abs(yaw) / 9.5)
        rest = 1 - energy
        dy += (
            fade
            * (0.48 * (breath - 0.5) - 0.58 * rest - 0.25 * pulse_level)
            * (1 - anchored)
        )
        shoulder = [
            d.shoulder[min(k * 2, len(d.shoulder) - 1)] * (1 - 0.8 * anchored)
            for d in drives
        ]
        yield (
            t,
            lean,
            max(-9.65, dy),
            pressure,
            energy,
            pulse_level,
            yaw,
            fade * shift,
            breath,
            *shoulder,
        )


def blink_track(stage):
    """Choose low-demand moments for a brief close and softer reopening."""
    eyes = [0.0] * len(stage)
    prev = 0
    while prev + 81 < len(stage) - 10:
        choices = range(prev + 81, min(prev + 185, len(stage) - 8))

        def cost(i, prev=prev):
            pressure = abs(stage[i + 5][3] - stage[i - 3][3])
            effort = sum(r[4] + 0.43 * r[5] for r in stage[i - 2 : i + 6]) / 8
            return effort + 0.52 * pressure + ((i - prev - 121) / 86) ** 2

        pick = min(choices, key=cost)
        for i in range(pick - 3, pick + 5):
            eyes[i] = pulse((i - pick) / 30, 0.084, 0.128)
        prev = pick
    return eyes


def focus_track(stage):
    """Eyes acquire the next target first, head and shoulders lag behind."""
    n = len(stage)
    target = [row[3] for row in stage]
    eyes = smooth([target[min(i + 4, n - 1)] for i in range(n)], 3)
    head = smooth([target[min(i + 1, n - 1)] for i in range(n)], 7)
    return zip(eyes, head, blink_track(stage))


def smile_track(stage):
    """Focus on a rise in effort, then relax after the run, at 30 Hz.

    An unbroken dense section should not keep the brow furrowed for the
    entire chorus. Compare effort to the surrounding phrase. Give the
    clearest releases a separate, slower smile and exhalation.
    """
    fast = smooth([r[4] for r in stage], 9)
    slow = smooth(fast, 48)
    n = len(fast)
    falls = [fast[max(0, i - 13)] - fast[min(n - 1, i + 8)] for i in range(n)]
    release = [0.0] * n
    last = -90
    for i, drop in enumerate(falls):
        if drop < 0.27 or i - last < 78 or drop < max(falls[max(0, i - 14) : i + 15]):
            continue
        last = i
        size = 0.45 + 0.55 * ease((drop - 0.27) / 0.37)
        # The mouth reaches its widest point just after the shoulders settle.
        for j in range(i, min(n, i + 50)):
            release[j] = size * pulse((j - i - 13) / 30, 0.42, 1.18)
    for effort, baseline, relief in zip(fast, slow, release, strict=True):
        rise = ease((effort - baseline + 0.035) / 0.21)
        focus = ease((effort - 0.68) / 0.29) * (0.18 + 0.82 * rise)
        yield effort, focus, relief
