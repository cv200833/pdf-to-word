"""스캔한 표의 칸에 깔린 색을 사진에서 잰다.

종이도 누렇거나 한쪽이 그늘지므로, 자리마다 종이의 색을 어림한 다음 그것보다 얼마나 짙은지로 칸의 색을 정한다.
"""
from dataclasses import replace
from statistics import median
from typing import NamedTuple

import numpy as np
import pymupdf

from art import from_rgb, light, rgb

BLOCK = 20  # 종이의 색을 재는 토막의 크기(포인트)
FAINT = 9  # 종이와 이만큼도 다르지 않으면(0~255) 색이 없는 칸이다
STAIN = 4.5  # 종이에 얼룩이 있으면 얼룩진 정도의 이만큼은 짙어야 회색 칸으로 본다


class _Photo(NamedTuple):
    colors: np.ndarray  # 점마다의 (빨강, 초록, 파랑)
    k: float  # 1포인트가 몇 점인가
    slope: float  # 글을 읽을 때 바로잡은 기울기


def paint(page, cells, slope):
    """칸마다 깔린 색(shade)을 적고, 짙은 칸의 흰 글자를 흰색으로 바꾼다. slope는 사진이 기운 정도."""
    photo = _shoot(page, slope)
    paper, rough = _paper(photo.colors, max(4, round(BLOCK * photo.k)))
    for c, color in zip(cells, _even([_shade(photo, paper, rough, c.box) for c in cells])):
        c.shade = color
        if color is not None and light(color) < 190 and _is_ink_light(photo, c.box):
            for run in (r for line in c.items for r in line.runs):
                run.style = replace(run.style, color=0xFFFFFF)


def _shoot(page, slope):
    k = min(2, 3000 / max(page.rect.width, page.rect.height))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(k, k), colorspace=pymupdf.csRGB, alpha=False)
    colors = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :3 * pix.width]
    return _Photo(colors.reshape(pix.height, pix.width, 3), k, slope)


# ---------------------------------------------------------------- 종이의 색

def _paper(colors, step):
    """(자리마다의 종이 색을 주는 함수, 종이가 얼룩진 정도)."""
    h, w = colors.shape[0] // step, colors.shape[1] // step
    if h < 3 or w < 3:
        return lambda x, y: np.full((len(x), 3), 255.0), 0
    blocks = colors[:h * step, :w * step].reshape(h, step, w, step, 3).transpose(0, 2, 1, 3, 4).reshape(h * w, -1, 3)
    usual = np.median(blocks, axis=1)  # 글이 있어도 토막의 절반을 넘게 덮지는 않는다
    y, x = (v.ravel() * step + step / 2 for v in np.mgrid[0:h, 0:w])
    terms = lambda x, y: np.stack([np.ones(len(x)), x / colors.shape[1], y / colors.shape[0],
                                   (x / colors.shape[1]) ** 2, (y / colors.shape[0]) ** 2], axis=1)
    bright, all_terms = usual.mean(1), terms(x, y)
    keep = bright >= np.percentile(bright, 50)
    for _ in range(8):  # 종이보다 짙은 토막(칸의 색, 사진)을 빼면서 다시 어림한다
        fit = np.linalg.lstsq(all_terms[keep], usual[keep], rcond=None)[0]
        off = bright - (all_terms @ fit).mean(1)
        spread = min(8, max(3, 2 * np.median(np.abs(off[keep]))))
        near = (off > -spread) & (off < 2 * spread)  # 칸의 색은 종이보다 짙으므로 짙은 쪽을 더 엄하게 뺀다
        if near.sum() < 20:
            break
        keep = near
    above = off[(off > 0) & (off < 30)]  # 얼룩은 종이를 밝게도 어둡게도 하지만 칸의 색은 밝게 하지 않는다
    rough = float(np.percentile(above, 60)) if len(above) else 0
    return lambda x, y: np.clip(terms(x, y) @ fit, 40, 255), rough


# ---------------------------------------------------------------- 칸의 색

def _inside(photo, box):
    """칸 안쪽 점들의 (색, 가로 자리, 세로 자리). 테두리는 뺀다."""
    x0, y0, x1, y1 = box
    edge = min(2.5, 0.2 * (x1 - x0), 0.2 * (y1 - y0))
    h, w = photo.colors.shape[:2]
    across, down = (np.arange((a + edge) * photo.k, (b - edge) * photo.k) for a, b in ((x0, x1), (y0, y1)))
    x, y = np.meshgrid(across, down)
    x, y = x.ravel(), y.ravel()
    x, y = x - photo.slope * (y - h / 2), y + photo.slope * (x - w / 2)  # 바로잡은 자리에서 사진 속의 자리로
    x, y = np.clip(np.rint(x), 0, w - 1).astype(int), np.clip(np.rint(y), 0, h - 1).astype(int)
    return photo.colors[y, x].astype(np.float32), x, y


def _shade(photo, paper, rough, box):
    colors, x, y = _inside(photo, box)
    if len(colors) < 30:
        return None
    seen = np.minimum(255, 255 * colors / paper(x, y))
    usual = np.median(seen, axis=0)
    if not _is_flat(seen, usual, 0.45):  # 글자가 빽빽한 작은 칸이면 밝은 쪽 절반이 바탕이다
        bright = seen.mean(1)
        usual = np.median(seen[bright >= np.median(bright)], axis=0)
        if not _is_flat(seen, usual, 0.35):  # 고르게 칠한 것이 아니라 사진이다
            return None
    if 255 - usual.mean() < max(FAINT, STAIN * rough) and max(usual) - min(usual) < FAINT:
        return None
    return from_rgb(*(int(round(v)) for v in usual))


def _is_flat(seen, usual, share):
    """점들 가운데 share보다 많은 몫이 usual과 비슷한 색인가."""
    return (np.abs(seen - usual).max(1) < 24).mean() > share


def _is_ink_light(photo, box):
    """칸의 글자가 바탕보다 밝은가."""
    colors = _inside(photo, box)[0].mean(1)
    dark, usual, bright = np.percentile(colors, (3, 50, 97))
    return bright - usual > max(35, usual - dark)


def _even(shades):
    """같은 색으로 칠한 칸도 사진에서는 조금씩 다르다. 비슷한 것끼리 묶어 하나로 맞춘다."""
    groups = []  # [(칸 번호, 색)]
    for i, s in enumerate(shades):
        if s is None:
            continue
        near = next((g for g in groups if max(abs(a - b) for a, b in zip(rgb(s), rgb(g[0][1]))) < 14), None)
        if near:
            near.append((i, s))
        else:
            groups.append([(i, s)])
    out = list(shades)
    for g in groups:
        color = from_rgb(*(int(median(rgb(s)[n] for _, s in g)) for n in range(3)))
        for i, _ in g:
            out[i] = color
    return out
