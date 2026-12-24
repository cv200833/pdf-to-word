"""사진에서 글줄이 놓인 자리를 찾는다. 자리는 모두 사진의 칸(점)으로 센다. k는 사진 한 칸의 포인트."""
from statistics import median
from typing import NamedTuple

import numpy as np

from ocr import networks
from ocr.rules import all_around, dark_points, solid_places


class Strip(NamedTuple):
    """글줄 하나의 자리. 조금 기울었으면 왼쪽 끝과 오른쪽 끝의 높이가 다르다."""
    x0: float
    x1: float
    left_y: float  # 왼쪽 끝에서 글줄 가운데의 높이
    right_y: float
    size: float  # 글자 크기

    @property
    def middle(self):
        return (self.left_y + self.right_y) / 2


class Found(NamedTuple):
    """사진 한 장에서 찾은 글줄들."""
    gray: np.ndarray  # 기울기를 바로잡은 사진
    plain: np.ndarray  # 거기서 짙은 상자 속을 뒤집어 흰 글씨도 검게 한 사진
    strips: list  # 위에서부터
    lying: bool  # 글줄이 옆으로 누워 있다
    slope: float  # 바로잡은 기울기. 바로잡지 않았으면 0


class _Blob(NamedTuple):
    """모델이 글줄이라고 칠한 덩어리."""
    x0: float
    x1: float
    left_y: float
    right_y: float
    thick: float  # 고른 두께. 글자 크기에 비례한다
    tall: float  # 덩어리의 맨 위부터 맨 아래까지


def find_strips(gray, dpi=200):
    """글줄을 찾는다. 사진이 조금 기울었거나 짙은 상자가 있으면 바로잡고 다시 찾는다."""
    blobs = _find_blobs(gray)
    slope = _sharper(gray, _slope(blobs))
    if abs(slope) <= 0.0008:
        slope = 0.0
    else:
        gray = _straighten(gray, slope)
    plain = light_boxes(gray, dpi)
    if slope or plain is not gray:
        blobs = _find_blobs(plain)
    lying = sum(b.tall > 2.5 * (b.x1 - b.x0) for b in blobs) / max(1, len(blobs)) >= 0.5
    strips = []
    for b in blobs:
        size = 2.43 * b.thick
        if size < 6 or b.tall > 1.8 * (b.x1 - b.x0):  # 세로로 쓴 글은 add_left_out이 한 글자씩 찾는다
            continue
        strips.append(Strip(max(0, b.x0 - 0.36 * size), min(gray.shape[1], b.x1 + 0.36 * size),
                            b.left_y, b.right_y, size))
    return Found(gray, plain, _merge(strips), lying, slope)


# ---------------------------------------------------------------- 덩어리

def _find_blobs(gray):
    heat, kx, ky = networks.line_map(gray)
    out = []
    for runs in _connected(heat > 0.3):
        y, a, b = runs.T
        wide = b - a
        area = wide.sum()
        x0, x1 = a.min(), b.max()
        if area < 12 or heat[y[0]:y[-1] + 1, x0:x1].max() < 0.6:
            continue
        slope = _tilt(runs, x0, x1) if x1 - x0 > 60 else 0.0
        cy = float((y * wide).sum() / area) + 0.5
        cx = float(((a + b) / 2 * wide).sum() / area)
        out.append(_Blob(x0 * kx, x1 * kx, (cy + slope * (x0 - cx)) * ky, (cy + slope * (x1 - cx)) * ky,
                         area / (x1 - x0) * ky, (y[-1] - y[0] + 1) * ky))
    return out


def _tilt(runs, x0, x1):
    """칸마다의 가운데 높이로 잰 덩어리의 기울기."""
    count, height = np.zeros(x1 - x0 + 1), np.zeros(x1 - x0 + 1)
    for y, a, b in runs.tolist():
        count[a - x0:b - x0] += 1
        height[a - x0:b - x0] += y
    ok = np.flatnonzero(count)
    return float(np.polyfit(ok, height[ok] / count[ok], 1)[0])


def _connected(mask):
    """이어진 덩어리들. 덩어리마다 가로 토막 (줄, 시작, 끝)의 배열이고, 먼저 나온 덩어리가 앞선다."""
    edge = np.diff(np.pad(mask, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    ys, a = np.nonzero(edge == 1)
    b = np.nonzero(edge == -1)[1]
    parent = list(range(len(ys)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    starts = np.searchsorted(ys, np.arange(mask.shape[0] + 1)).tolist()
    left, right = a.tolist(), b.tolist()  # 배열보다 목록이 하나씩 꺼내기에 빠르다
    for y in range(1, mask.shape[0]):
        i, j = starts[y - 1], starts[y]
        top, end = j, starts[y + 1]
        while i < top and j < end:
            if left[i] < right[j] and left[j] < right[i]:
                parent[root(j)] = root(i)
            if right[i] < right[j]:
                i += 1
            else:
                j += 1
    groups = {}
    for i in range(len(ys)):
        groups.setdefault(root(i), []).append(i)
    return [np.stack([ys[g], a[g], b[g]], 1) for g in groups.values()]


# ---------------------------------------------------------------- 기울기

def _slope(blobs):
    """긴 글줄들의 기울기. 오른쪽으로 1 갈 때 아래로 내려가는 만큼."""
    found = [(b.right_y - b.left_y) / (b.x1 - b.x0) for b in blobs if b.x1 - b.x0 > 12 * b.thick]
    if len(found) < 3:
        return 0.0
    usual = median(found)
    near = [v for v in found if abs(v - usual) < 0.01]
    return float(np.mean(near)) if len(near) > 0.6 * len(found) else 0.0


def _sharper(gray, slope):
    """글줄로 잰 기울기(slope)가 틀렸으면 고친다. 짧은 글줄만 있는 표에서는 크게 틀리기도 한다.

    바로 세우면 표의 가로선과 글줄이 저마다 한 줄에 모인다. 먹이 뚜렷하게 더 모이는 기울기가 있으면 그것이 맞다.
    """
    step = max(1, max(gray.shape) // 1100)
    ys, xs = np.nonzero(dark_points(gray)[::step, ::step])
    h, w = gray[::step, ::step].shape
    if not 200 < len(ys) < 0.3 * h * w:
        return slope
    xs = xs - w / 2

    def gathered(slope):
        rows = np.bincount(np.rint(ys - slope * xs).astype(int) + w, minlength=h + 2 * w).astype(float)
        return (rows ** 2).sum()

    best = max((n / 1000 for n in range(-35, 36)), key=gathered)
    best = max((best + n / 4000 for n in range(-3, 4)), key=gathered)
    return best if abs(best - slope) > 0.001 and gathered(best) > 1.15 * gathered(slope) else slope


def _straighten(gray, slope):
    """조금 기운 사진을 바로잡는다."""
    h, w = gray.shape
    y = np.arange(h)[:, None] + slope * (np.arange(w)[None] - w / 2)
    x = np.arange(w)[None] - slope * (np.arange(h)[:, None] - h / 2)
    low = np.floor(y).astype(np.int32)
    part = (y - low).astype(np.float32)
    x = np.clip(np.rint(x), 0, w - 1).astype(np.int32)
    a, b = gray[np.clip(low, 0, h - 1), x], gray[np.clip(low + 1, 0, h - 1), x]
    return np.rint(a * (1 - part) + b * part).astype(np.uint8)


# ---------------------------------------------------------------- 짙은 상자

def light_boxes(gray, dpi):
    """고르게 짙은 상자 안의 밝고 어두움을 뒤집은 사진. 흰 글씨도 여느 글자처럼 찾고 읽을 수 있다. 그런 상자가 없으면 gray 그대로."""
    least = round(dpi / 6)  # 12포인트보다 작은 것은 글자다
    dark, paper, out = dark_points(gray), int(np.median(gray)), None
    for runs in _connected(solid_places(dark, max(6, round(dpi / 25)))):
        y, a, b = runs.T
        x0, x1, y0, y1 = int(a.min()), int(b.max()), int(y[0]), int(y[-1]) + 1
        if x1 - x0 < least or y1 - y0 < least:
            continue
        box, ink = gray[y0:y1, x0:x1], dark[y0:y1, x0:x1]
        edges = np.concatenate([ink[2], ink[-3], ink[:, 2], ink[:, -3]])
        ground = box[all_around(ink, 5)]  # 글씨를 뺀 바탕
        if edges.mean() < 0.95 or len(ground) < 0.3 * box.size or ground.std() > 14:  # 사진이나 둥근 도형
            continue
        level = float(np.median(ground))
        if not 0.01 < (box > (level + paper) / 2).mean() < 0.5:  # 글씨가 없다
            continue
        out = gray.copy() if out is None else out
        out[y0:y1, x0:x1] = np.clip(paper + level - box, 0, paper)
        for edge in (np.s_[max(0, y0 - 3):y0, x0:x1], np.s_[y1:y1 + 3, x0:x1], np.s_[y0:y1, max(0, x0 - 3):x0], np.s_[y0:y1, x1:x1 + 3]):
            out[edge] = np.maximum(out[edge], paper)  # 상자의 흐린 가장자리가 선처럼 남지 않게
    return gray if out is None else out


# ---------------------------------------------------------------- 글줄 다듬기

def _merge(strips):
    """한 줄을 끊어 찾은 조각들을 왼쪽부터 잇는다."""
    out = []
    for s in sorted(strips, key=lambda s: s.x0):
        for i, o in enumerate(out):
            size = min(o.size, s.size)
            if abs(o.right_y - s.left_y) < 0.25 * size and max(o.size, s.size) < 1.35 * size \
                    and s.x0 - o.x1 < 0.7 * size:
                share = (o.x1 - o.x0) / (o.x1 - o.x0 + s.x1 - s.x0)
                out[i] = Strip(o.x0, max(o.x1, s.x1), o.left_y, s.right_y, o.size * share + s.size * (1 - share))
                break
        else:
            out.append(s)
    return sorted(out, key=lambda s: s.middle)


def cut_at_rules(strips, art, k):
    """표의 세로선에서 글줄을 자른다."""
    out = []
    for s in strips:
        y, room = s.middle * k, 0.3 * s.size
        at = sorted({round(v.x0 / k) for v in art.v if v.y0 - 1 < y < v.y1 + 1 and v.y1 - v.y0 > 1.3 * s.size * k
                     and s.x0 + room < v.x0 / k < s.x1 - room})
        height = lambda x: s.left_y + (s.right_y - s.left_y) * (x - s.x0) / max(1, s.x1 - s.x0)
        for a, b in zip([s.x0] + at, at + [s.x1]):
            if b - a > room:
                out.append(Strip(a + 2 * (a != s.x0), b - 2 * (b != s.x1), height(a), height(b), s.size))
    return out


def rows_in(gray, s):
    """글줄 하나로 찾은 자리에 줄이 둘 넘게 있으면 그 줄들. 줄 사이에는 먹이 거의 없는 틈이 있고 줄들의 키가 비슷하다."""
    top, x0, x1 = max(0, int(s.middle - 0.75 * s.size)), max(0, int(s.x0)), int(s.x1) + 1
    part = gray[top:int(s.middle + 0.75 * s.size) + 1, x0:x1].astype(np.float32)
    if abs(s.left_y - s.right_y) > 0.1 * s.size or part.shape[0] < 12 or part.shape[1] < 6:
        return []
    paper, (low, high) = float(np.median(part)), np.percentile(part, (1, 99))
    deep = np.abs(part - paper) > 0.4 * max(paper - low, high - paper, 25)
    full = deep.sum(1) >= max(1, 0.03 * part.shape[1])
    edge = np.flatnonzero(np.diff(np.concatenate(([0], full.view(np.int8), [0])))).tolist()
    bands = []
    for a, b in zip(edge[::2], edge[1::2]):
        if bands and a - bands[-1][1] < max(2, 0.025 * s.size):
            bands[-1][1] = b
        else:
            bands.append([a, b])
    tall = max((b - a for a, b in bands), default=0)
    rows = [(a, b) for a, b in bands if a > 0 and b < len(part) and b - a > 0.6 * tall]
    if len(rows) < 2 or not 9 <= tall <= 0.62 * s.size:
        return []
    return [Strip(s.x0, s.x1, top + (a + b) / 2, top + (a + b) / 2, (b - a) * 1.2) for a, b in rows]


# ---------------------------------------------------------------- 놓친 글자

class _Box(NamedTuple):
    x0: int
    y0: int
    x1: int
    y1: int


def add_left_out(gray, strips, art, k):
    """줄 찾기가 놓친 작은 글자들. 가까운 줄이 있으면 그 줄을 늘리고, 없으면 새 줄로 넣는다."""
    if not strips:
        return strips
    usual = median(s.size for s in strips)
    specks = _connected(_stray_ink(gray, strips, art, k))
    if len(specks) > 3000:  # 얼룩진 종이나 사진
        return strips
    walls = [(v.x0 / k, v.y0 / k, v.y1 / k) for v in art.v]
    strips, new = list(strips), []
    for box in _letters(specks, usual):
        i = _beside(box, strips, walls)
        if i is not None:
            s = strips[i]
            strips[i] = s._replace(x0=max(0, min(s.x0, box.x0 - 0.12 * s.size)),
                                   x1=min(gray.shape[1], max(s.x1, box.x1 + 0.12 * s.size)))
        elif box.y1 - box.y0 > 0.3 * usual and box.y1 - box.y0 < 1.6 * usual:
            new.append(_alone(box, strips, gray.shape[1]))
    return sorted(strips + new, key=lambda s: s.middle)


def _stray_ink(gray, strips, art, k):
    """표의 선과 찾은 글줄을 뺀 나머지 먹."""
    ink = gray < float(np.median(gray)) - 70
    for s in art.h + art.v:
        r = s.width / 2 / k + 3
        ink[max(0, int(s.y0 / k - r)):int(s.y1 / k + r) + 1, max(0, int(s.x0 / k - r)):int(s.x1 / k + r) + 1] = False
    for s in strips:
        top, bottom = int(min(s.left_y, s.right_y) - 0.55 * s.size), int(max(s.left_y, s.right_y) + 0.6 * s.size)
        ink[max(0, top):bottom + 1, max(0, int(s.x0)):int(s.x1) + 1] = False
    return ink


def _letters(specks, usual):
    """글자만 한 먹 덩어리들을 왼쪽부터 가까운 것끼리 묶은 상자들. usual은 보통 글자 크기."""
    boxes = []
    for runs in specks:
        y, a, b = runs.T
        box = _Box(int(a.min()), int(y[0]), int(b.max()), int(y[-1]) + 1)
        if (b - a).sum() < 0.012 * usual * usual or max(box.x1 - box.x0, box.y1 - box.y0) > 2.2 * usual:
            continue
        boxes.append(box)
    out = []
    for p in sorted(boxes):
        for i, g in enumerate(out):
            if p.x0 - g.x1 < 0.7 * usual and min(p.y1, g.y1) - max(p.y0, g.y0) > -0.35 * usual \
                    and max(p.y1, g.y1) - min(p.y0, g.y0) < 1.15 * usual:
                out[i] = _Box(min(g.x0, p.x0), min(g.y0, p.y0), max(g.x1, p.x1), max(g.y1, p.y1))
                break
        else:
            out.append(p)
    return out


def _beside(box, strips, walls):
    """상자의 글자를 이어 붙일 가장 가까운 글줄의 번호. 사이에 표의 세로선(walls)이 있으면 잇지 않는다. 없으면 None."""
    best = least = None
    y, tall = (box.y0 + box.y1) / 2, box.y1 - box.y0
    for i, s in enumerate(strips):
        gap = max(s.x0 - box.x1, box.x0 - s.x1)
        end = s.left_y if box.x1 <= s.x0 + s.size else s.right_y
        if gap < 1.3 * s.size and abs(y - end) < 0.5 * s.size and tall < 1.3 * s.size \
                and (box.x1 <= s.x0 + 0.5 * s.size or box.x0 >= s.x1 - 0.5 * s.size) \
                and not any(min(box.x0, s.x1) < x < max(box.x1, s.x0) and top < y < bottom and not s.x0 < x < s.x1
                            for x, top, bottom in walls) and (best is None or gap < least):
            best, least = i, gap
    return best


def _alone(box, strips, width):
    """가까운 글줄이 없는 글자의 새 줄. 글자 크기는 가장 가까운 줄을 따른다."""
    y, tall = (box.y0 + box.y1) / 2, box.y1 - box.y0
    near = min(strips, key=lambda s: abs(s.middle - y) + 0.2 * max(0, s.x0 - box.x1, box.x0 - s.x1)).size
    size = near if 0.55 * near < tall < 1.05 * near else tall * 1.15
    return Strip(max(0, box.x0 - 0.15 * size), min(width, box.x1 + 0.15 * size), y, y, size)
