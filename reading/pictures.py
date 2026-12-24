"""쪽에 놓인 사진과 선으로 그린 그래프를 그림으로 만들고, 그 속의 글을 글로도 꺼낸다."""
import hashlib
import re
from dataclasses import dataclass

import numpy as np
import pymupdf

from art import Fill, Shape, is_white
from layout.symbols import without_symbol
from letters import solid
from model import Line, Picture, Run, Style, area, center_in, count_letters, hull
from ocr.photo import read_line
from reading import scan


@dataclass
class Photo:
    box: tuple
    key: str  # 같은 그림인지 비교하는 값
    dpi: float  # 사진 자체의 해상도


# ---------------------------------------------------------------- 사진 찾기

def find(page, stamps):
    """쪽에 놓인 사진들. stamps는 글자로 읽은 조각이라 뺀다. 잘게 나뉘어 저장된 사진은 하나로 합친다."""
    out = []
    for i in page.get_image_info():
        whole = pymupdf.Rect(i["bbox"])
        r = whole & page.rect
        if tuple(whole) in stamps or r.width <= 1 or r.height <= 1:
            continue
        dpi = min(i["width"] / max(1, r.width), i["height"] / max(1, r.height)) * 72
        out.append(Photo(tuple(r), f'{i["width"]}x{i["height"]}/{i["size"]};', dpi))
    if len(out) <= 400:
        while _join_pieces(out):
            pass
    return out


def _join_pieces(photos):
    """맞닿은 두 조각을 하나로 합친다. 합칠 것이 없으면 거짓."""
    for a in photos:
        for b in photos:
            if a is not b and _touching(a.box, b.box):
                p, q = a.box, b.box
                a.box = min(p[0], q[0]), min(p[1], q[1]), max(p[2], q[2]), max(p[3], q[3])
                a.key, a.dpi = a.key + b.key, max(a.dpi, b.dpi)
                photos.remove(b)
                return True
    return False


def _touching(p, q):
    """q가 p의 바로 아래나 바로 오른쪽에 나란히 붙어 있는가."""
    below = abs(p[0] - q[0]) < 2 and abs(p[2] - q[2]) < 2 and -2 < q[1] - p[3] < 2
    beside = abs(p[1] - q[1]) < 2 and abs(p[3] - q[3]) < 2 and -2 < q[0] - p[2] < 2
    return below or beside


# ---------------------------------------------------------------- 사진 읽기

def read(page, photos, lines):
    """사진마다 문서에 옮길 것들의 목록: 그림과 그 아래의 글, 글자만 찍힌 사진이면 글줄들. lines는 쪽에 있는 진짜 글줄들."""
    out = [_read(page, p, lines, len(photos) <= 200) for p in photos]
    return [found for found in out if found]


def _read(page, photo, lines, few):
    """사진 하나. 문서에 옮길 것이 없으면 빈 목록. few는 사진이 많지 않은 쪽인지."""
    box = photo.box
    w, h, whole = box[2] - box[0], box[3] - box[1], abs(page.rect)
    over = count_letters([l for l in lines if center_in(l, box)])
    if few and h <= 20 and 4 <= w <= 60:
        number = _tiny_number(page, box, lines)
        if number:
            return [number]
    if min(w, h) < 28 or over >= 20 or area(box) > 0.6 * whole and count_letters(lines):  # 글 뒤에 깔린 바탕 그림
        return []
    found = _text_inside(page, photo, lines) if area(box) >= 0.04 * whole and min(w, h) >= 40 and over < 5 else []
    if found and _only_text(page, box, found):
        return found
    if not found and w * h < 0.03 * whole and page.rect.width > page.rect.height:  # 발표 자료의 장식
        return []
    words = _in_a_row(found)
    note = [_note(box, words)] if found and _is_readable(words) else []
    return [Picture(*box, _shoot(page, box, photo.dpi), words, photo.key)] + note


def _text_inside(page, photo, lines):
    """사진 속에서 읽은 믿을 만한 글줄들."""
    found = scan.read(page, pymupdf.Rect(*photo.box), not lines, max(scan.SCAN, min(300, photo.dpi))).lines
    sure = lambda l: l.sure > (0.94 if len(solid(l.text)) < 12 else 0.85) and any(c.isalnum() for c in l.text)
    found = _without_loose([l for l in map(_without_icons, filter(sure, found)) if l])  # 간판이나 무늬를 잘못 읽은 토막은 뺀다
    many = count_letters(found)
    if many < 5:
        return []
    if photo.box[3] - photo.box[1] < 90 and (many < 15 or not _is_readable(_in_a_row(found))):  # 로고나 도장
        return []
    return found


def _without_icons(line):
    """체크 표시나 전화기 같은 작은 그림을 글자로 잘못 읽은 낱말을 뺀 글줄. 알아볼 만한 글이 남지 않으면 None.

    작은 그림은 글줄의 앞뒤나 그래프의 범례 사이에 따로 떨어져 있고, 읽은 글자가 흐리다.
    """
    even = lambda w: sum(w.sure) / max(1, len(w.sure))
    icon = lambda w: max(w.sure, default=1) < (0.8 if len(w.text) <= 2 else 0.6 if len(w.text) == 3 else 0)
    mark = lambda w: even(w) < 0.95 and not any(c.isalnum() for c in w.text)
    words = [w for w in line.words if not mark(w)]
    while words and icon(words[0]):
        words = words[1:]
    while words and icon(words[-1]):
        words = words[:-1]
    text = "".join(w.text for w in words)
    unread = sum(any(s < 0.5 and (c.isalpha() or c.isdecimal()) for c, s in zip(w.text, w.sure)) for w in words)
    if not any(c.isalnum() for c in text) or unread > 0.25 * len(words):
        return None
    return line if len(words) == len(line.words) else scan.make_line(words, line.size, line.sure)


def _without_loose(lines):
    """외톨이로 흩어진 글자를 뺀 글줄들. 세로로 쓴 글이나 무늬에서 나온다. 크게 띄어 써서 나란히 놓인 글자는 둔다."""
    single = lambda l: len(solid(l.text)) == 1 and not l.text.strip().isdigit()
    beside = lambda a, b: a is not b and abs(a.cy - b.cy) < 0.4 * a.size and max(a.x0 - b.x1, b.x0 - a.x1) < 5 * a.size
    return [l for l in lines if not single(l) or any(beside(l, o) for o in lines)]


def _only_text(page, box, lines):
    """사진에 글자 말고는 아무것도 없는가."""
    k = 2  # 1pt를 몇 점으로 찍어 보나
    gray = scan.gray(page, pymupdf.Rect(*box), 72 * k)
    back = int(np.median(gray))
    ink = np.abs(gray.astype(int) - back) > 40
    total = ink.sum()
    for l in lines:
        top, left = max(0, int((l.y0 - box[1] - 3) * k)), max(0, int((l.x0 - box[0] - 4) * k))
        ink[top:int((l.y1 - box[1] + 3) * k), left:int((l.x1 - box[0] + 4) * k)] = False
    return back > 200 and ink.sum() < 0.12 * total


def _tiny_number(page, box, lines):
    """글 앞에 작은 그림으로 놓인 번호를 읽는다."""
    middle = (box[1] + box[3]) / 2
    near = [l for l in lines if l.y0 < middle < l.y1 and 0 < l.x0 - box[0] < 90]
    if not near:
        return None
    word, sure = read_line(scan.gray(page, pymupdf.Rect(*box), 3600 / (box[3] - box[1])))
    if sure < 0.8 or word == "0" or not re.fullmatch(r"\(?\d{1,3}([.-]\d{1,3})*[.)]?", word):
        return None
    l = min(near, key=lambda l: l.x0)
    return Line(box[0], l.y0, box[2], l.y1, [Run(word + " ", Style(l.size), l.base)], l.base)


_ODD = re.compile(r"[\u4e00-\u9fff]|[가-힣][A-Za-z&;:!?\\]+[가-힣]|[a-z][가-힣]|[가-힣][&;=•*]|[&;=*][가-힣]")


def _is_readable(words):
    """사진에서 읽은 글이 쓸 만한가. 흐린 사진에서는 한자와 기호가 뒤섞인 엉뚱한 글이 나온다."""
    words = [w for w in words.split() if w != "/"]
    odd = sum(bool(_ODD.search(w)) for w in words)
    return odd <= 0.12 * len(words) and any(c.isalpha() for w in words for c in w)  # 축에 적힌 숫자뿐이면 쓸 데가 없다


# ---------------------------------------------------------------- 그래프

def draw_charts(page, art, lines):
    """선과 도형으로 그린 그래프를 그림으로. (그림과 그 아래의 글들, 그림 속으로 들어간 글줄들)"""
    out, taken, rect = [], [], page.rect
    left = [p for p in art.unused() if (p.x1 - p.x0 < 0.97 * rect.width or p.y1 - p.y0 < 0.5 * rect.height)
            and not (isinstance(p, Fill) and is_white(p.color))]
    if not left or len(left) > 20000:
        return out, taken
    for group in _clusters(left, rect):
        around = hull(group)
        labels = _labels(around, lines) if _looks_drawn(group, around, rect) else []
        if not labels or not _mostly_numbers(labels):  # 글이 든 도식은 글로 남긴다
            continue
        box = _around(around, labels, rect)
        if _crossed(box, lines, labels):
            continue
        data, words = _shoot(page, box), _in_a_row(labels)
        out += [Picture(*box, data, words, hashlib.md5(data).hexdigest()), _note(box, words)]
        taken += labels
    return out, taken


def _clusters(items, rect):
    """가까이 모인 도형끼리 묶는다. 쪽을 4포인트 모눈으로 나누어, 도형이 닿은 눈이 이어지면 한 묶음이다."""
    step = 4
    w, h = int(rect.width / step) + 3, int(rect.height / step) + 3
    grid, spots = np.zeros((h, w), bool), []
    for p in items:
        a, b, c, d = (int(v / step) for v in (p.x0 - rect.x0, p.y0 - rect.y0, p.x1 - rect.x0, p.y1 - rect.y0))
        a, c = (min(w - 1, max(0, v)) for v in (a, c + 1))  # 쪽 밖으로 벗어난 도형은 가장자리에 둔다
        b, d = (min(h - 1, max(0, v)) for v in (b, d + 1))
        grid[b:d + 1, a:c + 1] = True
        spots.append((b, a))
    label, out = _spots(grid), {}
    for p, spot in zip(items, spots):
        out.setdefault(label[spot], []).append(p)
    return list(out.values())


def _spots(grid):
    """이어진(대각선으로도) 눈끼리 같은 번호를 붙인 모눈. 빈 눈은 0."""
    h, w = grid.shape
    label, n = np.zeros((h, w), np.int32), 0
    for spot in zip(*np.nonzero(grid)):
        if label[spot]:
            continue
        n += 1
        label[spot] = n
        todo = [spot]
        while todo:
            y, x = todo.pop()
            for ny in range(max(0, y - 1), min(h, y + 2)):
                for nx in range(max(0, x - 1), min(w, x + 2)):
                    if grid[ny, nx] and not label[ny, nx]:
                        label[ny, nx] = n
                        todo.append((ny, nx))
    return label


def _looks_drawn(group, hull, rect):
    """그래프라고 할 만큼 크고, 곡선이 있거나 막대가 셋 이상인가."""
    w, h = hull[2] - hull[0], hull[3] - hull[1]
    curves = sum(isinstance(p, Shape) for p in group)
    bars = sum(isinstance(p, Fill) for p in group)
    return w >= 80 and h >= 60 and len(group) >= 5 and (curves > 0 or bars >= 3) and w * h <= 0.6 * abs(rect)


def _labels(hull, lines):
    """그래프 안의 글과 바로 둘레의 짧은 글. 나란한 두 그래프가 같은 글을 함께 쓰기도 한다."""
    x0, y0, x1, y1 = hull
    near = x0 - 36, y0 - 6, x1 + 36, y1 + 18
    return [l for l in lines if center_in(l, hull) or len(solid(l.text)) <= 14 and center_in(l, near)]


def _mostly_numbers(labels):
    texts = [solid(l.text) for l in labels]
    numbers = sum(2 * sum(c.isdigit() or c in ".,%-" for c in t) >= len(t) for t in texts)
    return all(len(t) <= 24 for t in texts) and numbers >= 0.4 * len(texts)


def _around(hull, labels, rect):
    """그래프와 그 이름표들을 모두 담는 자리."""
    x0, y0, x1, y1 = hull
    return tuple(pymupdf.Rect(min([x0] + [l.x0 for l in labels]) - 3, min([y0] + [l.y0 for l in labels]) - 3,
                              max([x1] + [l.x1 for l in labels]) + 3, max([y1] + [l.y1 for l in labels]) + 3) & rect)


def _crossed(box, lines, labels):
    """이름표가 아닌 글이 그림 자리에 걸쳐 있는가."""
    own = {id(l) for l in labels}
    return any(id(l) not in own and l.x0 < box[2] and box[0] < l.x1 and l.y0 + 2 < box[3] and box[1] < l.y1 - 2
               for l in lines)


# ---------------------------------------------------------------- 그림에 딸린 것

def _shoot(page, box, dpi=200):
    dpi = int(max(96, min(220, dpi)))
    return page.get_pixmap(dpi=dpi, clip=pymupdf.Rect(*box), alpha=False).tobytes("jpeg", jpg_quality=88)


def _in_a_row(lines):
    """그림 속의 글을 위에서부터 한 줄로."""
    rows = sorted(lines, key=lambda l: (round(l.y0 / 6), l.x0))
    return " / ".join(without_symbol(" ".join(l.text.split())) for l in rows)


def _note(box, words):
    """그림 속의 글을 그림 바로 아래에 작은 글씨로. 크기 0은 작은 글씨라는 표시다."""
    return Line(box[0], box[3], box[2], box[3], [Run(words, Style(0, color=0x595959))])
