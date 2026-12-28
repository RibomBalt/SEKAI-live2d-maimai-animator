"""Re-solve the same charts without body sway or expressions in a temporary project."""

import argparse
import json
import subprocess
from math import hypot
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from live2d_maimai.backend.chart import parse
from live2d_maimai.backend.config import Config
from live2d_maimai.backend.ik import model_file
from live2d_maimai.backend.phrasing import shift
from live2d_maimai.backend.report import digest
from live2d_maimai.backend.verify import (
    checkpoints,
    match_traces,
    sample_times,
    slide_timing,
    stroke_side,
    summarize,
    ticks,
)
from live2d_maimai.cli import model_suffix


def read(root, song):
    artifacts = root / "artifacts"
    report = json.loads((artifacts / "evidence" / song / "report.json").read_text())
    if not report["passed"]:
        raise ValueError(f"Failed baseline for {song}")
    chart = artifacts / f"{song}.chart.json"
    motion = artifacts / f"{song}.motion3.json"
    if report["chart_sha256"] != digest(chart) or report["motion_sha256"] != digest(
        motion
    ):
        raise ValueError(f"Stale evidence for {song}")
    chart = json.loads(chart.read_text())
    files = json.loads((root / "tmp/catalog.json").read_text())[song]["files"]
    source = Path(files["track.mp3"]).with_name("maidata.txt")
    _, notes = parse(source.read_text(encoding="utf-8-sig"), chart["difficulty"])
    times = sample_times(notes, chart, json.loads(motion.read_text()))
    actual = json.loads((root / "tmp" / f"{song}.json").read_text())
    if report["wrist"] != actual["wrist"]:
        raise ValueError(f"Stale pose samples for {song}")
    samples = dict(zip(times, actual["samples"], strict=True))
    contacts = json.loads((root / "tmp" / f"{song}.contacts.json").read_text())
    scored = [n for n in notes if n.kind != "wifi" or n.lane]
    return report, samples, contacts, scored


def compare(song, reference):
    a, u, current, notes = read(Path("."), song)
    b, v, previous, other_notes = read(reference, song)
    if notes != other_notes or a["moc_sha256"] != b["moc_sha256"]:
        raise ValueError(f"Mismatched score or model for {song}")

    def distance(t, i):
        return hypot(u[t][2 * i] - v[t][2 * i], u[t][2 * i + 1] - v[t][2 * i + 1])

    config = json.loads(Path(f"artifacts/{song}.chart.json").read_text())["config"]
    cx, cy = config["center"]
    radius = config["radius"]

    def error(t, z, hand):
        x, y = u[t][2 * hand : 2 * hand + 2]
        return hypot(x - cx - z.real * radius, y - cy - z.imag * radius)

    traces = match_traces(notes, config, error)
    hits, paths = [], []
    for note, m, n in zip(notes, current, previous, strict=True):
        if note.token != m["token"] or note.start != m["start"]:
            raise ValueError(f"Unmatched note in {song} at {note.start} s")
        fields = (
            "token",
            "kind",
            "hand",
            "pad",
            "end_hand",
            "handoff_s",
            "handoffs",
            "passes",
            "lane",
            "start",
            "end",
            "stroke_start",
            "delay_ms",
        )
        instant = m["start"] == m["end"]
        # motion3 serializes times to seven places. An audio-frame
        # fraction such as 87 + 17/60 and its own key 87.2833333
        # denote the same event. Compare both palms at the same time.
        if any(m.get(k) != n.get(k) for k in fields) or (
            instant and round(m["at"], 7) != round(n["at"], 7)
        ):
            raise ValueError(f"Changed contact in {song} at {m['start']} s")
        hand = "RL".index(m["hand"])
        if instant:
            tick = next(t for t in (m["at"], n["at"]) if t in u and t in v)
            hits.append(distance(tick, hand))
            paths.append(hits[-1])
        elif m.get("passes"):
            # Compare every physical stroke, including the two sides of a
            # crossing and the extra release and re-entry on a long star.
            # Its idle interval belongs only in the free-flight comparison.
            _, trace, owner, _, _ = traces[id(note)]
            if owner != hand or m["passes"] != [[p.start, p.end] for p in trace.passes]:
                raise ValueError(f"Mismatched stroke ownership or timing in {song}")
            for guide in trace.guides:
                hits.extend(distance(t, hand) for t in (guide.start, guide.end))
                paths.extend(distance(t, hand) for t in checkpoints(guide))
        else:
            hits.append(distance(m.get("stroke_start", m["start"]), hand))
            swap = m.get("handoff_s")
            hits.append(distance(m["end"], stroke_side(hand, m["end"], swap)))
            path = shift(note, m.get("delay_ms", 0) / 1000)
            paths.extend(
                distance(t, stroke_side(hand, t, swap)) for t in checkpoints(path)
            )
    frames = [
        distance(t, h) for t in ticks(0, a["decoded_seconds"], 60) for h in (0, 1)
    ]

    # Replay both versions on the same free intervals. Old workspaces can
    # predate the hover report, so measure from their palm samples as well.
    def hover(root, notes, records, samples):
        chart = json.loads((root / "artifacts" / f"{song}.chart.json").read_text())
        palms = {
            t: (complex(x, y), complex(u, v)) for t, (x, y, u, v) in samples.items()
        }
        timing = slide_timing(notes, chart["config"], palms, records)
        return timing["hover_px"]

    return {
        "hover_px": hover(Path("."), notes, current, u),
        "reference_hover_px": hover(reference, other_notes, previous, v),
        "motion_sha256": a["motion_sha256"],
        "reference_motion_sha256": b["motion_sha256"],
        "matched_contacts": len(current),
        "max_error_px": a["position_px"]["maximum"],
        "reference_max_error_px": b["position_px"]["maximum"],
        "instant_hits_and_endpoints_difference_px": summarize(hits),
        "hit_and_path_difference_px": summarize(paths),
        "all_hand_frames_difference_px": summarize(frames),
    }


def record(reference, config, *, neutral=False):
    path = model_file(config.model)
    moc = json.loads(path.read_text(encoding="utf-8"))["FileReferences"]["Moc"]
    model = Path(moc).stem
    suffix = model_suffix(path, config)
    catalog = json.loads((reference / "tmp/catalog.json").read_text())
    songs = sorted(
        s
        for s, entry in catalog.items()
        if Path(entry["files"].get("model.moc3", "")).stem == model
        and "motion.json" in entry["files"]
    )
    if not songs:
        raise ValueError(f"No reference motions for {model}")
    data = {
        "method": (
            (
                "Reference regenerated without body posture or expressions. "
                if neutral
                else "Reference from a previously verified workspace. "
            )
            + "Use independent Cubism measurements of the same chart and model. "
            "The hands, note identities, instant hit times and stroke clocks must match. "
            "Pair the screen-space palm vertices at the actual hits, every hold (240 Hz) "
            "and rail (480 Hz) sample, including corners and endpoints. "
            "The separate 60 Hz comparison includes free flight. "
            "Hover error is the 60 Hz distance from the star's initial key "
            "during an uninterrupted same-hand wait of at most 1.2 s."
        ),
        "songs": {s: compare(s, reference) for s in songs},
    }
    name = "posture" if neutral else "contacts"
    out = Path(f"artifacts/evidence/{name}-comparison{suffix}.json")
    out.write_text(json.dumps(data, indent=2) + "\n")
    print(out)
    return songs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--legacy", action="store_true", help="Check the preset with no suffix"
    )
    selection.add_argument("--model", help="Preset name, directory or model3.json")
    selection.add_argument("--model-config", type=Path, help="Select one preset YAML")
    parser.add_argument(
        "--reference",
        type=Path,
        help="Compare to an existing verified project instead of regenerating",
    )
    args = parser.parse_args()
    config = Config.read(model_config=args.model_config)
    if args.legacy:
        args.model = next(
            (
                key
                for key, profile in config.arm_profiles.items()
                if profile.suffix == ""
            ),
            None,
        )
        if not args.model:
            parser.error("No preset with an empty suffix")
    config.model = model_file(config.model_path(args.model)).resolve()
    if args.reference:
        record(args.reference, config)
        return
    cfg = config.model_dump(mode="json")
    cfg["cabinet"]["posture"] = False
    cfg["expressions"] = False
    with TemporaryDirectory(dir="tmp") as temp:
        root = Path(temp)
        for name in ("public", "maimai-assets"):
            (root / name).symlink_to(Path(name).resolve(), target_is_directory=True)
        (root / "config").mkdir()
        (root / "config/config.yml").write_text(yaml.safe_dump(cfg))
        for command in ("batch", "verify"):
            subprocess.run(["maimai", command], cwd=root, check=True)
        for song in record(root, config, neutral=True):
            if song.startswith("tsunagite-d6"):
                subprocess.run(
                    ["node", Path(__file__).with_name("compare.mjs"), root, song],
                    check=True,
                )


if __name__ == "__main__":
    main()
