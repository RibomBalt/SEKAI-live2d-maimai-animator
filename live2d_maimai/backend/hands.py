"""Independent hand states on the audio clock, including lifted gestures."""

from math import cos, pi


def shared_tail(first, second, radius):
    """First instant when two paired rails share the rest of their path.

    Both have to finish at the same place and time. Walk *backwards*
    over the union of the two polylines' knots. Between two knots the
    separation is convex, so a bend away cannot be missed. Keep the
    tolerance inside half the 24-pixel contact allowance.
    """
    a, b = first.rail, second.rail
    if abs(a.end - b.end) > 1e-7 or abs(a.path[-1][1] - b.path[-1][1]) * radius > 0.1:
        return None
    start = max(a.start, b.start, first.ownership[-1][0], second.ownership[-1][0])
    last = min(a.end, b.end)
    if last <= start:
        return None
    marks = {start}
    marks.update(t for rail in (a, b) for t, _ in rail.path if start < t < last)
    for t in sorted(marks, reverse=True):
        if abs(a.at(t) - b.at(t)) * radius > 12:
            for _ in range(20):
                mid = (t + last) * 0.5
                if abs(a.at(mid) - b.at(mid)) * radius > 12:
                    t = mid
                else:
                    last = mid
            return last
        last = t
    return start


def paired_rails(arms):
    """Match coupled slides, including staggered starts and split strokes."""
    groups = [
        {
            round(q.pair_start if q.pair_start is not None else q.start, 5): q
            for q in arm
            if q.rail is not None
        }
        for arm in arms
    ]
    for key in sorted(groups[0].keys() & groups[1].keys()):
        yield groups[0][key], groups[1][key]


def common_ends(arms, radius):
    """Only tag simultaneous, actively covered terminal segments."""
    tails = {}
    for a, b in paired_rails(arms):
        if not a.ownership or not b.ownership:
            continue
        start = shared_tail(a, b, radius)
        if start is not None:
            tails[id(a)] = (*b.ownership[-1][2:], start)
            tails[id(b)] = (*a.ownership[-1][2:], start)
    return tails


def hand_states(tasks, duration, tails=None):
    """A tap is a point event. The open intervals in between are lifted."""
    states = []
    end = 0
    for q in tasks:
        if q.idle:
            continue
        mode = q.action
        if q.note:
            mode = "tap" if q.note.kind == "hold" else "touch"
        if end < q.start:
            states.append([end, q.start, "off"])
        if q.stamp is not None and q.start < q.end and q.action != mode:
            # A star head or tap may coincide with the first sensor of
            # an already moving slide. Preserve both, in this order.
            states.append([q.start, q.start, q.action])
        event = [q.start, q.end, mode]
        if q.note and q.note.kind in ("slide", "wifi"):
            # Trace ownership is separate from the press mode. Both
            # pieces of a split stroke refer to the same star head.
            event.extend([q.note.head, q.note.token])
        if q.ownership:
            for a, b, head, token in q.ownership:
                state = [a, b, mode, head, token]
                owners = q.co_owners
                tail = tails.get(id(q)) if tails else None
                if (
                    tail
                    and a <= tail[2] < b
                    and tail[:2] != (head, token)
                    and tail[:2] not in owners
                ):
                    owners = (*owners, tail)
                if owners:
                    state.append(owners)
                states.append(state)
        else:
            states.append(event)
        end = q.end
    if end < duration:
        states.append([end, duration, "off"])
    return states


def timeline(arms, duration, radius=340):
    tails = common_ends(arms, radius)
    return {side: hand_states(a, duration, tails) for side, a in zip("RL", arms)}


def breaks(tracks, duration):
    """A clear interval shared by both hands, excluding the intro and outro."""
    busy = sorted(
        (a, b) for rows in tracks.values() for a, b, mode, *_ in rows if mode != "off"
    )
    end = 0
    for a, b in busy:
        if a - end > 2.8 and 0 < end and a < duration:
            # First settle on the framing, and return to it well before
            # the next movement. Gestures never extend a rest window.
            width = min(2.20, a - end - 1.24)
            t = (a + end - width) / 2
            yield t, t + width
        end = max(end, b)


def ease(t):
    return (1 - cos(pi * min(1, max(0, t)))) / 2


def glove(h, u):
    """Hold out one wrist and use the other hand to straighten its cuff."""
    if h == 0:
        w = ease((u - 0.05) / 0.27) * ease((0.94 - u) / 0.25)
        target = -0.16 + 0.2j + (0.025 - 0.06j) * ease((u - 0.43) / 0.13)
    else:
        w = ease((u - 0.11) / 0.29) * ease((0.87 - u) / 0.21)
        tug = ease((u - 0.43) / 0.12) * ease((0.67 - u) / 0.12)
        target = -0.30 + 0.415j + (-0.135 + 0.048j) * tug
    return w, target


def wipe(h, u):
    """Briefly brush the forehead with the side of the right glove."""
    return ease((u - 0.04) / 0.26) * ease((0.95 - u) / 0.30), complex(
        0.27 - 0.59 * ease((u - 0.3) / 0.37), -1.027 - 0.027 * ease((u - 0.42) / 0.12)
    )


def flourishes(tracks, paths, lifts, duration, enabled):
    forms = [{}, {}]
    gestures = []
    if not enabled:
        return forms, gestures
    for index, (start, end) in enumerate(breaks(tracks, duration)):
        # Alternate the two actions on scores with several such breaks.
        # For a shorter break a one-handed wipe needs less preparation.
        previous = max(
            b
            for rows in tracks.values()
            for a, b, mode, *_ in rows
            if b < start and mode != "off"
        )
        low = (
            sum(min(p, key=lambda item: abs(item[0] - previous))[1].imag for p in paths)
            > 0.58
        )
        both = end - start > 2 and low
        gestures.append(
            {"start": start, "end": end, "kind": "glove" if both else "wipe"}
        )
        for h, path in enumerate(paths):
            if not both and h:
                continue
            shape = "GJ"[h] if both else "F"
            motions = forms[h]
            a = start + 0.23 * (end - start)
            b = end - 0.23 * (end - start)
            blend = [(a - 0.075, 0), (a, 1), (b, 1), (b + 0.075, 0)]
            motions.setdefault(shape, []).extend(blend)
            motions.setdefault("I", []).extend((t, 1 - v) for t, v in blend)
            levels = {start: 0, end: 0}
            for k, (t, z) in enumerate(path):
                if start < t < end:
                    u = (t - start) / (end - start)
                    w, target = (glove if both else wipe)(h, u)
                    path[k] = t, z + w * (target - z)
                    levels[t] = ease(u / 0.15) * ease((1 - u) / 0.15)
            lifts[h].extend(levels.items())
    return forms, gestures


def look_down(faces, breaks):
    """Direct the eyes toward the cuff. Blink as the glove passes the face."""
    for event in breaks:
        a, b = event["start"], event["end"]
        for t, face in faces:
            if not a < t < b:
                continue
            u = (t - a) / (b - a)
            weight = ease((u - 0.05) / 0.25) * ease((0.96 - u) / 0.22)
            if event["kind"] == "glove":
                face["ParamAngleY"] -= 10 * weight
                face["ParamAngleX"] -= 4 * weight
                face["ParamEyeballY"] -= 0.5 * weight
                face["ParamEyeballX"] -= 0.22 * weight
            else:
                face["ParamAngleZ"] += 5.7 * weight
                face["ParamAngleY"] += 3.4 * weight
                blink = ease((u - 0.32) / 0.1) * ease((0.62 - u) / 0.11)
                for key in ("ParamEyeLOpen", "ParamEyeROpen"):
                    face[key] *= 1 - 0.98 * blink
