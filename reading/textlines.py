"""맞춰 놓은 글자들을 글줄(Line)로 만든다."""
import re
from dataclasses import replace
from itertools import groupby
from typing import NamedTuple

from art import is_white, light
from letters import clean, is_blank, is_hangul
from model import Line, Run, Style, center_in, hull
from reading.glyphs import ink_of
from reading.tables import cell_at

_LEADER = re.compile(r"(?:[.·…‥ㆍ∙・]\s?){5,}|(?:[…‥]\s?){3,}")  # '……'는 말줄임표다
_WIDE_BLANK = re.compile(r"\s{3,}")


# ---------------------------------------------------------------- 글자 모양

class _Row(NamedTuple):
    base: float
    size: float
    x0: float
    x1: float
    chars: list


def _rows(raw):
    inks = [ink_of(chars) for chars in raw]
    return [_Row(ink[0].base, max(c.style.size for c in ink), min(c.x0 for c in ink), max(c.x1 for c in ink), chars)
            for ink, chars in zip(inks, raw)]


def decorate(raw, art, borders):
    """글자 밑·가운데의 선과 글자 뒤의 색을 글자 모양(밑줄·취소선·형광펜)으로 바꾼다. borders는 표의 가로선 (y, 왼쪽, 오른쪽)."""
    rows = _rows(raw)
    for s in art.h:
        if not any(abs(s.y0 - y) < 1.5 and s.x0 >= x0 - 3 and s.x1 <= x1 + 3 for y, x0, x1 in borders):
            _underline(rows, s, art)
    for f in art.fills:
        if is_white(f.color) or light(f.color) < 90 \
                or any(x0 - 2 <= f.x0 and f.x1 <= x1 + 2 and abs(y - f.y1) < 2 for y, x0, x1 in borders):
            continue
        _highlight(rows, f)


def _underline(rows, s, art):
    """선 s가 글자에 그은 밑줄이나 취소선이면 글자 모양으로."""
    for kind, lo, hi in (("underline", 0.02, 0.34), ("strike", -0.5, -0.18)):
        hit = [r for r in rows if lo * r.size <= s.y0 - r.base <= hi * r.size and min(s.x1, r.x1) > max(s.x0, r.x0)]
        if not hit or s.x1 - s.x0 < 0.9 * max(r.size for r in hit) and not _joined(s, art):  # 글자 한 획만 한 선
            continue
        if sum(min(s.x1, r.x1) - max(s.x0, r.x0) for r in hit) >= 0.75 * (s.x1 - s.x0):
            for r in hit:
                _restyle(r, s, **{kind: True})
            s.used = True
            return


def _joined(s, art):
    """다른 가로선과 이어져 있는가."""
    return any(o is not s and abs(o.y0 - s.y0) < 0.6 and o.x0 < s.x1 + 2 and s.x0 < o.x1 + 2 for o in art.h)


def _highlight(rows, f):
    for r in rows:
        if _is_behind(f, r) and f.x0 >= r.x0 - 0.8 * r.size and f.x1 <= r.x1 + 0.8 * r.size:
            _restyle(r, f, shade=f.color)
            f.used = True


def _is_behind(f, row):
    """색칠 f가 글줄 하나의 뒤에 그 높이만큼 깔렸는가."""
    return 0.7 * row.size <= f.y1 - f.y0 <= 1.9 * row.size and f.y0 < row.base - 0.35 * row.size < f.y1


def markers(raw, art):
    """글자의 처음과 끝에 딱 맞춰 칠한 형광펜들. 표의 칸이면 글자 둘레에 여백이 있다."""
    rows = _rows(raw)
    hugs = lambda f, r: any(abs(c.x0 - f.x0) < 1.2 for c in r.chars) and any(abs(c.x1 - f.x1) < 1.2 for c in r.chars)
    return [f for f in art.fills if any(_is_behind(f, r) and hugs(f, r) for r in rows)]


def _restyle(row, over, **change):
    """over가 가로로 덮은 글자들의 모양을 바꾼다."""
    for c in row.chars:
        if over.x0 - 1 <= c.cx <= over.x1 + 1:
            c.style = replace(c.style, **change)


def mark_lines(raw, art):
    """글 앞에 그려진 점과 네모 칸을 글자로."""
    out = []
    for m in art.marks:
        c = _first_after(m, raw)
        if c:
            size = c.style.size
            x0 = c.x0 - 1.3 * size if c.x0 - m.x1 > size else m.x0
            run = Run(m.char, Style(size, color=c.style.color), c.base)
            out.append(Line(x0, c.y0, c.x0 - 0.3 * size, c.y1, [run], c.base))
    return out


def _first_after(m, raw):
    """도형 m의 바로 오른쪽에 같은 높이로 놓인 글자. 없으면 None."""
    middle, tall, best = m.cy, m.y1 - m.y0, None
    for chars in raw:
        for c in chars:
            size = c.style.size
            if not c.c.isspace() and -1 < c.x0 - m.x1 < 2.6 * size and tall < 1.3 * size \
                    and abs(middle - (c.base - 0.36 * size)) < 0.42 * size and (best is None or c.x0 < best.x0):
                best = c
    return best


# ---------------------------------------------------------------- 글줄

def text_lines(raw, cells):
    """(글줄, 속한 칸) 목록. 글줄을 표의 칸 경계에서 자른다. 칸 밖이면 칸은 None이다."""
    out = []
    for chars in raw:
        for cell, part in _by_cell(chars, cells):
            for piece, dots in _cut(part):
                line = build(piece)
                if line:
                    line.dots = dots
                    out.append((line, cell))
    return out


def _by_cell(chars, cells):
    """놓인 칸이 바뀔 때마다 나눈다. [(칸, 글자들)]. 겹친 칸에서는 앞 글자의 칸에 머문다."""
    top, bottom = min(c.y0 + c.y1 for c in chars) / 2, max(c.y0 + c.y1 for c in chars) / 2
    near = [n for n in cells if n.box[1] <= bottom and top <= n.box[3]]
    if not near:
        return [(None, chars)]
    parts, cell = [], None
    for c in chars:
        if not (cell and center_in(c, cell.box)):
            cell = cell_at(c, near)
        if not parts or parts[-1][0] is not cell:
            parts.append((cell, []))
        parts[-1][1].append(c)
    return parts


def _cut(chars):
    """차례의 점선과 넓은 빈칸에서 글줄을 자른다. (글자 목록, 점선인지)를 차례로."""
    text = "".join(c.c for c in chars)

    def alone(k):
        """'신   청   서'처럼 벌려 쓴 제목의 글자인가."""
        return is_hangul(text[k]) and (k == 0 or text[k - 1].isspace()) \
            and (k + 1 == len(text) or text[k + 1].isspace())

    out, at = [], 0
    for a, b in [m.span() for m in _LEADER.finditer(text)] + [(len(text), len(text))]:
        for m in _WIDE_BLANK.finditer(text, at, a):
            i, j = m.span()
            if i > at and j < a and chars[j].x0 - chars[i - 1].x1 > 1.5 * chars[j].style.size \
                    and not alone(i - 1) and not alone(j):
                out.append((chars[at:i], False))
                at = j
        out += [(chars[at:a], False), (chars[a:b], True)]
        at = b
    return out


def build(chars):
    """이어진 글자들을 글줄로. 보이는 글자가 없으면 None."""
    ink = [i for i, c in enumerate(chars) if not is_blank(c.c)]
    if not ink:
        return None
    tail = " " if any(c.c.isspace() for c in chars[ink[-1] + 1:]) else ""  # 줄 끝 빈칸은 낱말이 끝났다는 표시라서 남긴다
    chars = chars[ink[0]:ink[-1] + 1]
    runs = []
    for style, same in groupby(chars, key=lambda c: c.style):
        same = list(same)
        base = next((c.base for c in same if not c.c.isspace()), same[-1].base)
        runs.append(Run(clean("".join(c.c for c in same)), style, base))
    runs[-1].text += tail
    line = Line(*hull(chars), [r for r in runs if r.text])
    line.base = line.main.base
    line.starts = tuple(b.x0 for a, b in zip(chars, chars[1:]) if a.c.isspace() or a.c in ":)]")
    return line
