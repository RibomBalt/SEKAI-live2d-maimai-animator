import re
from bisect import bisect_right
from dataclasses import dataclass
from math import isfinite

from .geometry import point, segment, timed


@dataclass
class Note:
    kind: str
    token: str
    flags: str
    path: list[tuple[float, complex]]
    head: float
    lane: int = 0
    explicit_wait: bool = False

    @property
    def start(self):
        return self.path[0][0]

    @property
    def end(self):
        return self.path[-1][0]

    def at(self, t):
        i = bisect_right(self.path, t, key=lambda k: k[0])
        if not i:
            return self.path[0][1]
        if i == len(self.path):
            return self.path[-1][1]
        a, x = self.path[i - 1]
        b, y = self.path[i]
        return x + (y - x) * ((t - a) / (b - a))

    def export(self):
        row = {
            "kind": self.kind,
            "token": self.token,
            "flags": self.flags,
            "head": self.head,
            "lane": self.lane,
            "path": [
                [round(t, 8), round(z.real, 5), round(z.imag, 5)] for t, z in self.path
            ],
        }
        if self.kind in ("slide", "wifi"):
            row["wait_time"] = round(self.start - self.head, 8)
            row["slide_time"] = round(self.end - self.start, 8)
            if not row["wait_time"]:
                # The guide replaces the tap at exactly head. A rounded
                # repeating fraction could otherwise precede it by a few ns.
                row["path"][0][0] = self.head
        return row


def positive(value):
    n = float(value)
    if n <= 0 or not isfinite(n):
        raise ValueError(value)
    return n


def duration(spec, bpm):
    """Seconds from star tap to launch, then seconds of actual tracing."""
    wait = None
    if "##" in spec:
        delay, spec = spec.split("##")
        wait = float(delay)
    if "#" in spec:
        speed, spec = spec.split("#")
        if speed:
            bpm = positive(speed)
    if ":" in spec:
        div, count = spec.split(":")
        seconds = 240 * float(count) / positive(div) / bpm
    else:
        seconds = float(spec)
    if wait is None:
        wait = 60 / bpm
    if not (isfinite(seconds + wait) and min(seconds, wait) >= 0):
        raise ValueError(spec)
    return wait, seconds


PART = re.compile(r"(pp|qq|V[1-8]|[-<>^pqvszw])([1-8])(b?)(?:\[([\d.:#]+)\])?")


def slide(start, branch, t, bpm, flags, token):
    parts = []
    rest = branch.removesuffix("b")
    if branch.endswith("b"):
        flags += "b"
    while rest:
        m = PART.match(rest)
        if not m:
            raise ValueError(token)
        parts.append(m.groups())
        rest = rest[m.end() :]
    if not parts or not parts[-1][3]:
        raise ValueError(token)
    if any(p[3] for p in parts[:-1]) and not all(p[3] for p in parts):
        raise ValueError(token)
    if any(p[2] for p in parts) and "b" not in flags:
        flags += "b"
    # The token is shared by all branches. Only the first timed section
    # of this branch specifies its wait, even on a segmented slide.
    explicit_wait = "##" in next(spec for _, _, _, spec in parts if spec)
    fan = parts[-1][0] == "w"
    for lane in (-1, 0, 1) if fan else (0,):
        points = []
        path = []
        i = start
        now = None
        for kind, end, _, spec in parts:
            j = int(end) + (lane if kind == "w" else 0)
            piece = segment(i, kind, j)
            points.extend(piece[bool(points) :])
            if spec:
                wait, seconds = duration(spec, bpm)
                if now is None:
                    now = t + wait
                section = timed(points, now, seconds)
                path.extend(section[bool(path) :])
                now += seconds
                points = []
            i = j
        yield Note(
            "wifi" if fan else "slide", token, flags, path, t, lane, explicit_wait
        )


def parse_token(token, t, bpm, each):
    m = re.match(r"(C[12]?|[ABDE][1-8]|[1-8])([bhxf$!?]*)", token)
    if not m:
        raise ValueError(token)
    label, mods = m.groups()
    rest = token[m.end() :]
    flags = mods + ("e" if each else "")
    touch = not label.isdigit()
    z = point(label)
    path = [(t, z)]
    if "h" in mods:
        if rest:
            spec = re.fullmatch(r"\[([\d.:#]+)\]", rest)
            if not spec:
                raise ValueError(token)
            _, seconds = duration(spec[1], bpm)
            if seconds:
                path.append((t + seconds, z))
        yield Note("touch-hold" if touch else "hold", token, flags, path, t)
    else:
        kind = (
            "touch"
            if touch
            else "star"
            if (rest and "!" not in mods) or "$" in mods
            else "tap"
        )
        if "?" not in mods and "!" not in mods:
            yield Note(kind, token, flags, path, t)
        if rest:
            branches = rest.split("*")
            for branch in branches:
                yield from slide(
                    int(label), branch, t, bpm, "e" if len(branches) > 1 else "", token
                )


def fields(text):
    return {
        m[1].strip(): m[2].strip()
        for m in re.finditer(
            r"^&([^=\n]+)=(.*?)(?=^&|\Z)",
            text.lstrip("\ufeff"),
            re.MULTILINE | re.DOTALL,
        )
    }


def difficulties(meta):
    return {
        int(k[6:]): v
        for k, v in meta.items()
        if re.fullmatch("inote_[0-9]+", k) and v.strip() not in ("", "E")
    }


def parse(text, difficulty=None):
    meta = fields(text)
    levels = difficulties(meta)
    if not levels:
        raise ValueError("No playable inote")
    level = max(levels) if difficulty is None else difficulty
    if level not in levels:
        raise ValueError(f"Available levels: {sorted(levels)}")
    source = re.sub(r"\s+", "", re.sub(r"\|\|[^\n]*", "", levels[level]))
    t = float(meta.get("first", 0))
    if not isfinite(t):
        raise ValueError("Invalid first")
    bpm = float(meta.get("wholebpm") or 0)
    div = 4
    fixed = None
    notes = []
    changes = []
    for slot in source.split(","):
        while slot.startswith(("(", "{")):
            if slot[0] == "(":
                value, slot = slot[1:].split(")", 1)
                bpm = positive(value)
                changes.append([t, bpm])
            else:
                value, slot = slot[1:].split("}", 1)
                if value.startswith("#"):
                    fixed = positive(value[1:])
                else:
                    div = positive(value)
                    fixed = None
        if slot == "E":
            break
        if not bpm:
            raise ValueError("Missing BPM")
        if slot:
            tokens = list(slot) if re.fullmatch("[1-8]+", slot) else slot.split("/")
            for token in tokens:
                notes.extend(parse_token(token, t, bpm, len(tokens) > 1))
        t += fixed if fixed is not None else 240 / bpm / div
    if not notes:
        raise ValueError("Empty chart")
    # The slide body can share its launch time with another body even when
    # their heads have different wait times. A single fan still counts once.
    launches = {}
    for note in notes:
        if note.kind in ("slide", "wifi"):
            launches.setdefault(round(note.start, 7), []).append(note)
    for group in launches.values():
        if sum(n.lane == 0 for n in group) > 1:
            for note in group:
                if "e" not in note.flags:
                    note.flags += "e"
    return {
        "title": meta.get("title", ""),
        "artist": meta.get("artist", ""),
        "difficulty": level,
        "level": meta.get(f"lv_{level}", ""),
        "first": float(meta.get("first", 0)),
        "tempo": changes,
    }, sorted(notes, key=lambda n: n.start)
