"""Evaluate serialized motion in the browser, without using planned hand assignments."""

import hashlib
import json
import subprocess
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from itertools import combinations, groupby, pairwise, permutations
from math import atan2, ceil, degrees, floor, hypot, pi, sin
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory

from . import handplan, palms, pose_metrics
from .chart import parse
from .config import Movement
from .contact_states import active_intervals, audit_states, height, lift_curves
from .geometry import point
from .ik import WEB
from .phrasing import (
    RAILS,
    beat,
    hold_releases,
    jack_pads,
    jack_strikes,
    jacks,
    meeting,
    shift,
    turns,
)
from .strokes import alternatives, designs, scheduled_paths
from .sweeps import lap_overlay, lap_pads, wheel_runs
from .touch import full_panel, palm_offset, touch_strokes

FRAME = 1 / 60


def ticks(a, b, hz):
    return [i / hz for i in range(ceil(a * hz), floor(b * hz) + 1)]


def summarize(values):
    values = sorted(values)
    if not values:
        return {"count": 0, "mean": 0, "p95": 0, "maximum": 0}
    return {
        "count": len(values),
        "mean": fmean(values),
        "p95": values[int(len(values) * 0.95)],
        "maximum": max(values),
    }


def checkpoints(n):
    # Check between the generator's rail keys, including every corner.
    hz = 480 if n.kind in RAILS else 240
    return sorted(set(ticks(n.start, n.end, hz) + [t for t, _ in n.path]))


def stroke_side(hand, t, swap):
    return 1 - hand if swap is not None and t > swap else hand


def read_strokes(notes, config, distance, *, variants=None):
    """Find the best legal hand clock directly from the model playback.

    Evaluate the unshifted path as a separate diagnostic. Both hands must
    agree on the launch of a coupled rail. Coincident branches can
    share a single hand only over their entire overlapping interval.
    """
    if variants is None:
        variants = handplan.launches(notes, config)
    launches = {}
    for n in notes:
        if n.kind in RAILS and (n.kind != "wifi" or n.lane):
            launches.setdefault(beat(n.start), []).append(n)
    shared_ids = {id(q.source) for q in designs(notes, config).values() if q.shared}
    strokes = {}
    for t, group in launches.items():

        def evaluate(delay, group=group):
            paths = [shift(n, delay) for n in group]
            at = meeting(paths)
            options = []
            for swap in [None, at] if at is not None else [None]:
                # Check the unmodified chart branches. If a shared vertex
                # permits an exchange, both hands have to swap together.
                peaks = [
                    [
                        max(
                            distance(u, n.at(u), stroke_side(h, u, swap))
                            for u in checkpoints(n)
                        )
                        for h in (0, 1)
                    ]
                    for n in paths
                ]
                hands = min(
                    ((0,) * len(group), (1,) * len(group))
                    if all(id(n) in shared_ids for n in group)
                    else permutations((0, 1), len(group)),
                    key=lambda pair: max(row[h] for row, h in zip(peaks, pair)),
                )
                errors = [row[h] for row, h in zip(peaks, hands)]
                options.append((max(errors), delay, hands, errors, swap))
            return min(options, key=lambda row: row[0]), options[0][3]

        strict, single = evaluate(0)
        best, fixed = min(
            [(strict, single), *(evaluate(d) for d in variants.get(t, ()))],
            key=lambda row: row[0][0],
        )
        for i, n in enumerate(group):
            strokes[id(n)] = (best[1], best[2][i], strict[3][i], best[4], fixed[i])
    return strokes


def frame_bound(notes, radius, step_limit):
    """Lower bound on misses if only video frames count.

    For a strike off the 60 Hz grid, ±1 frame contains two frame times.
    A single palm can cover two distinct targets only if the step plus
    both 24 px tolerances spans their separation. With two palms, two
    such pairs must be disjoint. Ignore holds and any ambiguous group,
    so the bound cannot overstate the number of unavoidable misses.

    Also report a conditional bound. If an isolated button must be on
    screen, its hand cannot expose any other target on the second frame.
    This diagnostic never changes scoring or the chosen hand.
    """
    groups = {}
    for n in notes:
        if n.start == n.end:
            groups.setdefault(n.start, []).append(n)
    bounds = []
    for t, group in groups.items():
        if len(group) <= 2 or len(ticks(t - FRAME - 1e-8, t + FRAME + 1e-8, 60)) != 2:
            continue
        points = [n.path[0][1] for n in group]
        distances = {
            (i, j): radius * abs(points[i] - points[j])
            for i, j in combinations(range(len(points)), 2)
        }
        if min(distances.values()) <= 48 + 1e-6:
            continue
        pairs = [set(k) for k, d in distances.items() if d <= step_limit + 48 + 1e-6]
        two = any(a.isdisjoint(b) for a, b in combinations(pairs, 2))
        capacity = 2 + int(bool(pairs)) + int(two)
        connected = set().union(*pairs)
        isolated = [
            n.token
            for i, n in enumerate(group)
            if i not in connected and n.kind in ("tap", "star")
        ]
        if len(group) > capacity:
            bounds.append(
                {
                    "at": t,
                    "targets": [n.token for n in group],
                    "max_visible": capacity,
                    "min_misses": len(group) - capacity,
                    "isolated_buttons": isolated,
                    "min_misses_preserving_buttons": (
                        len(group) - min(capacity, 4 - len(isolated))
                        if len(isolated) <= 2
                        else None
                    ),
                }
            )
    return bounds


def sweep_groups(records):
    """Group measured contacts for stepping through a chord in playback order."""
    clusters = {}
    for hit in records:
        if hit["kind"] in RAILS:
            continue
        # The diagnostic 'at' on a hold is its worst error, not the attack.
        stamp = hit["at"] if hit["start"] == hit["end"] else hit["start"]
        clusters.setdefault(beat(hit["start"]), []).append(
            (beat(stamp), hit["hand"], hit["token"])
        )
    groups = []
    for start, hits in sorted(clusters.items()):
        if len(hits) < 3:
            continue
        steps = []
        for time, same_time in groupby(sorted(hits), key=lambda hit: hit[0]):
            hands = [{"hand": h, "token": token} for _, h, token in same_time]
            steps.append({"at": time, "hits": hands})
        groups.append({"start": start, "steps": steps})
    return groups


def rim_measurements(records, samples, config):
    """Measure one hand at a time from the scored contacts, not the planner."""
    groups = {}
    center = complex(*config["center"])
    for hand, side in enumerate("RL"):
        entries = [
            (
                beat(r["start"]),
                (int(r["token"][0]),)
                if r["kind"] in {"tap", "star", "hold"} and not r.get("pad")
                else (),
            )
            for r in records
            if r["hand"] == side and r["kind"] not in RAILS
        ]
        for run in wheel_runs(
            sorted(entries), movement_settings(config).sweep_interval
        ):
            stamps = ticks(run.start + 1e-6, run.end - 1e-6, 60)
            path = [samples[t][hand] for t in stamps]
            distances = [abs(a - b) for a, b in pairwise(path)]
            groups.setdefault(run.start, []).append(
                {
                    "hand": side,
                    "keys": "".join(map(str, run.keys)),
                    "end": run.end,
                    "direction": run.direction,
                    "radius_error_px": summarize(
                        [abs(abs(z - center) - config["radius"]) for z in path]
                    ),
                    "speed_change_px": summarize(
                        [abs(x - y) for x, y in pairwise(distances)]
                    ),
                }
            )
    return [{"start": t, "lanes": lanes} for t, lanes in sorted(groups.items())]


def contact_lift(motion, cabinet, records):
    """Distance off the glass, independent of the 2D search for a hit.

    The browser validates the serialized linear segments. On a hold or
    slide a lift maximum must be at an endpoint or an interior vertex.
    Missing optional depth channels mean the rig has no lift animation.
    """
    if not cabinet or not cabinet.get("articulation"):
        return None
    curves = lift_curves(motion)
    if not curves:
        return None
    gaps = []
    for record in records:
        peak = 0
        for hand, a, b in active_intervals(record):
            times, values = curves[hand]
            interior = values[bisect_right(times, a) : bisect_left(times, b)]
            peak = max(
                peak,
                abs(height(a, times, values)),
                abs(height(b, times, values)),
                max(map(abs, interior), default=0),
            )
        # Same depth scale as camera.js. Never add lift to x/y or retime a hit.
        gaps.append(0.14 * cabinet["reach_depth"] * peak)
    return summarize(gaps)


def withdrawals(raised, samples, hand, center, limits, radius):
    """Times immediately around each lift and the pass through the idle lane."""
    for _, run in groupby(enumerate(raised), lambda x: round(x[1] * 60) - x[0]):
        times = [t for _, t in run]
        nearest = min(times, key=lambda t: abs(samples[t][1 - hand] - center))
        # A raised hand adjusting its glove is not dodging. Count a
        # withdrawal only if another palm passes through the idle lane.
        if abs(samples[nearest][1 - hand] - center) > 0.37 * radius + 2:
            continue
        yield {
            "before": max(limits[0], times[0] - FRAME),
            "crossing": nearest,
            "after": min(limits[1], times[-1] + FRAME),
            "spacing_px": abs(samples[nearest][0] - samples[nearest][1]),
        }


def rest_measurements(motion, config, samples, records):
    """Recover idle windows from observed hits without reading the planner.

    Choose a single frame midpoint per window from the first palm sample.
    Check all other samples against that same midpoint, including the time
    before and after a dodge. A raised hand is reported separately.
    """
    center = complex(*config["center"])
    radius = config["radius"]
    duration = motion["Meta"]["Duration"]
    sensors = [
        point(group + str(i)) * radius
        for group in ("", "A", "B", "D", "E")
        for i in range(1, 9)
    ]
    sensors.append(0j)
    curves = lift_curves(motion)
    intervals, errors, clearance, separation, raised = [], [], [], [], []
    off_glass, off_spacing = [], []
    for h, hand in enumerate("RL"):
        occupied = sorted(
            (a, b)
            for r in records
            for side, a, b in active_intervals(r)
            if side == hand
        )
        targets = {
            f"{key - 1}–{key}": point(f"D{key}")
            * ((radius + 18) / abs(point(f"D{key}")))
            for key in ((6, 7, 8) if h == 0 else (2, 3, 4))
        }
        last = 0
        for i, (first, end) in enumerate([*occupied, (duration, duration)]):
            if first - last > 1.2:
                a = last + 0.48 if i else 0
                b = first - 0.48 if i < len(occupied) else duration
                times = ticks(a, b, 60)
                initial = samples[times[0]][h] - center
                label = min(targets, key=lambda k: abs(initial - targets[k]))
                target = targets[label]
                up = []
                for t in times:
                    z = samples[t][h] - center
                    nearest = min(abs(z - p) for p in sensors)
                    spacing = abs(samples[t][0] - samples[t][1])
                    if hand in curves and height(t, *curves[hand]) > 0.001:
                        up.append(t)
                        raised.append(abs(z - target))
                        off_glass.append(nearest)
                        off_spacing.append(spacing)
                    else:
                        clearance.append(nearest)
                        separation.append(spacing)
                        errors.append(abs(z - target))
                intervals.append(
                    {
                        "hand": hand,
                        "between": label,
                        "start": a,
                        "end": b,
                        "raised_frames": len(up),
                        "withdrawals": list(
                            withdrawals(
                                up,
                                samples,
                                h,
                                center + target,
                                (times[0], times[-1]),
                                radius,
                            )
                        ),
                        "frames": len(times),
                    }
                )
            last = max(last, end)
    return {
        "intervals": intervals,
        "settled_px": summarize(errors),
        "raised_px": summarize(raised),
        "nearest_sensor_px": min(clearance, default=None),
        "minimum_palm_spacing_px": min(separation, default=None),
        "raised_nearest_sensor_px": min(off_glass, default=None),
        "raised_minimum_spacing_px": min(off_spacing, default=None),
    }


def slide_timing(notes, config, samples, records):
    """Check the hand's launch against simai, independently of the renderer.

    Keep one record per physical rail (two WiFi lanes). The star tap can
    be played by the opposite hand, or followed by an intervening job.
    Only score hover stability for a direct same-hand continuation.
    """
    center = complex(*config["center"])
    radius = config["radius"]
    scored = (n for n in notes if n.kind != "wifi" or n.lane)
    pairs = zip(scored, records, strict=True)

    heads = {}
    presses = set()
    occupied = {"R": [], "L": []}
    for hit in records:
        hand = hit["hand"]
        if hit["kind"] == "star":
            heads[hit["token"], beat(hit["start"])] = hit
        if hit["kind"] in ("tap", "star") and hit["token"]:
            presses.add((hand, beat(hit["start"]), hit["token"][0]))
            # Both hands can land on a fan head. The closer of two
            # measured presses may differ by only a fraction of a pixel.
            if second := hit.get("coincident_hand"):
                presses.add((second, beat(hit["start"]), hit["token"][0]))
        if hit["start"] == hit["end"]:
            occupied[hand].append((hit["at"], hit["at"]))
        else:
            occupied[hand].append(
                (hit.get("stroke_start", hit["start"]), hit.get("release", hit["end"]))
            )

    waits, hovers, restrikes, errors, strokes = [], [], [], [], []
    transfers = []
    early = explicit = 0
    for note, hit in pairs:
        hand = hit["hand"]
        if note.kind not in RAILS:
            continue
        start = hit["stroke_start"]
        early += start < note.start - 1e-7
        if note.lane != 1:
            waits.append(1000 * (note.start - note.head))
            explicit += note.explicit_wait
        previous = heads.get((note.token, beat(note.head)))
        strokes.append(
            {
                "token": note.token,
                "kind": note.kind,
                "lane": note.lane,
                "head_s": note.head,
                "tap_hand": previous["hand"] if previous else None,
                "tap_s": previous["at"] if previous else None,
                "explicit_wait": note.explicit_wait,
                "wait_ms": (note.start - note.head) * 1000,
                "guide_start_s": note.start,
                "slide_ms": (note.end - note.start) * 1000,
                "stroke_hand": hand,
                "end_hand": hit.get("end_hand", hand),
                "handoff_s": hit.get("handoff_s"),
                "stroke_start_s": start,
                "passes": hit.get("passes", [[start, note.end]]),
                "handoffs": hit.get("handoffs", []),
                "delay_ms": (start - note.start) * 1000,
                "stroke_ms": (note.end - start) * 1000,
                "end_s": note.end,
                "maximum_px": hit.get("px"),
            }
        )
        if (
            not previous
            or hand != previous["hand"]
            or not 1e-6 < start - previous["at"] <= 1.2
        ):
            continue
        # A star can coincide exactly with the launch of a different
        # rail. Test the whole open interval, not adjacency in note order.
        if any(
            a < start - 1e-6 and b > previous["at"] + 1e-6 for a, b in occupied[hand]
        ):
            continue
        target = center + radius * note.path[0][1]
        times = ticks(previous["at"], start, 60)
        deviations = [abs(samples[t]["RL".index(hand)] - target) for t in times]
        if not deviations:
            continue
        interval = {
            "token": note.token,
            "hand": hand,
            "tap": previous["at"],
            "launch": note.start,
            "stroke_start": start,
            "end": note.end,
            "frames": len(times),
            "maximum_px": max(deviations),
        }
        # Identify a second press from the chart and the actual hand.
        # Both contact instants are still checked by the ordinary tap
        # and stroke tests. The open interval is an intentional release.
        if (hand, beat(start), note.token[0]) in presses:
            restrikes.append(interval)
        elif "guide_offset_px" in hit:
            # A split launch can deliberately start away from the
            # tapped head. The transfer is free flight. Still check the
            # measured landing, the entire guide and all scored sensors.
            transfers.append(
                {
                    **interval,
                    "guide_offset_px": hit["guide_offset_px"],
                    "launch_error_px": hit["launch_error_px"],
                }
            )
        else:
            errors.extend(deviations)
            hovers.append(interval)
    return {
        "rails": len(strokes),
        "strokes": sorted(strokes, key=lambda q: q["head_s"]),
        "wait_ms": summarize(waits),
        "explicit_waits": explicit,
        "early_strokes": early,
        "hover_px": summarize(errors),
        "hovers": hovers,
        "restrikes": restrikes,
        "transfers": transfers,
    }


def hand_scale(config):
    cam = config.get("cabinet") or {}
    return cam.get("hand_scale") if cam.get("palm_slides") else None


def release_candidates(notes, config):
    if config.get("slide_mode") != "adaptive" or not hand_scale(config):
        return {}
    return hold_releases(notes, movement_settings(config).sweep_interval)


def movement_settings(config):
    return Movement.model_validate(config.get("movement", {}))


def surface_requests(notes, config, timing=()):
    """Sample the authored clock, the contact clock and nearby video frames."""
    requests = {}
    radius = config.get("radius", 340)
    clocks = {
        id(n): t for q in designs(notes, config).values() for n, t, _ in q.contacts()
    }
    targets = set(clocks)
    others = [n for n in notes if id(n) not in targets]
    for stroke in touch_strokes(others, radius, hand_scale=hand_scale(config)):
        targets.update(id(n) for n in stroke.sensors)
        if stroke.sensor_times:
            clocks.update(
                zip(map(id, stroke.sensors), stroke.sensor_times, strict=True)
            )
    for i, n in enumerate(notes):
        if id(n) not in targets:
            continue
        p = complex(*config["center"]) + radius * n.path[0][1]
        for time in (
            checkpoints(n)
            if n.kind == "touch-hold"
            else {
                n.start,
                clocks.get(id(n), n.start),
                *ticks(n.start - FRAME - 1e-8, n.start + FRAME + 1e-8, 60),
            }
        ):
            if time >= 0:
                row = requests.setdefault(time, {"time": time})
                row.setdefault("targets", []).append([i, p.real, p.imag])
    interval = movement_settings(config).jack_interval
    strikes = jack_strikes(notes, interval)
    for run in jacks(notes, interval):
        for n in run:
            t = n.start
            for time in (t, floor(t * 60 + 0.5) / 60):
                requests.setdefault(time, {"time": time})["strike"] = strikes[
                    beat(t)
                ].side
    # Request cached masks at every checkpoint of a broad double rail.
    # Targets are derived from chart geometry, never from the animated
    # glove. For an inward WiFi also keep the original outer line as a
    # separate diagnostic on the very same set of masks.
    indices = {id(n): i for i, n in enumerate(notes)}
    delays = dict(timing)
    for launch, choices in alternatives(
        notes, config, {t: [dt] for t, dt in delays.items()}
    ):
        for trace in choices.get(delays.get(launch, 0), choices[0]):
            if not trace.physical:
                continue
            idx = indices[id(trace.source)]
            for segment in trace.passes:
                for t in checkpoints(segment):
                    z = complex(*config["center"]) + segment.at(t) * radius
                    row = requests.setdefault(t, {"time": t})
                    # The two target masks are kept separately for a shared
                    # stroke. An idle or passing glove cannot rescue it.
                    key = "targets" if trace.shared else "rails"
                    if trace.inset:
                        row.setdefault(key, []).append([f"outer-{idx}", z.real, z.imag])
                        z = (
                            complex(*config["center"])
                            + trace.target(segment.at(t)) * radius
                        )
                    row.setdefault(key, []).append([idx, z.real, z.imag])
    return [requests[t] for t in sorted(requests)]


def measure_touch(notes, config, samples, distance, surfaces, styled):
    """Lock one actual hand to a whole arc. Never switch at a crossing."""
    index = {id(n): i for i, n in enumerate(notes)}
    masks = {(i, t): (a, b) for i, t, a, b in (surfaces or {}).get("touches", [])}
    groups, fixed = [], {}
    radius = config["radius"]
    cabinet = config.get("cabinet") or {}
    offset = cabinet.get("touch_offset_px", (0, 0))
    sweep_offset = cabinet.get("touch_sweep_offset_px") or offset

    def measure(g, sensors, hand, peak, wide, contacts=None):
        rows = []
        for n in sensors:
            i = index[id(n)]
            t, owner = (contacts or {}).get(id(n), (n.start, None))
            frames = [
                k
                for k in ticks(n.start - FRAME - 1e-8, n.start + FRAME + 1e-8, 60)
                if k in samples
            ]
            row = {
                "token": n.token,
                "time": n.start,
                "hit": t,
                "center_px": distance(t, n.path[0][1], hand),
                "gap_px": masks.get((i, t), (25, 25))[hand],
                "frame_gap_px": min(
                    (masks.get((i, k), (25, 25))[hand] for k in frames), default=25
                ),
            }
            if n.kind == "touch-hold":
                points = checkpoints(n)
                gaps = [masks.get((i, u), (25, 25))[hand] for u in points]
                row.update(
                    end=n.end,
                    samples=len(points),
                    center_px=max(distance(u, n.path[0][1], hand) for u in points),
                    gap_px=max(gaps),
                    frame_gap_px=max(
                        (
                            v
                            for u, v in zip(points, gaps)
                            if abs(u * 60 - round(u * 60)) < 1e-6
                        ),
                        default=max(gaps),
                    ),
                )
            if owner is not None:
                row["on_slide"] = owner
            rows.append(row)
            fixed[id(n)] = hand, wide, row
        rails = {r["on_slide"] for r in rows if "on_slide" in r}
        groups.append(
            {
                "start": g.start,
                "end": g.end,
                "hand": "RL"[hand],
                "wide": wide,
                "guide_peak_px": peak,
                "hits": rows,
                **({"on_slide": rails.pop()} if len(rails) == 1 else {}),
            }
        )

    # Identify the carrier on the replayed guide first. A free hand or a
    # conveniently close but lifted glove cannot rescue an on-rail TOUCH.
    for _, trace, hand, peak, _ in styled.values():
        if trace.sensors:
            contacts = {id(n): (t, index[id(rail)]) for n, t, rail in trace.contacts()}
            measure(
                trace.combined(guide=True), trace.sensors, hand, peak, True, contacts
            )
    remaining = [n for n in notes if id(n) not in fixed]
    panels = defaultdict(list)
    for stroke in touch_strokes(remaining, radius, hand_scale=hand_scale(config)):
        g = stroke.guide
        times = checkpoints(g)
        if stroke.grips:
            peak, hand = min(
                (max(distance(t, pad.at(t), h) for t in times), h)
                for h, pose in enumerate(stroke.grips)
                if pose
                for pad in [pose.path(g)]
            )
            contacts = None
            if stroke.sensor_times:
                contacts = {
                    id(n): (t, None)
                    for n, t in zip(stroke.sensors, stroke.sensor_times, strict=True)
                }
            measure(g, stroke.sensors, hand, peak, True, contacts)
            if (
                g.kind == "touch_group"
                and peak <= 24
                and all(
                    (index[id(n)], t) in masks
                    for n, t in zip(stroke.sensors, stroke.sensor_times, strict=True)
                )
            ):
                panels[beat(g.head)].extend(stroke.sensors)
            continue
        wide = any(n.token.startswith("B") for n in stroke.sensors)
        pad = sweep_offset if g.kind == "wide_arc" else offset
        peak, hand = min(
            (max(distance(t, g.at(t) + shift, h) for t in times), h)
            for h in (0, 1)
            for shift in [palm_offset(h, pad, radius) if wide else 0j]
        )
        measure(g, stroke.sensors, hand, peak, wide)
    for panel in panels.values():
        if not full_panel(panel):
            continue
        hits = [fixed[id(n)][2] for n in panel]
        direct = sorted(
            r["hit"]
            for r in hits
            if r["gap_px"] <= 24 and abs(r["hit"] - r["time"]) <= FRAME
        )
        # The complete panel is connected. Require real contacts on at
        # least 51% of its distinct sensors before crediting the others.
        required = ceil(len(hits) * 0.51)
        if len(direct) >= required:
            for hit in hits:
                hit["group_at"] = direct[required - 1]
                hit["group_direct"] = len(direct)
                hit["group_required"] = required
    return groups, fixed


def guide_errors(traces, hands, distance, headings, config):
    """Replay each candidate's actual guide before choosing its start time.

    A late straight guide may pass closer to a separated palm than the
    uncorrected on-time guide. Apply the same geometric correction to
    every candidate. Contact scores still come from the original rails.
    """
    paths = [list(q.guides) for q in traces]
    if (
        headings
        and len(traces) == 2
        and all(q.paired and q.source.kind == "slide" for q in traces)
    ):
        r, l = hands.index(0), hands.index(1)
        for i, (a, b) in enumerate(zip(paths[r], paths[l])):
            if abs(a.start - b.start) > 1e-5 and traces[r].pair_start is None:
                continue
            paths[r][i], paths[l][i] = palms.adjust(
                (a, b),
                (traces[r].passes[i], traces[l].passes[i]),
                headings,
                config["radius"],
                config["cabinet"]["hand_scale"],
            )
    return [
        max(
            distance(u, p.at(u), h ^ (trace.relay and j == 1))
            for j, p in enumerate(guides)
            for u in checkpoints(p)
        )
        for guides, h, trace in zip(paths, hands, traces)
    ]


def match_traces(notes, config, distance, headings=None, *, variants=None):
    """Identify a whole hand and one launch per coupled group. Use no
    exported assignments or clearing times to select a clock.
    """
    mapping = {}
    if variants is None:
        variants = handplan.launches(notes, config)
    indices = {id(n): i for i, n in enumerate(notes)}
    for t, choices in alternatives(notes, config, variants):
        candidates = []
        for delay, traces in choices.items():
            count = len(traces)
            choices_of_hands = (
                ((0,) * count, (1,) * count)
                if all(q.shared for q in traces)
                else permutations((0, 1), count)
            )
            for hands in choices_of_hands:
                errors = guide_errors(traces, hands, distance, headings, config)
                candidates.append((max(errors), delay, hands, errors))
        _, delay, hands, errors = min(candidates)
        selected = choices[delay]
        for err, h, trace in zip(errors, hands, selected):
            mapping[id(trace.source)] = (
                indices[id(trace.source)],
                trace,
                h,
                err,
                delay,
            )
    return mapping


def strike_order(hit):
    error, dt, *_ = hit
    if error <= 2 and dt < 1e-7:
        return 0, dt, error
    # Prioritise hits within the calibrated IK error. A rail check can
    # fall less than half a pixel before a sweep's real contact.
    if error <= 0.08:
        return 1, dt, error
    if error <= 0.5:
        return 2, dt, error
    return 3, error, dt


def assess(
    notes, config, times, samples, surfaces=None, *, motion=None, manual_starts=()
):
    center = complex(*config["center"])
    radius = config["radius"]
    movement = movement_settings(config)
    pads = jack_strikes(notes, movement.jack_interval)
    inner = lap_pads(notes, movement.sweep_interval)
    releases = release_candidates(notes, config)

    def distance(t, z, hand):
        return abs(center + radius * z - samples[t][hand])

    variants = handplan.launches(notes, config, manual_starts)
    strokes = read_strokes(notes, config, distance, variants=variants)
    camera = config.get("cabinet") or {}
    depth = lift_curves(motion) if motion and camera.get("articulation") else {}
    headings = (
        palms.replay_angles(motion, config.get("button_contact") == "middle")
        if motion and camera.get("native") and camera.get("articulation")
        else None
    )
    styled = match_traces(notes, config, distance, headings, variants=variants)
    gaps = {(i, u): gap for i, u, gap in (surfaces or {}).get("rails", [])}
    masks = {(i, t): (a, b) for i, t, a, b in (surfaces or {}).get("touches", [])}
    broad = []

    touch_groups, fixed_touches = measure_touch(
        notes, config, samples, distance, surfaces, styled
    )
    retimed = []
    follow_misses = []
    performed = {}
    positions = []
    delays = []
    misses = []
    middle = []
    discrete = []
    frame_misses = []
    records = []
    for note_index, n in enumerate(notes):
        start, end = n.start, n.end
        early = None
        pad = pads.get(beat(start)) if n.kind in ("tap", "star") else None
        sector = inner.get(note_index)
        touch = fixed_touches.get(id(n))
        if touch:
            hand, wide, hit = touch
            t = hit["hit"]
            delay = abs(t - start)
            err = hit["gap_px"] if wide else hit["center_px"]
            errors = [err]
            frame_error = (
                hit["frame_gap_px"]
                if wide
                else min(
                    distance(t, n.path[0][1], hand)
                    for t in ticks(start - FRAME - 1e-8, start + FRAME + 1e-8, 60)
                    if t in samples
                )
            )
        elif id(n) in styled:
            idx, trace, hand, guide_peak, offset = styled[id(n)]
            strict_px = strokes[id(n)][2]
            swap = trace.folds[0] if len(trace.folds) % 2 else None
            path = trace.combined()
            fixed = max(distance(t, n.at(t), hand) for t in checkpoints(n))
            errors = []
            sampled = []
            centers = []
            instants = []
            for segment in trace.passes:
                for t in checkpoints(segment):
                    center_error = distance(
                        t, segment.at(t), hand ^ (sum(t > at for at in trace.folds) % 2)
                    )
                    centers.append(center_error)
                    value = gaps.get((idx, t), 25) if trace.paired else center_error
                    if trace.shared:
                        value = masks.get((idx, t), (25, 25))[hand]
                    if abs(t * 60 - round(t * 60)) < 1e-6:
                        sampled.append(value)
                    errors.append(value)
                    instants.append(t)
            frame_error = max(sampled, default=max(errors))
            err = max(errors)
            t = instants[errors.index(err)]
            delay = 0
            op = {
                "token": n.token,
                "start": n.start,
                "end": n.end,
                "hand": "RL"[hand],
                "guide_peak_px": guide_peak,
                "center_px": max(centers),
                "peak_px": err,
                "passes": [[p.start, p.end] for p in trace.passes],
                "handoffs": list(trace.folds),
                "rest": list(trace.rest) if trace.rest else None,
                "paired": trace.paired,
                "samples": len(errors),
                "index": idx,
            }
            if trace.inset:
                op["inset"] = True
                op["outer_gap_px"] = max(
                    gaps.get((f"outer-{idx}", u), 25) for u in instants
                )
            if trace.shared:
                op["shared"] = [styled[id(q)][0] for q in trace.shared]
            broad.append(op)
        elif start == end:
            options = times[
                bisect_left(times, start - FRAME - 1e-8) : bisect_right(
                    times, start + FRAME + 1e-8
                )
            ]
            # Reconstruct the unique numbered surface from the source chart.
            # The idle hand cannot rescue a miss on an alternating strike.
            target = pad.position if pad else point(sector) if sector else n.path[0][1]
            candidates = (pad.side,) if pad else (0, 1)
            err, delay, t, hand = min(
                (
                    (distance(t, target, h), abs(t - start), t, h)
                    for t in options
                    for h in candidates
                ),
                key=strike_order,
            )
            errors = [err]
            frame_error = min(
                distance(t, target, h)
                for h in candidates
                for t in ticks(start - 1e-8 - FRAME, start + FRAME + 1e-8, 60)
                if t in samples
            )
        else:
            offset, forced, strict_px, swap, fixed = strokes.get(
                id(n), (0, None, None, None, None)
            )
            path = shift(n, offset)
            points = checkpoints(path)
            # One physical hand covers the entire hold or uninterrupted rail.
            errors, hand = min(
                (
                    (
                        [
                            distance(t, path.at(t), stroke_side(h, t, swap))
                            for t in points
                        ],
                        h,
                    )
                    for h in ((0, 1) if forced is None else (forced,))
                ),
                key=lambda item: max(item[0]),
            )
            err = max(errors)
            # Check the original, uncut hold first. A fallback must
            # cover every sample through the eligible release, including
            # the exact boundary. Neither the hand plan nor the state
            # track is accepted as evidence that a palm was present.
            until = releases.get(id(n))
            if err > 24 and until is not None and until in samples:
                prefix = sorted({u for u in points if u < until} | {until})
                held, side = min(
                    (([distance(u, n.at(u), h) for u in prefix], h) for h in (0, 1)),
                    key=lambda pair: max(pair[0]),
                )
                if max(held) <= 24:
                    early = {
                        "release": until,
                        "retained_fraction": (until - start) / (end - start),
                        "full_hold_px": max(distance(u, n.at(u), side) for u in points),
                    }
                    points, errors, hand = prefix, held, side
                    err = max(held)
            t = points[errors.index(err)]
            delay = 0
            frame_error = max(
                (
                    distance(t, path.at(t), stroke_side(hand, t, swap))
                    for t in ticks(path.start, until if early else end, 60)
                ),
                default=err,
            )
        # Resolve a subpixel tie using the independently measured
        # depth channel. A hovering glove cannot rescue a missing press.
        coincident = False
        if (
            n.kind in ("tap", "star")
            and not pad
            and not sector
            and start == end
            and err <= 0.08
            and (other := distance(t, n.path[0][1], 1 - hand)) <= 0.08
        ):
            if depth:
                raised = [
                    abs(height(t, *depth[side])) * 0.14 * camera["reach_depth"] > 0.1
                    for side in "RL"
                ]
                if raised[hand] and not raised[1 - hand]:
                    hand = 1 - hand
                    err = other
                    errors = [err]
                coincident = not any(raised)
            else:
                coincident = True
        record = {
            "token": n.token,
            "hand": "RL"[hand],
            "kind": n.kind,
            "lane": n.lane,
            "start": start,
            "end": end,
            "at": t,
            "px": err,
            "ms": 1000 * delay,
            "frame_px": frame_error,
        }
        if early:
            record.update(early)
        if coincident:
            record["coincident_hand"] = "RL"[1 - hand]
            record["coincident_px"] = other
        if n.kind == "wifi" and not n.lane:
            middle.append(record)
            continue
        if pad or sector:
            record["pad"] = pad.pad if pad else sector
            record["outer_only_px"] = distance(t, n.path[0][1], hand)
        if touch and wide:
            record["palm_center_px"] = hit["center_px"]
            record["palm_gap_px"] = hit["gap_px"]
            if "on_slide" in hit:
                record["on_slide"] = hit["on_slide"]
            if "group_at" in hit:
                record.update(
                    group_at=hit["group_at"],
                    group_direct=hit["group_direct"],
                    group_required=hit["group_required"],
                    group_credited=err > 24,
                )
        if n.kind in RAILS:
            record.update(
                head=n.head,
                wait_ms=1000 * (n.start - n.head),
                slide_ms=1000 * (n.end - n.start),
                stroke_start=path.start,
                delay_ms=offset * 1000,
                follow_px=strict_px,
                end_px=distance(end, n.at(end), stroke_side(hand, end, swap)),
            )
            if id(n) in styled:
                if trace.paired and n.kind == "wifi":
                    origin = trace.guides[0].path[0][1]
                    gap = abs(origin - n.path[0][1])
                    if gap > 1e-6:
                        record["guide_offset_px"] = gap * radius
                        record["launch_error_px"] = distance(path.start, origin, hand)
                record["passes"] = op["passes"]
                record["handoffs"] = op["handoffs"]
                record["end_hand"] = "RL"[hand ^ (len(trace.folds) % 2)]
                record["end_px"] = errors[-1]
            if swap is not None:
                record.update(
                    handoff_s=swap, end_hand="RL"[1 - hand], single_hand_px=fixed
                )
            if offset:
                retimed.append(record)
            if strict_px > 24:
                follow_misses.append(record)
        performed[id(n)] = record["hand"]
        records.append(record)
        positions.extend(errors)
        discrete.append(frame_error)
        delays.append(delay * 1000)
        if (err > 24 and not record.get("group_credited")) or delay > FRAME + 1e-8:
            misses.append(record)
        if frame_error > 24:
            frame_misses.append(record)
    trills = []
    changes = Counter()
    for a, b, c, repeat in turns(notes, movement.alternation_interval):
        hands = "".join(performed[id(n)] for n in (a, b, c))
        changes[sum(x != y for x, y in pairwise(hands))] += 1
        if repeat:
            trills.append(
                {
                    "start": a.start,
                    "end": c.start,
                    "keys": "".join(n.token[0] for n in (a, b, c)),
                    "hands": hands,
                }
            )
    kinds = Counter(r["kind"] for r in records)
    together = Counter(beat(n.start) for n in notes if n.kind not in RAILS)
    late = [
        {**r, "group_size": together[beat(r["start"])]} for r in records if r["ms"] > 8
    ]
    by_kind = {}
    for kind in sorted(kinds):
        hits = [r for r in records if r["kind"] == kind]
        by_kind[kind] = {
            "contacts": len(hits),
            "maximum_px": max(r["px"] for r in hits),
            "maximum_ms": max(r["ms"] for r in hits),
            "over_8ms": sum(r["ms"] > 8 for r in hits),
            "frame60_misses": sum(r["frame_px"] > 24 for r in hits),
            "misses": sum(r["kind"] == kind for r in misses),
        }
    return {
        "direction_changes": {
            "total": changes.total(),
            "alternating": changes[2],
            "one_switch": changes[1],
            "same_hand": changes[0],
        },
        "trills": trills,
        "alternated": sum(q["hands"] in ("RLR", "LRL") for q in trills),
        "retimed": retimed,
        "early_releases": [r for r in records if "release" in r],
        "group_credits": [r for r in records if r.get("group_credited")],
        "follow_misses": follow_misses,
        "contacts": len(records),
        "kinds": dict(kinds),
        "by_kind": by_kind,
        "over_8ms": len(late),
        "outside_target": late,
        "frame60_coverage": 1 - len(frame_misses) / len(records),
        "coverage": 1 - len(misses) / len(records),
        "position_px": summarize(positions),
        # Keep the original accuracy check on each driven centre, even
        # for a path whose sensors are contacted by a broader palm.
        "control_px": summarize(
            [r["px"] for r in records if "passes" not in r and "palm_gap_px" not in r]
            + [g["guide_peak_px"] for g in [*touch_groups, *broad]]
        ),
        "timing_ms": summarize(delays),
        "misses": misses,
        "frame60_px": summarize(discrete),
        "frame60_misses": frame_misses,
        "wifi_middle_diagnostic": middle,
        "touch_strokes": touch_groups,
        "palm_slides": broad,
        "rail_overlap": (surfaces or {}).get("separation", {}),
    }, records


def jack_measurements(notes, records, samples, motion, config):
    """Read the striking and releasing palms at each successive contact."""
    rows = {beat(r["start"]): r for r in records if "pad" in r}
    cabinet = config.get("cabinet") or {}
    curves = lift_curves(motion) if cabinet.get("articulation") else {}
    center = complex(*config["center"])
    groups = []
    interval = movement_settings(config).jack_interval
    for run in jacks(notes, interval):
        strikes = [rows[beat(n.start)].copy() for n in run]
        for i, strike in enumerate(strikes):
            t = strike["at"]
            palms = samples[t]
            h = "RL".index(strike["hand"])
            strike["spacing_px"] = abs(palms[0] - palms[1])
            # The most accurate frame is not always the one visible on
            # this beat. Use one nearest frame for both hands and depths.
            frame = floor(t * 60 + 0.5)
            displayed = samples.get(frame / 60)
            if displayed is not None:
                strike["nearest_frame"] = frame
                aim = center + config["radius"] * point(strike["pad"])
                strike["nearest_px"] = abs(displayed[h] - aim)
            if 0 < i < len(strikes) - 1:
                other = strikes[i - 1]
                previous = samples[other["at"]][1 - h]
                strike["release_px"] = abs(palms[1 - h] - previous)
                if displayed is not None and "nearest_frame" in other:
                    last = samples[other["nearest_frame"] / 60][1 - h]
                    strike["frame_release_px"] = abs(displayed[1 - h] - last)
                if curves:
                    scale = 0.14 * cabinet["reach_depth"]
                    curve = curves[other["hand"]]
                    strike["lift_px"] = scale * height(t, *curve)
                    if displayed is not None:
                        strike["frame_lift_px"] = scale * height(frame / 60, *curve)
        # Merely parking both hands on their respective targets cannot
        # produce a sequence of strikes. Check the release at the other
        # hand's beat as well as the actual contact.
        released = all(
            m["release_px"] > 24 and (not curves or m["lift_px"] > 10)
            for m in strikes[1:-1]
        )
        groups.append(
            {
                "key": run[0].token[0],
                "start": run[0].start,
                "end": run[-1].start,
                "strikes": strikes,
                "hands": "".join(r["hand"] for r in strikes),
                "released": released,
                "visible_at_60fps": (
                    all(m.get("nearest_px", float("inf")) <= 24 for m in strikes)
                    and len({m["nearest_frame"] for m in strikes}) == len(strikes)
                    and all(
                        m["frame_release_px"] > 24
                        and (not curves or m["frame_lift_px"] > 10)
                        for m in strikes[1:-1]
                    )
                ),
                "outer_only_misses": sum(r["outer_only_px"] > 24 for r in strikes),
            }
        )
    return groups


def low_key(n):
    if n.kind in ("tap", "star", "hold", "slide", "wifi"):
        for key in ("4", "5"):
            if abs(n.path[-1][1] - point(key)) < 1e-6:
                return key
    return None


def joint_times(notes, times):
    """Measure low keys, transitions and all sustained contacts in playback."""
    selected = set()
    touches = {beat(n.start) for n in notes if n.kind == "touch"}
    for n in notes:
        if n.kind in RAILS or n.kind in ("hold", "touch-hold"):
            selected.update(ticks(n.start, n.end, 60))
        if n.kind == "slide" and beat(n.start) in touches:
            selected.update(ticks(n.start - 0.05, n.end + 0.05, 60))
        if low_key(n):
            if n.start == n.end:
                a = bisect_left(times, n.start - FRAME - 1e-8)
                b = bisect_right(times, n.start + FRAME + 1e-8)
                selected.update(times[a:b])
            else:
                selected.add(n.end if n.kind in RAILS else n.start)
    return sorted(selected)


def low_reaches(notes, records, poses):
    """Measure the projected bones on the actual striking side."""
    if not poses:
        return []
    results = []
    scored = (n for n in notes if n.kind != "wifi" or n.lane)
    for n, record in zip(scored, records, strict=True):
        if not (key := low_key(n)):
            continue
        t = record["at"] if n.start == n.end else n.end if n.kind in RAILS else n.start
        hand = record.get("end_hand", record["hand"])
        x, y, u, v, a, b = poses[t]["RL".index(hand)]
        results.append(
            {
                "at": t,
                "key": key,
                "hand": hand,
                "own_side": hand == ("L" if key == "4" else "R"),
                "upper_deg": abs(degrees(atan2(u - x, v - y))),
                "forearm_px": hypot(a - u, b - v),
            }
        )
    return results


def peak_acceleration(points):
    """Maximum change of 2D velocity in pixels per display frame squared."""
    velocity = (b - a for a, b in pairwise(points))
    return max((abs(b - a) for a, b in pairwise(velocity)), default=0.0)


def touch_slides(notes, records, samples, radius, poses=None):
    """Compare the authored and played pace of touch-fed slides in pixels."""
    touches = {beat(n.start) for n in notes if n.kind == "touch"}
    results = []
    scored = (n for n in notes if n.kind != "wifi" or n.lane)
    for n, r in zip(scored, records, strict=True):
        if n.kind != "slide" or beat(n.start) not in touches:
            continue
        h = "RL".index(r["hand"])
        start = r["stroke_start"]
        times = [t for t in ticks(n.start - 0.05, n.end + 0.05, 60) if t in samples]
        # Follow the same physical arm through preparation, any exchange
        # at the shared vertex, and the first frames of recovery.
        steps = [abs(samples[t][h] - samples[s][h]) for s, t in pairwise(times)]
        palm_peak = peak_acceleration(samples[t][h] for t in times)
        elbow_peak = None
        if poses:
            elbow_peak = peak_acceleration(complex(*poses[t][h][2:4]) for t in times)
        length = radius * sum(abs(p - q) for (_, p), (_, q) in pairwise(n.path))
        results.append(
            {
                "token": n.token,
                "hand": r["hand"],
                "end_hand": r.get("end_hand", r["hand"]),
                "start": n.start,
                "end": n.end,
                "stroke_start": start,
                "delay_ms": r["delay_ms"],
                "slide_ms": r["slide_ms"],
                "stroke_ms": 1000 * (n.end - start),
                "distance_px": length,
                "speed_factor": (n.end - n.start) / (n.end - start),
                "peak_step_px": max(steps, default=0),
                "peak_speed_change_px": max(
                    (abs(x - y) for x, y in pairwise(steps)), default=0
                ),
                "peak_palm_acceleration_px_per_frame2": palm_peak,
                "peak_elbow_acceleration_px_per_frame2": elbow_peak,
                "end_px": r["end_px"],
            }
        )
    return results


def sample_times(notes, chart, motion):
    """Return the exact clock for comparing independent motion replays."""
    times = set(ticks(0, chart["duration"], 60))
    times.update(release_candidates(notes, chart["config"]).values())
    carried = set()
    for trace in designs(notes, chart["config"]).values():
        for n, t, _ in trace.contacts():
            carried.add(id(n))
            times.add(t)
    for stroke in touch_strokes(
        [n for n in notes if id(n) not in carried],
        chart["config"].get("radius", 340),
        hand_scale=hand_scale(chart["config"]),
    ):
        times.update(checkpoints(stroke.guide))
        times.update(stroke.sensor_times)
    variants = handplan.launches(notes, chart["config"], chart.get("manual_starts"))
    for _, choices in alternatives(notes, chart["config"], variants):
        for traces in choices.values():
            for trace in traces:
                for segment in (*trace.passes, *trace.guides):
                    times.update(checkpoints(segment))
    for n in notes:
        times.update(checkpoints(n))
        if n.kind in RAILS and (n.kind != "wifi" or n.lane):
            for offset in variants.get(beat(n.start), ()):
                times.update(checkpoints(shift(n, offset)))
    axes = {a["id"] for arm in chart["config"]["arms"] for a in arm["axes"]}
    for curve in motion["Curves"]:
        if curve["Id"] in axes:
            times.update(curve["Segments"][::3])
    return sorted(times)


def verify(sid, entry):
    # A terminated browser must not replace the last measured palms with
    # a pending list of sample times. Publish the report after its evidence.
    with TemporaryDirectory(dir="tmp") as cache:
        return _measure(sid, entry, Path(cache))


def _measure(sid, entry, cache):
    files = {k: Path(v) for k, v in entry["files"].items()}
    chart_bytes = files["chart.json"].read_bytes()
    motion_bytes = files["motion.json"].read_bytes()
    chart = json.loads(chart_bytes)
    motion = json.loads(motion_bytes)
    _meta, notes = parse(
        files["track.mp3"].with_name("maidata.txt").read_text(encoding="utf-8-sig"),
        chart["difficulty"],
    )
    if any(chart[k] != json.loads(json.dumps(v)) for k, v in _meta.items()) or chart[
        "notes"
    ] != [n.export() for n in notes]:
        raise ValueError("Chart data mismatch")
    duration = chart["duration"]
    if abs(duration - motion["Meta"]["Duration"]) > 1e-6:
        raise ValueError("Duration mismatch")
    times = sample_times(notes, chart, motion)
    root = Path("artifacts/evidence") / sid
    shots = {}
    for kind in ("wifi", "slide", "hold", "touch"):
        n = next((n for n in notes if n.kind == kind), None)
        if n:
            shots[str(root / f"{kind}.jpg")] = (n.start + n.end) / 2
    densest = Counter(n.start for n in notes if n.start == n.end).most_common(1)
    if densest and densest[0][1] > 2:
        shots[str(root / "sweep.jpg")] = densest[0][0]
    shots[str(root / "end.jpg")] = duration
    requests = surface_requests(notes, chart["config"], chart.get("strokes", []))
    dest = cache / "samples.json"
    dest.write_text(
        json.dumps(
            {
                "times": times,
                "low": joint_times(notes, times),
                "surfaces": requests,
                "shots": {str(cache / Path(path).name): t for path, t in shots.items()},
                "solo": str(cache / "chart.jpg"),
            }
        )
    )
    subprocess.run(["node", WEB / "browser.mjs", "check", sid, dest], check=True)
    result = json.loads(dest.read_text())
    samples = {
        t: (complex(a, b), complex(c, d))
        for t, (a, b, c, d) in zip(times, result.pop("samples"), strict=True)
    }
    surfaces = result.pop("surfaces", None)
    stats, records = assess(
        notes,
        chart["config"],
        times,
        samples,
        surfaces,
        motion=motion,
        manual_starts=chart.get("manual_starts"),
    )
    poses = dict(result.pop("lower"))
    # The overlay must clear the same geometry as the independently measured
    # palm strokes. Never consult this rendering hint to find a hit.
    expected = sorted(
        {(beat(n["start"]), beat(n["delay_ms"] / 1000)) for n in stats["retimed"]}
    )
    overlay_matches = expected == [
        tuple(pair) for pair in chart.get("strokes", [])
    ] and chart.get("clearing_paths", {}) == scheduled_paths(
        notes, expected, chart["config"]
    )
    movement = movement_settings(chart["config"])
    overlay_matches &= chart.get("lap_pads", {}) == lap_overlay(
        notes, movement.sweep_interval
    )
    interval = movement.jack_interval
    overlay_matches &= chart.get("jack_pads", {}) == jack_pads(notes, interval)
    trajectory = [samples[t] for t in ticks(0, duration, 60)]
    velocities = [[b[h] - a[h] for a, b in pairwise(trajectory)] for h in (0, 1)]
    limit = 2 * sin(pi / 8) * chart["config"]["radius"]
    result.update(
        stats,
        step_limit_px=limit,
        sweeps=sweep_groups(records),
        rim_sweeps=rim_measurements(records, samples, chart["config"]),
        jacks=jack_measurements(notes, records, samples, motion, chart["config"]),
        jack_visibility=(surfaces or {}).get("visibility", []),
        low_reaches=low_reaches(notes, records, poses),
        arm_motion=pose_metrics.measure(records, poses),
        touch_slides=touch_slides(
            notes, records, samples, chart["config"]["radius"], poses
        ),
        frame60_bounds=frame_bound(notes, chart["config"]["radius"], limit),
        overlay_matches_motion=overlay_matches,
        slide_mode=chart["config"].get("slide_mode", "follow"),
        star_clock=chart["config"].get("star_clock", "chart"),
        chart_sha256=hashlib.sha256(chart_bytes).hexdigest(),
        model=files["model.moc3"].name,
        moc_sha256=hashlib.sha256(files["model.moc3"].read_bytes()).hexdigest(),
        crossed_frames=sum(a.real > b.real + 5 for a, b in trajectory),
        close_frames=sum(abs(a - b) < 48 for a, b in trajectory),
        speed_px_per_frame=summarize([abs(x) for v in velocities for x in v]),
        acceleration_px_per_frame2=summarize(
            [abs(x - y) for v in velocities for x, y in pairwise(v)]
        ),
        shots=shots,
        song=sid,
        decoded_seconds=duration,
        frames=len(ticks(0, duration, 60)),
        runtime_samples=len(samples),
        motion_sha256=hashlib.sha256(motion_bytes).hexdigest(),
    )
    wrist = result["wrist"]
    cabinet = chart["config"].get("cabinet") or {}
    check_depth = cabinet.get("stabilize_elbows", False)
    lift = contact_lift(motion, cabinet, records)
    result["contact_lift_px"] = lift
    result["rest"] = rest_measurements(motion, chart["config"], samples, records)
    launches = slide_timing(notes, chart["config"], samples, records)
    result["slide_timing"] = launches
    result["hand_states"] = audit_states(
        chart, motion, records, result.get("brushes", [])
    )
    expected_strikes = [
        (request["time"], request["strike"])
        for request in requests
        if "strike" in request
    ]
    result["passed"] = (
        not result["misses"]
        and result["control_px"]["maximum"] <= 24
        and result["hand_states"]["passed"]
        and result["buttons"]["passed"]
        and result["rail_overlap"].get("overlap", 0) == 0
        and [(v[0], v[1]) for v in result["jack_visibility"]] == expected_strikes
        and all(v[2] >= 0.5 for v in result["jack_visibility"])
        and all(g["released"] for g in result["jacks"])
        and result["star_clock"] == "chart"
        and not launches["early_strokes"]
        and launches["hover_px"]["maximum"] <= 24
        and all(q["launch_error_px"] <= 24 for q in launches["transfers"])
        and (not lift or lift["maximum"] <= 0.1)
        and (
            not wrist
            or (
                wrist["max_sampled_bend_deg"] <= 12
                and wrist["bend_step_deg"]["maximum"] <= 4
                and result["wrist_turn_deg"] <= 35
                and (not check_depth or wrist["min_elbow_clearance_px"] >= 0)
            )
        )
        and overlay_matches
        and result["drift"] <= 0.1
        and result["step"] <= limit
        and result["projection_error_px"] <= 0.001
        and max(v["normalized"] for v in result["deltas"].values()) <= 0.4
        and abs(duration - result["duration"]) <= FRAME
    )
    temp = cache / "report.json"
    temp.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    contacts = cache / "contacts.json"
    contacts.write_text(json.dumps(records))
    if (
        files["chart.json"].read_bytes() != chart_bytes
        or files["motion.json"].read_bytes() != motion_bytes
    ):
        raise ValueError(f"Inputs changed during playback of {sid}")
    root.mkdir(exist_ok=True, parents=True)
    for picture in cache.glob("*.jpg"):
        picture.replace(root / picture.name)
    dest.replace(Path(f"tmp/{sid}.json"))
    contacts.replace(Path(f"tmp/{sid}.contacts.json"))
    temp.replace(root / "report.json")
    print(
        sid,
        len(records),
        "miss",
        len(stats["misses"]),
        "group credits",
        len(stats["group_credits"]),
        "peak",
        stats["position_px"]["maximum"],
        "60fps misses",
        len(stats["frame60_misses"]),
        "trills",
        f"{stats['alternated']}/{len(stats['trills'])}",
        "slide groups",
        launches["wait_ms"]["count"],
        "early",
        launches["early_strokes"],
        "hover peak px",
        round(launches["hover_px"]["maximum"], 3),
        "retimed",
        len(stats["retimed"]),
        "drift",
        result["drift"],
        "step",
        result["step"],
        "default passed",
        result["passed"],
        flush=True,
    )
    return result


def verify_all(songs, strict_frames=False, strict_slides=False):
    catalog = json.loads(Path("tmp/catalog.json").read_text())
    targets = songs or sorted(
        (sid for sid, item in catalog.items() if "motion.json" in item["files"]),
        key=lambda sid: not sid.endswith("-v2"),
    )
    if not targets:
        raise ValueError("No generated motions. Run maimai batch first.")
    results = [verify(sid, catalog[sid]) for sid in targets]
    passed = all(r["passed"] for r in results)
    for enabled, option, field, reason in (
        (strict_slides, "--strict-slides", "follow_misses", "条轨迹未逐时贴合谱面时钟"),
        (
            strict_frames,
            "--strict-frames",
            "frame60_misses",
            "个接触未被固定 60 Hz 画面采到",
        ),
    ):
        if not enabled:
            continue
        for row in results:
            if missed := len(row[field]):
                print(
                    f"{row['song']} {option} 未通过，{missed} {reason}。",
                    file=sys.stderr,
                )
                passed = False
    if not passed:
        raise SystemExit(1)
