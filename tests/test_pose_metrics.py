import pytest

from live2d_maimai.backend.pose_metrics import distance, measure


@pytest.mark.parametrize(
    "s,t,gap",
    [
        ((0, 1 + 1j), (1j, 1), 0),
        ((0, 1j), (4 + 1j, 4 + 2j), 4),
        ((0, 2), (1, 3), 0),
        ((0, 0), (1j, 1 + 1j), 1),
        ((1 + 1j, 1 + 1j), (0, 2), 1),
    ],
)
def test_projected_axes_include_intersections_and_degenerate_segments(s, t, gap):
    assert distance(*s, *t) == pytest.approx(gap)
    assert distance(*t, *s) == pytest.approx(gap)


def test_only_measure_concurrent_strokes_and_separate_holds():
    arm = [0, 0, 0, 1, 0, 2]
    cross = [4, 0, 1, 1, -1, 1]
    far = [4, 0, 4, 1, 4, 2]
    poses = {k / 60: [arm, cross if k == 12 else far] for k in range(61)}
    poses[1] = [[0, 0, 0, 1, 1, 1], far]
    records = [
        {
            "token": "x",
            "kind": "slide",
            "hand": "R",
            "start": 0,
            "end": 0.5,
            "passes": [[0, 0.25], [0.4, 0.5]],
        },
        {
            "token": "y",
            "kind": "slide",
            "hand": "L",
            "start": 0,
            "stroke_start": 0.1,
            "end": 0.35,
        },
        {"token": "z", "kind": "hold", "hand": "R", "start": 0.5, "end": 1},
    ]
    result = measure(records, poses)
    [dual] = result["dual_slides"]
    assert (
        dual["frames"] == 10
        and dual["crossed_frames"] == 1
        and dual["closest_s"] == 0.2
    )
    [hold] = result["holds"]
    assert hold["turn_deg"] == 90 and hold["peak_elbow_step_px"] == 0
    assert measure(records, {}) == {}
