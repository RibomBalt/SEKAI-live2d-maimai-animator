"""Read only named inputs. Do not extract arbitrary archive entries."""

import json
import shutil
import subprocess
from contextlib import nullcontext
from pathlib import Path
from zipfile import ZipFile

from .storage import staged


def unpack(source, folder):
    source = Path(source)
    archive = source.is_file()
    folder.mkdir(exist_ok=True, parents=True)
    with ZipFile(source) if archive else nullcontext(source) as src:
        paths = (
            src.namelist()
            if archive
            else [
                p.relative_to(source).as_posix()
                for p in source.rglob("*")
                if p.is_file()
            ]
        )
        charts = [
            p for p in paths if Path(p).name == "maidata.txt" and "__MACOSX" not in p
        ]
        if len(charts) != 1:
            raise ValueError("Expected one maidata.txt")
        for name in ["maidata.txt", "track.mp3", "bg.png"]:
            key = str(Path(charts[0]).with_name(name))
            dest = folder / name
            if name == "bg.png" and key not in paths:
                dest.unlink(missing_ok=True)
                continue
            if key not in paths:
                raise ValueError(f"Missing {key}")
            if not archive and (source / key).resolve() == dest.resolve():
                continue
            with (
                src.open(key) if archive else (source / key).open("rb") as stream,
                staged(dest) as candidate,
                candidate.open("wb") as out,
            ):
                shutil.copyfileobj(stream, out)
    return (folder / "maidata.txt").read_text(encoding="utf-8-sig")


def audio_duration(track):
    # Count decoded samples, excluding MP3 encoder delay and end padding.
    p = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=sample_rate:frame=nb_samples",
            "-of",
            "json",
            track,
        ],
        check=True,
        capture_output=True,
    )
    info = json.loads(p.stdout)
    return sum(f["nb_samples"] for f in info["frames"]) / int(
        info["streams"][0]["sample_rate"]
    )
