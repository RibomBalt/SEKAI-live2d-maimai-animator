from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveFloat,
    PositiveInt,
    model_validator,
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Axis(Strict):
    id: str
    low: float
    high: float

    @model_validator(mode="after")
    def check_range(self):
        if self.low >= self.high:
            raise ValueError(f"Invalid axis {self.id}")
        return self


class Binding(Strict):
    meshes: list[str]
    vertices: PositiveInt
    vertex: NonNegativeInt
    middle_vertex: NonNegativeInt | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    axes: tuple[Axis, Axis]
    fixed: dict[str, int | float]

    @model_validator(mode="after")
    def check_vertex(self):
        if not self.meshes or self.vertex >= self.vertices:
            raise ValueError("Invalid palm reference")
        if self.middle_vertex is not None and (
            self.middle_vertex >= self.vertices or self.middle_vertex == self.vertex
        ):
            raise ValueError("Invalid middle finger reference")
        return self


class NativePlane(Strict):
    """Palm circle under the same global transform as the whole body."""

    center_y: int
    middle_center_y: int | None = Field(default=None, exclude_if=lambda v: v is None)
    radius: PositiveFloat


class ArmGeometry(Strict):
    native: NativePlane | None = Field(default=None, exclude_if=lambda v: v is None)
    upper_length: PositiveFloat
    forearm_length: PositiveFloat
    reach_depth: PositiveFloat
    stabilize_elbows: bool = Field(default=False, exclude_if=lambda v: not v)
    palm_slides: bool = Field(default=False, exclude_if=lambda v: not v)
    sleeve_drop: float = Field(default=0.0, ge=0, le=0.75, exclude_if=lambda v: not v)
    touch_offset_px: tuple[float, float] = Field(
        default=(0, 0), exclude_if=lambda v: not any(v)
    )
    touch_sweep_offset_px: tuple[float, float] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


class Cabinet(ArmGeometry):
    body_scale: PositiveFloat
    body_origin_y: int
    hand_scale: PositiveFloat
    posture: bool = True
    articulation: bool = False


class Framing(Strict):
    """Scale and origin measured on one costume, in 1080p pixels."""

    body_scale: PositiveFloat
    body_origin_y: int
    hand_scale: PositiveFloat


# Integer N is shorthand for ArtMeshN. Some Cubism meshes have no numeric
# suffix at all. Preserve the full string ID in that case.
Mesh = NonNegativeInt | Annotated[str, Field(min_length=1)]
Meshes = Annotated[list[Mesh], Field(min_length=1)]
Seam = tuple[Meshes, Meshes]


class CuffCheck(Strict):
    arms: tuple[Meshes, Meshes]
    masks: tuple[tuple[Mesh, Mesh], tuple[Mesh, Mesh]]
    bodice: Meshes
    front: tuple[Meshes, Meshes]
    limit_px: PositiveFloat


class CostumeChecks(Strict):
    """Independent landmarks for WebGL tests. Never used in the pose solver."""

    shoulders: tuple[Seam, Seam]
    cuffs: CuffCheck | None = None


FaceValue = Annotated[float, Field(ge=-1, le=1)]
FaceTriplet = tuple[FaceValue, FaceValue, FaceValue]


class SmilePoses(Strict):
    """One column each for neutral, smiling and beaming. Mirror L/R."""

    mouth_form: FaceTriplet
    eye_form: FaceTriplet
    eye_smile: FaceTriplet
    brow_form: FaceTriplet
    cheek02: FaceTriplet


class EffortWeights(Strict):
    """Relative contributions to the expression signal only."""

    density: NonNegativeFloat = 0.46
    rhythm: NonNegativeFloat = 0.24
    coordination: NonNegativeFloat = 0.16
    travel: NonNegativeFloat = 0.14

    @model_validator(mode="after")
    def check_weights(self):
        if not any(self.model_dump().values()):
            raise ValueError("At least one expression weight must be positive")
        return self


class FaceStyle(Strict):
    """Independent facial channels. No change to the gaze or the body solve."""

    smile: float = Field(default=0.9, ge=0, le=1)
    smile_form: float = Field(default=0.5, ge=0, le=1)
    opening: float = Field(default=1.0, ge=0, le=2.0)
    poses: SmilePoses | None = None
    weights: EffortWeights = Field(default_factory=EffortWeights)
    smile_gap_s: float = Field(default=8.0, ge=3, le=90)


class ModelProfile(ArmGeometry):
    # Older arm_profiles can still supply just geometry by folder name.
    path: Path | None = None
    suffix: str | None = Field(default=None, pattern=r"^(?:-[a-zA-Z0-9_-]+)?$")
    framing: Framing | None = None
    arms: tuple[Binding, Binding] | None = None
    checks: CostumeChecks | None = None
    face: FaceStyle | None = None

    def camera_settings(self):
        settings = {k: getattr(self, k) for k in ArmGeometry.model_fields}
        if self.framing:
            settings.update(self.framing.model_dump())
        return settings


def model_folder(path):
    path = Path(path).resolve()
    return path.parent if path.name.endswith(".model3.json") else path


def validate_bindings(arms):
    names = []
    for arm in arms:
        names.extend(axis.id for axis in arm.axes)
        names.extend(arm.fixed)
    if len(names) != len(set(names)):
        raise ValueError("Duplicate joint or fixed parameter")


def read_yaml(path):
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ValueError(f"无法读取配置 {path}\n{error}") from error
    if not isinstance(data, dict) or not data:
        raise ValueError(f"配置文件需要一个非空 YAML 映射 {path}")
    return data


class Preview(Strict):
    """Visual settings only. The score and audio clocks stay fixed."""

    note_speed: float = Field(default=2.4, ge=0.25, le=12)
    note_size: float = Field(default=1.5, ge=0.25, le=3)


DEFAULT_SWEEP_MS = 80
DEFAULT_JACK_MS = 93.8
DEFAULT_ALTERNATION_MS = 140


class Movement(Strict):
    """Timing of rim strokes and strength of the two sides of an attack."""

    sweep_interval_ms: float = Field(default=DEFAULT_SWEEP_MS, ge=24, le=250)
    jack_interval_ms: float = Field(default=DEFAULT_JACK_MS, ge=24, le=125)
    alternation_interval_ms: float = Field(
        default=DEFAULT_ALTERNATION_MS, ge=24, le=250
    )
    shoulder_follow: float = Field(default=1, ge=0, le=2)
    hair_swing: float = Field(default=1, ge=0, le=2)
    accessory_swing: float = Field(default=1, ge=0, le=2)
    axis_alignment: float = Field(default=1, ge=0, le=2)
    anticipation: float = Field(default=1.35, ge=0, le=2)
    follow_through: float = Field(default=1.28, ge=0, le=2)

    @property
    def sweep_interval(self):
        return self.sweep_interval_ms / 1000

    @property
    def jack_interval(self):
        return self.jack_interval_ms / 1000

    @property
    def alternation_interval(self):
        return self.alternation_interval_ms / 1000


class Config(Strict):
    model: Path
    center: tuple[int, int]
    radius: PositiveFloat
    scale: PositiveFloat
    origin_y: int
    fps: Literal[60]
    arms: tuple[Binding, Binding]
    star_clock: Literal["chart"] = "chart"
    slide_mode: Literal["adaptive", "follow"] = "adaptive"
    expressions: bool = True
    face: FaceStyle = Field(default_factory=FaceStyle)
    dynamics: bool = True
    button_contact: Literal["palm", "middle"] = "palm"
    movement: Movement = Field(default_factory=Movement)
    preview: Preview = Field(default_factory=Preview)
    cabinet: Cabinet | None = None
    arm_profiles: dict[str, ModelProfile] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_rig(self):
        x, y = self.center
        if min(x, 1920 - x, y, 1080 - y) < self.radius:
            raise ValueError("判定环超出画布")
        validate_bindings(self.arms)
        suffixes = {"-chart"}
        folders = set()
        for name, profile in self.arm_profiles.items():
            if not name.strip() or name in (".", "..") or "/" in name or "\\" in name:
                raise ValueError(f"无效的模型预设名 {name!r}")
            if profile.arms:
                validate_bindings(profile.arms)
            if profile.path:
                folder = model_folder(profile.path)
                if folder in folders:
                    raise ValueError(f"模型预设路径重复 {name} {folder}")
                folders.add(folder)
            if profile.suffix is not None:
                if profile.suffix in suffixes:
                    raise ValueError(f"模型预设输出后缀冲突 {name} {profile.suffix!r}")
                suffixes.add(profile.suffix)
        self.model = self.model_path(self.model)
        return self

    def model_path(self, value=None):
        """Resolve the same preset selector for the CLI and YAML."""
        path = Path(value or self.model)
        profile = self.arm_profiles.get(str(path))
        return profile.path if profile and profile.path else path

    def profile_name(self, model):
        if model is None:
            return None
        path = self.model_path(model)
        folder = model_folder(path)
        for name, profile in self.arm_profiles.items():
            if profile.path and model_folder(profile.path) == folder:
                if (
                    path.name.endswith(".model3.json")
                    and profile.path.name.endswith(".model3.json")
                    and path.resolve() != profile.path.resolve()
                ):
                    return None
                return name
        # Only legacy entries without a path match by basename.
        other = self.arm_profiles.get(folder.name)
        return folder.name if other and not other.path else None

    def profile(self, model):
        return self.arm_profiles.get(self.profile_name(model))

    def for_model(self, model):
        """The scheduler only needs the model's palm calibration, without WebGL."""
        profile = self.profile(model)
        if not profile:
            return self
        settings = {}
        if self.cabinet:
            settings["cabinet"] = self.cabinet.model_copy(
                update=profile.camera_settings()
            )
        if profile.arms:
            settings["arms"] = profile.arms
        if profile.face:
            # A character's authored mouth and brow poses should not
            # accidentally reset the global rhythm weights or spacing.
            settings["face"] = profile.face.model_copy(
                update={
                    key: getattr(self.face, key)
                    for key in ("weights", "smile_gap_s")
                    if key not in profile.face.model_fields_set
                }
            )
        return self.model_copy(update=settings)

    def for_rig(self, rig, model=None):
        """Keep the optional camera channels only on compatible costumes."""
        selected = self.for_model(model)
        cam = selected.cabinet
        if not cam:
            return selected.model_copy(update={"button_contact": "palm"})
        # A few costumes use a compact range for one bearing or lack a
        # depth channel. Both forearms can still turn with their hands.
        ranges = rig["ranges"]
        available = all(
            ranges.get(f"ParamArm{hand}7") == [-10, 0, 10]
            and ranges.get(f"ParamArm{hand}8") in ([-40, 0, 40], [-1, -1, 1])
            for hand in "RL"
        )
        body = bool(rig.get("posture") and all(rig["posture"]))
        adjusted = cam.model_copy(
            update={
                "articulation": cam.articulation and available,
                "posture": cam.posture and body,
                "native": cam.native
                if rig.get("unit") and cam.articulation and available
                else None,
            }
        )
        settings = {"cabinet": adjusted}
        units = rig.get("unit")
        if not (
            adjusted.native
            and isinstance(units, (list, tuple))
            and len(units) == len(selected.arms)
            and all(
                a.middle_vertex is not None and u.get("middle") and u.get("offsets")
                for a, u in zip(selected.arms, units)
            )
        ):
            settings["button_contact"] = "palm"
        elif (
            selected.button_contact == "middle"
            and adjusted.native.middle_center_y is not None
        ):
            adjusted.native = adjusted.native.model_copy(
                update={"center_y": adjusted.native.middle_center_y}
            )
        if plane := adjusted.native:
            # The very same raw reference vertices have one affine image in each
            # view. Both share the whole-body framing and a single motion.
            ratio = self.radius / plane.radius
            settings.update(
                scale=cam.body_scale * ratio,
                origin_y=round(
                    self.center[1] + ratio * (cam.body_origin_y - plane.center_y)
                ),
            )
        return selected.model_copy(update=settings)

    @classmethod
    def read(cls, path=Path("config/config.yml"), model_config=None):
        """Read the project and optionally select or add a single costume.

        A new costume may inherit geometry from a named preset. Its file
        identity, output suffix, mesh bindings and pixel checks are separate.
        Overriding an existing costume keeps unspecified fields unchanged.
        """
        data = read_yaml(path)
        if model_config is not None:
            overlay = read_yaml(model_config)
            name = overlay.pop("preset", None)
            if not isinstance(name, str) or not name.strip():
                raise ValueError("--model-config 需要非空的 preset 名称")
            profiles = data.setdefault("arm_profiles", {})
            if not isinstance(profiles, dict):
                raise ValueError("arm_profiles 应为预设名到配置的映射")
            base = overlay.pop("extends", None)
            if base is not None:
                if not isinstance(base, str) or base not in profiles:
                    raise ValueError(f"找不到要继承的模型预设 {base!r}")
                if name in profiles:
                    raise ValueError(
                        "覆盖已有模型预设时请直接指定 preset，去掉 extends"
                    )
                parent = profiles[base]
                if not isinstance(parent, dict):
                    raise ValueError(f"模型预设格式无效 {base}")
                settings = {
                    key: parent[key]
                    for key in ArmGeometry.model_fields
                    if key in parent
                }
            else:
                settings = profiles.get(name, {})
            if not isinstance(settings, dict):
                raise ValueError(f"模型预设格式无效 {name}")
            profiles[name] = settings | overlay
            if not profiles[name].get("path"):
                raise ValueError(f"模型预设 {name} 缺少 path")
            data["model"] = name
        return cls.model_validate(data)
