"""Numerical inverse of the measured Cubism palm surface."""

import hashlib
import json
import subprocess
from collections import defaultdict
from math import ceil, floor
from pathlib import Path

from .storage import exclusive, staged

WEB = Path(__file__).resolve().parents[1] / "frontend"


def model_file(model):
    model = Path(model)
    if model.is_dir():
        files = list(model.glob("*.model3.json"))
        if len(files) != 1:
            raise ValueError("Specify one model3.json")
        model = files[0]
    if not model.is_file():
        raise ValueError(f"找不到模型文件 {model}")
    if not model.name.endswith(".model3.json"):
        raise ValueError(f"请指定 .model3.json 文件或模型目录 {model}")
    return model


def probe(model, config):
    model = model_file(config.model_path(model))
    config = config.for_model(model)
    profile = json.dumps(config.model_dump(include={"arms"})["arms"])
    refs = json.loads(model.read_text())["FileReferences"]
    moc = model.parent / refs["Moc"]
    digest = hashlib.sha256(
        moc.read_bytes()
        + profile.encode()
        + (WEB / "core.js").read_bytes()
        + Path("public/live2dcubismcore.min.js").read_bytes()
    ).hexdigest()
    cache = Path("tmp") / f"{digest}.json"
    if not cache.exists():
        with exclusive(f"probe-{digest}"):
            if not cache.exists():
                with staged(cache) as target:
                    subprocess.run(
                        ["node", WEB / "browser.mjs", "probe", moc, target, profile],
                        check=True,
                    )
    rig = json.loads(cache.read_text())
    preset = config.profile(model)
    if (
        preset
        and preset.native
        and config.cabinet
        and config.cabinet.articulation
        and not config.for_rig(rig, model).cabinet.native
    ):
        raise ValueError(
            f"模型 {model} 缺少预设要求的 unit 关节或参数范围，请校对绑定或关闭 native"
        )
    return model, rig


def clamp(x, limit):
    return min(max(0, x), limit)


def cubic(t, a, b, c, d):
    """Interpolate four consecutive samples, starting at index zero."""
    return a + t * (
        b - a + (t - 1) / 2 * (c - 2 * b + a + (t - 2) / 3 * (d - 3 * c + 3 * b - a))
    )


class Arm:
    def __init__(self, rig, side, config):
        self.side = side
        grid = rig["grid"]
        self.grid = [
            [
                complex(960, config.origin_y)
                + complex(*pair[side]).conjugate() * config.scale
                - complex(*config.center)
                for pair in row
            ]
            for row in grid
        ]
        self.axes = rig["arms"][side]["axes"]
        axis = self.axes[0]
        self.zero = -axis["low"] * (len(grid) - 1) / (axis["high"] - axis["low"])
        self.spans = [
            rig["ranges"][a["id"]][2] - rig["ranges"][a["id"]][0] for a in self.axes
        ]
        self._cache = {}
        self.radius = config.radius
        self.scale = config.scale
        self.origin = complex(960, config.origin_y) - complex(*config.center)
        self.posture = (rig.get("posture") or [None, None])[side]
        self.nodes = [
            (z, i, j) for i, row in enumerate(self.grid) for j, z in enumerate(row)
        ]

        # Index neighboring cells to avoid scanning every measured pose per key.
        self.cells = defaultdict(list)
        for node in self.nodes:
            z = node[0]
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    self.cells[z.real // 24 + dx, z.imag // 24 + dy].append(node)

    def surface(self, i, j):
        """Evaluate the calibrated palm position in pixels.

        The main rotation can have two different slopes at neutral. Select
        four probes from the same side of the joint, including zero if it
        lies on the grid. This avoids smoothing across the change of slope.
        """
        a = min(max(0, int(i) - 1), len(self.grid) - 4)
        if i >= self.zero and ceil(self.zero) <= len(self.grid) - 4:
            a = max(a, ceil(self.zero))
        elif i < self.zero and floor(self.zero) >= 3:
            a = min(a, floor(self.zero) - 3)
        b = min(max(0, int(j) - 1), len(self.grid[0]) - 4)
        rows = [cubic(j - b, *row[b : b + 4]) for row in self.grid[a : a + 4]]
        return cubic(i - a, *rows)

    def forward(self, i, j):
        a, b = min(int(i), len(self.grid) - 2), min(int(j), len(self.grid[0]) - 2)
        u, v = i - a, j - b
        top, bottom = self.grid[a : a + 2]
        s = top[b] * (1 - v) + top[b + 1] * v
        t = bottom[b] * (1 - v) + bottom[b + 1] * v
        # Local secants give a stable Jacobian for the Newton step.
        # Tiny custom calibration grids still use bilinear interpolation.
        position = (
            self.surface(i, j)
            if len(self.grid) >= 4 and len(top) >= 4
            else s * (1 - u) + t * u
        )
        return (
            position,
            t - s,
            (top[b + 1] - top[b]) * (1 - u) + (bottom[b + 1] - bottom[b]) * u,
        )

    def body_transform(self, lean, dy, yaw=0, dx=0, breath=0, right=0, left=0):
        if not self.posture or not any((lean, dy, yaw, dx, breath, right, left)):
            return 1, 0, 0, 0, 1, 0
        i = min(13, int(lean + 7))
        f = lean + 7 - i

        def lean_at(row):
            lo, hi = row[i : i + 2]
            return [x + (y - x) * f for x, y in zip(lo, hi)]

        def lookup(table):
            if not yaw or len(table) == 1:
                return lean_at(table[len(table) // 2])
            j = min(9, int(yaw / 2 + 5))
            weight = yaw / 2 + 5 - j
            return [
                x + (y - x) * weight
                for x, y in zip(lean_at(table[j]), lean_at(table[j + 1]))
            ]

        if turns := self.posture.get("turns"):
            a, b, c, d, e, g = lookup(turns)
        else:
            a, b, c, d, e, g = lean_at(self.posture["angles"])
        x, y = self.posture["vertical"]
        if offsets := self.posture.get("offsets"):
            bx, by, sx, sy = lookup(offsets)
            shoulder = (right, left)[self.side]
            c += breath * bx + shoulder * sx
            g += breath * by + shoulder * sy
        return a, b, c + x * dy + y * dx, d, e, g + y * dy

    def compensate(self, point, lean, dy, yaw=0, *support):
        """Invert torso sway and vertical motion before solving the two joints."""
        if not self.posture or not any((lean, dy, yaw, *support)):
            return point
        z = ((point * self.radius - self.origin) / self.scale).conjugate()
        a, b, c, d, e, g = self.body_transform(lean, dy, yaw, *support)
        u, v = z.real - c, z.imag - g
        local = complex(e * u - b * v, a * v - d * u) / (a * e - b * d)
        return (self.scale * local.conjugate() + self.origin) / self.radius

    def solve(self, target):
        pose, error = self.fit(target)
        if error > 23:
            raise ValueError(f"Unreachable target {target} ({error:.2f}px)")
        return pose

    def fit(self, target):
        """Return the nearest measured joint solution and its residual in px."""
        if target in self._cache:
            return self._cache[target]
        z = target * self.radius
        nodes = self.cells.get((z.real // 24, z.imag // 24), self.nodes)
        _, i, j = min(nodes, key=lambda node: abs(node[0] - z))
        best = (float("inf"), 0, 0)
        for _ in range(7):
            p, x, y = self.forward(i, j)
            diff = z - p
            best = min(best, (abs(diff), i, j))
            det = (x.conjugate() * y).imag
            if abs(det) < 1e-5 or abs(diff) < 0.0001:
                break
            i = clamp(i + (diff.conjugate() * y).imag / det, len(self.grid) - 1)
            j = clamp(j + (x.conjugate() * diff).imag / det, len(self.grid[0]) - 1)
        error, i, j = best
        pose = tuple(
            axis["low"] + value * ((axis["high"] - axis["low"]) / (size - 1))
            for axis, value, size in zip(
                self.axes, (i, j), (len(self.grid), len(self.grid[0]))
            )
        )
        self._cache[target] = (pose, error)
        return pose, error


def reachability(model, rig, config):
    """Replay actual IK solutions on independent targets, including crossed arms."""
    from cmath import exp
    from math import tau
    from tempfile import TemporaryDirectory

    from .geometry import point
    from .unit import UnitArm

    labels = (
        [str(i) for i in range(1, 9)]
        + ["C"]
        + [group + str(i) for group in "ABDE" for i in range(1, 9)]
    )
    targets = [point(name) for name in labels] + [
        exp(1j * i * tau / 360) for i in range(360)
    ]
    solver = UnitArm if config.cabinet and config.cabinet.native else Arm
    arms = [solver(rig, h, config) for h in range(2)]
    pairs = list(zip(targets, targets[::-1]))
    solutions = [[arm.solve(z) for arm, z in zip(arms, pair)] for pair in pairs]
    moc = model.parent / json.loads(model.read_text())["FileReferences"]["Moc"]
    with TemporaryDirectory(dir="tmp") as folder:
        file = Path(folder) / "replay.json"
        file.write_text(json.dumps(solutions))
        profile = json.dumps(config.model_dump(include={"arms"})["arms"])
        subprocess.run(
            [
                "node",
                WEB / "browser.mjs",
                "reach",
                moc,
                file,
                profile,
            ],
            check=True,
        )
        actual = json.loads(file.read_text())
    # Each view has a single affine transform from these same measured
    # vertices. No renderer or projected elbow enters this probe.
    residuals = [
        (complex(x, -y), complex(*config.center) + z * config.radius)
        for palms, pair in zip(actual, pairs, strict=True)
        for (x, y), z in zip(palms, pair, strict=True)
    ]
    origin = complex(960, config.origin_y)
    errors = [
        abs(origin + config.scale * measured - target) for measured, target in residuals
    ]
    native = {}
    if (cam := config.cabinet) and cam.native:
        ratio = cam.body_scale / config.scale
        offset = complex(960, cam.body_origin_y)
        native = {
            "center": [
                config.center[0],
                cam.body_origin_y + ratio * (config.center[1] - config.origin_y),
            ],
            "radius": config.radius * ratio,
            "maximum_px": max(
                abs(
                    offset
                    + cam.body_scale * measured
                    - (offset + (target - origin) * ratio)
                )
                for measured, target in residuals
            ),
        }
    detail = f"   native {native['maximum_px']:.3f} px" if native else ""
    print(
        f"{model.parent.name}   {rig['meshes']}   {len(errors)} samples   max {max(errors):.3f} px{detail}",
        flush=True,
    )
    return {
        "meshes": rig["meshes"],
        "articulation": bool(config.cabinet and config.cabinet.articulation),
        "samples": len(errors),
        "maximum_px": max(errors),
        "mean_px": sum(errors) / len(errors),
        **({"native": native} if native else {}),
    }
