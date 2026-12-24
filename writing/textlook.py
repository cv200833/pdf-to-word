"""문서 전체에 통일해서 쓰는 글꼴과 글자 크기, 글자 모양."""
import os
from collections import Counter
from functools import lru_cache

import pymupdf

from letters import solid
from model import Line
from writing import docxml

FONT, FONT_FILE = "Noto Sans KR", "C:/Windows/Fonts/NotoSansKR-VF.ttf"
if not os.path.exists(FONT_FILE):  # 예전 윈도우
    FONT, FONT_FILE = "맑은 고딕", "C:/Windows/Fonts/malgun.ttf"
# 본문, 큰 제목(Heading 1), 작은 제목(Heading 2), 표의 칸. 앞의 셋은 네이버 편집기의 글자 크기 15·24·19에 맞는 크기
BODY, TITLE, HEADING, CELL = 11, 18, 14, 10


@lru_cache(1)
def _font():
    try:
        return pymupdf.Font(fontfile=FONT_FILE)
    except Exception:
        return pymupdf.Font("korea")


@lru_cache(4096)
def _advance(c):
    return _font().glyph_advance(ord(c))


def text_width(s):
    """크기 1일 때의 글 너비."""
    return sum(map(_advance, s))


def body_size(items):
    """글자들의 가운데 크기. 제목이나 각주가 섞여 있어도 본문 크기가 나온다. 크기를 아는 글이 없으면 0."""
    count = Counter()
    for i in items:
        if isinstance(i, Line):
            for r in i.runs:
                if r.style.size:
                    count[round(r.style.size * 2) / 2] += len(solid(r.text))
    half, total = sum(count.values()) / 2, 0
    for size in sorted(count):
        total += count[size]
        if total >= half:
            return size
    return 0


@lru_cache(4096)
def run_look(style, base, plain, heading):
    """글자 모양 XML. base는 원본의 보통 크기, plain은 워드에서의 보통 크기."""
    return docxml.run_props(
        FONT, _size(style.size, base, plain, heading), bold=style.bold or heading, italic=style.italic,
        strike=style.strike, color=style.color, underline=style.underline, shade=style.shade, rise=style.rise)


def _size(size, base, plain, heading):
    """보통 글과 크기가 비슷하면 보통 크기로 통일하고, 눈에 띄게 작거나 큰 글만 다르게 쓴다."""
    ratio = size / base if size else 0  # 그림 속 글을 옮겨 적은 것은 크기가 0이다
    if heading or 0.87 <= ratio < 1.55:
        return plain
    if ratio < 0.87:
        return max(plain - 1.5, 7)
    return min(TITLE, round(plain * ratio * 2) / 2)  # 제목이 아닌 글은 큰 제목보다 커지지 않게
