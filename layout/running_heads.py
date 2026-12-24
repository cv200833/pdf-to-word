"""쪽마다 되풀이되는 머리글·바닥글과 쪽 번호를 뺀다."""
import re
from collections import Counter
from dataclasses import replace
from statistics import median
from typing import NamedTuple

from letters import solid
from model import Line, Picture, Table

_PAGE_NO = re.compile(r"\W*(?:page|p\.)?\s*(\d{1,4})\s*(?:(?:/|of)\s*\d{1,4}|쪽|페이지)?\W*", re.I)
_DASHED = re.compile(r"\s*[-–—]\s*(\d{1,4})\s*[-–—]\s*|\s*(\d{1,4})\s*/\s*(\d{1,4})\s*")  # '- 1 -', '1 / 3'
_FIRST_NUMBER, _LAST_NUMBER = re.compile(r"\d+"), re.compile(r"\d+(?=\D*$)")
_TITLE = re.compile(r"\W*(?:붙임|첨부|별첨|별지|별표|참고|부록|서식)\s*\d")  # 쪽마다 하나씩 있어도 제목이다


class _Spot(NamedTuple):
    """쪽의 맨 위나 맨 아래에 있는 글줄."""
    page: int
    line: Line
    owner: object  # 지울 때 함께 지울 것. 글줄 자신이거나 그 글줄을 담은 색 띠


def drop_running_heads(pages, heights):
    """쪽마다 되풀이되는 머리글·바닥글은 처음 한 번만 남기고, 쪽 번호와 되풀이되는 작은 그림은 뺀다. pages를 고친다."""
    edge, margin = _near_edges(pages, heights)
    drop = _marked_numbers(margin, heights)  # 지울 것들의 id
    _cut_numbers(margin, len(pages))
    drop |= _page_numbers(margin, len(pages))
    moved = _repeated_lines(pages, heights, edge, drop)
    drop |= _repeated_pictures(pages, heights)
    for i, rows in enumerate(pages):
        pages[i] = [r for r in rows if id(r) not in drop]
    pages[-1] += moved


def _near_edges(pages, heights):
    """(쪽 끝에 아주 가까운 글줄, 조금 넓게 본 가장자리의 글줄). 큰 글씨는 제목이라 뺀다."""
    edge, margin = [], []
    sizes = [l.size for rows in pages for l in rows if isinstance(l, Line)]
    largest = 1.6 * median(sizes) if sizes else 0
    for i, rows in enumerate(pages):
        for r in rows:
            band = _band_line(r)  # 색 띠 속에 적은 쪽 번호
            if band and _page_number(band.text) is not None and _is_near(r, heights[i], 0.12, 0.85):
                margin.append(_Spot(i, band, r))
            if isinstance(r, Line) and r.size <= largest:
                if _is_near(r, heights[i], 0.09, 0.9):
                    edge.append(_Spot(i, r, r))
                if _is_near(r, heights[i], 0.12, 0.85):
                    margin.append(_Spot(i, r, r))
    return edge, margin


def _is_near(item, height, top, bottom):
    """쪽 높이의 top 위쪽이나 bottom 아래쪽에 있는가."""
    return item.y0 > bottom * height or item.y1 < top * height


def _band_line(item):
    """글이 한 줄만 든 한 칸짜리 표이면 그 줄."""
    if isinstance(item, Table) and len(item.cells) == 1 and len(item.cells[0].items) == 1:
        line = item.cells[0].items[0]
        return line if isinstance(line, Line) else None
    return None


# ---------------------------------------------------------------- 쪽 번호

def _page_number(text):
    """쪽 번호처럼 생긴 글이면 그 수."""
    m = _PAGE_NO.fullmatch(text.strip())
    return int(m[1]) if m and int(m[1]) < 1900 else None  # 2024는 해이다


def _steady(numbers, count):
    """쪽마다 1씩 늘어나야 쪽 번호다. (적힌 수, 몇째 쪽)들에서, 절반 이상의 쪽에 되풀이된 (적힌 수 - 몇째 쪽)을 고른다."""
    firsts = Counter(n - page for n, page in dict.fromkeys(numbers) if n is not None)
    return [first for first, n in firsts.items() if n >= 2 and n >= 0.5 * count]


def _marked_numbers(margin, heights):
    """'- 1 -', '1 / 3', 혼자 맨 아래에 놓인 1처럼 한 번만 나와도 쪽 번호인 것."""
    drop = set()
    for i, line, owner in margin:
        m = _DASHED.fullmatch(line.text)
        alone = len(heights) == 1 and line.text.strip() == "1" and line.y0 > 0.9 * heights[i]
        if m and (m[1] or int(m[3]) == len(heights) and int(m[2]) == i + 1) or alone:
            drop.add(id(owner))
    return drop


def _page_numbers(margin, count):
    found = [(_page_number(s.line.text), s) for s in margin]
    steady = _steady([(n, s.page) for n, s in found], count)
    return {id(s.owner) for n, s in found if n is not None and n - s.page in steady}


def _cut_numbers(margin, count):
    """'문서 이름 ... 3쪽'처럼 한 줄에 있는 쪽 번호는 그 조각만 뺀다."""
    tabbed = [s for s in margin if s.line.tabs]
    numbers = [(_page_number(p.text), s.page) for s in tabbed for p in _pieces(s.line)]
    for first in _steady(numbers, count):
        for i, line, _ in tabbed:
            keep = [p for p in _pieces(line) if _page_number(p.text) != first + i]
            if keep and len(keep) < len(line.tabs) + 1:
                line.runs, line.tabs = [r for p in keep for r in p.runs], line.tabs[:len(keep) - 1]
                line.runs[-1].text = line.runs[-1].text.rstrip()


def _pieces(line):
    """탭으로 나뉜 조각들."""
    out = [replace(line, runs=[], tabs=[])]
    for r in line.runs:
        out[-1].runs.append(r)
        if r.text.endswith("\t"):
            out.append(replace(line, runs=[], tabs=[]))
    return [p for p in out if p.runs]


# ---------------------------------------------------------------- 되풀이되는 글과 그림

def _bare(text):
    return re.sub(r"[\W_]", "", text)


def _repeated_lines(pages, heights, edge, drop):
    """되풀이되는 줄을 drop에 더한다. 한 번은 남기되 본문을 끊을 자리면 문서 맨 뒤로 보내려고 돌려준다."""
    whole = "".join(_bare(r.text) for rows in pages for r in rows if isinstance(r, Line))
    first_page = {id(r) for r in pages[0]}
    moved = []
    for number in (None, _FIRST_NUMBER, _LAST_NUMBER):  # 글이 똑같거나, 처음 또는 마지막 숫자가 쪽마다 1씩 늘어나는 줄
        same = {}
        for i, line, _ in edge:
            if id(line) not in drop and not solid(line.text).isdigit() and not (number and _TITLE.match(line.text)):
                same.setdefault(_wording(line.text, i, number), []).append((i, line))
        for found in same.values():
            if len({i for i, _ in found}) < 3:
                continue
            lines = [line for _, line in found]
            first, *others = lines
            drop |= {id(l) for l in others}
            name = _bare(number.sub("", first.text, count=1)) if number else ""
            if name and whole.count(name) > len(lines):  # 장 제목을 되풀이한 것이면 본문에 이미 있다
                drop.add(id(first))
            elif id(first) not in first_page or first.y0 > heights[0] / 2:
                drop.add(id(first))
                moved.append(first)
    return moved


def _wording(text, page, number):
    """되풀이를 알아볼 글. number에 맞는 숫자는 쪽마다 1씩 늘어나면 같은 글이 되게 바꾼다."""
    text = " ".join(text.split())
    return number.sub(lambda m: f"<{int(m[0]) - page}>", text, count=1) if number else text


def _repeated_pictures(pages, heights):
    """세 쪽 이상에 나오는 작은 그림."""
    seen = {}  # 그림 -> {쪽: [그 쪽에 놓인 것들]}
    for i, rows in enumerate(pages):
        for r in rows:
            if isinstance(r, Picture) and r.y1 - r.y0 < 0.2 * heights[i]:
                seen.setdefault(r.key, {}).setdefault(i, []).append(r)
    return {id(r) for on in seen.values() if len(on) >= 3 for same in on.values() for r in same}
