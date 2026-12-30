"""Cross-check the two state tracks after measuring physical contact.

The tracks never decide which hand passed a rail or hit a note. They
must agree with the observed hand and the released intervals on replay.
"""

from bisect import bisect_right
from itertools import pairwise
from math import ceil, floor


def lift_curves(motion):
    axes = {f"ParamArm{h}9": h for h in "RL"}
    curves = {}
    for curve in motion["Curves"]:
        if curve["Id"] in axes:
            data = curve["Segments"]
            curves[axes[curve["Id"]]] = (data[::3], data[1::3])
    if not curves:
        return {}
    if len(curves) != 2:
        raise ValueError("Unpaired arm depth channels")

    return curves


def height(t, times, values):
    i = bisect_right(times, t)
    if not i:
        return values[0]
    if i == len(times):
        return values[-1]
    u = (t - times[i - 1]) / (times[i] - times[i - 1])
    return values[i - 1] + u * (values[i] - values[i - 1])


EPSILON = 1e-6


def active_intervals(hit):
    """Follow the actual rail owner at every handoff and through the tail."""
    side = hit["hand"]
    if hit["start"] == hit["end"]:
        yield side, hit["at"], hit["at"]
        return
    turns = hit.get("handoffs") or ([hit["handoff_s"]] if "handoff_s" in hit else [])
    for a, b in hit.get(
        "passes",
        [[hit.get("stroke_start", hit["start"]), hit.get("release", hit["end"])]],
    ):
        for u, v in pairwise([a, *(m for m in turns if a < m < b), b]):
            flip = sum(m <= u for m in turns) % 2
            yield ("L" if side == "R" else "R") if flip else side, u, v


def validate_tracks(tracks, duration, hits):
    failures = []
    for h in "RL":
        cursor = 0
        for a, b, mode, *_ in tracks.get(h, ()):
            if (
                mode not in ("tap", "touch", "off")
                or abs(a - cursor) > EPSILON
                or b < a - EPSILON
            ):
                failures.append([h, a, b, mode, "invalid interval"])
            cursor = b
        if abs(cursor - duration) > EPSILON:
            failures.append([h, cursor, "incomplete"])
    for hit in hits:
        mode = "tap" if hit["kind"] in ("star", "tap", "hold") else "touch"
        for h, a, b in active_intervals(hit):
            candidates = [h]
            if hit["kind"] in ("tap", "star") and "coincident_hand" in hit:
                candidates.append(hit["coincident_hand"])
            if not any(
                t <= a + EPSILON and u >= b - EPSILON and action == mode
                for side in candidates
                for t, u, action, *_ in tracks.get(side, ())
            ):
                failures.append([h, a, b, mode, hit["token"]])
    return failures


def gesture_checks(chart, motion, tracks):
    """Inspect serialized grip curves at all keys and display frames."""
    forms = {}
    for curve in motion["Curves"]:
        if curve["Id"].startswith("ParamHand"):
            v = curve["Segments"]
            forms[curve["Id"][9:]] = (v[::3], v[1::3])
    depth = lift_curves(motion)
    measured = []
    for gesture in chart.get("rest_gestures", []):
        a, b = gesture["start"], gesture["end"]
        free = all(
            any(mode == "off" and t <= a and u >= b for t, u, mode, *_ in tracks[h])
            for h in "RL"
        )
        checks = []
        for h, form in ("RG", "LJ") if gesture["kind"] == "glove" else ("RF",):
            available = {k[1]: v for k, v in forms.items() if k.startswith(h)}

            def value(f, t, available=available):
                return height(t, *available[f]) if f in available else 0

            grid = {a, b, *(k / 60 for k in range(ceil(a * 60), floor(b * 60) + 1))}
            grid.update(
                t for times, _ in available.values() for t in times if a <= t <= b
            )
            if h in depth:
                grid.update(t for t in depth[h][0] if a <= t <= b)
            peak = max(value(form, t) for t in grid)
            restored = min(value("I", t) for t in (a, b))
            error = max(abs(sum(value(f, t) for f in available) - 1) for t in grid)
            lift = min(
                (
                    height(t, *depth[h])
                    for t in grid
                    if value(form, t) > 1e-5 and h in depth
                ),
                default=0,
            )
            checks.append(
                {
                    "hand": h,
                    "shape": form,
                    "peak": peak,
                    "recovered": restored,
                    "blend_error": error,
                    "minimum_lift": lift,
                    "passed": peak > 0.999
                    and restored > 0.999
                    and error < 0.001
                    and lift > 0.98,
                }
            )
        measured.append(
            dict(
                **gesture,
                free=free,
                grips=checks,
                passed=free and all(q["passed"] for q in checks),
            )
        )
    return measured


def inspect_brushes(chart, brushes, tracks):
    failures = []
    for route in brushes:
        idx = route["index"]
        note = chart["notes"][idx]
        a = note["path"][0][0]
        end = note["path"][-1][0]
        last = progress = a - EPSILON
        for t, u, h in route["events"]:
            if t < a - EPSILON or t < last or u <= max(t, progress) or u >= end - 1e-8:
                failures.append(
                    [idx, t, u, h, "brush outside path or full early clear"]
                )
            elif not any(
                m == "touch"
                and b - EPSILON <= t <= e + EPSILON
                and (
                    not owner
                    or all(
                        abs(head - note["head"]) > EPSILON
                        or token != note["token"]
                        or (since and t < since[0])
                        for head, token, *since in [
                            owner[:2],
                            *(owner[2] if len(owner) > 2 else ()),
                        ]
                    )
                )
                for b, e, m, *owner in tracks[h]
            ):
                failures.append([idx, t, u, h, "no other touching hand"])
            last, progress = t, u
    return failures


def audit_states(chart, motion, hits, brushes):
    tracks = chart.get("hand_states", {})
    errors = validate_tracks(tracks, chart["duration"], hits)
    gestures = gesture_checks(chart, motion, tracks)
    illegal = inspect_brushes(chart, brushes, tracks)
    return {
        "counts": {
            h: {m: sum(q[2] == m for q in rows) for m in ("off", "touch", "tap")}
            for h, rows in tracks.items()
        },
        "failures": errors,
        "gestures": gestures,
        "early_clears": illegal,
        "passed": not errors and not illegal and all(e["passed"] for e in gestures),
    }
