"""Secondary arm motion for the cabinet view, independent of contact IK."""

from bisect import bisect_right
from cmath import rect
from itertools import pairwise
from math import acos, atan2, ceil, cos, degrees, pi, radians, sin, sqrt
from typing import NamedTuple

from .plan import (
    REST_GAP,
    PoseError,
    launch_strike,
    rebound,
    repeated_strike,
    rest_span,
    wait_for_slide,
)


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
    direction only. The final projection sets the actual length and depth.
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


def projectable_bearing(delta, lift, bend, cam, lateral_lead=0.0, *, preferred=None):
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
    axis = degrees(atan2(relative.imag, relative.real))
    half = degrees(acos(min(1, cosine)))
    # On a low outward hold the allowed sector can cross +180°.
    # A forearm at -100° may already be in it. Taking only the positive
    # lower bound would force a round trip as the shoulders sway.
    if (
        preferred is not None
        and axis - preferred > 180
        and preferred + 360 <= axis + half
    ):
        return -145
    return axis - half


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
                travel(previous.end, q.start, 1 if launch_strike(q) else 0.56)
            elif span := rest_span(previous, q):
                arrive, leave = span
                travel(previous.end, arrive)
                lift.extend([(arrive, 0), (leave, 0)])
                travel(leave, q.start)
            else:
                # Two palms sharing a slide endpoint can put the outer
                # centre beyond the side of the rim. Retract it promptly
                # after the last contact, before the forearm goes end-on.
                outside = (
                    previous.rail is not None
                    and previous.broad
                    and abs(previous.last.real) > 1
                )
                travel(
                    previous.end, q.start, release=previous.pad or outside, press=q.pad
                )
        lift.extend([(q.start, 0), (q.end, 0)])
    return lift


def predict_elbow(palm, shoulder, angle, bend, lift, cam):
    """Predict the two-bone solution in mirrored screen pixels.

    Steer free elbow motion before baking the projected length with the
    calibrated shoulder and measured wrist pivot.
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


def guide_elbows(poses, angles, bends, levels, cam, floors):
    """Choose the free angle around the shoulder-to-palm ray jointly.

    Linearize the elbow position as a function of bearing. A regularized
    least-squares fit keeps the elbow near a leading, low-pass guide while
    penalizing velocity and second differences of both elbow and bearing.
    The scalar updates cannot change either contact coordinates or timing.
    """
    n = len(poses)
    elbows = []
    slopes = []
    for (palm, shoulder), a, b, lift in zip(poses, angles, bends, levels, strict=True):

        def point(v, p=palm, s=shoulder, h=lift, b=b):
            return predict_elbow(p, s, v, b, h, cam)

        elbows.append(point(a))
        slopes.append((point(a + 0.15) - point(a - 0.15)) / 0.30)
    guide = smooth(elbows, 6)
    constraints = []
    for i, (palm, shoulder) in enumerate(poses):
        velocity = abs(guide[min(n - 1, i + 1)] - guide[max(0, i - 1)]) / 2
        fast = ease((velocity - 14) / 38)
        bias = 0.84 - 0.35 * fast
        ahead = guide[min(n - 1, i + 3)]
        aim = elbows[i] + bias * (ahead - elbows[i])
        # Near the bottom of the ring the forearm points almost straight
        # towards the player. Avoid a singular folded solution there.
        span = 9 - 7.5 * ease(((palm - shoulder).imag - 205) / 120)
        floor = min(angles[i], floors[i])
        constraints.append(
            (aim, max(floor, angles[i] - span), angles[i] + span, 16 + 20 * fast)
        )

    # A coordinate update uses the two adjacent velocity differences and
    # the three neighbouring acceleration differences. Sweeping in both
    # directions avoids a bias towards the start of a long circular pass.
    out = angles.copy()
    position_speed, position_accel = 1.2, 4
    turn_speed, turn_accel = 18, 80
    for iteration in range(12):
        for i in range(2, n - 2) if iteration % 2 == 0 else range(n - 3, 1, -1):
            derivative = slopes[i]
            scale = abs(derivative) ** 2
            if scale < 0.1 or scale > 2200:
                continue
            aim, low, high, weight = constraints[i]
            p = elbows[i]
            near = elbows[i - 1] + elbows[i + 1]
            far = elbows[i - 2] + elbows[i + 2]
            force = (
                p
                - aim
                + position_speed * (2 * p - near)
                + position_accel * (6 * p - 4 * near + far)
            )
            a = out[i]
            near = out[i - 1] + out[i + 1]
            far = out[i - 2] + out[i + 2]
            turn = (
                weight * (a - angles[i])
                + turn_speed * (2 * a - near)
                + turn_accel * (6 * a - 4 * near + far)
            )
            step = ((force * derivative.conjugate()).real + turn) / (
                (1 + 2 * position_speed + 6 * position_accel) * scale
                + weight
                + 2 * turn_speed
                + 6 * turn_accel
            )
            out[i] = min(high, max(low, a - step))
            elbows[i] += derivative * (out[i] - a)
    return out


def steady_elbows(
    clocks, poses, angles, bends, lift, cam, between=(), anticipate=False
):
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
        projectable_bearing(palm - shoulder, up, bend, cam, preferred=a)
        for (palm, shoulder), up, bend, a in zip(poses, levels, bends, angles)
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
        angle = angles[k] * (1 - u) + angles[k + 1] * u
        needed = projectable_bearing(palm - shoulder, up, bend, cam, preferred=angle)
        deficit = needed - angle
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
                palm - shoulder, levels[i], bends[i], cam, lead, preferred=angles[i]
            )
            angles[i] = max(angles[i], minimum)
    if anticipate:
        angles = guide_elbows(poses, angles, bends, levels, cam, floors)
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


def settle_holds(tasks, clocks, poses, angles):
    """Brace a planted forearm lightly while the shoulders continue to move."""
    for q in tasks:
        if not q.note or q.note.kind not in ("hold", "touch-hold"):
            continue
        strength = 0.76 * ease((q.end - q.start - 0.25) / 0.45)
        if not strength:
            continue
        first, last = ceil(q.start * 60), int(q.end * 60)
        target = sum(angles[first : last + 1]) / (last - first + 1)
        start = poses[first][0]
        for i in range(max(0, first - 12), min(len(clocks), last + 13)):
            # Approach and release have to reconnect to the next gesture.
            gap = max(0, q.start - clocks[i], clocks[i] - q.end)
            weight = strength * ease(1 - gap / 0.20)
            weight *= ease(1 - abs(start - poses[i][0]) / 195)
            angles[i] += weight * (target - angles[i])


def gesture(
    tasks, points, side, duration, cfg, transform=None, retreats=(), drive=None
):
    """Plan bend, bearing and depth before converting to rig-specific axes."""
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
    # On an inward V from the upper rim, the companion rail can already
    # be far away when the palm lands. Release the paired horizontal
    # grip, leaving room for the lower arm to turn into the cabinet.
    tuck_ends = {
        id(q)
        for q in broad
        if q.rail
        and q.rail.path[0][1].imag < -0.8
        and q.rail.path[-1][1].imag > 0.8
        and len(q.rail.path) > 2
        and abs(q.rail.path[-2][1]) < 0.08
        and abs(q.last - q.rail.path[-1][1]) < 0.08
        and sign * q.last.real < 0
    }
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
                # adjacent low keys for a mirrored sweep.
                if stroke.first.imag > 0.85 and abs(stroke.first.real) < 0.4:
                    # A fixed torso cannot lower the shoulders to point
                    # both hands up. Aiming horizontally would put the
                    # fingertips together. Approach from above instead.
                    entry = ease((0.24 - abs(t - stroke.start)) / 0.16)
                    towards += (-25 if cam.posture else 58) * entry
                if id(stroke) in tuck_ends:
                    towards -= 15 * ease((point.imag - 0.08) / 0.55)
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
    if drive:
        angles = [v + extra for v, extra in zip(angles, drive.arm, strict=True)]
        bends = [
            max(-6.85, min(2.5, b + v)) for b, v in zip(bends, drive.wrist, strict=True)
        ]
        # Keep the wrist resting on the forearm during fast changes of
        # direction. Share any excess flexion across adjacent frames.
        for _ in range(2):
            for i in range(1, len(bends)):
                bends[i] = max(bends[i - 1] - 0.46, min(bends[i - 1] + 0.46, bends[i]))
            bends.reverse()
    yield 7, list(zip(clocks, bends))
    lift = retraction(tasks)
    if retreats:
        lift = sorted([*lift, *retreats])
    if cam.stabilize_elbows:
        settle_holds(tasks, clocks, poses, angles)
    headings = smooth(angles, 6)
    if cam.stabilize_elbows:
        between = (
            (t, complex(sign * p.real, p.imag))
            for t, z in points
            if z.imag > 0
            for p in [origin + z * cfg.radius]
        )
        headings = steady_elbows(
            clocks, poses, headings, bends, lift, cam, between, anticipate=bool(drive)
        )
    else:
        headings = lead_low_reaches(headings, heights, cam)
    if cam.stabilize_elbows and cfg.button_contact == "middle":
        # Begin turning inwards before the low button. Set the bearing
        # before any grip locks or coupled-rail clearance are applied.
        tuck = []
        for contact, shoulder in poses:
            delta = (contact - shoulder) / cam.upper_length
            low = ease((delta.imag - 0.37) / 0.26)
            near = ease((0.41 - abs(delta.real)) / 0.26)
            tuck.append(10 * low * near)
        headings = [v - d for v, d in zip(headings, smooth(tuck, 4))]
    # Aim the whole forearm before covering a wide chord. The wrist
    # keeps its usual small relative bend and the palm stays planted.
    grips = [q for q in tasks if q.palm_angle is not None]
    # A held chord can roll back onto the single remaining sensor.
    # Once that sensor is under the palm, the forearm is free to aim
    # for the release chord. Its touch interval stays pinned to q.end.
    ends = [
        q.grips[side].aim_until
        if q.grips and q.grips[side].aim_until is not None
        else q.end
        for q in grips
    ]
    for j, (q, end) in enumerate(zip(grips, ends, strict=True)):
        previous = ends[j - 1] if j else None
        following = grips[j + 1] if j + 1 < len(grips) else None
        for i in range(
            max(0, int((q.start - 0.24) * 60)),
            min(len(clocks), ceil((end + 0.24) * 60)),
        ):
            t = clocks[i]
            w = ease((0.23 - max(q.start - t, t - end, 0)) / 0.20)
            # Two nearby grips share one turn. A new wind-up must not
            # overwrite the bearing at the preceding sensor (especially
            # the far fingertip of a three-pad chord).
            if (
                following
                and end < t <= following.start
                and following.start - end < 0.23
            ):
                w = 1
            if previous is not None and t < q.start and q.start - previous < 0.23:
                gap = q.start - previous
                pin = min(0.012, 0.12 * gap)
                w = ease((t - previous - pin) / max(1e-6, gap - 2 * pin))
            aim = q.palm_angle
            if q.grips:
                aim = q.grips[side].heading(q.start, q.end, t)
            headings[i] += w * (aim - bends[i] - headings[i])
    yield 8, [(t, (v + 45) / 2.5) for t, v in zip(clocks, headings)]
    yield 9, lift


def project_forearm(delta, lift, axis, bend, hand, cam, minimum=0.04):
    """Project one physical elbow before serializing the two unit rigs.

    Solve the intersection on the ray from the wrist at the planned
    forearm bearing. At full extension rotate towards the reach, keeping
    the relative wrist angle. Return the projected length and bearing.
    """
    lower = cam.forearm_length
    depth = cam.reach_depth * (1 - 0.14 * lift)
    length = hand * cam.hand_scale / (1 + (cam.reach_depth - depth) / 1150)

    def solve(angle):
        wrist = delta - rect(length, angle + bend)
        q = (wrist * rect(1, -angle)).real
        r = q * q + depth**2
        k = (abs(wrist) ** 2 + depth**2 + lower**2 - cam.upper_length**2) / 2
        disc = lower**2 * r - k * k
        return (q * k + depth * sqrt(disc)) / r if disc >= 0 else -1

    projected = solve(axis)
    if projected >= lower * minimum:
        return projected, axis
    lo = axis
    target = atan2(delta.imag, delta.real) - axis
    hi = axis + atan2(sin(target), cos(target))
    if solve(hi) < lower * minimum:
        raise ValueError("Cannot reach the contact plane")
    for _ in range(20):
        mid = (lo + hi) / 2
        if solve(mid) >= lower * minimum:
            hi = mid
        else:
            lo = mid
    return solve(hi), hi


def finger_weight(spread):
    """Contact runs from palm (-4 and above) to middle pad (-8 and below).

    Keep in sync with fingerWeight() in core.js. ParamFinger is a standard
    Cubism channel, so both players can recover this without the chart.
    """
    return min(1, max(0, (-spread - 4) / 4))


class Projection(NamedTuple):
    time: float
    delta: complex  # shoulder to contact in mirrored screen pixels
    lift: float
    bearing: float  # forearm degrees
    bend: float  # relative wrist radians
    hand: complex  # wrist to contact in local model units
    weight: float
    shoulder_shift: float = 0.0  # depth change in pixels during a crossed entry


def bake_projection(
    points, arm, config, transform, channels, spread=None, tasks=(), twist=None
):
    """Arm3 drives actual wrist flexion. Arm7/8 store a projected vector.

    Projection has no influence on the native IK or the contact point.
    Include every subframe contact so a fast sweep has its actual elbow
    at the instant it touches each sensor.
    """
    cam = config.cabinet
    shoulder = arm.shoulder
    hand = arm.hand_length
    length = []
    heading = []
    curves = {key: Linear(values) for key, values in channels.items()}

    def projection(t, z):
        x, y = shoulder.real, shoulder.imag
        if transform:
            a, b, c, d, e, f = transform(t)
            x, y = a * x + b * y + c, d * x + e * y + f
        origin = complex(960, cam.body_origin_y) + cam.body_scale * complex(x, -y)
        delta = complex(*config.center) + z * config.radius - origin
        delta = complex(arm.sign * delta.real, delta.imag)
        g = spread(t) if spread else 0
        vector = arm.contact_vector(g) if spread else hand
        weight = arm.contact_weight(g) if spread else 0
        return Projection(
            t,
            delta,
            curves[9](t),
            2.5 * curves[8](t) - 45,
            radians(curves[7](t)),
            vector,
            weight,
            twist(t) * cam.forearm_length if twist else 0.0,
        )

    rows = [projection(t, z) for t, z in points]
    if spread:
        from .pressure import project

        fixed = [
            (q.start, q.end)
            for q in tasks
            if q.palm_angle is not None or q.sensor_hits or q.broad or q.ownership
        ]
        joints = project(rows, cam, arm.side, fixed)
    else:
        joints = []
        for row in rows:
            try:
                s, a = project_forearm(
                    row.delta, row.lift, radians(row.bearing), row.bend, row.hand, cam
                )
            except ValueError as error:
                raise PoseError(arm.side, row.time, error) from error
            joints.append((s, degrees(a)))
    for (t, z), (s, angle) in zip(points, joints):
        length.append((t, min(10, 10 * s / cam.forearm_length)))
        heading.append((t, (angle + 45) / 2.5))
    return length, heading, curves


class Linear:
    def __init__(self, keys):
        self.times, self.values = zip(*keys)

    def __call__(self, t):
        times, values = self.times, self.values
        i = bisect_right(times, t)
        if i == 0 or i == len(times):
            return values[0 if not i else -1]
        u = (t - times[i - 1]) / (times[i] - times[i - 1])
        return values[i - 1] + (values[i] - values[i - 1]) * u
