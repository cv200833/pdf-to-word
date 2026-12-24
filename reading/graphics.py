"""쪽에 그려진 선·색칠·도형을 읽는다."""
from dataclasses import dataclass

import numpy as np
import pymupdf

from art import Art, Fill, Mark, Shape, Stroke, from_rgb, is_white, rgb, stroke

MAX_PATHS = 6000  # 이보다 복잡한 그림(지도·설계도)은 선을 하나하나 따지지 않는다
MAX_DOTS = 60000  # 점선의 점까지 합쳐 이보다 많으면 점인지 세어 보지도 않는다


# ---------------------------------------------------------------- 쪽에 그려진 것 읽기

@dataclass(slots=True)
class _Path:
    """그린 것 하나. color와 fill은 선과 칠의 색이고, 없거나 안 보이면 None이다."""
    items: list  # pymupdf의 ("l", 점, 점), ("c", 점 넷), ("re", 네모, 방향), ("qu", 네 꼭짓점)
    rect: pymupdf.Rect
    color: int | None
    fill: int | None
    width: float

    @property
    def blank(self):
        """흰색으로 칠하기만 해서 종이와 구분되지 않는가."""
        return self.color is None and is_white(self.fill)


def _visible(g):
    """pymupdf가 준 g를 _Path로. 아무것도 보이지 않으면 None."""
    color, fill = _to_int(g.get("color")), _to_int(g.get("fill"))
    ink, paint = (1 if g.get(k) is None else g[k] for k in ("stroke_opacity", "fill_opacity"))
    if ink < 0.05 or "s" not in g["type"]:
        color = None
    if paint < 0.05 or "f" not in g["type"]:
        fill = None
    elif fill is not None and paint < 1:
        fill = _on_paper(fill, paint)
    if color is None and fill is None:
        return None
    items = g["items"]
    if fill is not None and _is_lined_box(items, g["rect"]):
        items = [("re", g["rect"], 1)]
    return _Path(items, g["rect"], color, fill, g.get("width") or 0.5)


def _is_lined_box(items, rect):
    """선 넷을 이어 그린 네모인가. 한글(HWP)은 칸의 색을 이렇게 칠한다. 얇은 것은 글자의 획일 수 있어 그대로 둔다."""
    return len(items) == 4 and min(rect.width, rect.height) > 3 and all(i[0] == "l" and _is_upright(*i[1:3]) for i in items)


def _to_int(color):
    """0~1의 (빨강, 초록, 파랑)을 0xRRGGBB로."""
    if color is None:
        return None
    return from_rgb(*(round(min(1, max(0, v)) * 255) for v in color))


def _on_paper(color, opacity):
    """반투명한 색이 흰 종이에 섞여 보이는 색."""
    return from_rgb(*(round(v * opacity + 255 * (1 - opacity)) for v in rgb(color)))


def _is_dot(items, rect):
    """점선의 점 하나인가."""
    return len(items) == 1 and items[0][0] == "l" and max(rect.width, rect.height) < 3


def _is_simple(paths):
    """선을 하나하나 따져 볼 만한 그림인가. 점선의 점은 세지 않는다."""
    if len(paths) <= MAX_PATHS:
        return True
    return len(paths) < MAX_DOTS and sum(not _is_dot(g["items"], g["rect"]) for g in paths) <= MAX_PATHS


def read(page, chars=()):
    """쪽에 그려진 것을 종류별로 나눈다. chars는 글자들의 (x0, y0, x1, y1). 그 위에 겹쳐 그린 글자 윤곽선은 뺀다."""
    art = Art()
    try:
        paths = page.get_drawings()
    except Exception:  # 그림이 깨진 PDF라도 글은 살린다
        return art
    drawn = [p for p in map(_visible, paths) if p]
    if not _is_simple(paths):
        art.shapes = [Shape(*p.rect) for p in drawn if not p.blank]
        return art
    frame, glyphs = page.rect, np.array(chars, float).reshape(-1, 4).T
    for p in drawn:
        _add_path(art, p, frame, glyphs)
    art.h, art.v = _connect(art.h, True), _connect(art.v, False)
    art.marks = _lone(art.marks)
    return art


def _add_path(art, p, frame, glyphs):
    """그린 것 하나를 알맞은 종류로 담는다. 위에서부터 먼저 맞는 것으로 정한다."""
    if _is_dot(p.items, p.rect):
        if p.color is not None:
            _add_line(art, *_bounds(p.items[0][1:]), p.color, p.width)
        return
    box = p.rect & frame  # 폭이나 높이가 0인 네모는 쪽 밖에 있어도 잘리지 않는다
    if box.is_empty and max(box.width, box.height) < 1 or _traces_glyph(p, box, glyphs):
        return
    mark = _mark(p, box)
    if mark:
        art.marks.append(mark)
    elif p.fill is not None and len(p.items) > 8 and all(i[0] != "re" for i in p.items):  # 글자 윤곽선이나 그림 조각
        if not p.blank:
            art.shapes.append(Shape(*box))
    else:
        for item in p.items:
            _add_item(art, p, item)


def _traces_glyph(p, box, glyphs):
    """글자 위에 겹쳐 그린 그 글자의 윤곽선인가. 획을 덧그려 굵게 만든 글자도 있다."""
    if p.fill is None:
        fits = 1.5 < max(box.width, box.height) < 40
    else:
        fits = len(p.items) >= 3 and box.width < 60
    if not fits:
        return False
    x, y, (x0, y0, x1, y1) = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2, glyphs
    tall, inside = y1 - y0, (x0 <= x) & (x <= x1) & (y0 <= y) & (y <= y1)
    return bool(np.any(inside & (box.width < 1.8 * tall) & (box.height < 1.3 * tall)))


def _mark(p, box):
    """작은 네모나 동그라미면 Mark로. 아니면 None."""
    w, h, items = box.width, box.height, p.items
    if p.blank or not (1.5 <= w <= 14 and 1.5 <= h <= 14 and 0.75 < w / h < 1.33):
        return None
    kinds = {i[0] for i in items}
    solid = p.fill is not None and not is_white(p.fill)
    if kinds <= {"re", "qu"} or kinds == {"l"} and len(items) == 4 and all(_is_upright(a, b) for _, a, b in items):
        return Mark(*box, "■" if solid else "□")
    if kinds <= {"c", "l"} and len(items) <= 24 and sum(i[0] == "c" for i in items) >= max(3, len(items) - 2):
        return Mark(*box, ("•" if w < 6 else "●") if solid else "○")
    return None


def _is_upright(a, b):
    return min(abs(a.x - b.x), abs(a.y - b.y)) < .3


def _is_level(quad):
    """기울지 않은 네모인가."""
    corners = quad.ul, quad.ur, quad.lr, quad.ll
    return all(_is_upright(a, b) for a, b in zip(corners, corners[1:] + corners[:1]))


def _lone(marks):
    """줄지은 점은 글머리표가 아니라 점선이므로 뺀다. 네모 속에 네모를 겹쳐 그린 것은 겉의 것 하나로 본다."""
    if len(marks) >= 1500:
        return []
    marks = [p for i, p in enumerate(marks) if not any(_covers(q, p) and (j < i or not _covers(p, q))
                                                       for j, q in enumerate(marks) if j != i)]
    beside = lambda p, q: p is not q and abs(p.y0 - q.y0) < 2 and abs(p.x0 - q.x0) < 2.5 * (p.x1 - p.x0)
    return [p for p in marks if not any(beside(p, q) for q in marks)]


def _covers(q, p):
    return q.x0 - 0.5 <= p.x0 and q.y0 - 0.5 <= p.y0 and p.x1 <= q.x1 + 0.5 and p.y1 <= q.y1 + 0.5


def _add_item(art, p, item):
    kind, first = item[:2]
    if kind == "l":
        _add_line(art, *_bounds(item[1:]), p.fill if p.color is None else p.color, p.width)
    elif kind == "re" or kind == "qu" and _is_level(first):
        _add_box(art, p, first if kind == "re" else first.rect)
    elif not p.blank:
        art.shapes.append(Shape(*(first.rect if kind == "qu" else _bounds(item[1:]))))


def _add_box(art, p, r):
    """네모를 색칠과 네 변으로. 얇게 칠한 네모는 선이다."""
    thick = min(r.width, r.height)
    if p.fill is not None and thick <= 3:
        x, y = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
        _add_line(art, *((r.x0, y, r.x1, y) if r.width >= r.height else (x, r.y0, x, r.y1)), p.fill, thick)
        return
    if p.fill is not None:
        art.fills.append(Fill(*r, p.fill))
    if p.color is not None:
        x0, y0, x1, y1 = r
        for side in ((x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)):  # 위, 아래, 왼쪽, 오른쪽
            _add_line(art, *side, p.color, p.width)


def _bounds(points):
    xs, ys = [p.x for p in points], [p.y for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _add_line(art, x0, y0, x1, y1, color, width):
    """곧은 선을 가로줄이나 세로줄로. 기울었으면 Shape로. 흰 선과 점은 버린다."""
    w, h = x1 - x0, y1 - y0
    if is_white(color) or max(w, h) < 0.1:
        return
    if h < 1 and w >= h:
        y = (y0 + y1) / 2
        art.h.append(Stroke(x0, y, x1, y, width, color))
    elif w < 1:
        x = (x0 + x1) / 2
        art.v.append(Stroke(x, y0, x, y1, width, color))
    elif w >= 1:  # 자리가 넘친(inf, nan) 선은 버린다
        art.shapes.append(Shape(x0, y0, x1, y1))


def _connect(strokes, across):
    """점선의 토막들을 한 줄로 잇는다. 토막이 아닌 선이 앞에, 이은 선이 뒤에 온다."""
    out, rows = [], {}
    for s in strokes:
        at, a, b = s.along(across)
        if b - a >= 8:
            out.append(s)
        else:
            rows.setdefault((round(at * 2), s.color), []).append((a, b, at, s.width))
    for (_, color), pieces in rows.items():
        pieces.sort(key=lambda p: p[:2])
        for chain in _chains(pieces):
            a, b, (_, _, at, width) = chain[0][0], max(p[1] for p in chain), chain[0]
            if b - a >= 1:
                out.append(stroke(across, at, a, b, width, color))
    return out


def _chains(pieces):
    """왼쪽부터 늘어놓은 (시작, 끝, …)들을 3.5 넘게 벌어진 곳에서 끊는다."""
    out = [pieces[:1]]
    for p in pieces[1:]:
        if p[0] - max(q[1] for q in out[-1][-3:]) > 3.5:
            out.append([])
        out[-1].append(p)
    return out
