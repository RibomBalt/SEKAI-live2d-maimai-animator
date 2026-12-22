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


class ArmGeometry(Strict):
    upper_length: PositiveFloat
    forearm_length: PositiveFloat
    reach_depth: PositiveFloat
    stabilize_elbows: bool = Field(default=False, exclude_if=lambda v: not v)


class Cabinet(Strict):
    body_scale: PositiveFloat
    body_origin_y: int
    hand_scale: PositiveFloat
    upper_length: PositiveFloat
    forearm_length: PositiveFloat
    reach_depth: PositiveFloat
    stabilize_elbows: bool = Field(default=False, exclude_if=lambda v: not v)
    posture: bool = True
    articulation: bool = False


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

    def for_rig(self, rig, model=None):
        """Keep the optional camera channels only on compatible costumes."""
        cam = self.cabinet
        if not cam:
            return self
        # Resolve by the actual loaded directory, including --model overrides.
        if model and (profile := self.arm_profiles.get(model.parent.name)):
            cam = cam.model_copy(update=dict(profile))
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
            }
        )
        return self.model_copy(update={"cabinet": adjusted})

    @classmethod
    def read(cls, path=Path("config/config.yml")):
        return cls.model_validate(yaml.safe_load(Path(path).read_text()))
