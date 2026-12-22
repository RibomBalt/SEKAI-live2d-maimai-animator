"""Compare adaptive play with the original slide clock on all V2 charts."""

import json
import subprocess
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from live2d_maimai.backend.config import Config
from live2d_maimai.backend.report import digest
from live2d_maimai.backend.verify import verify


def read(root, song):
    folder = root / "artifacts"
    report = json.loads((folder / "evidence" / song / "report.json").read_text())
    if report["motion_sha256"] != digest(folder / f"{song}.motion3.json") or report[
        "chart_sha256"
    ] != digest(folder / f"{song}.chart.json"):
        raise ValueError(f"Stale measurement for {song}")
    return report


def summary(row):
    fields = (
        "motion_sha256",
        "chart_sha256",
        "passed",
        "contacts",
        "position_px",
        "timing_ms",
        "step",
        "stepTime",
        "step_limit_px",
        "alternated",
        "direction_changes",
        "acceleration_px_per_frame2",
    )
    return {
        **{name: row[name] for name in fields},
        **{
            name: len(row[name])
            for name in (
                "misses",
                "follow_misses",
                "retimed",
                "frame60_misses",
                "trills",
            )
        },
    }


def record(root):
    """Use existing 60 Hz and subframe measurements only for identical motions."""
    catalog = json.loads((root / "tmp/catalog.json").read_text())
    unchanged = {}
    different = {}
    for song in sorted(catalog):
        main = read(Path("."), song)
        if not main["passed"] or main["slide_mode"] != "adaptive":
            raise ValueError(f"Run verify on the default motion first for {song}")
        if digest(root / f"artifacts/{song}.motion3.json") == main["motion_sha256"]:
            if main["follow_misses"] or main["retimed"]:
                raise ValueError(f"Unexpected retiming in {song}")
            unchanged[song] = main["motion_sha256"]
            continue
        other = read(root, song)
        if other["slide_mode"] != "follow" or other["retimed"]:
            raise ValueError(f"Expected the original slide clock for {song}")
        for key in ("moc_sha256", "decoded_seconds", "kinds"):
            if main[key] != other[key]:
                raise ValueError(f"Mismatched {key} for {song}")
        different[song] = {"adaptive": summary(main), "follow": summary(other)}
    data = {
        "method": (
            "All V2 motions regenerated with slide_mode=follow and star_clock=chart. "
            "Compare the full motion bytes against the default adaptive version. "
            "Re-evaluate changed motions in Cubism using the same limits, reporting "
            "any failed criteria. Identical motions reuse the default playback measurements. "
            "A triple is a sequence of three solo hits with direction reversal, "
            "including overlapping triples. Trills are the A-B-A subset."
        ),
        "identical": unchanged,
        "changed": different,
    }
    path = Path("artifacts/evidence/slide-clock-comparison-v2.json")
    path.write_text(json.dumps(data, indent=2) + "\n")
    print(path, len(unchanged), "identical,", len(different), "changed")


def main():
    cfg = Config.read().model_dump(mode="json")
    cfg.update(slide_mode="follow", star_clock="chart")
    with TemporaryDirectory(dir="tmp") as temp:
        root = Path(temp)
        for name in ("public", "maimai-assets"):
            (root / name).symlink_to(Path(name).resolve(), target_is_directory=True)
        (root / "config").mkdir()
        (root / "config/config.yml").write_text(yaml.safe_dump(cfg, sort_keys=False))
        subprocess.run(["maimai", "batch", "--all-difficulties"], cwd=root, check=True)
        catalog = json.loads((root / "tmp/catalog.json").read_text())
        for song, entry in catalog.items():
            regular = Path(f"artifacts/{song}.motion3.json")
            if digest(root / regular) != digest(regular):
                # A failed reference is useful evidence. Keep the same pass/fail checks.
                with chdir(root):
                    verify(song, entry)
        record(root)
        subprocess.run(
            ["node", Path(__file__).with_name("compare.mjs"), root, "7-wonders-d5-v2"],
            check=True,
        )


if __name__ == "__main__":
    main()
