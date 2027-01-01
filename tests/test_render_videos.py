import json
import runpy
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

render = runpy.run_path(str(Path(__file__).parents[1] / "scripts/render-videos.py"))


def make_zip(path, text):
    with ZipFile(path, "w") as archive:
        archive.writestr("pkg/maidata.txt", text)
    return path


def test_difficulty_names_resolve_against_maidata():
    parse = render["parse_difficulty_spec"]
    resolve = render["resolve_levels"]
    levels = {2: "6.0", 3: "8.2", 4: "12.8", 5: "14.9"}

    assert parse(None, False) == ["highest"]
    assert parse(["master"], False) == [5]
    assert parse(["re:master", "basic"], False) == [6, 2]
    assert parse(["3,4"], False) == [3, 4]
    assert parse(["all"], False) == ["all"]
    assert parse(None, True) == ["all"]

    assert resolve(levels, ["highest"]) == [5]
    assert resolve(levels, ["all"]) == [5, 4, 3, 2]
    assert resolve(levels, parse(["4,4"], False)) == [4]
    with pytest.raises(ValueError):
        resolve(levels, [6])
    with pytest.raises(render["ScriptError"]):
        parse(["unknown"], False)
    with pytest.raises(render["ScriptError"]):
        parse(["all", "master"], False)


def test_read_maidata_levels_from_zip_and_directory(tmp_path):
    text = (
        "\ufeff&title=T\n&lv_2=6.0\n&inote_2=6.0,E\n"
        "&inote_3=E\n&lv_5=14.9\n&inote_5=2,E"
    )
    archive = tmp_path / "bundle.zip"
    with ZipFile(archive, "w") as z:
        z.writestr("__MACOSX/maidata.txt", "&inote_2=1")
        z.writestr("pack/maidata.txt", text)

    assert render["parse_levels"](render["read_maidata"](archive))[0] == {
        2: "6.0",
        5: "14.9",
    }

    folder = tmp_path / "unpacked"
    folder.mkdir()
    (folder / "maidata.txt").write_text(text, encoding="utf-8")
    assert render["parse_levels"](render["read_maidata"](folder))[0] == {
        2: "6.0",
        5: "14.9",
    }


def test_discover_and_expand_tasks(tmp_path):
    adx = tmp_path / "adx"
    adx.mkdir()
    first = make_zip(adx / "a.zip", "&inote_5=1,E")
    second = make_zip(adx / "b.adx", "&inote_4=1,E\n&inote_5=1,E")
    (adx / "ignore.txt").write_text("x")

    sources = render["discover_sources"]([str(adx)])
    assert sources == [first.resolve(), second.resolve()]

    tasks, errors = render["expand_tasks"](sources, ["all"])
    assert not errors
    assert [(task.source.name, task.difficulty) for task in tasks] == [
        ("a.zip", 5),
        ("b.adx", 5),
        ("b.adx", 4),
    ]

    tasks, errors = render["expand_tasks"](sources, [5])
    assert len(tasks) == 2
    tasks, errors = render["expand_tasks"]([first, tmp_path / "bad.zip"], ["highest"])
    assert errors
    assert len(tasks) == 1


def test_output_names_follow_cli_conventions(tmp_path):
    parser = render["build_parser"]()

    def context(argv):
        args = parser.parse_args(argv)
        return render["Context"](
            args=args,
            mode="full",
            layer=args.layer or "model",
            config_path=Path("config/config.yml"),
            model_arg=None,
            output_dir=tmp_path,
            log_dir=tmp_path / "logs",
            manifest_path=tmp_path / "manifest.json",
            plan_in=None,
            plan_out=None,
        )

    task = render["Task"](index=0, source=Path("a.zip"), difficulty=5, sid="x-d5-v2")
    ctx = context(["--format", "video", "--native", "--seconds", "2"])
    outputs, prefix = render["output_paths"](task, ctx)
    assert [path.name for path in outputs] == ["x-d5-v2-native-clip-0s-2s.mp4"]
    assert prefix is None

    ctx = context(
        [
            "--format",
            "both",
            "--layer",
            "overlay",
            "--native",
            "--start",
            "1.5",
            "--seconds",
            "2",
        ]
    )
    outputs, prefix = render["output_paths"](task, ctx)
    assert [path.name for path in outputs] == [
        "x-d5-v2-native-overlay-clip-1_5s-2s.webm",
        "x-d5-v2-native-overlay-clip-1_5s-2s-color.mp4",
        "x-d5-v2-native-overlay-clip-1_5s-2s-mask.mp4",
    ]
    assert prefix == tmp_path / "x-d5-v2-native-overlay-clip-1_5s-2s"


def test_plan_in_and_out_paths(tmp_path):
    parser = render["build_parser"]()
    plans = tmp_path / "plans"
    plans.mkdir()
    args = parser.parse_args(["--plan-in", str(plans), "--plan-out", str(plans)])
    ctx = render["Context"](
        args=args,
        mode="full",
        layer=None,
        config_path=Path("config/config.yml"),
        model_arg=None,
        output_dir=tmp_path,
        log_dir=tmp_path / "logs",
        manifest_path=tmp_path / "manifest.json",
        plan_in=plans,
        plan_out=plans,
    )
    task = render["Task"](index=0, source=Path("a.zip"), difficulty=5, sid="x-d5-v2")

    with pytest.raises(render["TaskError"]):
        render["plan_input_file"](task, ctx, 1)
    (plans / "x-d5-v2.json").write_text("{}")
    assert render["plan_input_file"](task, ctx, 1) == plans / "x-d5-v2.json"
    assert render["plan_output_file"](task, ctx, 1) == plans / "x-d5-v2.json"

    fallback = tmp_path / "fallback"
    fallback.mkdir()
    task.sid = None
    ctx.plan_in = fallback
    ctx.plan_out = fallback
    (fallback / "a-d5.json").write_text("{}")
    assert render["plan_input_file"](task, ctx, 1) == fallback / "a-d5.json"
    assert render["plan_output_file"](task, ctx, 1) == fallback / "a-d5.json"


def test_launch_environment_chrome_and_gpu_wrapper(tmp_path):
    fake = tmp_path / "chrome"
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)

    with render["launch_environment"](
        SimpleNamespace(chrome=str(fake), gpu="auto")
    ) as env:
        assert env["CHROME"] == str(fake)

    with render["launch_environment"](
        SimpleNamespace(chrome=str(fake), gpu="off")
    ) as env:
        wrapper = Path(env["CHROME"])
        assert wrapper != fake
        content = wrapper.read_text()
        assert "LIBGL_ALWAYS_SOFTWARE=1" in content
        assert "--use-angle=swiftshader" in content
        assert str(fake) in content
    assert not wrapper.exists()

    with render["launch_environment"](
        SimpleNamespace(chrome=str(fake), gpu="on")
    ) as env:
        content = Path(env["CHROME"]).read_text()
        assert "LIBGL_ALWAYS_SOFTWARE=0" in content
        assert "--ignore-gpu-blocklist" in content


def test_manifest_writer_records_summary(tmp_path):
    path = tmp_path / "manifest.json"
    manifest = render["ManifestWriter"](path)
    manifest.set(("task", 0), {"status": "success", "sid": "x-d5-v2"})
    manifest.set(("error", 0), {"status": "failed", "source": "bad.zip"})
    data = json.loads(path.read_text())
    assert data["summary"] == {"success": 1, "failed": 1}
    assert [entry.get("sid", entry.get("source")) for entry in data["tasks"]] == [
        "x-d5-v2",
        "bad.zip",
    ]


def test_dry_run_has_no_side_effects(tmp_path, capsys):
    archive = make_zip(tmp_path / "song.zip", "&title=T\n&inote_5=1,E\n&inote_4=1,E")
    second = make_zip(tmp_path / "song2.zip", "&inote_5=1,E")
    output = tmp_path / "out"
    assert (
        render["main"](
            ["--dry-run", str(archive), "--mode", "chart", "-o", str(output)]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert "d5 (master)" in captured.out
    assert "导出:" in captured.out
    assert not output.exists()

    assert (
        render["main"](
            [
                "--dry-run",
                str(archive),
                str(second),
                "--seconds",
                "2",
                "-o",
                str(output),
            ]
        )
        == 2
    )
    assert "仅支持" in capsys.readouterr().err


def test_option_validation_rejects_conflicts(tmp_path):
    archive = make_zip(tmp_path / "song.zip", "&inote_5=1,E")
    assert (
        render["main"](
            ["--dry-run", str(archive), "--format", "video", "--layer", "chart"]
        )
        == 2
    )
    assert (
        render["main"](["--dry-run", str(archive), "--mode", "full", "--no-motion"])
        == 2
    )
    assert (
        render["main"](
            ["--dry-run", str(archive), "--mode", "chart", "--plan-out", str(tmp_path)]
        )
        == 2
    )
    assert render["main"](["--dry-run", str(archive), "--model-config", "x"]) == 2


def test_single_preset_override_reaches_generation_and_output_name(tmp_path, capsys):
    source = make_zip(tmp_path / "x.adx", "&inote_5=1,E")
    conf = tmp_path / "costume.yml"
    conf.write_text("preset: 15nene_unit\nsuffix: -new")
    target = tmp_path / "out"
    args = ["--dry-run", str(source), "--model-config", str(conf), "-o", str(target)]
    assert render["main"](args) == 0
    log = capsys.readouterr().out
    assert str(conf) in log and "-d5-new.mp4" in log
    assert not target.exists()
    assert render["main"](args + ["--model", "v2_15nene_unit"]) == 2
    assert render["main"](args + ["--mode", "chart"]) == 2


@pytest.mark.parametrize("fast", [False, True])
def test_parallel_stages_publish_before_launch_and_isolate_failure(
    tmp_path, monkeypatch, fast
):
    from threading import Barrier

    folder = tmp_path / "out"
    source = make_zip(tmp_path / "x.adx", "&inote_3=1,E\n&inote_4=2,E\n&inote_5=3,E")
    done = set()
    rendered = set()
    gate = Barrier(3, timeout=10)

    def generate(task, *_):
        if not fast:
            gate.wait()
        done.add(task.difficulty)
        if task.difficulty == 5:
            raise render["TaskError"]("failed test song")

    def export(task, *_):
        assert done == {3, 4, 5} and not fast
        rendered.add(task.difficulty)

    scope = render["run"].__globals__
    monkeypatch.setitem(scope, "ensure_tools", lambda: None)
    monkeypatch.setitem(scope, "generate_task", generate)
    monkeypatch.setitem(scope, "render_task", export)
    args = [str(source), "--all-difficulties", "-j", "3", "-o", str(folder)]
    if fast:
        args.append("--fail-fast")
    assert render["main"](args) == 1
    summary = json.loads((folder / "manifest.json").read_text())["summary"]
    if fast:
        assert summary == {"cancelled": 2, "failed": 1} and done == {5}
    else:
        assert summary == {"success": 2, "failed": 1} and rendered == {3, 4}


@pytest.mark.parametrize("switch", ["--prefer-paging", "--no-prefer-paging"])
def test_paging_is_forwarded_only_when_generating_motion(tmp_path, capsys, switch):
    source = make_zip(tmp_path / "s.adx", "&inote_5=1,E")
    args = ["--dry-run", str(source), switch]
    assert render["main"](args) == 0
    assert switch in capsys.readouterr().out
    assert render["main"]([*args, "--mode", "chart"]) == 2
