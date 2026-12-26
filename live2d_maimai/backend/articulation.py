"""Secondary arm motion for the cabinet view, independent of contact IK."""

from bisect import bisect_right
from cmath import rect
from itertools import pairwise
from math import acos, atan2, ceil, cos, degrees, pi, radians, sqrt

from .plan import REST_GAP, rebound, repeated_strike, rest_span, wait_for_slide


def smooth(values, radius):
    """Symmetric raised cosine, with constant extension at song boundaries."""
    taps = [
        (j, (1 + cos(j * pi / radius)) / (2 * radius))
        for j in range(1 - radius, radius)
    ]
    padded = [values[0]] * radius + values + [values[-1]] * radius
    return [
        sum(w * padded[i + j + radius] for j, w in taps) for i in range(len(values))
    ]


def ease(x):
    u = min(1, max(0, x))
    return u * u * (3 - 2 * u)


def bearing(x, y):
    """Forearm direction and a small relative wrist angle, in mirrored degrees.

    The relaxed elbow rests below and outside its shoulder. Bring it in
    on a cross-body reach and under a wide strike. This reference controls
    direction only. The camera solves the actual length and depth.
    """
    inward = ease((x - 0.06) / 0.85)
    outward = ease((-x - 0.15) / 0.55)
    tucked = outward * ease((y + 0.4) / 0.76)
    dx = x + 0.92 - 0.68 * inward - 0.26 * tucked
    aim = degrees(atan2(y - 0.86, max(0.03, dx))) - 11 * outward - 4.5
    bend = -4.8 + 2.6 * inward - 0.8 * outward + 1.4 * y
    return max(-112, min(24, aim)), max(-9, min(3, bend))


def low_bearing(delta, aim, cam):
    """Tuck the elbow under the shoulder as the hand descends.

    At the lower rim the forearm points mostly towards the cabinet.
    Aim from a nearly hanging upper arm, allowing for the depth the upper
    arm still has to span even with the forearm pointing straight ahead.
    Blend by reach, so passing through the bottom of a slide uses the
    same posture as a tap or a hold.
    """
    a, b = delta.real, delta.imag
    upper = cam.upper_length
    weight = ease((b / upper - 0.24) / 0.34) * ease((a / upper + 0.54) / 0.4)
    if not weight:
        return aim
    outward = 0.186 * upper
    dx = max(0.14 * upper, a + outward)
    # On a cross-body reach the forearm has to span the chest too.
    # Account for this projection before predicting the elbow height.
    lower = cam.forearm_length
    projected = min(0.78 * lower, max(0, dx - 0.02666 * cam.hand_scale))
    depth = max(0, cam.reach_depth - sqrt(lower**2 - projected**2))
    drop = sqrt(max(0, upper**2 - outward**2 - depth**2))
    tucked = degrees(atan2(b - drop, dx))
    return aim + weight * (tucked - aim)


def projectable_bearing(delta, lift, bend, cam, lateral_lead=0.0):
    """Smallest low-reach bearing with a legible forearm projection.

    In the plane of the screen the shoulder, elbow and palm form a
    triangle. At the minimum projection both other lengths are known
    from the two fixed 3D bone lengths and the current hand depth.
    """
    if delta.imag < 0.25 * cam.upper_length:
        return -145
    retreat = 0.14 * cam.reach_depth * lift
    # A forearm crossing the torso still needs a lateral component.
    across = ease(((delta.real + lateral_lead) / cam.upper_length - 0.12) / 0.45)
    low = ease((delta.imag / cam.upper_length - 0.28) / 0.35)
    projection = (0.125 + 0.27 * across * low) * cam.forearm_length
    forward = sqrt(cam.forearm_length**2 - projection**2)
    reach = cam.reach_depth - retreat - forward
    arm = sqrt(max(0, cam.upper_length**2 - reach**2))
    hand = 0.02666 * cam.hand_scale / (1 + retreat / 1150)
    offset = projection + rect(hand, radians(bend))
    d, s = abs(delta), abs(offset)
    if d + s <= arm:
        return -145
    cosine = (d**2 + s**2 - arm**2) / (2 * d * s)
    relative = delta * offset.conjugate()
    return degrees(atan2(relative.imag, relative.real) - acos(min(1, cosine)))


def lead_low_reaches(angles, heights, cam):
    """Turn the forearm ahead of a very low strike, then release gradually.

    Near full extension, the elbow cannot descend past the upper arm
    length. Reserve vertical space for the projected forearm and palm,
    spreading any last-minute angular correction over the approach.
    """
    correction = [0.0] * len(angles)
    available = cam.upper_length
    if cam.stabilize_elbows:
        # Even pointing straight into the screen, the forearm can't
        # bridge the entire depth. Reserve a small margin for the bend.
        gap = max(0, cam.reach_depth - cam.forearm_length)
        available = sqrt(max(0, available**2 - gap**2)) - 0.03 * available
    for k, (a, y) in enumerate(zip(angles, heights)):
        margin = available - y
        if margin >= 0.2 * cam.forearm_length:
            continue
        lower = degrees(
            atan2(0.02 * cam.forearm_length - margin, 0.33 * cam.forearm_length)
        )
        delta = (lower - a) * ease(1 - margin / (0.2 * cam.forearm_length))
        if delta <= 0:
            continue
        for i in range(max(0, k - 5), min(len(angles), k + 6)):
            correction[i] = max(correction[i], delta * ease(1 - abs(i - k) / 6))
    return [min(36, a + d) for a, d in zip(angles, correction)]


def rest_weight(tasks, t, i):
    """Lower the elbows during the still portion of a long rest."""
    previous = tasks[i - 1] if i else None
    following = tasks[i] if i < len(tasks) else None
    since = t - previous.end if previous and not previous.idle else float("inf")
    until = following.start - t if following and not following.idle else float("inf")
    if since + until <= REST_GAP:
        return 0
    return ease((min(since, until) - 0.14) / 0.42)


def retraction(tasks):
    """Lift only while travelling. A parked palm rests on the rim."""
    lift = []

    def travel(start, end, amplitude=1, *, release=False, press=False):
        gap = end - start
        if gap <= 0.065:
            return
        height = amplitude * min(1, (gap - 0.065) / 0.17)
        if release or press:
            height = max(height, 0.82)
        width = min(0.14, gap * 0.46)
        rise = min(width, 0.05) if release else width
        fall = min(width, 0.05) if press else width
        count = max(3, ceil(width * 60))
        for j in range(1, count + 1):
            u = j / count
            lift.append((start + rise * u, height * ease(u)))
        for j in range(count, 0, -1):
            u = j / count
            lift.append((end - fall * u, height * ease(u)))

    for i, q in enumerate(tasks):
        if i:
            previous = tasks[i - 1]
            if repeated_strike(previous, q):
                lift.extend((t, 0.82 * level) for t, level in rebound(previous, q))
            elif wait_for_slide(previous, q):
                # Release the star tap with a short lift and settle back
                # onto the same key at the chosen stroke launch.
                travel(previous.end, q.start, 0.56)
            elif span := rest_span(previous, q):
                arrive, leave = span
                travel(previous.end, arrive)
                lift.extend([(arrive, 0), (leave, 0)])
                travel(leave, q.start)
            else:
                travel(previous.end, q.start, release=previous.pad, press=q.pad)
        lift.extend([(q.start, 0), (q.end, 0)])
    return lift


def predict_elbow(palm, shoulder, angle, bend, lift, cam):
    """Approximate the camera's two-bone solution in mirrored screen pixels.

    Used only to steer free elbow motion. Playback solves the actual pose
    again using the current shoulder and the measured wrist pivot.
    """
    depth = cam.reach_depth * (1 - 0.14 * lift)
    # Measured wrist-to-palm distance in the gloved unit mesh.
    hand = 0.02666 * cam.hand_scale / (1 + (cam.reach_depth - depth) / 1150)
    axis = rect(1, radians(angle))
    wrist = palm - rect(hand, radians(angle + bend))
    u = wrist - shoulder
    q = (u * axis.conjugate()).real
    r = q * q + depth * depth
    lower = cam.forearm_length
    k = (abs(u) ** 2 + depth**2 + lower**2 - cam.upper_length**2) / 2
    s = (q * k + depth * sqrt(max(0, lower**2 * r - k * k))) / r
    return wrist - axis * max(0.04 * lower, s)


def steady_elbows(clocks, poses, angles, bends, lift, cam, between=()):
    """Let the elbow lead turns while the palm keeps every contact key."""
    times = [t for t, _ in lift]
    levels = []
    for t in clocks:
        i = bisect_right(times, t)
        if not i or i == len(lift):
            levels.append(lift[-1 if i else 0][1])
        else:
            a, x = lift[i - 1]
            b, y = lift[i]
            levels.append(x + (y - x) * ((t - a) / (b - a)))
    for _ in range(2):
        elbows = [
            predict_elbow(palm, shoulder, angle, bend, height, cam)
            for (palm, shoulder), angle, bend, height in zip(
                poses, angles, bends, levels
            )
        ]
        aimed = []
        for (palm, _), a, bend, elbow in zip(poses, angles, bends, smooth(elbows, 5)):
            # Difference between the current bearing and the direction from
            # the smoothed elbow to the palm. Account for the slight bend.
            v = (palm - elbow) * rect(1, -radians(a))
            correction = degrees(atan2(v.imag, v.real)) - bend * 49 / max(80, abs(v))
            aimed.append(a + 0.8 * max(-6, min(6, correction)))
        angles = smooth(aimed, 3)
    # Anticipate the limit before smoothing can close the elbow too far.
    floors = [
        projectable_bearing(palm - shoulder, up, bend, cam)
        for (palm, shoulder), up, bend in zip(poses, levels, bends)
    ]
    # The deepest reach of a sweep can fall between display frames.
    # Constrain the *interpolated* heading there, preserving both palm
    # keys. The shoulder moves slowly enough for linear interpolation.
    for t, palm in between:
        k = int(t * 60)
        if k + 1 >= len(clocks) or abs(t * 60 - round(t * 60)) < 1e-6:
            continue
        u = (t - clocks[k]) / (clocks[k + 1] - clocks[k])
        shoulder = poses[k][1] * (1 - u) + poses[k + 1][1] * u
        bend = bends[k] * (1 - u) + bends[k + 1] * u
        up = levels[k] * (1 - u) + levels[k + 1] * u
        needed = projectable_bearing(palm - shoulder, up, bend, cam)
        deficit = needed - (angles[k] * (1 - u) + angles[k + 1] * u)
        if deficit > 0:
            for i in (k, k + 1):
                floors[i] = max(floors[i], angles[i] + deficit)
    correction = [0.0] * len(angles)
    for k, (minimum, a) in enumerate(zip(floors, angles)):
        if a < minimum:
            for i in range(max(0, k - 5), min(k + 6, len(angles))):
                correction[i] = max(
                    correction[i], (minimum - a) * ease(1 - abs(i - k) / 6)
                )
    angles = [a + c for a, c in zip(angles, correction)]
    # A fast low sweep changes forearm projection as it crosses the torso.
    # Reserve the excess lateral travel above one third of a forearm per
    # frame. This steers only the bearing, never the palm or the wrist bend.
    for i in range(1, len(poses) - 1):
        speed = abs((poses[i + 1][0] - poses[i - 1][0]).real) / 2
        lead = speed - cam.forearm_length / 3
        if lead > 0:
            palm, shoulder = poses[i]
            minimum = projectable_bearing(
                palm - shoulder, levels[i], bends[i], cam, lead
            )
            angles[i] = max(angles[i], minimum)
    # Share a very fast turn across adjacent frames, moving both ends
    # toward the midpoint. This changes only the bearing, never the bend.
    for _ in range(6):
        excess = [0.0]
        for a, b in pairwise(angles):
            speed = b - a
            excess.append(0.45 * (speed - max(-16, min(16, speed))))
        excess.append(0.0)
        angles = [a + excess[i + 1] - excess[i] for i, a in enumerate(angles)]
    # Preserve the Cubism bearing range through a fully foreshortened reach.
    return [min(55, max(-145, a)) for a in angles]


def gesture(tasks, points, side, duration, cfg, transform=None, retreats=()):
    """Arm7 encodes wrist flexion, Arm8 the forearm bearing, Arm9 depth."""
    sign = 1 if side == 0 else -1
    origin = complex(*cfg.center)
    cam = cfg.cabinet
    times = [t for t, _ in points]
    clocks = [min(duration, k / 60) for k in range(ceil(duration * 60) + 1)]
    bends, angles, heights, poses = [], [], [], []
    starts = [q.start for q in tasks]
    pairs = [q for q in tasks if q.pad and q.first.imag < -0.6]
    pair_times = [q.start for q in pairs]
    broad = [q for q in tasks if q.broad]
    for t in clocks:
        i = bisect_right(times, t)
        if not i or i == len(times):
            z = points[-1 if i else 0][1]
        else:
            a, u = points[i - 1]
            b, v = points[i]
            z = u + (v - u) * ((t - a) / (b - a))
        # Reference shoulder from the calibrated standing pose of 15nene.
        x, y = -sign * 0.076, 0.171
        if transform:
            a, b, c, d, e, f = transform(t)
            x, y = a * x + b * y + c, d * x + e * y + f
        shoulder = complex(960, cam.body_origin_y) + cam.body_scale * complex(x, -y)
        delta = z + (origin - shoulder) / cfg.radius
        aim, bend = bearing(sign * delta.real, delta.imag)
        if cam.stabilize_elbows:
            tucked = low_bearing(
                complex(sign * delta.real, delta.imag) * cfg.radius, aim, cam
            )
            aim += (tucked - aim) * ease((z.imag - 0.54) / 0.25)
            # At a shared upper button keep the two sets of fingers nearly
            # parallel. Turn the whole forearm before the first strike.
            j = bisect_right(pair_times, t)
            for tap in pairs[max(0, j - 1) : j + 1]:
                weight = ease((0.18 - abs(tap.start - t)) / 0.10)
                direction = -83 if tap.pad.startswith("A") else -95
                aim += weight * (direction - aim)
            for stroke in broad:
                distance = max(0, stroke.start - t, t - stroke.end)
                if distance > 0.25:
                    continue
                point = stroke.note.at(t)
                w = ease((0.25 - distance) / 0.17)
                towards = -69 + 49 * ease((point.imag + 0.12) / 0.42)
                # Leave room between fingertips while preparing two
                # adjacent low keys for a long mirrored sweep.
                if (
                    stroke.first.imag > 0.85
                    and abs(stroke.first.real) < 0.4
                    and stroke.end - stroke.start > 0.65
                ):
                    towards -= 25 * ease((0.24 - abs(t - stroke.start)) / 0.16)
                aim += w * (towards - bend - aim)
            palm = origin + z * cfg.radius
            poses.append(
                tuple(complex(sign * p.real, p.imag) for p in (palm, shoulder))
            )
        heights.append(delta.imag * cfg.radius)
        bends.append(bend)
        resting = rest_weight(tasks, t, bisect_right(starts, t))
        still = resting * (1 - ease((1 - abs(z.real)) / 0.35))
        angles.append(aim + (-101 - aim) * still)

    # A wide sweep rotates the forearm and palm together. Wrist flexion
    # changes more slowly and is encoded relative to the forearm.
    bends = smooth(bends, 10)
    yield 7, list(zip(clocks, bends))
    lift = retraction(tasks)
    if retreats:
        lift = sorted([*lift, *retreats])
    headings = smooth(angles, 6)
    if cam.stabilize_elbows:
        between = (
            (t, complex(sign * p.real, p.imag))
            for t, z in points
            if z.imag > 0
            for p in [origin + z * cfg.radius]
        )
        headings = steady_elbows(clocks, poses, headings, bends, lift, cam, between)
    else:
        headings = lead_low_reaches(headings, heights, cam)
    yield 8, [(t, (v + 45) / 2.5) for t, v in zip(clocks, headings)]
    yield 9, lift
