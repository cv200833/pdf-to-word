"""표를 워드에서 어떤 모양으로 그릴지 정한다: 열 너비, 글자 크기, 놓을 자리, 제목 행, 칸의 정렬."""
import re
from dataclasses import dataclass

from layout.paragraphs import group_lines
from letters import solid
from model import Line
from writing.textlook import BODY, CELL, body_size, text_width


@dataclass
class TableLook:
    widths: list  # 열 너비(1/20포인트)
    base: float  # 원본의 보통 글자 크기
    plain: float  # 워드에서의 보통 글자 크기
    pad: float  # 글 위아래의 여백(포인트)
    side: int  # 글 양옆의 여백(1/20포인트)
    head: bool  # 첫 행이 제목 행인가
    place: str | None  # 쪽에서 놓일 자리(center나 right). 왼쪽이면 None


def table_look(t, source_width, width, size):
    """source_width는 원본에서 표가 놓인 단의 너비, width는 워드에서 글이 놓이는 너비, size는 문서의 본문 크기."""
    share = (t.x1 - t.x0) / max(1, source_width)
    total = width * (1 if share >= 0.6 else share)
    k = total / (t.x1 - t.x0)
    widths = _column_widths(t.xs, k, total)
    if len(t.cells) == 1:  # 글상자
        return TableLook(widths, size, BODY, 3, 160, False, _place(t, share, source_width))
    base = body_size([x for c in t.cells for x in c.items]) or size
    plain = _fit(t, widths, max(7, min(CELL, round(base * k * 2.1) / 2)))
    pad, side = (2, 100) if plain >= 9 else (0.7, 40)
    return TableLook(widths, base, plain, pad, side, _has_head(t), _place(t, share, source_width))


def _column_widths(xs, k, total):
    widths = [max(6, (b - a) * k) for a, b in zip(xs, xs[1:])]
    whole = sum(widths)
    return [round(w * total / whole * 20) for w in widths]


def _place(t, share, source_width):
    if share >= 0.6:
        return None
    indent = t.x0 - t.left
    return "right" if indent > 0.45 * source_width else "center" if indent > 0.12 * source_width else None


def _fit(t, widths, plain):
    """원본에서 한 줄이던 글이 칸 안에서 꺾이지 않을 글자 크기."""
    fits, words = [], []
    for c in t.cells:
        room = sum(widths[c.c0:c.c1]) / 20 - (12 if plain >= 9 else 5)
        for g in group_lines(c.items):
            if isinstance(g, list) and not g[0].tabs:
                text = "".join(l.text for l in g).strip()
                if len(g) == 1:
                    fits.append(room / max(.1, text_width(text)))
                words += [0.92 * room / text_width(w) for w in re.findall(r"[(\d,.%)]{4,}", text)]  # 굵은 숫자는 조금 더 넓다
    size = plain
    if fits:
        size = min(size, sorted(fits)[len(fits) // 25])  # 유난히 긴 몇 줄(4%)은 꺾이게 둔다
    if words:
        size = min(size, min(words))
    return max(7, int(size * 2) / 2)


def _has_head(t):
    """첫 행이 제목 행인가: 칸마다 짧은 글이 가운데 놓여 있다."""
    first = [c for c in t.cells if c.r0 == 0]
    filled = [c for c in first if c.items]
    if t.rows < 2 or len(filled) < max(2, len(first) - 1) or any(c.shade for c in t.cells):
        return False
    return all(isinstance(i, Line) and len(solid(i.text)) <= 24 and cell_align([i], c) == "center"
               for c in filled for i in c.items)


def cell_align(lines, c):
    """칸 안에서 놓인 자리로 본 정렬. 왼쪽이면 None."""
    first = lines[0]
    if len(lines) > 1 or first.tabs:
        return None
    size, width = first.size or CELL, c.box[2] - c.box[0]
    a, b = first.x0 - c.box[0], c.box[2] - first.x1  # 왼쪽과 오른쪽에 남은 자리
    if b < a and b < 1.3 * size and re.fullmatch(r"[\d,.%()△▲\-+\s원₩]+", first.text) and a - b > 3:
        return "right"
    if abs(a - b) < max(4, 0.12 * width) and (a > 0.9 * size or c.r0 == 0 and len(solid(first.text)) <= 20):
        return "center"
    return "right" if b < 1.3 * size and a > 2.5 * size else None
