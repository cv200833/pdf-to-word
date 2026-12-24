"""그려진 것을 읽고 표를 찾는 규칙. 진짜 문서에서는 드문 경우를 함수에 직접 넣어 본다."""
import math
from types import SimpleNamespace

import pymupdf
import pytest

from art import Shape
from model import Cell, Table
from reading import graphics, pictures, tables

BLACK, WHITE, RED = (0, 0, 0), (1, 1, 1), (1, 0, 0)


def line(x0, y0, x1, y1, **kw):
    a, b = pymupdf.Point(x0, y0), pymupdf.Point(x1, y1)
    rect = pymupdf.Rect(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    return {"type": "s", "items": [("l", a, b)], "rect": rect, "color": BLACK, "width": .5, **kw}


def box(x0, y0, x1, y1, fill=None, color=None, **kw):
    r = pymupdf.Rect(x0, y0, x1, y1)
    kind = ("f" if fill else "") + ("s" if color else "")
    return {"type": kind, "items": [("re", r, 1)], "rect": r, "fill": fill, "color": color, "width": .5, **kw}


def page(*paths):
    return SimpleNamespace(get_drawings=lambda: list(paths), rect=pymupdf.Rect(0, 0, 595, 842))


def spots(items):
    return [i.box for i in items]


def test_그림이_깨진_쪽은_빈_그림으로_읽는다():
    def broken():
        raise RuntimeError
    art = graphics.read(SimpleNamespace(get_drawings=broken, rect=pymupdf.Rect(0, 0, 595, 842)))
    assert not (art.h or art.v or art.fills or art.shapes or art.marks)


def test_아주_복잡한_그림은_선으로_나누지_않고_모두_도형으로_둔다():
    art = graphics.read(page(*[line(50, 100, 300, 100)] * 6001, box(50, 200, 300, 300, fill=WHITE)))
    assert len(art.shapes) == 6001 and not (art.h or art.v or art.fills)


def test_점선의_점은_아무리_많아도_복잡한_그림으로_치지_않는다():
    dots = [line(50 + .02 * i, 100, 50.5 + .02 * i, 100) for i in range(6100)]
    art = graphics.read(page(*dots, line(50, 200, 300, 200)))
    assert spots(art.h)[0] == (50, 200, 300, 200) and len(art.h) == 2 and not art.shapes


def test_점선은_색과_높이가_같은_토막끼리만_잇는다():
    dash = lambda y, color: [line(50 + 4 * i, y, 52 + 4 * i, y, color=color) for i in range(10)]
    art = graphics.read(page(*dash(100, BLACK), *dash(100, RED), *dash(103, BLACK), line(200, 100, 202, 100)))
    assert spots(art.h) == [(50, 100, 88, 100), (200, 100, 202, 100), (50, 100, 88, 100), (50, 103, 88, 103)]


def test_반투명한_색은_종이에_섞인_색으로_본다():
    half, clear = (box(50, y, 300, y + 90, fill=BLACK, fill_opacity=o) for y, o in ((100, .5), (300, 0)))
    art = graphics.read(page(half, clear))
    assert [f.color for f in art.fills] == [0x808080]


def test_칸의_색은_맨_위에_칠한_색이고_흰색으로_덮으면_없다():
    spot = 60, 100, 160, 130
    under, over, cover = (box(50, 90, 300, 140, fill=c) for c in (RED, (0, 0, 1), WHITE))
    small = box(60, 100, 110, 130, fill=BLACK)  # 칸의 절반만 덮은 것은 칸의 색이 아니다
    color = lambda *paths: graphics.read(page(*paths)).background(spot)
    assert color(under, over, small) == color(under, cover, over) == 0x0000FF and color(under, cover) is None
    art = graphics.read(page(under))
    art.fills[0].used = True  # 형광펜으로 쓴 색도 칸의 색이 될 수 있다
    assert art.background(spot) == 0xFF0000


def test_줄지은_점은_글머리표가_아니다():
    dot = lambda x: box(x, 100, x + 4, 104, fill=BLACK)
    assert len(graphics.read(page(dot(50), dot(200))).marks) == 2
    assert not graphics.read(page(dot(50), dot(58), dot(66))).marks


def test_대각선으로_닿은_도형도_한_묶음이다():
    shapes = [Shape(x, x, y, y) for x, y in ((100, 110), (400, 410), (117, 130))]
    groups = pictures._clusters(shapes, pymupdf.Rect(0, 0, 595, 842))
    assert [spots(g) for g in groups] == [[(100, 100, 110, 110), (117, 117, 130, 130)], [(400, 400, 410, 410)]]


def test_같은_크기의_상자는_칠한_것이_먼저다():
    art = graphics.read(page(box(50, 100, 300, 200, color=BLACK), box(50, 100.5, 300, 200.5, fill=RED)))
    found = tables._boxes(art, page())
    assert found[0] == (50, 100.5, 300, 200.5) and (50, 100, 300, 200) in found


def table_art(*spots):
    """가운데에 십자 선이 있는 100×40 표들."""
    lines = []
    for x, y in spots:
        lines += [line(x, y + k, x + 100, y + k) for k in (0, 20, 40)]
        lines += [line(x + k, y, x + k, y + 40) for k in (0, 50, 100)]
    return graphics.read(page(*lines))


def test_작은_표가_먼저_오고_크기가_같으면_위의_왼쪽_것이_먼저다():
    found = tables.find(table_art((300, 100), (50, 100), (50, 300)))
    assert [(t.x0, t.y0) for t in found] == [(50, 100), (300, 100), (50, 300)]


def test_표의_선을_찾아도_그림은_그대로다():
    """글자 인식 결과는 저장해 두고 다시 쓰므로 그 안의 선을 고치면 안 된다."""
    art = table_art((50, 100))
    before = repr(art)
    tables.find(art)
    assert repr(art) == before


def test_행을_나눠도_칸은_열을_따라_늘어놓는다():
    text = lambda base, s: SimpleNamespace(base=base, size=10, text=s)
    t = Table(0, 0, 200, 60, [0, 100, 200], 1, [Cell(0, 0, 1, 1, (0, 0, 100, 60)), Cell(0, 1, 1, 2, (100, 0, 200, 60))])
    tables.split_rows(t, [[text(y, "1,234") for y in (15, 35, 55)], [text(y, "56.7") for y in (15, 35, 55)]])
    assert t.rows == 3 and [(c.c0, c.r0) for c in t.cells] == [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)]
    assert [c.box[1::2] for c in t.cells[:3]] == [(0, 21.5), (21.5, 41.5), (41.5, 60)]


@pytest.mark.parametrize("empty", [[], ()])
def test_글자가_없는_쪽도_읽는다(empty):
    assert len(graphics.read(page(line(50, 100, 300, 100)), empty).h) == 1


def test_자리가_수가_아닌_선은_버린다():
    far = float("inf")
    art = graphics.read(page(line(far, 100, far, 200), line(far, 100, far, 100)))
    assert not (art.h or art.v or art.shapes)


def test_여러_토막으로_그린_동그라미도_글머리표다():
    p = [pymupdf.Point(60 + 4 * math.cos(math.pi * i / 6), 60 + 4 * math.sin(math.pi * i / 6)) for i in range(13)]
    ring = {"type": "f", "items": [("c", a, a, b, b) for a, b in zip(p, p[1:])], "rect": pymupdf.Rect(56, 56, 64, 64), "fill": BLACK}
    art = graphics.read(page(ring))
    assert [m.char for m in art.marks] == ["●"] and not art.shapes


def test_점선의_틈은_바로_앞_세_토막에서_잰다():
    row = lambda *spans: spots(graphics.read(page(*[line(a, 100, b, 100) for a, b in spans])).h)
    assert row((50, 55), (51, 52), (56, 58)) == [(50, 100, 58, 100)]
    assert row((50, 57), (51, 52), (52, 53), (53, 54), (58, 60)) == [(50, 100, 57, 100), (58, 100, 60, 100)]


def test_점선의_자리는_첫_토막의_자리다():
    dash = lambda k: line(50 + 4 * k, 100 + .04 * k, 52 + 4 * k, 100 + .04 * k, width=.5 + k)
    (s,) = graphics.read(page(*[dash(k) for k in range(5)])).h
    assert s.box == (50, 100, 68, 100) and s.width == .5
