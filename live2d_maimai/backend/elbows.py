"""Continuity of the two unit rigs in the model's own coordinate system.

An elbow is a 2D point relative to its shoulder. The palm is a constant
throughout this optimization. Each proposed joint must stay in the shoulder
sector and in the reachable annulus around that palm. Angles use radians.
"""

from cmath import phase, rect
from math import pi, radians
from typing import NamedTuple

MIN_ANGLE = pi / 2
MAX_ANGLE = radians(192)


def heading(point):
    """Unwrap at the vertical above the shoulder."""
    return phase(-1j * point) + pi / 2


def turn(angle, previous):
    return (angle - previous + pi) % (2 * pi) - pi


class Pose(NamedTuple):
    elbow: complex
    length: float
    angle: float
    fold: float
    bearing: float
    error: float


class Forearm:
    """Measured reach and fold for the selected marker at one pose."""

    def __init__(self, arm, long, mid, short):
        self.maximum = long - 0.75
        self.minimum = short + 1.5
        self.mid = mid
        self.knot = arm.knot
        self.slopes = ((long - mid) / arm.knot, (mid - short) / (20 - arm.knot))

    def fold(self, distance):
        return self.knot + (self.mid - distance) / self.slopes[distance < self.mid]

    def radius(self, fold):
        return self.mid + (self.knot - fold) * self.slopes[fold > self.knot]


class ElbowPath:
    def __init__(self, arm, palms, radii=None):
        self.arm = arm
        self.palms = palms
        self.limits = [arm.extension_limit(q) for q in palms]
        self.unit = arm.scale_px / 1650
        if radii:
            self.limbs = [Forearm(arm, *shape) for shape in radii]
            self.minimum_length = [
                arm.required(q, arm.short, short)
                for q, (_, _, short) in zip(palms, radii)
            ]
        else:
            base = Forearm(arm, *map(abs, arm.lower(-5, 0)))
            base.maximum = arm.reach
            self.limbs = [base] * len(palms)
            self.minimum_length = [arm.short] * len(palms)

    def project(self, i, elbow):
        q = self.palms[i]
        distance = abs(elbow - q)
        limb = self.limbs[i]
        if not limb.minimum <= distance <= limb.maximum:
            radius = max(limb.minimum, min(limb.maximum, distance))
            elbow = q + (elbow - q) * (radius / max(distance, 1e-8))
        length = max(self.minimum_length[i], min(self.limits[i], abs(elbow)))
        angle = min(MAX_ANGLE, max(MIN_ANGLE, heading(elbow)))
        angle = self.arm.clamp_direction(
            q, length, angle, limb.minimum - 1, limb.maximum + 0.5
        )
        return rect(length, angle)

    def ease_fold(self, i, target, folds, elbows, weight):
        # Arm5 has two distinct rates. Limit its parameter change, not
        # just the projected travel in pixels, on either side of the knot.
        low, high = sorted((folds[i - 1], folds[i + 1]))
        step = 6.4
        if high - low > 2 * step:
            middle = (low + high) * 0.5
            low, high = middle - step, middle + step
        limb = self.limbs[i]
        small = max(limb.minimum, limb.radius(low + step))
        large = min(limb.maximum, limb.radius(high - step))
        axis = self.palms[i] - target
        d = abs(axis)
        if d > 1e-5 and not small <= d <= large:
            target += axis * ((d - max(small, min(large, d))) * weight / d)
        # Leave some room for the last nonlinear projection and for
        # wrist/finger changes after fitting the reference hand.
        left, right = abs(elbows[i - 1]), abs(elbows[i + 1])
        low = max(self.arm.short, max(left, right) - 40 * self.unit)
        high = min(self.limits[i], min(left, right) + 40 * self.unit)
        return rect(max(low, min(high, abs(target))), phase(target))

    def fit(self, reference):
        """Smooth elbow positions and forearm directions jointly.

        Alternate forward and backward Gauss-Seidel passes. The local
        quadratic terms are the squared first and second differences on
        each track. A change in elbow position only changes the forearm
        bearing along its tangent, with sensitivity 1 / forearm length.
        """
        elbows = [self.project(i, e) for i, e in enumerate(reference)]
        facing = [(q - e) / abs(q - e) for q, e in zip(self.palms, elbows)]
        folds = [
            limb.fold(abs(q - e)) for q, e, limb in zip(self.palms, elbows, self.limbs)
        ]
        speed, accel = 1.8, 8
        rotation, angular_accel = 2.1, 7
        pos_weight = 1 + 2 * speed + 6 * accel
        angle_weight = 2 * rotation + 6 * angular_accel
        lever = (185 * self.unit) ** 2 * angle_weight
        interior = range(2, len(elbows) - 2)
        for k in range(20):
            for i in interior if k % 2 == 0 else reversed(interior):
                e = elbows[i]
                desired = (
                    reference[i]
                    + (speed + 4 * accel) * (elbows[i + 1] + elbows[i - 1])
                    - accel * (elbows[i + 2] + elbows[i - 2])
                ) / pos_weight
                aim = (
                    (rotation + 4 * angular_accel) * (facing[i + 1] + facing[i - 1])
                    - angular_accel * (facing[i + 2] + facing[i - 2])
                ) / angle_weight
                distance = abs(self.palms[i] - e)
                tangent = 1j * facing[i]
                ratio = lever / (distance**2 * pos_weight + lever)
                delta = desired - e
                along = ((delta + distance * aim) * tangent.conjugate()).real
                target = e + 1.18 * (delta - ratio * tangent * along)
                if k >= 5:
                    target = self.ease_fold(
                        i, target, folds, elbows, min(1, 0.20 + k / 20)
                    )
                e = elbows[i] = self.project(i, target)
                ray = self.palms[i] - e
                facing[i] = ray / abs(ray)
                folds[i] = self.limbs[i].fold(abs(ray))
        return self.refine(elbows)

    def candidates(self, i, pose, origin, scale):
        """Include the fitted solution, then explore both sides of the bend."""
        yield pose._replace(error=abs(pose.elbow - origin) ** 2)
        offsets = (0, 10, 20, 30, 42, 58, 88)
        lengths = {
            min(
                self.limits[i],
                max(self.arm.short, pose.length + s * scale * self.unit * j),
            )
            for j in offsets
            for s in (-1, 1)
        }
        steps = (0, 4, 8, 12, 17, 23, 30, 42) if scale == 1 else (0, 5, 10, 20)
        angles = {
            min(MAX_ANGLE, max(MIN_ANGLE, pose.angle + radians(s * scale * j)))
            for j in steps
            for s in (-1, 1)
        }
        for length in sorted(lengths):
            for angle in sorted(angles):
                e = rect(length, angle)
                ray = self.palms[i] - e
                if (
                    abs(pose.elbow - e) < self.unit
                    or not self.limbs[i].minimum <= abs(ray) <= self.limbs[i].maximum
                ):
                    continue
                yield Pose(
                    e,
                    length,
                    angle,
                    self.limbs[i].fold(abs(ray)),
                    phase(ray),
                    abs(e - origin) ** 2,
                )

    def refine(self, elbows):
        """At a joint limit the best continuous bend can change branch.

        Run a short beam search only around fast turns. Include two fixed
        poses at each end so velocity and acceleration match at the join.
        """
        poses = [
            Pose(e, abs(e), heading(e), limb.fold(abs(q - e)), phase(q - e), 0)
            for q, e, limb in zip(self.palms, elbows, self.limbs)
        ]
        windows = []
        for i in range(1, len(poses)):
            a, b = poses[i - 1], poses[i]
            if (
                abs(a.fold - b.fold) <= 7.05
                and abs(a.length - b.length) <= 44 * self.unit
                and abs(turn(a.bearing, b.bearing)) <= radians(30)
                and abs(a.angle - b.angle) <= radians(24)
            ):
                continue
            start, end = max(2, i - 5), min(len(poses) - 3, i + 4)
            if start > end:
                continue
            if windows and windows[-1][1] + 1 >= start:
                windows[-1][1] = end
            else:
                windows.append([start, end])
        for start, end in windows:
            for scale in (1, 0.23):
                self.search(poses, elbows, start, end, scale)
        return [p.elbow for p in poses]

    def search(self, poses, reference, start, end, scale):
        a, b = poses[start - 2 : start]
        states = [(0, b, b.elbow - a.elbow, turn(b.bearing, a.bearing), None)]
        for i in range(start, end + 3):
            options = (
                self.candidates(i, poses[i], reference[i], scale)
                if i <= end
                else [poses[i]]
            )
            following = []
            for option in options:
                p, r, t, s, bearing, error = option
                best = float("inf")
                for cost, previous, velocity, spin, parent in states:
                    if cost > best:
                        break
                    u, length, angle, fold, f, _ = previous
                    # Respect the 40% per-frame limit before trading
                    # deviations in the softer motion objectives.
                    penalty = 270000 * (
                        max(0, abs(s - fold) - 7.25) ** 2
                        + (0.2 * max(0, abs(r - length) / self.unit - 49)) ** 2
                    )
                    if cost + penalty > best:
                        continue
                    dt = turn(bearing, f)
                    penalty += 58000000 * (
                        max(0, abs(dt) - radians(32)) ** 2
                        + max(0, abs(t - angle) - 0.52) ** 2
                    )
                    if cost + penalty > best:
                        continue
                    dx = p - u
                    loss = (
                        cost
                        + penalty
                        + (
                            0.55 * error
                            + 0.43 * abs(dx) ** 2
                            + 1.2 * abs(dx - velocity) ** 2
                        )
                        / self.unit**2
                        + 39000 * (dt**2 + 0.85 * (dt - spin) ** 2)
                    )
                    if loss < best:
                        best = loss
                        choice = (loss, option, dx, dt, (option, parent))
                following.append(choice)
            following.sort(key=lambda state: state[0])
            states = following[:56]
        node = states[0][-1][1][1]
        for i in range(end, start - 1, -1):
            poses[i], node = node
