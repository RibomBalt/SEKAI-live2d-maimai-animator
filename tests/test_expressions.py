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
