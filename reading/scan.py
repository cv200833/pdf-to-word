"""쪽이나 그 일부를 사진으로 찍어 글자를 읽고, 읽은 것을 쪽의 자리로 되돌린다."""
from statistics import median
from typing import NamedTuple

import numpy as np
import pymupdf

from art import Art
from letters import clean
from model import Line, Run, Style, Table, center_in, count_letters, hull
from ocr import photo
from ocr.photo import Word
from reading import scan_colors
from reading import tables as table_finder

SCAN = 200  # 스캔한 쪽을 찍는 해상도


class Reading(NamedTuple):
    lines: list
    angle: int  # 바로 세우려고 돌린 각도
    art: Art  # 사진에서 찾은 표의 선
    dark_art: Art | None  # 짙게 칠한 칸의 가장자리까지 넣은 것
    slope: float  # 사진에서 바로잡은 기울기


def gray(page, clip, dpi):
    pix = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), colorspace=pymupdf.csGRAY, clip=clip, alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]


def read(page, clip, turn, dpi=SCAN):
    """clip 부분을 사진으로 찍어 글자를 읽는다. 글줄은 쪽의 자리로 되돌린다. 선(art)은 되돌리지 않아 clip이 쪽 전체일 때만 맞는다."""
    most = 72 * 6000 / max(clip.width, clip.height)  # 큰 종이는 사진이 너무 커지지 않게 덜 또렷하게 찍는다
    dpi = min(dpi, most)
    sheet = photo.read(gray(page, clip, dpi), turn, dpi)
    if sheet.lines and dpi < min(280, most) and median(l.size for l in sheet.lines) < 17:  # 작은 글씨는 더 크게
        return read(page, clip, turn, 300)
    k = 72 / dpi
    # 돌려 읽었으면 원래 자리에 맞춰 줄인다
    fit = k * min(1, clip.width / (sheet.width * k), clip.height / (sheet.height * k))
    sizes = _even_sizes([l.size * k for l in sheet.lines])
    out = []
    for l, size in zip(sheet.lines, sizes):
        words = [w for w in (_on_page(w, clip, fit) for w in l.words) if w.text]
        if words:
            out.append(make_line(words, size, l.sure))
    return Reading(out, sheet.angle, sheet.art, sheet.dark_art, sheet.slope)


def _on_page(w, clip, fit):
    """사진 속 낱말을 쪽의 자리로."""
    x, y = clip.x0, clip.y0
    text, at = clean(w.text).strip(), tuple(x + c * fit for c in w.at)
    return Word(x + w.x0 * fit, y + w.y0 * fit, x + w.x1 * fit, y + w.y1 * fit, text, at, w.sure)


def _even_sizes(sizes):
    """사진에서 잰 글자 크기는 줄마다 조금씩 다르다. 비슷한 크기끼리 묶어 하나로 맞춘다."""
    out, group = {}, []
    for s in sorted(sizes) + [1e9]:
        if group and s > 1.12 * group[0]:
            for g in group:
                out[g] = round(median(group), 1)
            group = []
        group.append(s)
    return [out[s] for s in sizes]


def make_line(words, size, sure=0):
    """나란한 낱말들로 된 글줄."""
    x0, y0, x1, y1 = hull(words)
    base = (y0 + y1) / 2 + 0.37 * size
    return Line(x0, y0, x1, y1, [Run(" ".join(w.text for w in words), Style(size), base)], base,
                starts=tuple(w.x0 for w in words[1:]), words=words, sure=sure)


# ---------------------------------------------------------------- 스캔한 쪽

def read_page(page, turn):
    """사진뿐인 쪽을 읽는다. 옆으로 누웠으면 쪽을 바로 세우고(page가 바뀐다), 선이 있으면 표로 만든다.

    page._find_tables와 달리 is_real로 거르거나 split_rows로 행을 나누지는 않는다.
    """
    lines, angle, art, dark_art, slope = read(page, page.rect, turn)
    if lines and angle:
        page.set_rotation(angle)
        page.remove_rotation()
        lines, _, art, dark_art, slope = read(page, page.rect, False)
    if not lines:
        return []
    tables = _with_dark_tables(_find_tables(art), _find_tables(dark_art) if dark_art else [], lines)
    cells = [c for t in tables for c in t.cells]
    items = table_finder.put_in_cells([p for l in lines for p in _split_by_cells(l, cells)], tables)
    if cells:
        scan_colors.paint(page, cells, slope)
    return items


def _find_tables(art):
    return table_finder.find(art) if len(art.h) >= 2 and len(art.v) >= 2 else []


def _with_dark_tables(tables, dark, lines):
    """짙은 칸의 가장자리로 찾은 표(dark) 가운데 진짜 표를 더하고, 그 자리의 덜 찾은 표를 뺀다. 로고나 그림은 좁거나 글이 없다."""
    words = [w for l in lines for w in l.words]
    for t in dark:
        same = [o for o in tables if o.x0 < t.x1 and t.x0 < o.x1 and o.y0 < t.y1 and t.y0 < o.y1]
        written = sum(any(center_in(w, c.box) for w in words) for c in t.cells)
        if t.x1 - t.x0 >= 150 and written >= 2 and len(t.cells) > sum(len(o.cells) for o in same):
            tables = [o for o in tables if not any(o is s for s in same)] + [t]
    return sorted(tables, key=lambda t: (t.x1 - t.x0) * (t.y1 - t.y0))  # 안에 든 작은 표가 먼저다


def _split_by_cells(line, cells):
    """글줄을 칸 경계에서 자른 (글줄, 칸) 목록. 낱말 하나가 두 칸에 걸치면 글자마다 놓인 칸을 본다."""
    y = line.cy
    near = [c for c in cells if c.box[1] <= y <= c.box[3]]
    groups = []
    for w in line.words:
        parts = []
        for k, x in enumerate(w.at[:len(w.text)]):
            cell = next((c for c in near if c.box[0] <= x <= c.box[2]), None)
            if not parts or parts[-1][0] is not cell:
                parts.append((cell, []))
            parts[-1][1].append(k)
        for cell, ks in parts:
            if not groups or groups[-1][0] is not cell:
                groups.append((cell, []))
            groups[-1][1].append(_piece(w, ks[0], ks[-1] + 1))
    return [(make_line(words, line.size), cell) for cell, words in groups]


def _piece(w, a, b):
    """낱말의 a번째부터 b번째 앞까지의 글자. 자른 자리는 두 글자의 가운데다."""
    x0 = w.x0 if a == 0 else (w.at[a - 1] + w.at[a]) / 2
    x1 = w.x1 if b == len(w.at) else (w.at[b - 1] + w.at[b]) / 2
    return Word(x0, w.y0, x1, w.y1, w.text[a:b], w.at[a:b], w.sure[a:b])


def keep_real_text(items, real):
    """인식한 글과 진짜 글자가 겹치면 진짜 글자를 쓴다. (항목들, 인식으로 더해진 글자 수)"""
    kept = []

    def filtered(found):
        out = []
        for l in found:
            if isinstance(l, Line):
                if _doubled(l, real):
                    continue
                kept.append(l)
            out.append(l)
        return out

    items = filtered(items)
    cells = [c for t in items if isinstance(t, Table) for c in t.cells]
    for c in cells:
        c.items = filtered(c.items)
    for r in real:
        if not any(k.x0 - 2 <= r.x0 and r.x1 <= k.x1 + 2 and k.y0 < r.cy < k.y1 for k in kept):
            home = table_finder.cell_at(r, cells)
            (home.items if home else items).append(r)
    return items, count_letters(kept)


def _doubled(line, real):
    """같은 높이의 진짜 글자들이 line의 절반 넘게 덮는가."""
    same = [r for r in real if min(line.y1, r.y1) - max(line.y0, r.y0) > 0.4 * min(line.y1 - line.y0, r.y1 - r.y0)
            and min(line.x1, r.x1) > max(line.x0, r.x0)]
    return sum(min(line.x1, r.x1) - max(line.x0, r.x0) for r in same) > 0.5 * (line.x1 - line.x0)
