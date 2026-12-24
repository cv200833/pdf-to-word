"""PDF에 적힌 글자를 저장된 줄 그대로 꺼낸다."""
import re
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache

import pymupdf

from art import rgb
from letters import from_wingdings, is_blank
from model import Style

TEXT_FLAGS = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP


@dataclass(slots=True)
class Char:
    c: str
    x0: float
    y0: float
    x1: float
    y1: float
    base: float  # 기준선
    style: Style

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2


def ink_of(chars):
    """빈칸을 뺀 글자들."""
    return [c for c in chars if not c.c.isspace()]


def upright_blocks(page):
    """쪽을 돌려서 글자가 똑바로 서게 하고 글자들을 읽는다."""
    if page.rotation:
        page.remove_rotation()
    blocks = page.get_text("rawdict", flags=TEXT_FLAGS)["blocks"]
    dirs = Counter()
    for block in blocks:
        for line in block.get("lines", []):
            dirs[tuple(round(v) for v in line["dir"])] += sum(len(s["chars"]) for s in line["spans"])
    angle = {(0, 1): 270, (0, -1): 90, (-1, 0): 180}.get(dirs.most_common(1)[0][0]) if dirs else None
    if angle:
        page.set_rotation(angle)
        page.remove_rotation()
        blocks = page.get_text("rawdict", flags=TEXT_FLAGS)["blocks"]
    return blocks


@lru_cache(4096)
def _style(color, flags, font, size):
    if max(rgb(color)) < 0x38:  # 거의 검은색
        color = None
    bold = bool(flags & 16) or bool(re.search(r"bold|heavy|black|extrab", font, re.I))
    return Style(round(size, 1), bold, bool(flags & 2), color=color)


def stored_lines(page, blocks, outlined):
    """저장된 줄마다의 글자 목록. outlined는 테두리를 그린 글자가 있는 쪽인지."""
    thick = _outlined_spots(page) if outlined else ()
    out = []
    for block in blocks:
        for line in block.get("lines", []):
            chars = [c for span in line["spans"] for c in span_chars(span, thick)]
            if not all(is_blank(c.c) for c in chars):
                out.append(chars)
    return out


def _outlined_spots(page):
    """테두리를 덧칠해 굵게 만든 글자들의 자리."""
    return {(round(c[2][0]), round(c[2][1])) for t in page.get_texttrace() if t["type"] in (1, 2) for c in t["chars"]}


def span_chars(span, thick=()):
    style = _style(span["color"], span["flags"], span["font"], span["size"])
    bold = replace(style, bold=True)
    wingdings = "wingding" in span["font"].lower()
    out = []
    for ch in span["chars"]:
        c, (x, y) = ch["c"], ch["origin"]
        if ch["synthetic"] and c == " ":  # 간격을 보고 지어낸 빈칸은 나중에 직접 판단한다
            continue
        out.append(Char(from_wingdings(c) if wingdings else c, *ch["bbox"], y,
                        bold if thick and (round(x), round(y)) in thick else style))
    return out


def drop_shadows(raw):
    """그림자나 테두리를 내려고 조금씩 비껴 겹쳐 그린 같은 글자를 하나만 남긴다."""
    seen, out = {}, []
    for chars in raw:
        kept = []
        for c in chars:
            if c.c.isspace() or not _is_shadow(c, kept[-1] if kept else None, seen):
                kept.append(c)
        if any(not is_blank(c.c) for c in kept):
            out.append(kept)
    return out


def _is_shadow(c, before, seen):
    """바로 옆에 이미 놓인 같은 글자가 있는가. 없으면 seen에 적어 둔다. before는 줄에서 바로 앞에 남긴 글자."""
    size = max(1, c.style.size)
    row, col = round(c.base / (0.3 * size)), round(c.x0 / (0.3 * size))
    near = min(0.25 * size, 0.45 * (c.x1 - c.x0))  # 'll'이나 '...'처럼 나란한 글자는 남긴다
    if before and before.c == c.c:
        near = min(near, 0.12 * size)
    for i in (col - 1, col, col + 1):
        for j in (row - 1, row, row + 1):
            for x, y in seen.get((c.c, i, j), ()):
                if abs(x - c.x0) < near and abs(y - c.base) < 0.25 * size:
                    return True
    seen.setdefault((c.c, col, row), []).append((c.x0, c.base))
    return False

