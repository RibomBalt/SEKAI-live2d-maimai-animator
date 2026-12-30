"""Bake inertial motion for visible accessories on the audio timeline."""

from math import tanh

from .articulation import ease
from .config import Movement


class FollowThrough:
    """Damped response to a moving attachment point in screen coordinates."""

    def __init__(self, frequency, damping=1.45):
        self.frequency = frequency
        self.damping = damping
        self.position = self.velocity = 0j

    def step(self, target):
        # Two semi-implicit 60 Hz steps per 30 Hz body sample.
        w = self.frequency
        for _ in range(2):
            self.velocity += (
                w * w * (target - self.position) - self.damping * w * self.velocity
            ) / 60
            self.position += self.velocity / 60
        return self.position


def costume_motion(stage, faces, movement=None, ranges=None):
    """Respond to the head, chest, shoulders and hips with distinct time lags.

    The supplied physics3 files use HuwaControl as an *input*. A raw Core
    player has no physics engine, so also bake the vertical response of
    fringe, locks and tips. Only emit channels supported by the costume.
    """
    motion = movement or Movement()
    split = ranges is None or "ParamHairBackA" in ranges
    fringe = FollowThrough(24)
    lock = FollowThrough(17, 1.28)
    tips = FollowThrough(13, 1.10)
    back = FollowThrough(11, 1.15)
    ends = FollowThrough(10, 1.05)
    trim = FollowThrough(22)
    bow = FollowThrough(19)
    hem = FollowThrough(12, 1.26)
    drift = FollowThrough(10, 1.30)
    for row, (t, params) in zip(stage, faces, strict=True):
        _, lean, height, _, _, _, *body = row
        yaw, travel, breath, right, left = (body + [0.0] * 5)[:5]
        chest = complex(
            0.12 * lean + 0.055 * travel + 0.038 * yaw + 0.008 * (right - left),
            -0.16 * height - 0.016 * (left + right) - 0.07 * breath,
        )
        head = chest + complex(
            0.030 * params["ParamAngleX"] + 0.038 * params["ParamAngleZ"],
            -0.030 * params["ParamAngleY"],
        )
        hips = complex(0.061 * lean + 0.064 * travel + 0.038 * yaw, -0.10 * height)
        top = fringe.step(head) - head
        side = lock.step(head) - head
        tip = tips.step(lock.position) - lock.position
        tail = back.step(head) - head
        end = ends.step(back.position) - back.position
        ribbon = bow.step(chest) - chest
        clasp = trim.step(chest) - chest
        skirt = hem.step(hips) - hips
        trail = drift.step(hem.position) - hem.position
        # A drop lifts the hair off the shoulders. A sharp turn also fans
        # it out. Let the long ends catch up after the body has stopped.
        air = -0.95 * side.imag + 0.36 * (side.real - tail.real) ** 2
        fade = ease(t / 0.42) * ease((faces[-1][0] - t) / 0.5)

        hair = {
            "HairFront": 2.0 * top.real,
            "HairFront2": 1.20 * side.real,
            "HairFrontHuwa": -1.20 * top.imag,
            "HairHuwa": 0.86 * air,
            "HairHuwa2": -0.78 * tip.imag + 0.23 * air,
            "HuwaControl": 1.36 * air,
        }
        if split:
            hair.update(
                HairSideA=1.10 * side.real,
                HairSideA2=0.80 * tip.real,
                HairBackA=0.48 * tail.real,
                HairBackA2=0.30 * end.real,
                HairBackB=0.47 * side.real,
                HairBackB2=0.36 * tail.real,
            )
        else:
            hair.update(
                HairSide=1.10 * side.real,
                HairSide2=0.80 * tip.real,
                HairBack=0.46 * tail.real,
                HairBack2=0.32 * end.real,
            )
        cloth = {
            "HeadSwingA": 1.76 * top.real,
            "HeadSwingB": -1.42 * top.imag,
            "SkirtSwing": 0.86 * skirt.real,
            "SkirtSwing2": 0.63 * trail.real,
            "BodySwingA": -1.12 * clasp.real if split else 0.76 * clasp.real,
            "BodySwingB": -1.20 * ribbon.imag if split else 0.89 * ribbon.real,
            "BodySwingC": 1.28 * ribbon.real if split else 0.72 * ribbon.real,
            "BodySwingD": -1.1 * clasp.imag if split else 0.88 * clasp.real,
            "BodySwingE": 1.06 * ribbon.real,
            "BodySwingF": -1.03 * ribbon.imag,
            "BodySwingG": -0.85 * clasp.imag,
            "BodySwingH": 0.96 * ribbon.real,
            "NeckSwin": 1.15 * clasp.real,
        }
        for parts, gain, maximum in (
            (hair, motion.hair_swing, 0.55),
            (cloth, motion.accessory_swing, 0.40),
        ):
            for key, value in parts.items():
                name = "Param" + key
                if ranges is None or name in ranges:
                    params[name] = fade * maximum * tanh(gain * value / maximum)
