"""스캔한 쪽의 사진에서 표의 선을 찾고 지운다.

세로줄은 사진을 눕혀서(.T) 가로줄과 똑같이 찾는다. 사진의 자리는 칸(점)이고 찾은 선의 자리는 포인트다. k는 사진 한 칸의 포인트.
"""
from typing import NamedTuple

import numpy as np

from art import Art, stroke


class _View(NamedTuple):
    """한 방향으로 본 사진. 이 안에서 선은 늘 가로로 놓여 있다."""
    across: bool  # 가로줄을 찾는가. 아니면 눕힌 사진이다
    dark: np.ndarray  # 뚜렷하게 어두운 점
    depth: np.ndarray  # 가로로 고르게 본 어두운 정도
    noise: float


def find(gray, dpi):
    """dpi 해상도로 찍은 쪽의 사진에서 표의 선을 찾는다. 글자를 읽을 때 지울 선들이다."""
    return _find(gray, dark_points(gray), dpi)


def find_around_dark(gray, dpi):
    """짙게 칠한 칸의 가장자리와 그 안의 선까지 찾는다. 짙은 칸이 없으면 None.

    그림이나 로고의 짙은 무늬도 선으로 잡히므로 글자를 읽을 때 지우는 데는 쓰지 않는다.
    """
    dark = dark_points(gray)
    solid = solid_places(dark, max(8, round(dpi / 12)))
    return _find(gray, dark & ~all_around(solid, 5), dpi) if solid.any() else None


def dark_points(gray):
    """종이보다 뚜렷하게 어두운 점."""
    return gray < min(170, int(np.median(gray)) - 40)


def _find(gray, dark, dpi):
    k = 72 / dpi
    level, upright = _View(True, dark, *_depth(gray)), _View(False, dark.T, *_depth(gray.T))
    art = Art(h=_rules(level, round(60 * dpi / 150), k), v=_rules(upright, round(45 * dpi / 150), k))
    for _ in range(2):  # 가로줄이 늘어나면 세로줄이 새로 닿을 곳이 생긴다
        _reach(art.h, art.v, level, k)
        _reach(art.v, art.h, upright, k)
    # 표의 선은 다른 방향의 선과 만난다. 글자 획이 우연히 이어진 것은 버린다
    h = [s for s in art.h if s.x1 - s.x0 > 100 or any(_meet(s, t) for t in art.v)]
    v = [s for s in art.v if sum(_meet(s, t) for t in art.h) >= 2]
    return Art(h=h, v=v)


def solid_places(dark, n):
    """가로세로 n칸 넘게 짙게 칠해진 곳. 글자의 획은 이보다 가늘다."""
    whole = all_around(dark, n)
    return _count_around(whole, n) > 0


def all_around(mask, n):
    """둘레 n×n칸이 모두 참인 곳."""
    return _count_around(mask, n) == n * n


def _count_around(mask, n):
    """둘레 n×n칸에 든 참의 수."""
    before, after = n // 2, n - n // 2
    total = np.cumsum(np.cumsum(np.pad(mask, ((before + 1, after - 1), (before + 1, after - 1))), 0, np.int32), 1)
    return total[n:, n:] - total[:-n, n:] - total[n:, :-n] + total[:-n, :-n]


def _meet(s, t):
    return t.x0 - 4 <= s.x1 and s.x0 <= t.x1 + 4 and t.y0 - 4 <= s.y1 and s.y0 <= t.y1 + 4


def _depth(gray):
    """가로로 고르게 본 어두운 정도와 잡음의 크기.

    흐린 선과 점선은 한 점씩 보면 안 보이고 가로로 고르게 이어진 것을 보아야 드러난다.
    """
    a = gray.astype(np.float32)
    h, w = a.shape
    if h < 20 or w < 20:
        return np.zeros((h, w), np.float32), 0.0
    total = np.cumsum(np.pad(a, ((1, 0), (0, 0))), axis=0)
    side = (total[3:] - total[:-3]) / 3  # side[i]는 i~i+2줄의 평균
    deep = np.zeros((h, w), np.float32)
    deep[6:h - 6] = np.minimum(side[:h - 12], side[10:h - 2]) - a[6:h - 6]  # 위아래로 4~6줄 떨어진 바탕과의 차이
    deep = np.clip(deep, -40, 40)
    deep[1:-1] = np.maximum(np.maximum(deep[:-2], deep[1:-1]), deep[2:]) * 0.5 + deep[1:-1] * 0.5
    run = np.cumsum(np.pad(deep, ((0, 0), (8, 7)), mode="edge"), axis=1)
    mean = np.empty_like(deep)  # 가로 15칸의 평균
    mean[:, 0] = run[:, 14] / 15
    mean[:, 1:] = (run[:, 15:15 + w - 1] - run[:, :w - 1]) / 15
    noise = float(np.median(np.abs(mean[::7, ::7]))) * 1.5
    return mean, noise


def _rules(view, need, k):
    """need칸 넘게 이어진 선들."""
    out = []
    for a, b, top, bottom in _long_runs(view.dark | (view.depth > max(9.0, 5 * view.noise)), need):
        if _is_rule(view.dark, a, b, top, bottom):
            thick = max(0.5, min(2, (bottom - top + 1) * k))
            out.append(stroke(view.across, (top + bottom + 1) / 2 * k, a * k, b * k, thick, 0))
    return out


def _long_runs(img, need):
    """가로로 need칸 넘게 이어진 어두운 부분을 [시작, 끝, 위, 아래]로."""
    total = np.cumsum(np.pad(img, ((0, 0), (1, 0))), axis=1, dtype=np.int32)
    hit = total[:, need:] - total[:, :-need] >= 0.97 * need
    open_, done = [], []  # 바로 윗줄까지 이어지던 것과 끝난 것
    for y in np.flatnonzero(hit.any(axis=1)):
        edge = np.flatnonzero(np.diff(np.concatenate(([0], hit[y].view(np.int8), [0]))))
        for a, b in zip(edge[::2], edge[1::2] + need - 1):
            for run in open_:
                if run[3] >= y - 2 and a <= run[1] + 6 and b >= run[0] - 6:
                    run[:] = min(run[0], a), max(run[1], b), run[2], y
                    break
            else:
                open_.append([a, b, y, y])
        done += [r for r in open_ if r[3] < y - 2]
        open_ = [r for r in open_ if r[3] >= y - 2]
    return [r for r in done + open_ if r[3] - r[2] < max(12, 0.03 * (r[1] - r[0]))]


def _is_rule(dark, a, b, top, bottom):
    """흐릿하게 이어진 것이 정말 선인가. 위아래로 쌓인 글자의 획은 바로 옆에 다른 획이 있고, 선은 양옆이 비어 있다."""
    if dark[top:bottom + 1, a:b].any(axis=0).mean() > 0.93:
        return True
    return _empty(dark[max(0, top - 9):max(0, top - 3), a:b]) and _empty(dark[bottom + 4:bottom + 10, a:b])


def _empty(side):
    return side.size == 0 or side.any(axis=0).mean() < 0.15


def _reach(strokes, others, view, k):
    """흐려서 일부만 잡힌 선을 자취를 따라 다음 선(others)까지 잇는다."""
    crossing = [o.along(not view.across) for o in others]
    for s in strokes:
        at, a, b = s.along(view.across)
        row = int(round(at / k))
        walls = sorted(x for x, lo, hi in crossing if lo - 4 <= at <= hi + 4)
        for wall in [w for w in walls if w > b + 4]:
            if not _traced(view, row, b / k, wall / k):
                break
            b = wall
        for wall in [w for w in walls[::-1] if w < a - 4]:
            if not _traced(view, row, wall / k, a / k):
                break
            a = wall
        if view.across:
            s.x0, s.x1 = a, b
        else:
            s.y0, s.y1 = a, b


def _traced(view, row, a, b):
    """row줄의 a칸부터 b칸까지 흐린 자취가 이어지는가."""
    a, b = int(a) + 4, int(b) - 3
    if b <= a:
        return True
    faint = view.depth[max(0, row - 3):row + 4, a:b].max(axis=0) > max(3.0, 2 * view.noise)
    return faint.mean() > 0.9 and _empty(view.dark[max(0, row - 11):max(0, row - 4), a:b]) \
        and _empty(view.dark[row + 5:row + 12, a:b])


def erase(gray, art, k):
    """표의 선을 지운 사진. 글자에 붙어 보이는 선이 크기를 재고 읽는 데 끼어들지 않게 한다."""
    out = gray.copy()
    for view, strokes, across in ((out, art.h, True), (out.T, art.v, False)):  # out.T에 적으면 out이 바뀐다
        for s in strokes:
            at, a, b = s.along(across)
            r = int(np.ceil(s.width / 2 / k)) + 2
            row, a, b = int(round(at / k)), max(0, int(a / k) - 2), int(b / k) + 3
            top, bottom = row - r, row + r
            if top < 2 or bottom > view.shape[0] - 3:
                continue
            up, down = view[top - 2:top, a:b].max(axis=0), view[bottom + 1:bottom + 3, a:b].max(axis=0)
            view[top:bottom + 1, a:b] = np.maximum(view[top:bottom + 1, a:b], np.minimum(up, down))
    return out
