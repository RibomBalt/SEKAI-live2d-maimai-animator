from pathlib import Path

import pytest
import yaml

from live2d_maimai.backend.config import Config
from live2d_maimai.backend.ik import model_file
from live2d_maimai.cli import song_id


@pytest.mark.parametrize(
    "name,suffix,framing",
    [
        ("v2_15nene_unit", "-v2", (1650, 804, 1732.5)),
        ("15nene_unit", "", (1650, 804, 1732.5)),
        ("v2_14emu_unit", "-emu-v2", (1678, 789, 1861)),
    ],
)
def test_alias_folder_and_file_share_a_preset(name, suffix, framing):
    cfg = Config.read()
    path = cfg.model_path(name)
    for key in [name, path.resolve(), path / (path.name + ".model3.json")]:
        assert cfg.profile_name(key) == name
        cam = cfg.for_model(key).cabinet
        assert (cam.body_scale, cam.body_origin_y, cam.hand_scale) == framing
        assert song_id("trial", 5, key, cfg) == "trial-d5" + suffix
    # A folder name does not identify a moc or its shoulder mesh IDs.
    assert cfg.profile(Path("other") / path.name) is None
    assert song_id("trial", 5, None, cfg) == "trial-d5-chart"


def test_separate_file_selects_and_overrides_only_one_preset(tmp_path):
    base = Config.read()
    path = tmp_path / "selected.yml"
    path.write_text("preset: v2_14emu_unit\nsuffix: -test\nsleeve_drop: 0.23")
    cfg = Config.read(model_config=path)
    assert cfg.model == base.model_path("v2_14emu_unit")
    assert cfg.for_model(cfg.model).cabinet.sleeve_drop == 0.23
    assert cfg.for_model(base.model).cabinet.sleeve_drop == 0.46
    assert cfg.profile(cfg.model).checks == base.profile("v2_14emu_unit").checks
    assert cfg.for_model(cfg.model).face.poses
    assert song_id("x", 5, cfg.model, cfg) == "x-d5-test"
    assert cfg.for_model(cfg.model).cabinet.body_scale == 1678


def test_new_preset_inherits_geometry_but_has_its_own_meshes(tmp_path):
    base = Config.read()
    arms = base.model_dump(mode="json")["arms"]
    arms[0]["vertex"] = 41
    path = tmp_path / "new.yml"
    data = {
        "preset": "test",
        "extends": "v2_14emu_unit",
        "path": str(tmp_path / "test"),
        "arms": arms,
        "suffix": "-test",
    }
    path.write_text(yaml.safe_dump(data))
    cfg = Config.read(model_config=path)
    selected = cfg.for_model(cfg.model)
    assert selected.arms[0].vertex == 41 and cfg.arms[0].vertex == 80
    assert selected.cabinet.native == base.for_model("v2_14emu_unit").cabinet.native
    assert selected.cabinet.body_scale == base.cabinet.body_scale
    assert selected.face == base.face
    assert cfg.profile(cfg.model).checks is None
    assert cfg.profile(cfg.model).framing is None
    assert cfg.profile(cfg.model).suffix == "-test"
    with pytest.raises(ValueError, match="找不到模型"):
        model_file(cfg.model)


@pytest.mark.parametrize(
    "data,message",
    [
        ("[]", "非空"),
        ("preset: []", "preset"),
        ("preset: new\nextends: 55\npath: new", "找不到"),
        ("preset: new\nextends: 15nene_unit", "缺少 path"),
        ("preset: 15nene_unit\nextends: v2_15nene_unit", "覆盖"),
        ("preset: 15nene_unit\nsuffix: -chart", "后缀冲突"),
        ("preset: 15nene_unit\nsuffix: -v2", "后缀冲突"),
        ("preset: 15nene_unit\nsuffix: ../data", "suffix"),
        ("preset: 15nene_unit\npath: public/models/15nene/v2_15nene_unit", "路径重复"),
        ("preset: 15nene_unit\nwrong_field: 3", "wrong_field"),
        ("preset: 15nene_unit\nface: {ParamArmR1: 4}", "ParamArmR1"),
    ],
)
def test_invalid_overrides_fail_before_generation(tmp_path, data, message):
    path = tmp_path / "bad.yml"
    path.write_text(data, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        Config.read(model_config=path)
