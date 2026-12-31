"""Closed-form inversion of the five moving arm axes on the two unit rigs.

All calculations use a common mirrored frame with the elbow on the left.
Distances are measured in pixels at the standing body scale. No target,
bone position or corrective offset needs to be stored outside motion3.
"""

from cmath import phase, rect
from math import acos, asin, ceil, degrees, pi, radians, sqrt

from .articulation import ease, finger_weight, smooth
from .elbows import MAX_ANGLE, ElbowPath, heading
from .ik import Arm


def mix(a, b, weight):
    return a + (b - a) * weight


def cosine_angle(x):
    return acos(max(-1, min(1, x)))


def soft_max(a, b, width):
    return max(a, b) + max(0, width - abs(a - b)) ** 2 / (4 * width)


def sample(values, t):
    j = min(len(values) - 2, int(t * 60))
    return mix(values[j], values[j + 1], t * 60 - j)


class UnitArm(Arm):
    def __init__(self, rig, side, config):
        super().__init__(rig, side, config)
        measured = rig["unit"][side]
        self.sign = -1 if side else 1
        self.scale_px = config.cabinet.body_scale
        self.shoulder = complex(*measured["shoulder"])

        def local(pair):
            return self.scale_px * complex(self.sign * pair[0], -pair[1])

        self.upper = local(measured["elbow"]) - local(measured["shoulder"])
        self.near = local(measured["near"]) - local(measured["shoulder"])
        self.stride = self.near - self.upper
        self.knot = measured["knot"]
        self.hand_length = measured["hand_length"]
        self.wrists = [
            [[local(q) for q in finger] for finger in row] for row in measured["wrists"]
        ]
        self.middle = None
        if config.button_contact == "middle":
            self.middle = [
                [[local(q) for q in finger] for finger in row]
                for row in measured["middle"]
            ]
            self.finger_reach = min(abs(r[0][0]) for r in self.middle) - 1.5
            self.finger_fold = max(abs(r[-1][0]) for r in self.middle) + 2
            self.palm_fold = max(abs(r[-1][0]) for r in self.wrists) + 2
            self.offsets = [complex(*p) for p in measured["offsets"]]
        self.short = abs(self.near)
        self.long = abs(self.upper)
        self.reach = min(abs(row[0][1]) for row in self.wrists) - 1
        self.bounds = None
        self.angles = None

    def relative(self, target):
        z = (
            (target * self.radius - self.origin) / self.scale
        ).conjugate() - self.shoulder
        return self.scale_px * complex(self.sign * z.real, -z.imag)

    def fit(self, target):
        # The hanging, maximally shortened upper arm guarantees a continuous
        # branch through a cross-body passage. Leave room for the wrist.
        q = self.relative(target)
        return (), max(0, abs(q - self.short * 1j) - self.reach)

    def can_reach(self, target, spread):
        """Leave space to *fold* the arm as well as to extend it.

        At an outer key the extra reach of a finger allows a longer
        cross-body press. Near the shoulder the same lever needs more
        room between the elbow and the button even on the shortest arm.
        """
        w = self.contact_weight(spread)
        if not w:
            return self.fit(target)[1] <= 0.01
        q = self.relative(target)
        reach = mix(self.reach, self.finger_reach, w)
        fold = mix(self.palm_fold, self.finger_fold, w)
        far = max(abs(q - 1j * self.long), abs(q - rect(self.long, MAX_ANGLE)))
        return abs(q - 1j * self.short) <= reach and far >= fold

    def extension_limit(self, q):
        x, y = q.real, q.imag
        return min(self.long, max(self.short, y + sqrt(max(0, self.reach**2 - x * x))))

    def prepare(self, points, duration, lower=None):
        """Shorten the upper arm before a high reach, relax it afterwards."""
        # The motion clock is rounded to seven decimals. A fractional
        # tail within plan.frames' endpoint tolerance is the final frame,
        # not an empty penultimate pose followed a few nanoseconds later.
        cap = [self.long] * (ceil((duration - 1e-7) * 60) + 1)
        path = [None] * len(cap)
        for t, target in points:
            q = self.relative(target)
            u = self.extension_limit(q)
            if abs(round(t * 60) - t * 60) < 1e-5 or t == duration:
                path[round(t * 60) if t != duration else -1] = q
            if u >= self.long:
                continue
            k = int(t * 60)
            for i in range(max(0, k - 9), min(len(cap), k + 10)):
                w = ease((abs(i - t * 60) - 1) / (8 if i < k else 7))
                cap[i] = min(cap[i], mix(u, self.long, w))
        self.bounds = cap
        # The leading elbow gets one continuous direction for a sweep.
        # Keep the original palm target at every key by solving for the
        # two link lengths again after blending the elbow preferences.
        self.angles = smooth([self.preferred(q, l) for q, l in zip(path, cap)], 4)
        base = [rect(l, angle) for l, angle in zip(self.bounds, self.angles)]
        radii = (
            [tuple(map(abs, lower(min(i / 60, duration)))) for i in range(len(path))]
            if lower
            else None
        )
        joints = ElbowPath(self, path, radii).fit(base)
        self.bounds = list(map(abs, joints))
        self.angles = list(map(heading, joints))

    def preferred(self, q, length):
        inward = (0.22 + 0.36 * ease((q.imag / self.long - 0.065) / 0.33)) * self.long
        spread = soft_max(inward - q.real, 0.012 * self.long, 0.2 * self.long)
        return pi / 2 + asin(min(0.96, spread / length))

    def lower(self, wrist, finger):
        """Elbow-to-palm vectors at the three measured Arm5 stops."""
        i = min(15, int(wrist + 12))
        j = int(finger >= 0)
        w, f = wrist + 12 - i, finger / 10 + 1 - j

        def measure(table):
            return [
                mix(mix(a[j], a[j + 1], f), mix(b[j], b[j + 1], f), w)
                for a, b in zip(table[i], table[i + 1])
            ]

        values = measure(self.wrists)
        weight = self.contact_weight(finger)
        if weight:
            return [mix(a, b, weight) for a, b in zip(values, measure(self.middle))]
        return values

    def contact_weight(self, finger):
        if self.middle is None:
            return 0
        return finger_weight(finger)

    def contact_vector(self, finger):
        w = self.contact_weight(finger)
        return (
            self.hand_length
            + w * mix(self.offsets[0], self.offsets[1], max(0, 1 + finger / 10))
            if w
            else self.hand_length
        )

    def pose(self, target, t=0, wrist=-5, finger=0, lift=0):
        q = self.relative(target)
        full, mid, short = self.lower(wrist, finger)
        lo, hi = abs(short), abs(full)
        length = self.extension_limit(q)
        if self.bounds:
            length = min(length, sample(self.bounds, t))
        if self.contact_weight(finger):
            length = self.required(q, length, lo)
        # Constrain the elbow to the intersection of the upper-arm circle
        # with the reachable annulus of the forearm. Follow the outward
        # branch, including during a pass directly over the shoulder.
        direction = sample(self.angles, t) if self.angles else self.preferred(q, length)
        direction -= radians(2) * lift
        direction = self.clamp_direction(q, length, direction, lo, hi)
        return self.parameters(q, length, direction, wrist, full, mid, short, t)

    def required(self, q, length, lo):
        """Keep room to fold the lower arm behind a fingertip near the shoulder.

        At least one end of the permitted shoulder sector must be
        outside the inner circle. Solve for the first such length.
        """
        outward = rect(1, MAX_ANGLE)
        dot = min((q * outward.conjugate()).real, q.imag)
        r = dot * dot + (lo + 1.5) ** 2 - abs(q) ** 2
        if r > 0 and abs(q) < lo + 1.5:
            return min(self.long, max(length, dot + sqrt(r)))
        return length

    @staticmethod
    def clamp_direction(q, length, direction, lo, hi):
        d = abs(q)
        if d > 1e-6:
            a = phase(q)
            nearest = cosine_angle(
                (d * d + length * length - (lo + 1) ** 2) / (2 * d * length)
            )
            farthest = cosine_angle(
                (d * d + length * length - (hi - 0.5) ** 2) / (2 * d * length)
            )
            if direction - a < -pi:
                a -= 2 * pi
            if direction - a > pi:
                a += 2 * pi
            if abs(direction - a) < nearest:
                direction = a + nearest if a + nearest < MAX_ANGLE else a - nearest
            direction = max(a - farthest, min(a + farthest, direction))
        return direction

    def parameters(self, q, length, direction, wrist, full, mid, short, t):
        # Arm4 and Arm5 shorten by linear translations, with a small
        # transverse component. Invert the actual vector norms, not a
        # scalar bone-length approximation.
        def fraction(start, delta, distance):
            dot = (start.conjugate() * delta).real
            square = abs(delta) ** 2
            det = dot * dot - square * (abs(start) ** 2 - distance**2)
            return max(0, min(1, (-dot - sqrt(max(0, det))) / square))

        w = fraction(self.upper, self.stride, length)
        u = self.upper + w * self.stride
        turn = max(-45, min(60, degrees(direction - phase(u))))
        offset = q * rect(1, -radians(turn)) - u
        if abs(offset) > abs(mid):
            start, end, j, k = full, mid, 0, self.knot
        else:
            start, end, j, k = mid, short, self.knot, 20
        f = fraction(start, end - start, abs(offset))
        v = mix(start, end, f)
        flex = degrees(phase(v) - phase(offset)) % 360
        if flex > 320:
            flex -= 360
        elbow = flex / 4 if flex <= 240 else 60 + (flex - 240) * 3 / 8
        residual = abs(abs(v) - abs(offset))
        if residual > 0.04 or not -10 <= elbow <= 90:
            raise ValueError(
                f"Native arm {self.side} at {t:.6f}s cannot reach {q} ({residual:.3f}px, flex={flex:.2f})"
            )
        return turn if turn >= 0 else turn / 0.9, elbow, wrist, 40 * w, mix(j, k, f)

    def solve(self, target):
        return self.pose(target)
