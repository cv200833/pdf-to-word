"""크롬으로 인쇄한 웹페이지를 읽는다.

크롬(엣지·웨일도)은 PDF 안에 웹페이지의 뼈대(문단·제목·목록·표)를 함께 적어 둔다. 자리를 보고 어림하지 않고 그 뼈대대로
읽으므로, 옆 메뉴와 본문이 섞이지 않고 글쓴이가 줄을 바꾼 자리가 그대로 남는다.
"""
import re
from statistics import median
from typing import NamedTuple

import pymupdf

from art import Art
from letters import is_blank
from model import Box, Cell, Line, Page, Tab, Table, center_in, hull
from reading import graphics, pictures
from reading.glyphs import TEXT_FLAGS, ink_of, span_chars
from reading.textlines import build, decorate

# 이 안의 글은 한 덩어리다. 나머지(NonStruct)는 문단일 수도, 문단 속의 낱말일 수도 있다
_BLOCKS = {"P", "H1", "H2", "H3", "H4", "H5", "H6", "H", "LI", "TD", "TH", "Caption", "BlockQuote", "Table", "TR", "L"}
_STAMP = re.compile(r"\d+\s*/\s*\d+\s*$")  # 크롬이 쪽마다 아래에 찍는 '주소  3/12'


class _Piece(NamedTuple):
    """뼈대의 맨 끝에 달린 글 한 토막."""
    path: tuple  # 뼈대에서의 자리: (종류, 몇째 자식)들
    rows: list  # 줄마다의 글자들


def is_webpage(doc):
    """크롬이 뼈대를 넣어 인쇄한 PDF인가."""
    return "Skia/PDF" in ((doc.metadata or {}).get("producer") or "") \
        and doc.xref_get_key(doc.pdf_catalog(), "StructTreeRoot")[0] == "xref"


def read_page(page):
    """한 쪽을 읽어 Page로. 읽는 순서는 항목마다 적어 둔 뼈대의 자리(leaf)로 나중에 정한다."""
    tree = page.get_text("rawdict", flags=TEXT_FLAGS | pymupdf.TEXT_COLLECT_STRUCTURE)["blocks"]
    pieces = [p for block in tree for p in _pieces(block, ())]
    pieces = [p for p in _without_stamps(pieces, page.rect) if p.rows]
    lines = _lines(pieces)
    ink = [(c.x0, c.y0, c.x1, c.y1) for l in lines for c in ink_of(l.chars)]
    art = graphics.read(page, ink) if page.get_cdrawings() else Art()
    decorate([l.chars for l in lines], art, [])
    items = _with_tables([l for l in map(_finish, lines) if l])
    _set_edges(items)
    items += _pictures(page, [i for i in items if isinstance(i, Line)])
    return Page(page.rect.width, page.rect.height, items, False, False, web=True)


# ---------------------------------------------------------------- 뼈대에서 글 꺼내기

def _pieces(block, path):
    if block["type"] == 0:
        rows = [[c for span in line["spans"] for c in span_chars(span)] for line in block["lines"]]
        rows = [[c for c in row if not "\ue000" <= c.c <= "\uf8ff"] for row in rows]  # 글꼴로 그린 그림 단추
        yield _Piece(path, [row for row in rows if row])
    for child in block.get("blocks", ()):
        yield from _pieces(child, path + ((child.get("std"), child.get("index")),) if child["type"] == 2 else path)


def _without_stamps(pieces, frame):
    """크롬이 쪽마다 위아래 여백에 찍는 날짜·제목·주소·쪽 번호를 뺀다."""
    def in_margin(p):
        return p.rows and all(c.y1 < 0.045 * frame.height or c.y0 > 0.955 * frame.height for row in p.rows for c in row)

    margin = [p for p in pieces if in_margin(p)]
    stamped = {p.path for p in margin if any(_STAMP.search("".join(c.c for c in row)) for row in p.rows)}
    return [p for p in pieces if not (p.path in stamped and in_margin(p))]


# ---------------------------------------------------------------- 글줄로 잇기

class _Row:
    """눈에 보이는 한 줄. follows는 앞줄에서 저절로 넘어온 줄인가."""

    def __init__(self, path, chars, follows):
        self.path, self.chars, self.follows = path, list(chars), follows
        self.key = _block(path)


def _block(path):
    """글이 든 덩어리의 자리."""
    deep = max((i for i, (kind, _) in enumerate(path) if kind in _BLOCKS), default=None)
    return path[:deep + 1] if deep is not None else path[:-1]


def _lines(pieces):
    out, before = [], None
    for piece in pieces:
        for n, chars in enumerate(piece.rows):
            last = out[-1] if out else None
            if not _has_ink(chars):  # 낱말 사이의 빈칸만 따로 들어 있기도 하다
                if last and abs(chars[0].base - last.chars[-1].base) < 0.35 * chars[0].style.size:
                    last.chars += chars
                continue
            if last and _on_same_row(last.chars, chars) and not _in_other_cells(last.path, piece.path):
                last.chars += chars
            else:
                out.append(_Row(piece.path, chars, None if n else _wraps(last, before, piece, chars) if last else False))
        if any(map(_has_ink, piece.rows)):
            before = piece
    return out


def _has_ink(chars):
    return any(not is_blank(c.c) for c in chars)


def _on_same_row(a, b):
    end, start = ink_of(a)[-1], ink_of(b)[0]
    size = max(end.style.size, start.style.size)
    return abs(end.base - start.base) < 0.35 * size and start.x0 > end.x1 - 0.5 * size


def _cell(path):
    deep = max((i for i, (kind, _) in enumerate(path) if kind in ("TD", "TH")), default=None)
    return path[:deep + 1] if deep is not None else None


def _in_other_cells(a, b):
    return _cell(a) != _cell(b)


def _wraps(last, before, piece, chars):
    """새 토막이 새 줄에서 시작할 때, 글이 저절로 넘어온 것인가. 아니면 글쓴이가 줄을 바꾼 것이다. 모르면 None."""
    if _block(piece.path) != last.key or before is None:
        return False
    if before.path == piece.path:  # 한 토막이 여러 줄에 걸쳤다
        return None
    if before.path[:-1] == piece.path[:-1]:  # 나란한 두 토막 사이에는 줄바꿈 표시가 있다
        return False
    return None if ink_of(chars)[0].base - ink_of(last.chars)[-1].base < 2.4 * chars[0].style.size else False


def _finish(row):
    line = build(row.chars)
    if line:
        line.leaf, line.path, line.follows = row.path, row.key, row.follows
        _add_tabs(line, row.chars)
    return line


def _add_tabs(line, chars):
    """한 줄에서 멀리 떨어진 말들 사이에 탭을 넣는다."""
    ink = ink_of(chars)
    gaps = [(a, b) for a, b in zip(ink, ink[1:]) if b.x0 - a.x1 > 1.8 * a.style.size]
    if not gaps:
        return
    parts, at = [], 0
    for _, b in gaps:
        k = next(i for i, c in enumerate(chars) if c is b)
        parts.append(chars[at:k])
        at = k
    parts.append(chars[at:])
    runs = []
    for n, part in enumerate(parts):
        made = build(part)
        if not made:
            continue
        if n and runs:
            runs[-1].text = runs[-1].text.rstrip() + "\t"
            line.tabs.append(Tab(made.x0, False))
        runs += made.runs
    line.runs = runs


# ---------------------------------------------------------------- 표

def _with_tables(lines):
    """표의 칸(TD, TH)에 든 글줄들을 표로 묶는다."""
    out, tables = [], {}
    for l in lines:
        cell = _cell(l.path)
        root = max((i for i, (kind, _) in enumerate(cell or ()) if kind == "Table"), default=None)
        if root is None:
            out.append(l)
            continue
        where = cell[:root + 1]
        if where not in tables:
            tables[where] = {}
            out.append(where)
        tables[where].setdefault(cell, []).append(l)
    return [i for o in out for i in (_table(tables[o]) if isinstance(o, tuple) else [o])]


def _table(cells):
    """{칸의 자리: 글줄들}을 표로. 한 칸뿐이거나 자리 잡기에 쓴 표이면 글줄 그대로."""
    rows = {}
    for path, lines in cells.items():
        rows.setdefault(path[:-1], []).append((path, lines))
    wide = max(len(r) for r in rows.values())
    plain = [l for lines in cells.values() for l in lines]
    if len(cells) < 2 or wide < 2 or len(plain) > 12 * len(cells):
        return plain
    xs = _columns([lines for r in rows.values() for _, lines in r], wide)
    made, ys = [], []
    for n, r in enumerate(rows.values()):
        top, bottom = min(l.y0 for _, ls in r for l in ls), max(l.y1 for _, ls in r for l in ls)
        ys.append((top, bottom))
        starts = [max((k for k in range(len(xs) - 1) if xs[k] <= min(l.x0 for l in ls) + 1), default=0) for _, ls in r]
        if len(set(starts)) < len(starts):
            starts = list(range(len(r)))
        for k, (c0, (_, ls)) in enumerate(zip(starts, r)):
            c1 = starts[k + 1] if k + 1 < len(starts) else len(xs) - 1
            made.append(Cell(n, c0, n + 1, max(c0 + 1, c1), (xs[c0], top - 3, xs[max(c0 + 1, c1)], bottom + 3), ls))
    return [Table(xs[0], ys[0][0] - 3, xs[-1], ys[-1][1] + 3, xs, len(rows), made, leaf=plain[0].leaf)]


def _columns(cells, wide):
    """칸들의 글이 시작하는 자리로 본 세로줄들."""
    boxes = [hull(ls) for ls in cells]
    left, right = min(b[0] for b in boxes) - 4, max(b[2] for b in boxes) + 4
    near = []
    for x in sorted(b[0] for b in boxes):
        if not near or x - near[-1][-1] > 12:
            near.append([])
        near[-1].append(x)
    starts = sorted(sorted(near, key=len, reverse=True)[:wide])
    xs = [left] + [g[0] - 4 for g in starts[1:]]
    while len(xs) < wide:  # 가운데 맞춘 칸은 시작하는 자리가 제각각이다
        xs.append(xs[-1] + (right - xs[-1]) / (wide - len(xs) + 1))
    return xs + [max(right, xs[-1] + 10)]


# ---------------------------------------------------------------- 자리와 그림

def _set_edges(items):
    """줄마다 글이 놓인 자리의 왼쪽·오른쪽 끝과 줄 간격. 뼈대를 거슬러 올라가 줄이 여섯 넘게 모인 곳을 본다."""
    groups = {}
    lines = [i for i in items if isinstance(i, Line)]
    for l in lines:
        for n in range(len(l.path) + 1):
            groups.setdefault(l.path[:n], []).append(l)
    for l in lines:
        near = next((groups[l.path[:n]] for n in range(len(l.path) - 1, -1, -1) if len(groups[l.path[:n]]) >= 6), lines)
        near = [o for o in near if o.x0 < l.x1 and l.x0 < o.x1]  # 옆에 놓인 메뉴는 뺀다
        l.left = sorted(o.x0 for o in near)[len(near) // 20]  # 쪽을 가로지르는 단추줄 몇 개는 무시한다
        l.right = sorted((o.x1 for o in near), reverse=True)[len(near) // 20]
        steps = [b.y0 - a.y0 for a, b in zip(near, near[1:]) if 0 < b.y0 - a.y0 < 2.4 * a.size]
        l.pitch = median(steps) if steps else 0
        # 넘어간 자리의 빈칸을 남기는 웹페이지도 있고 지우는 곳도 있다
        l.glued = any(a.leaf == b.leaf and a.text.endswith(" ") for a, b in zip(near, near[1:]))
    widest = {}
    for l in lines:
        widest[l.leaf] = max(widest.get(l.leaf, 0), l.x1)
    for a, b in zip(lines, lines[1:]):
        if b.follows is None:  # 첫 낱말이 앞줄에 들어갈 자리가 없었으면 저절로 넘어온 것이다
            word = (b.x1 - b.x0) * len(b.text.split()[0]) / max(1, len(b.text))
            right = widest[a.leaf] if a.leaf == b.leaf else a.right
            b.follows = a.x1 + min(word, 8 * a.size) > right - 0.5 * a.size
    for t in items:
        if isinstance(t, Table):
            t.left, t.right = min(t.x0, *(l.left for l in lines)) if lines else t.x0, t.x1
            for c in t.cells:
                for l in c.items:
                    l.left, l.right, l.apart = c.box[0], c.box[2], not l.follows


def _pictures(page, lines):
    """그림들과 그 아래에 붙는 글. 뼈대에 적힌 자리를 함께 적어 둔다."""
    if not page.get_image_info():
        return []
    tree = page.get_text("dict", flags=TEXT_FLAGS | pymupdf.TEXT_COLLECT_STRUCTURE | pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]
    places = [place for block in tree for place in _image_places(block, ())]
    out = []
    for found in pictures.read(page, pictures.find(page, ()), lines):
        box = found[0].box
        leaf = next((path for spot, path in places if center_in(spot, box)), None)
        for item in found:
            item.leaf, item.left, item.right = leaf, box[0], box[2]
            if isinstance(item, Line):
                item.path, item.follows = leaf or (), False
        out += found
    return out


def _image_places(block, path):
    if block["type"] == 1:
        yield Box(*block["bbox"]), path
    for child in block.get("blocks", ()):
        yield from _image_places(child, path + ((child.get("std"), child.get("index")),) if child["type"] == 2 else path)
