"""Simai geometry. Complex coordinates use right/down axes and unit judgment radius."""

from cmath import exp, phase
from itertools import pairwise
from math import acos, ceil, cos, pi, sin

STEP = pi / 4
RADII = {"A": 410 / 480, "B": 220 / 480, "C": 0, "D": 440 / 480, "E": 310 / 480}


def key(n):
    return -1j * exp(1j * (int(n) - 0.5) * STEP)


def point(label):
    if label.startswith("C"):
        return 0j
    if label.isdigit():
        return key(label)
    group, n = label
    return key(n) * RADII[group] * (exp(-0.5j * STEP) if group in "DE" else 1)


def arc(center, radius, start, sweep):
    n = ceil(abs(sweep) * 24)
    return [center + radius * exp(1j * (start + sweep * i / n)) for i in range(n + 1)]


def segment(i, kind, j):
    a, b = key(i), key(j)
    if kind in ("-", "w"):
        return [a, b]
    if kind == "v":
        return [a, 0j, b]
    if kind.startswith("V"):
        return [a, key(kind[1]), b]
    if kind in ("s", "z"):
        bend = a * (1j if kind == "z" else -1j) * (2**0.5 - 1)
        return [a, bend, -bend, b]
    if kind in ("<", ">", "^"):
        clockwise = (kind == ">") == (i in (1, 2, 7, 8))
        if kind == "^":
            clockwise = (j - i) % 8 <= 4
        sign = 1 if clockwise else -1
        return arc(0j, 1, phase(a), sign * ((sign * (j - i)) % 8 or 8) * STEP)
    if kind not in ("p", "q", "pp", "qq"):
        raise ValueError(kind)
    # Join both straight legs tangentially to the inner circle.
    sign = 1 if kind[0] == "q" else -1
    big = len(kind) == 2
    r = cos(STEP / 2) / 2 if big else sin(STEP / 2)
    c = r * a * exp(-sign * 1.5j * STEP) if big else 0j
    start = phase(a - c) + sign * acos(r / abs(a - c))
    end = phase(b - c) - sign * acos(r / abs(b - c))
    angle = (sign * (end - start)) % (2 * pi)
    if angle < 1e-7 or (big and (sign * (i - j)) % 8 in (3, 4) and angle < pi):
        angle += 2 * pi
    return [a, *arc(c, r, start, sign * angle), b]


def timed(points, start, duration):
    lengths = [abs(a - b) for a, b in pairwise(points)]
    total = sum(lengths)
    if not total or duration <= 0:
        raise ValueError("Empty slide")
    result = [(start, points[0])]
    distance = 0
    for length, p in zip(lengths, points[1:]):
        distance += length
        if length:
            result.append((start + duration * distance / total, p))
    return result
