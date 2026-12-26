"""Joint interpolation should respect the same contact clock at every zoom."""

from itertools import pairwise
from types import SimpleNamespace

import pytest

from live2d_maimai.backend.ik import Arm
from live2d_maimai.backend.motion import joint_keys
from live2d_maimai.backend.plan import Task
from live2d_maimai.backend.posture import low_landings
from live2d_maimai.backend.verify import strike_order


def test_swept_contact_is_not_an_earlier_rail_sample():
    # B4f/E5 in the four-touch sweep of 系ぎて, difficulty 4.
    near = (0.4088, 0.007773, 139.30625)
    contact = (0.028, 0.0079, 139.3063774)
    assert min(near, contact, key=strike_order) == contact
    assert strike_order((0.04, 0.0079)) < strike_order((0.02, 0.015))
    assert strike_order((0.15, 0)) < strike_order(contact)


def arm_from_grid(size, position):
    def coordinates(i, j):
        z = position(i, j)
        return [z.real, -z.imag]

    half = (size - 1) / 2
    cfg = SimpleNamespace(origin_y=490, scale=1, center=(960, 490), radius=1)
    return Arm(
        {
            "grid": [[[coordinates(i, j)] for j in range(size)] for i in range(size)],
            "arms": [
                {
                    "axes": [
                        {"id": "x", "low": -half, "high": half},
                        {"id": "y", "low": 0, "high": size - 1},
                    ]
                }
            ],
            "ranges": {"x": [-half, 0, half], "y": [0, 0, size - 1]},
        },
        0,
        cfg,
    )


@pytest.mark.parametrize("size", [8, 9])
def test_cubic_stencil_does_not_bridge_the_neutral_joint(size):
    zero = (size - 1) / 2

    def position(i, j):
        x = i - zero
        return complex(
            4 * x + 0.55 * abs(x) + 0.001 * x * j**2, 3 * j + 0.003 * x**2 * j**3
        )

    arm = arm_from_grid(size, position)
    for i in [0.0, 0.2, zero - 0.02, zero, zero + 0.24, size - 1.01, size - 1.0]:
        for j in [0.0, 0.05, 3.6, size - 1.01, size - 1.0]:
            value = arm.forward(i, j)[0]
            assert value == pytest.approx(position(i, j), abs=1e-9)
            if abs(i - zero) < 0.5:
                solved = arm.solve(value)
                assert solved == pytest.approx((i - zero, j), abs=0.00005)


def test_small_probes_use_local_bilinear_interpolation():
    def pos(i, j):
        return complex(i + i * j, j)

    arm = arm_from_grid(2, pos)
    assert arm.forward(0.25, 0.7) == pytest.approx([pos(0.25, 0.7), 1.7, 0.25 + 1j])


def test_refinement_only_inside_holds_and_slides():
    points = [(0, 0j), (1, 1j), (1.5, 1j), (2, 2j), (3, 0j)]
    tasks = [Task(1, 1.5, 1j, 1j, note=object()), Task(1.5, 2, 1j, 2j, note=object())]

    def solve(t, z):
        return (z.imag + t**2, z.imag**2)

    result = list(joint_keys(points, tasks, solve))
    assert result[0] == (0, 0, 0) and result[-1] == (3, 9, 0)
    assert all(1 <= t <= 2 for t, *_ in result[1:-1])
    assert all((t, *solve(t, z)) in result for t, z in points)
    assert len(result) > len(points)
    for (t, x, y), (v, q, r) in pairwise(result[1:-1]):
        assert t < v
        u = (t + v) / 2
        expected = solve(u, 1j * max(1, 2 * u - 2))
        assert ((x + q) / 2, (y + r) / 2) == pytest.approx(expected, abs=0.0006)


def test_low_landing_guides_both_shoulders_and_leaves_arms_locked():
    n = SimpleNamespace(kind="slide", end=1.0, path=[(1, 0.38 + 0.92j)])

    def capture(sign):
        first = [(0.8, sign * 0.81 + 0.92j), (1.2, sign * 0.77 + 0.92j)]
        second = [(1, -sign * 0.025 + 0.92j)]
        return low_landings([n], [first, second], 61)

    a, b = capture(1), capture(-1)
    assert a[30][0] == 1 and 5 < a[30][1] < 6
    assert a[30][1] == -b[30][1]
    assert 0 < a[25][0] < 1 and 0 < a[35][0] < 1
    assert a[0] == a[-1] == (0, 0)
    assert not any(w for w, _ in low_landings([n], [[(1, 0.82j)], [(1, -1j)]], 61))
