"""선과 색칠에서 표를 찾는다. 점선은 토막을 이어 붙이고, 이웃한 칸 사이에 실제로 선이 있는지 보고 칸을 나누거나 합친다."""
import re
from typing import NamedTuple

from art import is_white
from model import Cell, Table, center_in, count_letters

NEAR = 3  # 이만큼 떨어진 선은 만난 것으로 본다
MAX_CELLS = 20000
MAX_CROSSINGS = 400000  # 가로줄 수 × 세로줄 수. 이보다 많으면 표가 아니라 도면이다


class Rule(NamedTuple):
    """표의 선 하나. 가로줄이면 at은 높이이고 a, b는 왼쪽·오른쪽 끝이다. 세로줄이면 at은 가로 자리이고 a, b는 위·아래 끝이다."""
    at: float
    a: float
    b: float


def find(art, markers=()):
    """art에서 찾은 표들. 안에 든 작은 표가 먼저 온다. markers는 칸의 색이 아니라 글에 칠한 형광펜들."""
    h, v = [Rule(*s.along(True)) for s in art.h], [Rule(*s.along(False)) for s in art.v]
    for f in art.fills:  # 색칠한 칸은 가장자리가 곧 선이다. 흰 칸의 가장자리는 종이와 구분되지 않는다
        if f.x1 - f.x0 >= 15 and f.y1 - f.y0 >= 9 and not is_white(f.color) and not any(f is m for m in markers):
            h += Rule(f.y0, f.x0, f.x1), Rule(f.y1, f.x0, f.x1)
            v += Rule(f.x0, f.y0, f.y1), Rule(f.x1, f.y0, f.y1)
    h, v = _join(h), _join(v)
    if len(h) * len(v) > MAX_CROSSINGS:
        return []
    # 셋이면 된다: 쪽이 바뀌는 곳에서는 위나 아래의 가로줄이 없기도 하다
    found = [_grid(a, b) for a, b in _groups(h, v) if len(a) + len(b) >= 3]
    return sorted((t for t in found if t), key=lambda t: (t.x1 - t.x0) * (t.y1 - t.y0))


# ---------------------------------------------------------------- 선 다듬기

def _join(rules):
    """같은 자리에 조금씩 떨어진 토막을 한 줄로 잇는다."""
    rows = []
    for r in sorted(rules):
        if rows and r.at - rows[-1][0].at < 0.8:
            rows[-1].append(r)
        else:
            rows.append([r])
    out = []
    for row in rows:
        row.sort(key=lambda r: r.a)
        at, a, b = row[0]
        for r in row[1:]:
            if r.a - b <= 3.5:
                b = max(b, r.b)
            else:
                out.append(Rule(at, a, b))
                at, a, b = r
        out.append(Rule(at, a, b))
    return [r for r in out if r.b - r.a >= 5]


def _groups(h, v):
    """서로 만나는 선끼리 묶는다. [(가로줄들, 세로줄들)]"""
    parent = list(range(len(h) + len(v)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    order = sorted(range(len(v)), key=lambda j: v[j].at)
    for i, (y, x0, x1) in enumerate(h):
        for j in order:
            x, y0, y1 = v[j]
            if x > x1 + NEAR:
                break
            if x >= x0 - NEAR and y0 - NEAR <= y <= y1 + NEAR:
                parent[root(i)] = root(len(h) + j)
    out = {}
    for i, r in enumerate(h + v):
        across, down = out.setdefault(root(i), ([], []))
        (across if i < len(h) else down).append(r)
    return [(across, down) for across, down in out.values() if across and down]


# ---------------------------------------------------------------- 칸 나누기

def _grid(h, v):
    """선 묶음 하나를 표로. 칸이 하나뿐이면 None."""
    xs = _edges([r.at for r in v], min(r.a for r in h), max(r.b for r in h))
    ys = _edges([r.at for r in h], min(r.a for r in v), max(r.b for r in v))
    rows, cols = len(ys) - 1, len(xs) - 1
    if not 2 <= rows * cols <= MAX_CELLS:
        return None
    spans = _spans(rows, cols, _walls(v, xs, ys), _walls(h, ys, xs))
    if len(spans) < 2:
        return None
    cells = [Cell(r0, c0, r1, c1, (xs[c0], ys[r0], xs[c1], ys[r1])) for r0, c0, r1, c1 in spans]
    return Table(xs[0], ys[0], xs[-1], ys[-1], xs, rows, cells)


def _edges(values, low, high):
    """칸의 경계가 되는 자리들. 서로 가까운 선은 하나로 보고, 끝이 트인 표는 만나는 선의 끝(low, high)을 경계로 삼는다."""
    near = []
    for x in sorted(values):
        if not near or x - near[-1][-1] > NEAR or x - near[-1][0] > 2 * NEAR:
            near.append([])
        near[-1].append(x)
    out = [sum(g) / len(g) for g in near]
    return ([low] if out[0] - low > 8 else []) + out + ([high] if high - out[-1] > 8 else [])


def _walls(rules, at, edges):
    """[i][k]는 at[i] 자리에서 edges의 k번째와 k+1번째 사이에 선이 놓여 있는가."""
    out, spans = [], list(zip(edges, edges[1:]))
    for p in at:
        lines = _union([(r.a, r.b) for r in rules if abs(r.at - p) <= NEAR + 0.5])
        covered = [sum(max(0, min(b, hi) - max(a, lo)) for a, b in lines) for lo, hi in spans]
        out.append([c >= 0.6 * (hi - lo) for c, (lo, hi) in zip(covered, spans)])
    return out


def _union(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _spans(rows, cols, beside, above):
    """사이에 선이 없는 칸을 합쳐 (위 행, 왼쪽 열, 아래 행, 오른쪽 열)로. beside[c][r]은 칸의 왼쪽 선, above[r][c]는 위쪽 선이 있는가."""
    taken = [[False] * cols for _ in range(rows)]
    out = []

    def same_side(c, r, top):
        """c번째 세로줄이 top행에 있었으면 r행에도 있는가. 표의 바깥 둘레는 따지지 않는다."""
        return c in (0, cols) or beside[c][r] or not beside[c][top]

    def goes_down(r, c0, c1, top):
        """top행에서 시작한 칸이 r행까지 이어지는가. 사이에 선이 없고 양옆의 선이 그대로여야 한다."""
        return not any(above[r][k] or taken[r][k] for k in range(c0, c1)) \
            and not any(beside[k][r] for k in range(c0 + 1, c1)) and same_side(c0, r, top) and same_side(c1, r, top)

    for r in range(rows):
        for c in range(cols):
            if taken[r][c]:
                continue
            c1, r1 = c + 1, r + 1
            while c1 < cols and not beside[c1][r] and not taken[r][c1]:
                c1 += 1
            while r1 < rows and goes_down(r1, c, c1, r):
                r1 += 1
            for row in taken[r:r1]:
                row[c:c1] = [True] * (c1 - c)
            out.append((r, c, r1, c1))
    return out


# ---------------------------------------------------------------- 선이 없는 행

_NUMBER = re.compile(r"[\d,.()%△▲▽▼+\-−–~*\s]*(?:\d|^\s*[-–−]\s*$)[\d,.()%△▲▽▼+\-−–~*pe\s]*")


def split_rows(table, lines):
    """행 사이에 선이 없는 표를, 숫자 열들이 나란히 맞추고 있는 줄마다 행으로 나눈다. lines는 칸마다의 글줄들."""
    bands = {}  # 같은 행들에 걸친 칸끼리
    for cell, inside in zip(table.cells, lines):
        bands.setdefault((cell.r0, cell.r1), []).append((cell, _levels(inside)))
    cuts, split = {}, set()  # 띠마다의 나눌 높이들, 나눌 칸들의 id
    for band, group in bands.items():
        at, cells = _cut_band(group, band[1] - band[0])
        if cells is not None:
            cuts[band] = at
            split |= {id(c) for c in cells}
    if not cuts:
        return
    ys = sorted({round(c.box[k], 2) for c in table.cells for k in (1, 3)})
    for at in cuts.values():
        for y in at:
            if all(abs(y - o) > 3 for o in ys):  # 방금 넣은 것과도 견준다
                ys.append(y)
        ys.sort()
    row_at = lambda y: min(range(len(ys)), key=lambda i: abs(ys[i] - y))
    out = []
    for c in table.cells:
        inner = cuts[c.r0, c.r1] if id(c) in split else []
        edges = [row_at(y) for y in (c.box[1], *inner, c.box[3])]
        out += [Cell(a, c.c0, b, c.c1, (c.box[0], ys[a], c.box[2], ys[b])) for a, b in zip(edges, edges[1:]) if b > a]
    table.cells, table.rows = out, len(ys) - 1


def _levels(lines):
    """글줄을 같은 높이끼리 묶는다."""
    out = []
    for l in sorted(lines, key=lambda l: l.base):
        if out and l.base - out[-1][-1].base < 0.4 * l.size:
            out[-1].append(l)
        else:
            out.append([l])
    return out


def _cut_band(group, height):
    """같은 행들에 걸친 칸들을 (나눌 높이들, 나눌 칸들)로. 나눌 것이 아니면 (None, None). height는 걸친 행의 수."""
    is_number = lambda level: bool(_NUMBER.fullmatch(" ".join(l.text for l in level)))
    numeric = [levels for _, levels in group if len(levels) >= 2 and sum(map(is_number, levels)) >= 0.7 * len(levels)]
    if len(numeric) < 2:
        return None, None
    longest = max(numeric, key=len)
    at = [level[0].base for level in longest]
    fits = lambda levels: all(any(abs(level[0].base - y) < 0.4 * level[0].size for y in at) for level in levels)
    if sum(fits(levels) and len(levels) >= 0.6 * len(at) for levels in numeric) < max(2, 0.6 * len(numeric)):
        return None, None
    size = longest[0][0].size
    cells = [cell for cell, levels in group if fits(levels) and (len(levels) > 1 or not levels or height == 1)]
    return [(a + b) / 2 - 0.35 * size for a, b in zip(at, at[1:])], cells


# ---------------------------------------------------------------- 표와 글

def is_real(table, spots, shapes):
    """글이 든 칸이 둘 이상인가. 눈금이 있는 도표를 표로 잘못 본 것은 뺀다. spots는 글자들이 놓인 점 (x, y)들."""
    boxes = [c.box for c in table.cells]
    filled = sum(any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in spots) for x0, y0, x1, y1 in boxes)
    curves = any(center_in(s, table.box) and s.x1 - s.x0 > 12 for s in shapes)
    return filled >= 2 and not (curves and filled < 0.4 * len(table.cells))


def cell_at(item, cells):
    """item의 가운데가 놓인 칸. 표는 작은 것부터 늘어서 있으므로 겹친 표에서는 안쪽 표의 칸이다. 없으면 None."""
    return next((c for c in cells if center_in(item, c.box)), None)


def put_in_cells(placed, tables):
    """(항목, 칸) 가운데 칸이 있는 것은 칸에 담고, 나머지 항목과 표를 돌려준다."""
    for item, cell in placed:
        if cell:
            cell.items.append(item)
    return [item for item, cell in placed if not cell] + tables


def find_boxes(page, art, lines, others):
    """글을 둘러싼 넓은 상자를 한 칸짜리 표로. others(표와 그림)와 겹치거나 글줄을 가르는 상자는 뺀다."""
    out = []
    for b in _boxes(art, page):
        inside = [l for l in lines if center_in(l, b)]
        if count_letters(inside) >= 2 and all(l.x0 >= b[0] - 2 and l.x1 <= b[2] + 2 for l in inside) \
                and all(_apart(b, o.box) for o in others + out) \
                and all(center_in(l, b) or _apart(b, (l.x0, l.y0 + 2, l.x1, l.y1 - 2)) for l in lines):
            cell = Cell(0, 0, 1, 1, b, inside, art.background(b))
            out.append(Table(*b, [b[0], b[2]], 1, [cell]))
            art.use_inside(b)
    return out


def _boxes(art, page):
    """네 변이 다 그려졌거나 색이 깔린 넓은 상자. 큰 것부터."""
    limit = 0.55 * abs(page.rect)
    fits = lambda b: b[2] - b[0] >= 150 and 24 <= b[3] - b[1] and (b[2] - b[0]) * (b[3] - b[1]) < limit
    found = [f.box for f in art.fills if not f.used and not is_white(f.color)] + _frames(art, fits)
    return sorted((b for b in found if fits(b)), key=lambda b: (b[0] - b[2]) * (b[3] - b[1]))  # 크기가 같으면 칠한 것이 먼저


def _frames(art, fits):
    """위아래 가로줄과 양옆 세로줄로 둘러싸인 네모들."""
    rules = sorted((s for s in art.h if not s.used and s.x1 - s.x0 >= 150), key=lambda s: s.y0)
    if len(rules) > 200:
        return []
    side = lambda x, box: any(abs(s.x0 - x) < 3 and s.y0 < box[1] + 4 and s.y1 > box[3] - 4 for s in art.v)
    out = []
    for i, a in enumerate(rules):
        for b in rules[i + 1:]:
            box = a.x0, a.y0, a.x1, b.y0
            if abs(a.x0 - b.x0) < 3 and abs(a.x1 - b.x1) < 3 and fits(box) and side(a.x0, box) and side(a.x1, box):
                out.append(box)
                break
    return out


def _apart(p, q):
    """두 자리가 겹치지 않는가."""
    return p[2] <= q[0] + 1 or q[2] <= p[0] + 1 or p[3] <= q[1] + 1 or q[3] <= p[1] + 1
