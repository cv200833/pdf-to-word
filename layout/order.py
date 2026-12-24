"""글줄을 사람이 읽는 순서로 늘어놓고, 줄마다 자기 단의 왼쪽·오른쪽 끝을 정한다."""
import re
from dataclasses import replace
from itertools import count
from statistics import median

from letters import is_hangul, solid
from model import Line, Tab


# ---------------------------------------------------------------- 읽는 순서

def arrange(items, columns, full=True):
    """사람이 읽는 순서로 늘어놓고, 줄마다 자기 단의 왼쪽·오른쪽 끝과 줄 간격을 적어 둔다. items의 줄들을 고쳐 쓴다.

    columns는 단마다 하나씩 꺼내 쓰는 번호(문서 전체에서 겹치지 않아야 한다), full은 쪽 전체 너비를 쓰는 글인지."""
    x = _find_gutter(items)
    if x is not None:
        out = []
        for across, left, right in _bands(items, x):
            for part, is_full in ((across, full), (left, False), (right, False)):
                if part:
                    out += arrange(part, columns, is_full)
        return out
    rows = _merge_rows(items)
    lines = [r for r in rows if isinstance(r, Line)]
    if lines:
        _measure(rows, lines, next(columns), full)
    return rows


def arrange_cell(items, box):
    """표의 칸에 든 것을 늘어놓는다. 칸 속의 줄은 page가 늘 0이고 단 번호도 칸마다 1부터다."""
    rows = arrange(items, count(1))
    x0, _, x1, _ = box
    for r in rows:
        r.right = max(x1 - 6, r.x1)
        if isinstance(r, Line) and abs(r.x0 - x0 - x1 + r.x1) < 0.8 * r.size:
            r.spare = max(0, r.x0 - x0 - 6)
    lines = [r for r in rows if isinstance(r, Line)]
    if len(lines) >= 3 and all(len(solid(l.text)) <= 6 for l in lines):
        for l in lines:
            l.apart = True
    return rows


def _find_gutter(items):
    """두 단 사이의 빈 세로줄 위치. 단이 아니면 None."""
    lines = [i for i in items if isinstance(i, Line)]
    if len(lines) < 10:
        return None
    x0, x1 = min(i.x0 for i in items), max(i.x1 for i in items)
    best = at = None
    for step in range(25, 76):
        x = x0 + (x1 - x0) * step / 100
        score = _gutter_score(lines, x, x1 - x0)
        if score and (best is None or score > best):  # 점수가 같으면 먼저 본 왼쪽 자리
            best, at = score, x
    return at


def _gutter_score(lines, x, width):
    """x가 두 단의 사이로 얼마나 그럴듯한지 (걸친 줄이 적을수록, 빈 폭이 넓을수록 크다). 단 사이가 아니면 None."""
    left = [l for l in lines if l.x1 <= x]
    right = [l for l in lines if l.x0 >= x]
    cross = len(lines) - len(left) - len(right)
    if min(len(left), len(right)) < 5 or cross > 0.3 * len(lines):
        return None
    # 짧은 항목·값이 나란한 것은 단이 아니다. 글이 단 너비를 채워야 단으로 본다
    for side in (left, right):
        widths = _row_widths(side)
        usual = median(widths)
        if not (usual > 0.6 * max(widths) and usual > 0.25 * width):
            return None
    top = max(min(l.y0 for l in left), min(l.y0 for l in right))
    bottom = min(max(l.y1 for l in left), max(l.y1 for l in right))
    if not bottom - top > 0:
        return None
    return -cross, min(l.x0 for l in right) - max(l.x1 for l in left)


def _row_widths(lines):
    """같은 높이의 조각들을 한 줄로 보았을 때 줄마다의 너비."""
    rows = []  # [위, 아래, 왼쪽, 오른쪽]
    for l in sorted(lines, key=lambda l: l.y0 + l.y1):
        middle = l.cy
        if rows and rows[-1][0] < middle < rows[-1][1]:
            rows[-1][2:] = min(rows[-1][2], l.x0), max(rows[-1][3], l.x1)
        else:
            rows.append([l.y0, l.y1, l.x0, l.x1])
    return [right - left for _, _, left, right in rows]


def _bands(items, x):
    """두 단으로 된 쪽을 위에서부터 (두 단에 걸친 것, 왼쪽 단, 오른쪽 단)으로 나눈다."""
    bands = [([], [], [])]
    for it in sorted(items, key=lambda i: i.y0):
        across, left, right = bands[-1]
        begun = left or right
        if it.x1 > x > it.x0 or not begun and across and _ends_block(across[-1], it, x):
            if begun:  # 두 단에 걸친 제목·표가 나오면 그 위쪽 단들을 먼저 끝낸다
                bands.append(([it], [], []))
            else:
                across.append(it)
        else:
            (left if it.x1 <= x else right).append(it)
    return bands


def _ends_block(above, it, x):
    """it이 두 단에 걸친 요약문의 짧은 마지막 줄인가."""
    return isinstance(above, Line) and isinstance(it, Line) and it.x1 <= x and above.size == it.size \
        and abs(above.x0 - it.x0) < it.size and it.y0 - above.y0 < 1.9 * it.size


# ---------------------------------------------------------------- 한 줄로 합치기

def _merge_rows(items):
    """같은 높이에 있는 글줄 조각을 왼쪽부터 한 줄로 합친다."""
    rows = []
    for it in sorted(items, key=lambda i: i.cy):
        if rows and isinstance(it, Line) and isinstance(rows[-1][0], Line) and _same_height(rows[-1], it):
            rows[-1].append(it)
        else:
            rows.append([it])
    return [_merge_row(sorted(row, key=lambda l: l.x0)) if isinstance(row[0], Line) else row[0] for row in rows]


def _same_height(row, line):
    y0, y1 = min(l.y0 for l in row), max(l.y1 for l in row)
    both = min(y1, line.y1) - max(y0, line.y0)
    return both > 0.5 * min(y1 - y0, line.y1 - line.y0) or both > 0 and abs(line.base - row[-1].base) < 0.2 * line.size


def _merge_row(pieces):
    """왼쪽부터 놓인 조각들을 첫 조각에 이어 붙인다. 벌어진 만큼 빈칸이나 탭을 넣는다."""
    line, *rest = pieces
    # '판    결'처럼 벌려 쓴 제목은 탭으로 가르지 않는다
    spread = bool(rest) and all(len(solid(p.text)) == 1 and is_hangul(solid(p.text)) for p in pieces)
    dots = False
    for p in rest:
        if p.dots and p is not rest[-1]:  # 차례의 점선은 탭의 채움선으로 되살린다
            dots = True
            continue
        gap, last = p.x0 - line.x1, line.runs[-1]
        # line.size는 조각이 붙을 때마다 달라질 수 있어 매번 다시 본다
        if (gap > 1.5 * line.size or dots) and not spread:
            last.text = last.text.rstrip() + "\t"
            line.tabs.append(Tab(p.x0, dots))
        elif gap > 0.15 * line.size and not line.text.endswith(" ") and not p.text.startswith(" "):
            last.text += " "
        line.runs += p.runs
        line.starts += (p.x0, *p.starts)
        line.quote |= p.quote
        line.x1, line.y0, line.y1 = max(line.x1, p.x1), min(line.y0, p.y0), max(line.y1, p.y1)
        dots = False
    _set_rise(line)
    return line


def _set_rise(line):
    """본문보다 작고 위나 아래로 어긋난 글자를 위첨자·아래첨자로."""
    main = line.main
    size = main.style.size
    for r in line.runs:
        ratio = r.style.size / size if size else 1
        if ratio < 0.9 and r.text.strip():
            up = (main.base - r.base) / size
            rise = 1 if up > (0.12 if ratio < 0.8 else 0.25) else -1 if up < -0.08 else 0
            if rise:
                r.style = replace(r.style, rise=rise, size=size)


# ---------------------------------------------------------------- 단의 모양

def _measure(rows, lines, column, full):
    """한 단으로 된 rows에 단 번호, 왼쪽·오른쪽 끝, 줄 간격을 적고, 양쪽 맞춤으로 벌어진 탭을 빈칸으로 되돌린다. lines는 그 가운데 글줄들."""
    gaps = [b.y0 - a.y0 for a, b in zip(lines, lines[1:]) if 0 < b.y0 - a.y0 < 3 * a.size]
    pitch = median(gaps) if gaps else 0
    left, right = min(l.x0 for l in lines), _right_edge(lines)[0]
    body = median(l.size for l in lines)
    even = len(lines) >= 5 and sum(abs(l.x1 - right) < 0.2 * l.size for l in lines) >= 0.5 * len(lines)
    _close_wide_spaces(lines, left, right)
    for l in lines:
        l.column, l.full, l.even = column, full, even
        l.pitch = pitch * max(1, l.size / body if body else 1)
    for r in rows:
        r.left, r.right = left, max(right, left + 1)


_MARKER = re.compile(r"\s*(?:\(?\d{1,3}[.)]?|\(?[가-하A-Za-z][.)]|[①-⑳])\s*")


def _close_wide_spaces(lines, left, right):
    """양쪽 맞춤 때문에 넓게 벌어진 띄어쓰기는 칸 나눔(탭)이 아니라 빈칸이다."""
    fills = lambda l: l.x1 > right - 0.4 * l.size and l.x0 < left + 2.5 * l.size
    for k, l in enumerate(lines):  # 위에서부터 차례로. 아랫줄은 윗줄에서 이미 없앤 탭과 견주지 않는다
        if not l.tabs or any(t.dots for t in l.tabs) or not fills(l):
            continue
        near = [o for o in lines[max(0, k - 1):k] + lines[k + 1:k + 2]
                if fills(o) and abs(o.size - l.size) < 0.1 * l.size and abs(o.y0 - l.y0) < 2.7 * l.size]
        if not near or any(abs(s.x - t.x) < 1 for o in near for s in o.tabs for t in l.tabs):  # 옆줄과 나란한 탭은 진짜다
            continue
        words = l.text.split("\t")
        keep = 1 if _MARKER.fullmatch(words[0]) else 0  # 번호 뒤의 탭은 남긴다
        if any(not re.search(r"[가-힣A-Za-z]", w) for w in words[keep:]) or l.x1 - l.x0 > 45 * l.size:
            continue
        for r in [r for r in l.runs if r.text.endswith("\t")][keep:]:
            r.text = r.text[:-1] + " "
        l.tabs = l.tabs[:keep]


def _right_edge(lines):
    """줄들이 끝나는 오른쪽 경계와 거기까지 닿은 줄 수. 혼자 튀어나온 줄은 무시한다."""
    ends = sorted(((l.x1, l.size) for l in lines), reverse=True)
    need = max(2, 0.1 * len(ends)) if len(ends) >= 4 else 1
    for x, size in ends:
        near = [e for e, _ in ends if x - 1.5 * size <= e <= x]
        if len(near) >= need:
            return median(near), len(near)
    return ends[0][0], 1


# ---------------------------------------------------------------- 문서 전체에서 본 오른쪽 끝

def widen_edges(pages, widths):
    """짧은 줄만 있는 쪽에서 별개의 줄을 잇지 않도록, 문서 전체의 오른쪽 경계를 기준으로 삼는다."""
    columns = _by_column(l for rows in pages for l in rows if isinstance(l, Line))
    for lines in columns:  # 쪽 번호 등을 뺀 뒤의 왼쪽 끝
        left = min(l.x0 for l in lines)
        for l in lines:
            l.left = left
    _mark_lone_columns(columns)
    by_width = {}
    for rows, width in zip(pages, widths):
        for l in rows:
            if isinstance(l, Line) and l.full:
                by_width.setdefault(round(width), []).append(l)
    begins = {}
    for width, lines in by_width.items():
        begin, edge = sorted(l.x0 for l in lines)[len(lines) // 10], _right_edge(lines)[0]
        begins[width] = begin
        for column in _by_column(lines):
            _set_right(column, width, begin, edge)
    for rows, width in zip(pages, widths):
        for r in rows:
            if not r.right:  # 글줄이 하나도 없는 쪽의 표. 왼쪽 여백은 다른 쪽을 보고 어림한다
                r.left = begins.get(round(width), 0.12 * width)


def _by_column(lines):
    """단마다의 글줄들. 단은 먼저 나온 차례대로."""
    columns = {}
    for l in lines:
        columns.setdefault(l.column, []).append(l)
    return list(columns.values())


def _mark_lone_columns(columns):
    """두 단짜리 문서의 마지막 쪽처럼 한 단만 찬 쪽도 두 단의 한쪽으로 본다."""
    halves = [(c[0].left, c[0].right) for c in columns if not c[0].full and len(c) >= 5]
    for lines in columns:
        first, size = lines[0], lines[0].size
        own, reach = _right_edge(lines)
        if first.full and reach >= 2 and any(abs(first.left - a) < size and abs(own - b) < size for a, b in halves):
            for l in lines:
                l.full, l.right = False, own


def _set_right(column, width, begin, edge):
    """한 단의 줄들의 오른쪽 끝을 정한다. begin과 edge는 너비가 width인 쪽들에서 글이 시작하고 끝나는 자리."""
    own, reach = _right_edge(column)
    least = column[0].left + 0.5 * width  # 이보다 좁으면 줄이 꽉 찬 것이 아니라 원래 짧은 줄이다
    filled = reach >= max(6, 0.5 * len(column))  # 좁아도 여러 줄이 같은 자리에서 끝나면 거기가 끝이다
    right = own if reach >= 3 and (own >= least or filled) else max(edge, least)
    for block in _blocks(column):
        own, reach = _right_edge(block)
        narrow = reach >= max(3, 0.5 * len(block)) and own >= least  # 본문보다 폭이 좁은 요약문·인용문
        for l in block:
            l.right = min(right, own) if narrow else right
            if not narrow and _is_centered(l, width, begin, edge):  # 짧은 줄만 있는 표지에서도 가운데 놓인 줄을 알아보게
                l.left, l.right = begin, l.x1 + (l.x0 - begin)


def _blocks(lines):
    """간격과 들여쓰기가 고르게 이어지는 줄끼리 묶는다."""
    out = [[lines[0]]]
    for a, b in zip(lines, lines[1:]):
        if a.page != b.page or b.y0 - a.y0 > 1.25 * (a.pitch or 2 * a.size) or abs(a.x0 - b.x0) > 4 * a.size:
            out.append([])
        out[-1].append(b)
    return out


def _is_centered(line, width, begin, edge):
    """글이 놓이는 폭이나 종이의 한가운데에 놓인 줄인가."""
    size, before, after = line.size, line.x0 - begin, edge - line.x1
    if not before > 2 * size:
        return False
    return after > 2 * size and abs(before - after) < 1.2 * size \
        or width - begin - line.x1 > 2 * size and abs(line.x0 + line.x1 - width) < 1.2 * size
