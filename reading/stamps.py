"""글자 대신 그림 조각으로 찍어 넣은 글자를 찾아 읽는다."""
from difflib import SequenceMatcher

import pymupdf

from model import Style
from reading import scan
from reading.glyphs import Char, ink_of


def find_stamps(page):
    """글자의 일부를 글자 대신 또렷한 그림 조각으로 넣은 자리들.

    'Microsoft Print to PDF'는 숫자와 부호를, 한글(HWP)은 가운뎃점과 낫표를 그렇게 넣기도 한다.
    조각은 한두 가지 색뿐이고, 인쇄기의 해상도로 똑같이 찍혀 있다. 로고나 잘게 나뉜 사진은 색이 많다.
    """
    if not any(_dpi(i) for i in page.get_image_info()):
        return []
    found, colors = {}, {}
    for i in page.get_image_info(xrefs=True):  # 그림의 번호를 알아내는 데는 시간이 걸려 따로 부른다
        dpi, xref = _dpi(i), i["xref"]
        if not dpi:
            continue
        if xref not in colors:
            colors[xref] = _count_colors(page.parent, xref)
        if colors[xref] <= 2:
            box = tuple(pymupdf.Rect(i["bbox"]))
            found.setdefault(round(dpi / 25), []).append((box, _is_letter(i, box, dpi, colors[xref])))
    return [box for same in found.values() for box, sure in same if sure or len(same) >= 3]


def _dpi(info):
    """글자 조각만큼 작고 또렷한 그림이면 그 해상도. 아니면 None."""
    r = pymupdf.Rect(info["bbox"])
    if not (5 < r.height < 48 and r.width > 2):
        return None
    dpi, across = info["height"] / r.height * 72, info["width"] / r.width * 72
    return dpi if dpi > 280 and abs(across - dpi) < 0.08 * dpi else None


def _count_colors(doc, xref):
    try:
        return pymupdf.Pixmap(doc, xref).color_count()
    except Exception:  # 쪽의 내용 속에 바로 적힌 그림은 번호가 없다
        return 2


def _is_letter(info, box, dpi, colors):
    """쪽에 한두 개뿐이어도 글자 조각이라고 믿을 만한가. 두 가지 색으로 된 로고는 투명한 바탕(mask)에 그려져 있다."""
    if min(abs(dpi - d) for d in (300, 600, 1200)) >= 8:
        return False
    return colors == 1 if info.get("has-mask") else box[2] - box[0] < 2 * (box[3] - box[1]) < 60


def read_stamps(page, stamps, raw):
    """그림 조각에 찍힌 글자를 읽어, 진짜 글자 사이의 제자리에 끼울 글자 줄로 돌려준다."""
    real = sorted((c for chars in raw for c in ink_of(chars)), key=lambda c: c.x0)
    out = []
    for line in scan.read(page, page.rect, turn=False).lines:
        before = None  # 바로 앞 낱말에서 만든 글자들
        for word in line.words:
            made, whole = _read_word(word, stamps, real)
            if made and before and whole:  # 낱말과 낱말 사이
                a, b = before[-1], made[0]
                before.append(Char(" ", a.x1, b.y0, word.x0, b.y1, b.base, b.style))
            if made:
                out.append(made)
            before = made
    return out


def _read_word(word, stamps, real):
    """인식한 낱말에서 그림 조각에 찍힌 글자만. (글자들, 낱말의 첫 글자부터인지)"""
    middle, tall = (word.y0 + word.y1) / 2, word.y1 - word.y0
    here = [s for s in stamps if s[1] - 1 < middle < s[3] + 1 and s[0] < word.x1 and word.x0 < s[2]]
    if not here:
        return None, False
    row = [c for c in real if abs(c.cy - middle) < 0.6 * (c.y1 - c.y0)]
    spans = [(x - 0.45 * _wide(c) * tall, x + 0.45 * _wide(c) * tall) for c, x in zip(word.text, word.at)]
    stamped = lambda a, b: any(s[0] - 2 < (a + b) / 2 < s[2] + 2 for s in here)
    keep = [i for i in _missing(word.text, "".join(c.c for c in row if word.x0 - 1 < c.cx < word.x1 + 1))
            if stamped(*spans[i])]
    if not keep:
        return None, False
    if row:
        near = min(row, key=lambda c: abs(c.x0 - word.x0))
        top, bottom, base, style = near.y0, near.y1, near.base, near.style
    else:  # 둘레에 진짜 글자가 없으면 조각의 높이로 어림한다
        _, top, _, bottom = here[0]
        base, style = bottom - 0.27 * (bottom - top), Style(round(0.66 * (bottom - top), 1))
    return [Char(word.text[i], spans[i][0], top, spans[i][1], bottom, base, style) for i in keep], keep[0] == 0


def _wide(c):
    """글자 높이가 1일 때의 어림한 너비."""
    return 1 if "\u2e80" <= c else 0.35 if c in ".,:;'`|!·‘’" else 0.55


def _missing(text, real):
    """인식한 text에서 진짜 글자 real에 없는 글자들의 차례."""
    keep = set(range(len(text)))
    for tag, a, b, c, d in SequenceMatcher(None, text, real, autojunk=False).get_opcodes():
        if tag == "equal" or tag == "replace" and d - c >= b - a:
            keep -= set(range(a, b))
    return sorted(keep)
