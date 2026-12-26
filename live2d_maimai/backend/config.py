from pathlib import Path
from typing import Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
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
    axes: tuple[Axis, Axis]
    fixed: dict[str, int | float]

    @model_validator(mode="after")
    def check_vertex(self):
        if not self.meshes or self.vertex >= self.vertices:
            raise ValueError("Invalid palm reference")
        return self


class NativePlane(Strict):
    """Palm circle under the same global transform as the whole body."""

    center_y: int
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


class Cabinet(ArmGeometry):
    body_scale: PositiveFloat
    body_origin_y: int
    hand_scale: PositiveFloat
    posture: bool = True
    articulation: bool = False


class Preview(Strict):
    """Visual settings only. The score and audio clocks stay fixed."""

    note_speed: float = Field(default=2.4, ge=0.25, le=12)
    note_size: float = Field(default=1.5, ge=0.25, le=3)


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
    dynamics: bool = True
    preview: Preview = Field(default_factory=Preview)
    cabinet: Cabinet | None = None
    arm_profiles: dict[str, ArmGeometry] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_rig(self):
        x, y = self.center
        if min(x, 1920 - x, y, 1080 - y) < self.radius:
            raise ValueError("判定环超出画布")
        names = []
        for arm in self.arms:
            names.extend(a.id for a in arm.axes)
            names.extend(arm.fixed)
        if len(names) != len(set(names)):
            raise ValueError("Duplicate joint or fixed parameter")
        return self

    def for_model(self, model):
        """The scheduler only needs the model's palm calibration, without WebGL."""
        if (
            self.cabinet
            and model
            and (profile := self.arm_profiles.get(model.parent.name))
        ):
            return self.model_copy(
                update={"cabinet": self.cabinet.model_copy(update=dict(profile))}
            )
        return self

    def for_rig(self, rig, model=None):
        """Keep the optional camera channels only on compatible costumes."""
        cam = self.for_model(model).cabinet
        if not cam:
            return self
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
        if plane := adjusted.native:
            # The very same raw palm vertices have one affine image in each
            # view. Both share the whole-body framing and a single motion.
            ratio = self.radius / plane.radius
            settings.update(
                scale=cam.body_scale * ratio,
                origin_y=round(
                    self.center[1] + ratio * (cam.body_origin_y - plane.center_y)
                ),
            )
        return self.model_copy(update=settings)

    @classmethod
    def read(cls, path=Path("config/config.yml")):
        return cls.model_validate(yaml.safe_load(Path(path).read_text()))
