"""Free motion around an unchanged sequence of contact keys."""

from dataclasses import replace
from math import pi

import pytest

from live2d_maimai.backend.articulation import Linear, retraction
from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.config import Movement
from live2d_maimai.backend.dynamics import attacks, drive
from live2d_maimai.backend.geometry import key
from live2d_maimai.backend.plan import (
    Task,
    launch_strike,
    rim_runs,
    samples,
    tangent,
    transition,
)
from live2d_maimai.backend.verify import slide_timing, ticks


def buttons(period):
    return [
        Task.tap(1 + i * period, key(n), 1 + i * period)
        for i, n in enumerate((5, 6, 7, 8))
    ]


def test_regular_slow_adjacent_taps_settle_then_restart():
    tasks = buttons(0.25)
    attacks([tasks, []], [])
    assert not list(rim_runs(tasks))
    assert not tangent(*tasks[:3])
    path = Linear(samples(tasks, 0))
    for q in tasks:
        assert path(q.start) == pytest.approx(q.first)
    for q in tasks[1:-1]:
        t = q.start
        strike = abs(path(t + 1 / 60) - path(t))
        flight = abs(path(t + 8 / 60) - path(t + 7 / 60))
        assert strike < 0.35 * flight
        assert q.attack > 0.5


def test_reversal_is_a_separate_attack_even_at_sweep_speed():
    tasks = buttons(0.075)
    tasks[2] = Task.tap(1.15, key(5), 1.15)
    attacks([tasks, []], [])
    assert tasks[1].attack > 0


def test_transition_to_a_wheel_is_progressive_and_configurable():
    rates = [abs(tangent(*buttons(t)[:3])) * t for t in (0.08, 0.1, 0.12, 0.14, 0.16)]
    assert rates == sorted(rates, reverse=True)
    assert len(set(rates)) == 5
    assert rates[-1] == 0
    tasks = buttons(0.1)
    assert not list(rim_runs(tasks))
    style = Movement(sweep_interval_ms=100)
    attacks([tasks, []], [], style)
    [run] = rim_runs(tasks, style.sweep_interval)
    assert run[3] == pytest.approx(pi / 0.4)
    assert not tasks[1].attack and not tasks[2].attack
    path = Linear(samples(tasks, 0, movement=style))
    for i in range(19):
        z = path(1 + i / 60)
        assert abs(z) == pytest.approx(1)
    for q in tasks:
        assert path(q.start) == pytest.approx(q.first)


def test_gains_are_independent_and_leave_contacts_in_place():
    tasks = buttons(0.25)
    attacks([tasks, []], [])
    signals = []
    for wind, finish in [(0, 0), (1.5, 0), (0, 1.5)]:
        movement = Movement(anticipation=wind, follow_through=finish)
        path = list(samples(tasks, 0, movement=movement))
        for q in tasks:
            assert Linear(path)(q.start) == pytest.approx(q.first)
        signals.append(drive(tasks, path, 0, 3, movement).arm)
    neutral, before, after = signals
    assert not any(neutral)
    assert max(before) > 0 and min(before) == 0
    assert min(after) < 0 and max(after) == 0


def test_visible_wind_up_and_return_on_an_ordinary_press():
    tasks = buttons(0.25)
    attacks([tasks, []], [])
    quiet = Movement(anticipation=0, follow_through=0)
    reference = Linear(samples(tasks, 0, movement=quiet))
    moving = Linear(samples(tasks, 0))
    q = tasks[1]

    def offset(frame):
        t = q.start + frame / 60
        delta = (moving(t) - reference(t)) * 340
        return (delta * q.first.conjugate()).real

    assert -36 < min(map(offset, range(-6, 0))) < -18
    assert offset(0) == pytest.approx(0)
    assert -30 < min(map(offset, range(1, 8))) < -14
    assert 0 < offset(1) < 10


def test_paired_low_launch_controls_spread_without_losing_the_slap():
    _, notes = parse("&first=1\n&inote_5=(201){4}4b-7[8:1],4,E")
    rail = next(n for n in notes if n.kind == "slide")
    q = Task.from_note(rail)
    q.stamp = q.start
    paired = replace(q, rail=rail, broad=True)
    attacks([[q], [paired]], notes)
    assert paired.attack == q.attack > 0
    free, shared = (drive([task], task.note.path, 1, 3) for task in (q, paired))
    assert shared.shoulder == free.shoulder
    assert max(shared.fingers) < max(free.fingers)
    assert max(shared.arm) < max(free.arm)


def test_same_button_at_slide_launch_is_a_new_attack():
    _, notes = parse("&first=1\n&inote_5=(150){4}4-7[4:1],4,E")
    star = next(n for n in notes if n.kind == "star")
    rail = next(n for n in notes if n.kind == "slide")
    head = Task.tap(star.start, star.path[0][1], star.start)
    slide = Task.from_note(rail)
    slide.stamp = rail.start
    assert launch_strike(slide)
    attacks([[head, slide], []], notes)
    assert slide.attack > 0
    free = list(transition(head, slide, -1))
    assert max(abs(z - head.first) for _, z in free) > 0.1
    assert all(head.end < t < slide.start for t, _ in free)
    lift = Linear(retraction([head, slide]))
    assert lift(star.start) == lift(rail.start) == lift(rail.end) == 0
    assert lift((star.start + rail.start) / 2) > 0.9
    trajectory = Linear(samples([head, slide], 0))
    assert trajectory(star.start) == pytest.approx(trajectory(rail.start))
    for t, z in rail.path:
        assert trajectory(t) == pytest.approx(z)
    hits = [
        {
            "token": n.token,
            "kind": n.kind,
            "start": n.start,
            "end": n.end,
            "at": n.start,
            "hand": "L",
            "stroke_start": n.start,
        }
        for n in notes
    ]
    cfg = {"center": [0, 0], "radius": 340}
    points = {t: (0j, 340 * trajectory(t)) for t in ticks(star.start, rail.start, 60)}
    report = slide_timing(notes, cfg, points, hits)
    assert not report["hovers"] and len(report["restrikes"]) == 1
    assert report["restrikes"][0]["maximum_px"] > 32
    next(row for row in hits if row["kind"] == "tap")["hand"] = "R"
    report = slide_timing(notes, cfg, points, hits)
    assert not report["restrikes"] and report["hover_px"]["maximum"] > 32
    next(row for row in hits if row["kind"] == "tap")["coincident_hand"] = "L"
    report = slide_timing(notes, cfg, points, hits)
    assert not report["hovers"] and len(report["restrikes"]) == 1
