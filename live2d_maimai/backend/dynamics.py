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


def shoulder_chain(stage, paths, support, strength):
    """Lead an overhead/cross-body reach and let the shoulder blade settle.

    The shoulder follows the slower arc of each hand, not individual hits
    within a sweep. React to a push back up from a crouch as well. Keep the
    low paired landing anchored and leave the final pose to the turn solver.
    """
    if not strength or not stage:
        return
    n = len(stage)
    arms = []
    for path in paths:
        position = Linear(path)
        arms.append(smooth([position(row[0]) for row in stage], 6))
    height = smooth([row[2] for row in stage], 5)
    twist = smooth([row[6] for row in stage], 6)
    extra = [[], []]
    for k, row in enumerate(stage):
        t = row[0]
        a, b = max(0, k - 2), min(n - 1, k + 3)
        # Follow the torso through the change in height. Stagger the two
        # shoulders on entry to and release from a turn.
        spring = 1.35 * tanh((height[b] - height[a]) / 2.3)
        rotate = 1.45 * tanh((twist[b] - twist[a]) / 4.5)
        fade = ease((t - 0.48) / 0.48) * ease((stage[-1][0] - t - 0.48) / 0.48)
        weight = strength * fade * (1 - 0.92 * support[k][0])
        for hand, (path, old) in enumerate(zip(arms, row[9:])):
            sign = 1 if hand == 0 else -1
            reach = path[min(k + 1, n - 1)]
            high = ease((-reach.imag + 0.08) / 0.85)
            across = ease((sign * reach.real + 0.28) / 1.04)
            rise = tanh(1.9 * (path[a] - path[b]).imag)
            impulse = 0.43 * old + 1.6 * high + 1.65 * across + 1.55 * rise
            change = impulse + spring + sign * rotate
            extra[hand].append(0.78 * weight * change)

    # The scapula takes longer to reverse than the elbow or the hand.
    for k, (dr, dl) in enumerate(zip(*(smooth(side, 5) for side in extra))):
        shoulders = []
        for old, delta in zip(stage[k][9:], (dr, dl)):
            # Keep room for a diagonal accent when already near an extreme.
            margin = 9.5 - abs(old)
            shoulders.append(old + margin * tanh(delta / max(margin, 0.1)))
        stage[k] = (*stage[k][:9], *shoulders)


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


def support_buttons(stage, tracks, paths, strength):
    """Make room under a finger press on the lower rim.

    One weight transfer covers the whole low phrase. Let the torso lead
    and the striking shoulder follow it. A cross-body reach already has
    some horizontal room for the wrist, so needs less vertical travel.
    """
    n = len(stage)
    crouch = [0.0] * n
    shoulders = [[0.0] * n for _ in paths]
    for h, (track, path) in enumerate(zip(tracks, paths)):
        at = Linear(path)
        sign = -1 if h == 0 else 1
        for a, b, mode, *_ in track:
            if mode != "tap":
                continue
            p = at(a)
            low = ease((p.imag - 0.53) / 0.35)
            if not low:
                continue
            own = ease((sign * p.real + 0.38) / 0.76)
            for i in range(max(0, int((a - 0.34) * 30)), min(n, ceil((b + 0.4) * 30))):
                t = stage[i][0]
                load = ease((t - a + 0.34) / 0.30) * ease((b + 0.40 - t) / 0.36)
                settle = ease((t - a + 0.23) / 0.21) * ease((b + 0.30 - t) / 0.25)
                crouch[i] = max(crouch[i], low * load * (1.25 + 1.65 * own))
                shoulders[h][i] = max(shoulders[h][i], low * settle * (1.1 + 1.9 * own))

    def lower(current, change, limit):
        margin = max(1e-4, limit + current)
        return current - margin * tanh(change / margin)

    # A wheel or a downward sweep may already be taking the weight.
    # Leave its wind-up and rebound intact.
    room = smooth(
        [
            ease((9.1 + min(p[2] for p in stage[max(0, i - 5) : i + 8])) / 2.3)
            for i in range(n)
        ],
        4,
    )
    for i, (down, dr, dl) in enumerate(
        zip(smooth(crouch, 3), *(smooth(s, 3) for s in shoulders))
    ):
        if down <= 0:
            continue
        row = stage[i]
        fade = room[i] * ease(row[0] / 0.45) * ease((stage[-1][0] - row[0]) / 0.48)
        y = lower(row[2], down * fade, 9.65)
        r = lower(row[9], dr * fade * strength, 9.5)
        l = lower(row[10], dl * fade * strength, 9.5)
        stage[i] = (*row[:2], y, *row[3:9], r, l)
