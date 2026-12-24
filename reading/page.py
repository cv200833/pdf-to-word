"""한 쪽을 읽어 글줄·표·그림으로 정리한다. 나머지 reading의 파일들을 차례대로 부르는 곳이다."""
import re
from collections import Counter
from dataclasses import replace

import pymupdf

from art import Art, from_rgb, light, rgb
from layout.order import arrange_cell
from letters import clean, is_garbled, solid
from model import Line, Page, Picture, Table, all_lines, area, count_letters
from reading import graphics, pictures, scan
from reading import tables as table_finder
from reading.glyphs import TEXT_FLAGS, ink_of, upright_blocks
from reading.rawlines import raw_lines
from reading.stamps import find_stamps
from reading.textlines import decorate, mark_lines, markers, text_lines


# ---------------------------------------------------------------- 종이 한 장

def read_pages(page):
    """종이 한 장을 읽는다. 두 쪽을 모아 찍은 종이면 Page가 둘이다."""
    out = []
    for half in halves(page):
        page.set_mediabox(half)
        out.append(read_page(page))
    return out or [read_page(page)]


def halves(page):
    """가로로 넓은 종이에 두 쪽을 나란히 모아 찍은 것이면 왼쪽과 오른쪽 절반의 자리. 아니면 빈 목록."""
    w, h = page.rect.width, page.rect.height
    if page.rotation or not 1.3 < w / h < 1.5:
        return []
    blocks = page.get_text("dict", flags=TEXT_FLAGS)["blocks"]
    found = [l for b in blocks for l in b.get("lines", [])]
    if sum(l["dir"][0] > 0.9 for l in found) < 0.5 * len(found):  # 글자가 누웠으면 세로로 긴 종이 한 장이다
        return []
    lines = [pymupdf.Rect(l["bbox"]) for l in found]
    left, right = [l for l in lines if l.x1 < 0.5 * w], [l for l in lines if l.x0 > 0.5 * w]
    if len(left) + len(right) < len(lines) or min(len(left), len(right)) < 4 or max(len(left), len(right)) < 15:
        return []
    # 진짜 두 쪽이면 가운데에 두 쪽의 여백이 비어 있고, 선도 가운데를 넘지 않는다
    if min(l.x0 for l in right) - max(l.x1 for l in left) < 0.05 * w:
        return []
    drawn = (pymupdf.Rect(g["rect"]) for g in page.get_cdrawings())
    if any(r.x0 < 0.49 * w and r.x1 > 0.51 * w and r.width < 0.98 * w for r in drawn):
        return []
    box = page.mediabox
    middle = (box.x0 + box.x1) / 2
    return [pymupdf.Rect(box.x0, box.y0, middle, box.y1), pymupdf.Rect(middle, box.y0, box.x1, box.y1)]


# ---------------------------------------------------------------- 한 쪽

def read_page(page):
    """한 쪽을 읽어 Page로."""
    blocks = upright_blocks(page)  # 쪽을 돌려 세우기도 하므로 맨 먼저
    log = Counter(kind for kind, *_ in page.get_bboxlog())  # 쪽에 그려진 것의 종류마다의 수
    stamps = find_stamps(page) if log["fill-image"] or log["fill-imgmask"] else []
    raw = raw_lines(page, blocks, log["stroke-text"], stamps)
    text = clean("".join(c.c for chars in raw for c in chars))
    chars, garbled = len(solid(text)), is_garbled(text)
    photos = pictures.find(page, stamps) if any(re.search("image|imgmask|shade", kind) for kind in log) else []
    whole = abs(page.rect)
    covered = sum(area(p.box) for p in photos) > 0.6 * whole  # 사진이 쪽을 거의 덮었다

    if _needs_ocr(chars, garbled, bool(photos), covered, log):
        items = _scanned(page, raw, chars, garbled)
        if items:
            return _finish(page, items, used_ocr=True)

    if covered and log["ignore-text"] >= max(1, log["fill-text"]):  # 사진 뒤에 글자를 숨겨 둔 스캔본
        photos = [p for p in photos if area(p.box) < 0.6 * whole]
        for c in (c for cs in raw for c in cs):
            c.style = replace(c.style, color=None)
    ink = [(c.x0, c.y0, c.x1, c.y1) for cs in raw for c in ink_of(cs)]
    art = graphics.read(page, ink) if _has_paths(log) else Art()
    tables = _find_tables(raw, art)
    items, used_ocr = _place(page, raw, art, tables, photos)
    items = _frame(page, art, items, tables)
    unread = chars == 0 and (bool(photos) or log["fill-path"] > 50)
    return _finish(page, items, used_ocr, unread)


def _has_paths(log):
    return any(kind.endswith("path") for kind in log)


def _needs_ocr(chars, garbled, pictured, covered, log):
    """글자 정보만으로는 모자라 쪽을 사진으로 찍어 읽어 볼 쪽인가."""
    if chars == 0:
        return pictured or _has_paths(log)
    outlined = chars < 20 and log["fill-path"] > 50  # 글자를 도형으로 바꿔 저장한 PDF
    return garbled or outlined or chars < 100 and covered


def _scanned(page, raw, chars, garbled):
    """쪽을 사진으로 찍어 읽은 항목들. 이미 있는 글자보다 나을 것이 없으면 빈 목록."""
    items = scan.read_page(page, turn=not chars or garbled)  # 바로 선 글자가 있으면 누운 쪽이 아니다
    if garbled or not chars:
        return items if count_letters(all_lines(items)) > chars else []
    items, added = scan.keep_real_text(items, [l for l, _ in text_lines(raw, [])])
    return items if added > max(10, 0.3 * chars) else []


def _find_tables(raw, art):
    """글이 든 표들. 행 사이에 선이 없는 표는 줄마다 행으로 나눈다. 스캔한 쪽의 표는 scan.read_page가 따로 만든다."""
    spots = [(c.cx, c.cy) for chars in raw for c in chars[::max(1, len(chars) // 8)] if not c.c.isspace()]
    tables = [t for t in table_finder.find(art, markers(raw, art)) if table_finder.is_real(t, spots, art.shapes)]
    cells = [c for t in tables for c in t.cells]
    inside = {id(c): [] for c in cells}
    for line, cell in text_lines(raw, cells) if cells else ():
        if cell:
            inside[id(cell)].append(line)
    for t in tables:
        table_finder.split_rows(t, [inside[id(c)] for c in t.cells])
    return tables


def _place(page, raw, art, tables, photos):
    """글줄과 그림을 제 칸에 담는다. (칸 밖에 남은 것들과 표, 그림 속에서 글을 읽었는지)"""
    cells = [c for t in tables for c in t.cells]
    decorate(raw, art, [(y, c.box[0], c.box[2]) for c in cells for y in (c.box[1], c.box[3])])
    placed = text_lines(raw, cells) + [(m, table_finder.cell_at(m, cells)) for m in mark_lines(raw, art)]
    for t in tables:
        for c in t.cells:
            c.shade = art.background(c.box)
        art.use_inside(t.box)
    used_ocr = False
    for new in pictures.read(page, photos, [l for l, _ in placed]):
        used_ocr |= isinstance(new[-1], Line)
        home = table_finder.cell_at(new[0], cells)  # 그림 속의 글은 그림을 따라간다
        placed += [(i, home) for i in new]
    return table_finder.put_in_cells(placed, tables), used_ocr


def _frame(page, art, items, tables):
    """표가 되지 않은 선과 색칠을 상자, 인용문의 세로줄, 그래프의 차례로 알아본다.

    앞에서 쓴 것(used)은 뒤에서 다시 보지 않으므로 차례를 바꾸면 안 된다.
    """
    lines = [i for i in items if isinstance(i, Line)]
    boxes = table_finder.find_boxes(page, art, lines, tables + [i for i in items if isinstance(i, Picture)])
    gone = {id(l) for b in boxes for l in b.cells[0].items}
    lines = [l for l in lines if id(l) not in gone]
    _mark_quotes(lines, art)
    charts, labels = pictures.draw_charts(page, art, lines)
    gone |= {id(l) for l in labels}
    return [i for i in items if id(i) not in gone] + boxes + charts


def _mark_quotes(lines, art):
    """왼쪽에 세로줄 하나가 그어진 글을 인용문으로."""
    bars = [s for s in art.v if not s.used and s.y1 - s.y0 >= 15]
    for s in bars:
        level = [l for l in lines if s.y0 - 4 <= l.cy <= s.y1 + 4]
        if level and all(0 < l.x0 - s.x0 < 40 for l in level) \
                and not any(o is not s and o.y0 < s.y1 and s.y0 < o.y1 for o in bars):  # 막대가 수만 개인 도면도 있어 맨 나중에 본다
            s.used = True
            for l in level:
                l.quote = True


# ---------------------------------------------------------------- 마무리

def _finish(page, items, used_ocr, unread=False):
    """칸마다 글을 늘어놓고 Page로 담는다. 누운 스캔본은 읽다가 돌려 세우므로 쪽의 크기는 여기서 잰다."""
    for t in items:
        if isinstance(t, Table):
            for c in t.cells:
                c.items = arrange_cell(c.items, c.box)
    _fix_light_text(items)
    return Page(page.rect.width, page.rect.height, items, used_ocr, unread)


def _fix_light_text(items, shade=None):
    """바탕색과 비슷해 안 보이게 될 글자를 읽을 수 있는 색으로 바꾼다."""
    for i in items:
        if isinstance(i, Table):
            for c in i.cells:
                _fix_light_text(c.items, c.shade)
        elif isinstance(i, Line):
            for r in i.runs:
                back, color = shade if r.style.shade is None else r.style.shade, r.style.color
                if color and light(color) > 190 and light(back) > light(color) - 60:
                    r.style = replace(r.style, color=_darker(color))
                elif light(back) < 90 and light(color or 0) < light(back) + 60:
                    r.style = replace(r.style, color=0xFFFFFF)


def _darker(color):
    """강조색이면 같은 계열의 진한 색, 흰색이나 회색이면 검정(None)."""
    if max(rgb(color)) - min(rgb(color)) < 60:
        return None
    k = 135 / light(color)
    return from_rgb(*(int(v * k) for v in rgb(color)))
