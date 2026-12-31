import itertools
import json
from pathlib import Path

import pytest

from live2d_maimai.backend.config import Config, FaceStyle
from live2d_maimai.backend.motion import expression, smile_pose


def emu():
    return Config.read().for_model("v2_14emu_unit").face


@pytest.mark.parametrize(
    "name,level,blink",
    [("normal_01", 0, 0), ("smile_01", 1, 0), ("smile_02", 2, 0), ("smile_03", 2, 1)],
)
def test_authored_pose_channels_match_emu_when_available(name, level, blink):
    pose = smile_pose(emu().poses, level, blink, 0, 1)
    assert pose["ParamMouthForm"] == level / 2
    assert pose["ParamEyeLForm"] == -min(level, 1)
    assert pose["ParamEyeROpen"] == 1 - blink
    assert pose["ParamBrowLForm"] == (0.2 if not level else 0)
    assert pose["ParamCheek02"] == 1
    # ref-motions is an optional local library. The generator uses only YAML.
    path = Path("public/ref-motions/motion/14emu") / f"face_{name}.motion3.json"
    if path.exists():
        reference = {
            c["Id"]: c["Segments"][-1] for c in json.loads(path.read_bytes())["Curves"]
        }
        for key, value in pose.items():
            if key != "ParamMouthOpenY":
                assert reference[key] == value


def test_release_smile_and_focus_leave_gaze_and_head_intact():
    stage = [
        (i / 30, 1, 0, 0.65 + 0.3j, float(55 <= i <= 164), 0.0) for i in range(271)
    ]
    original = list(expression(stage, 9, FaceStyle(smile=0)))
    active = list(expression(stage, 9))
    character = list(expression(stage, 9, emu()))
    for (t, old), (u, default), (v, pose) in zip(
        original, active, character, strict=True
    ):
        assert t == u == v
        for key in old:
            if key.startswith(
                ("ParamAngle", "ParamEyeball", "ParamHair", "ParamSkirt")
            ):
                assert old[key] == default[key] == pose[key]
        assert not any(
            name.startswith(("ParamArm", "ParamHand", "ParamBody")) for name in pose
        )
        assert not any(name.startswith("ParamMouthScale") for name in pose)
        assert pose["ParamEyeLForm"] == -pose["ParamEyeRSmile"]
        assert 0 <= pose["ParamMouthOpenY"] <= 0.22
    assert active[110][1]["ParamMouthForm"] > original[110][1]["ParamMouthForm"]
    poses = [face for _, face in character]
    assert poses[0] == poses[-1]
    assert poses[65]["ParamMouthForm"] < poses[120]["ParamMouthForm"]
    assert poses[120]["ParamMouthOpenY"] == 0
    peak = max(range(len(poses)), key=lambda i: poses[i]["ParamMouthForm"])
    assert 164 < peak < 191 and poses[peak]["ParamMouthForm"] == 1
    assert poses[-40]["ParamMouthForm"] == pytest.approx(0.5, abs=0.01)


def test_rhythm_counts_subdivision_changes_not_double_notes_or_stops():
    from live2d_maimai.backend.chart import Note
    from live2d_maimai.backend.emotion import rhythm_changes, workload

    def notes(times):
        return [Note("tap", "1", "", [(t, 1j)], t) for t in times]

    regular = notes([0.2, 0.3, 0.4, 0.4, 0.5, 1.7])
    irregular = notes([0.2, 0.3, 0.45, 0.45, 0.55, 1.7])
    assert not rhythm_changes(regular)
    assert [t for t, _ in rhythm_changes(irregular)] == [0.3, 0.45]
    stage = [(i / 30, 0, 0, 0j, 0.5, 0) for i in range(61)]
    weights = FaceStyle(
        weights={"density": 0, "rhythm": 1, "coordination": 0, "travel": 0}
    ).weights
    assert max(workload(stage, regular, [], weights)) == 0
    assert max(workload(stage, irregular, [], weights)) > 0.6
    weights.rhythm = 0
    weights.coordination = 1
    assert max(workload(stage, regular, [], weights)) == pytest.approx(0.8)
    weights.coordination = 0
    weights.travel = 1
    path = [(0, 0j), (1, 2j), (2, 2j)]
    assert max(workload(stage, regular, [path], weights)) == pytest.approx(0.2)


def test_smile_gap_and_quiet_transition_do_not_affect_targeting():
    from live2d_maimai.backend.emotion import smile_track

    stage = [(i / 30, 0, 0, 0.2j, float(i % 120 < 70), 0) for i in range(721)]
    style = FaceStyle(smile_gap_s=8)
    effort = list(smile_track(stage, style, (), ()))
    peaks = [i for i, (_, _, r) in enumerate(effort) if r == 1]
    assert len(peaks) == 3
    assert all(b - a >= 240 for a, b in itertools.pairwise(peaks))
    for i, (_, _, relief) in enumerate(effort):
        if relief >= 0.33:
            assert not any(f for _, f, _ in effort[i - 10 : i + 11])
    active = list(expression(stage, 24, style))
    quick = list(expression(stage, 24, FaceStyle(smile_gap_s=3)))
    assert max(p["ParamMouthScaleX"] for t, p in active) > 0.55
    assert sum(p["ParamMouthOpenY"] > 0.16 for _, p in active) < sum(
        p["ParamMouthOpenY"] > 0.16 for _, p in quick
    )
    for (_, a), (_, b) in zip(active, quick):
        assert a["ParamAngleX"] == b["ParamAngleX"]
        assert a["ParamEyeballY"] == b["ParamEyeballY"]


def test_effort_weights_are_relative_and_can_be_shared_across_presets():
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="must be positive"):
        FaceStyle(weights={"density": 0, "rhythm": 0, "coordination": 0, "travel": 0})
    with pytest.raises(ValidationError):
        FaceStyle(weights={"density": -1})
    cfg = Config.read()
    cfg.face.smile_gap_s = 12
    cfg.face.weights.coordination = 0.5
    style = cfg.for_model("v2_14emu_unit").face
    assert style.poses and style.smile_gap_s == 12
    assert style.weights.coordination == 0.5
