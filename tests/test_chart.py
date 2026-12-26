import itertools
from math import pi
from pathlib import Path
from zipfile import ZipFile

import pytest

from live2d_maimai.backend.chart import duration, parse
from live2d_maimai.backend.geometry import key, point, segment


def chart(tokens):
    return parse("&inote_5=(120){4}" + tokens + ",E")[1]


def test_clock_and_highest_nonempty():
    source = """\ufeff&title=Clock
&first=1.25
&inote_2=(120){4}1,E
&inote_5=(120){4}1,,(60){8}E1,|| gap
{#0.125}2,,4,E
&inote_6=
"""
    meta, notes = parse(source)
    assert meta["difficulty"] == 5
    assert [n.start for n in notes] == [1.25, 2.25, 2.75, 3]
    assert meta["tempo"] == [[1.25, 120], [2.25, 60]]
    assert len(parse(source, 2)[1]) == 1
    with pytest.raises(ValueError, match="Available levels"):
        parse(source, 4)


@pytest.mark.parametrize(
    "spec,wait,seconds",
    [
        ("8:3", 0.5, 0.75),
        ("#0.8", 0.5, 0.8),
        ("160#2:1", 0.375, 0.75),
        ("160#2", 0.375, 2),
        ("0.3378##1.6892", 0.3378, 1.6892),
        ("3##8:3", 3, 0.75),
        ("3##160#8:3", 3, 0.5625),
    ],
)
def test_slide_time(spec, wait, seconds):
    assert duration(spec, 120) == pytest.approx((wait, seconds))


def test_modifiers_and_each():
    notes = chart("1bx/5hb[4:1]/Chf[#1.25]/A7/E1f,23")
    assert [n.kind for n in notes] == [
        "tap",
        "hold",
        "touch-hold",
        "touch",
        "touch",
        "tap",
        "tap",
    ]
    assert "x" in notes[0].flags and "b" in notes[0].flags
    assert all("e" in n.flags for n in notes)
    assert notes[1].end == 0.5 and notes[2].end == 1.25
    assert notes[3].at(0) == point("A7")
    assert "f" in notes[4].flags
    assert chart("Chf[1:0]")[0].end == 0


def test_branched_chain_head_and_length():
    head, a, b = chart("1bx-5-3[4:2]b*-7[8:1]")
    assert head.kind == "star" and "x" in head.flags
    assert a.start == b.start == 0.5 and a.end == 1.5 and b.end == 0.75
    assert "b" in a.flags and "b" not in b.flags
    assert "e" in a.flags and "e" in b.flags
    t = 0.5 + 2 / (2 + 2**0.5)
    assert a.at(t) == pytest.approx(key(5))
    assert a.at(0.5) == key(1)
    assert a.at(1.5) == key(3)
    _, chain = chart("1-5[4:1]-3[8:1]")
    assert chain.at(1) == pytest.approx(key(5))
    assert chain.end == 1.25


def test_wifi_has_three_visual_lanes():
    head, *lanes = chart("1bw5[8:1]b")
    assert [n.lane for n in lanes] == [-1, 0, 1]
    for n, j in zip(lanes, [4, 5, 6]):
        assert n.at(n.end) == pytest.approx(key(j))
        assert n.start == 0.5 and n.end == 0.75
        assert n.at(n.start) == head.at(0)


def test_touch_topology():
    assert point("C") == 0
    assert point("D1") == pytest.approx(-1j * 440 / 480)
    assert point("E3") == pytest.approx(310 / 480)
    assert point("B8") == pytest.approx(key(8) * 220 / 480)
    assert point("A1").real > 0 and point("A1").imag < 0


def test_arc_direction_turns_and_circles():
    assert segment(1, ">", 3)[1].real > key(1).real
    assert segment(4, ">", 2)[1].real > key(4).real
    assert len(segment(1, "^", 8)) < len(segment(1, ">", 8))
    full = segment(1, "<", 1)
    assert sum(abs(a - b) for a, b in itertools.pairwise(full)) == pytest.approx(
        2 * pi, abs=0.001
    )
    assert segment(1, "V3", 5) == [key(1), key(3), key(5)]
    assert segment(1, "v", 4)[1] == 0
    assert segment(1, "s", 5)[1] == -segment(1, "z", 5)[1]
    assert segment(1, "s", 5)[1].real < 0
    assert segment(1, "p", 5)[1] == pytest.approx(
        complex(-0.270598, -0.270598), abs=1e-5
    )
    for kind in ("p", "q", "pp", "qq"):
        for j in range(1, 9):
            path = segment(1, kind, j)
            assert path[0] == key(1) and path[-1] == key(j)
            assert all(abs(p) <= 1.00001 for p in path)


@pytest.mark.parametrize("token", ["9", "1-2", "1-3[4:1]junk", "1h[0:1]", "A9", "(0)1"])
def test_invalid_input_never_drops_silently(token):
    with pytest.raises(ValueError):
        chart(token)


def test_every_pack_and_difficulty():
    paths = sorted(Path("maimai-assets/adx").glob("*.zip"))
    assert len(paths) == 3
    for path, counts, last in zip(
        paths,
        [[262, 356, 705, 1287], [344, 539, 752, 1202, 1404], [180, 380, 463, 759]],
        [147.63392857, 164.342116, 133.5],
    ):
        with ZipFile(path) as z:
            source = z.read("maidata.txt").decode("utf-8-sig")
        for level, count in enumerate(counts, 2):
            meta, notes = parse(source, level)
            assert len(notes) == count
            assert notes == sorted(notes, key=lambda n: n.start)
            assert all(n.start <= n.end for n in notes)
        assert parse(source)[0] == meta
        assert notes[-1].end == pytest.approx(last, abs=1e-6)


def test_simultaneous_bodies_and_staggered_heads():
    ns = chart("1-5[1##1],5-1[4:2]")
    bodies = [n for n in ns if n.kind == "slide"]
    assert len(bodies) == 2
    assert all(n.start == 1 and "e" in n.flags for n in bodies)
    assert all("e" not in n.flags for n in ns if n.kind == "star")


def test_launch_uses_head_bpm_and_preserves_explicit_zero_and_chain_timing():
    # A tempo change between the head and the first move cannot shorten
    # the first wait. The second piece takes its duration from its own BPM.
    _, notes = parse(
        "&first=1.25\n&inote_5=(120){16}1-5[4:1]-3[240#4:1],(240)7-3[0##0.3],E"
    )
    first, second, instant, chain = notes
    assert (first.kind, second.kind) == ("star", "star")
    assert second.start == 1.375
    assert instant.head == instant.start == second.start
    assert instant.export()["wait_time"] == 0
    assert instant.export()["slide_time"] == 0.3
    assert chain.head == first.start == 1.25
    assert chain.start == 1.75
    assert chain.at(1.6) == key(1)
    assert chain.at(2.25) == pytest.approx(key(5))
    assert chain.end == 2.5
    assert chain.export()["wait_time"] == 0.5
    assert chain.export()["slide_time"] == 0.75
    assert "wait_time" not in first.export()


def test_launch_is_independent_per_branch_and_holds_start_immediately():
    head, hold, short, long = chart("1-4[0.1##0.3]*-6[0.9##0.2]/7h[4:1]")
    assert head.start == hold.start == short.head == long.head == 0
    assert hold.end == 0.5
    assert (short.start, short.end, long.start, long.end) == pytest.approx(
        (0.1, 0.4, 0.9, 1.1)
    )
    assert not any(n.kind == "star" for n in chart("7?-3[8:1]"))
    assert chart("7?-3[8:1]")[0].start == 0.5
    assert all(n.export()["wait_time"] == 0.8721 for n in chart("1!w5[0.8721##0.1689]"))
    with pytest.raises(ValueError):
        duration("-0.2##1", 120)


def test_explicit_wait_belongs_to_a_branch_not_the_whole_token():
    _, explicit, default = chart("1-4[0.25##0.75]*-6[120#4:1]")
    assert explicit.explicit_wait and not default.explicit_wait
    _, chain = chart("1-4[4:1]-6[0.25##0.75]")
    assert not chain.explicit_wait
    assert chain.start == 0.5 and chain.end == 1.75


def test_zero_wait_at_repeating_timestamp_keeps_exact_star_handoff():
    _, tap, *lanes = chart("1,{#0.3333333333333333},8w4[0##0.75]")
    assert abs(tap.head - round(tap.head, 8)) > 1e-10
    assert len(lanes) == 3
    for n in lanes:
        exported = n.export()
        assert exported["wait_time"] == 0
        assert exported["path"][0][0] == exported["head"] == tap.head


def test_every_bundled_star_clock_against_exact_maidata_beats():
    """Independent rational clock for the two slide notations in these packs.

    Read the original measure divisions and tempo markers directly, so
    a shared timing bug in the generator and player cannot cancel out.
    """
    import re
    from fractions import Fraction

    groups = explicit = lanes = 0
    for pack in Path("maimai-assets/adx").glob("*.zip"):
        with ZipFile(pack) as archive:
            text = archive.read("maidata.txt").decode("utf-8-sig")
        first = Fraction(re.search(r"(?m)^&first=(.*)$", text)[1].strip())
        for stanza in re.finditer(r"(?ms)^&inote_(\d+)=(.*?)(?=^&|\Z)", text):
            score = re.sub(r"\s+", "", re.sub(r"\|\|[^\n]*", "", stanza[2]))
            clock = first
            expected = []
            for slot in score.split(","):
                if slot == "E":
                    break
                if tempo := re.search(r"\(([\d.]+)\)", slot):
                    beat_seconds = 60 / Fraction(tempo[1])
                if division := re.search(r"\{(\d+)\}", slot):
                    beats = Fraction(4, int(division[1]))
                body = re.sub(r"\([\d.]+\)|\{\d+\}", "", slot)
                for token in body.split("/"):
                    if not re.match(r"[1-8][bx$!?]*[-<>^pqvswzV]", token):
                        continue
                    for branch in token.split("*"):
                        [timing] = re.findall(r"\[([\d.#:]+)\]", branch)
                        if "##" in timing:
                            wait, travel = map(Fraction, timing.split("##"))
                            explicit += 1
                        else:
                            div, num = map(int, timing.split(":"))
                            wait = beat_seconds
                            travel = beat_seconds * Fraction(4 * num, div)
                        groups += 1
                        for _ in range(3 if "w" in branch else 1):
                            expected.append(
                                (
                                    token,
                                    float(clock),
                                    float(clock + wait),
                                    float(clock + wait + travel),
                                )
                            )
                clock += beats * beat_seconds
            _, notes = parse(text, int(stanza[1]))
            actual = sorted(
                (n.token, n.head, n.start, n.end)
                for n in notes
                if n.kind in ("slide", "wifi")
            )
            for row, reference in zip(actual, sorted(expected), strict=True):
                assert row[0] == reference[0]
                assert row[1:] == pytest.approx(reference[1:], rel=0, abs=1e-8)
            lanes += len(actual)
    assert (groups, explicit, lanes) == (511, 13, 531)


@pytest.mark.parametrize(
    "token,head_break,slide_break",
    [
        ("1b-4[8:1]", True, False),
        ("4-1[16:3]b", False, True),
        ("4-1b[16:3]", False, True),
        ("1b-5b[8:1]", True, True),
        ("1bw5b[8:1]", True, True),
    ],
)
def test_slide_break_marker_on_head_body_and_both(token, head_break, slide_break):
    notes = chart(token)
    head, *bodies = notes
    assert ("b" in head.flags) is head_break
    assert bodies and all(("b" in n.flags) is slide_break for n in bodies)
    assert all(n.head == head.head for n in bodies)
    assert all(n.end > n.start for n in bodies)


def test_each_slide_branch_keeps_its_own_break_flag():
    head, first, second = chart("1-4b[4:1]*-6[8:1]b")
    assert "b" not in head.flags
    assert "e" in first.flags and "b" in first.flags
    assert "e" in second.flags and "b" in second.flags
    _, plain, marked = chart("4-1b[16:3]*>2[8:1]")
    assert "b" in plain.flags and "b" not in marked.flags
