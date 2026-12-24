"""저장된 글자 조각을 눈에 보이는 줄로 맞춘다."""
import re
from collections import Counter
from statistics import median

from reading.glyphs import Char, drop_shadows, ink_of, stored_lines
from letters import is_blank, is_hangul
from reading.stamps import read_stamps


def raw_lines(page, blocks, outlined, stamps=()):
    """줄마다의 글자(Char) 목록. 줄마다 보이는 글자가 적어도 하나 있다. 글자를 빼는 단계를 더하면 빈 줄도 함께 뺀다.

    outlined는 테두리를 그린 글자가 있는 쪽인지, stamps는 글자를 찍어 둔 그림 조각들.
    """
    raw = drop_shadows(stored_lines(page, blocks, outlined))
    if stamps:
        raw += read_stamps(page, stamps, raw)
    spaced = _made_by_word(page, raw)  # 아래에서 글자를 고치기 전에 센다
    _align_marks(raw)
    _circle_numbers(raw)
    return [_fill_spaces(chars, spaced) for chars in _rejoin(_untangle(raw), spaced)]


def _made_by_word(page, raw):
    """워드가 만든 쪽인가. 워드는 띄어쓰기를 모두 빈칸 글자로 넣고, 한글과 숫자·부호 사이를 저절로 조금 벌린다.
    한글(HWP) 등은 띄어 쓴 자리를 간격만 벌려 두기도 한다."""
    maker = " ".join(str((page.parent.metadata or {}).get(k)) for k in ("producer", "creator"))
    if re.search(r"hancom|hwp", maker, re.I):
        return False
    count = Counter(c.c.isspace() for chars in raw for c in chars)
    if count[True] <= 0.05 * count[False]:
        return False
    if re.search(r"Word", maker):
        return True
    gaps = Counter(is_hangul(a.c) and is_hangul(b.c) for chars in raw for a, b in _touching(chars)
                   if 0.13 * a.style.size < b.x0 - a.x1 < a.style.size)
    return gaps[True] < 0.1 * gaps[False] or not gaps[True]


def _touching(chars):
    """사이에 빈칸 글자 없이 이웃한 두 글자들."""
    return [(a, b) for a, b in zip(chars, chars[1:]) if not a.c.isspace() and not b.c.isspace()]


def _space_between(a, b):
    return Char(" ", a.x1, a.y0, b.x0, a.y1, a.base, a.style)


# ---------------------------------------------------------------- 어긋난 글자

_LOOSE = ",.･·・ㆍ:;()[]'\"‘’“”~/「」『』-"


def _align_marks(raw):
    """다른 글꼴로 따로 놓인 쉼표·가운뎃점·괄호는 기준선이 어긋나 있기도 하다. 놓인 자리의 글줄에 맞춘다."""
    inks = [ink_of(chars) for chars in raw]
    lines = [ink for ink in inks if len(ink) >= 4 and any(c.c.isalnum() for c in ink)]
    for chars, marks in zip(raw, inks):
        if 1 <= len(marks) <= 3 and all(c.c in _LOOSE for c in marks):
            base = _base_around(marks, lines)
            if base is not None:
                for c in chars:
                    c.base = base


def _base_around(marks, lines):
    """marks가 끼어든 글줄의 기준선. 끼어든 글줄이 없거나 이미 기준선이 맞는 글줄이 있으면 None."""
    size, first = max(c.style.size for c in marks), marks[0]
    off = lambda l: abs(l[0].base - first.base)
    near = [l for l in lines if 0.15 * size < off(l) < 0.6 * size and l[0].x0 - size < first.x0
            and marks[-1].x1 < max(c.x1 for c in l) + size
            and not any(o.x0 + 0.2 * size < c.cx < o.x1 - 0.2 * size for o in l for c in marks)]
    if not near or any(off(l) <= 0.15 * size and l[0].x0 - size < first.x0 < l[-1].x1 + size for l in lines):
        return None
    return min(near, key=off)[0].base


def _circle_numbers(raw):
    """숫자를 두른 동그라미를 ⑩ 같은 글자로 바꾼다."""
    rings = [(chars, c) for chars in raw for c in chars if c.c in "◯○"]
    if len(rings) >= 200:
        return
    for chars, ring in rings:
        inside = _digits_in(ring, raw)
        number = "".join(c.c for _, c in sorted(inside, key=lambda i: i[1].x0))
        if number and len(number) <= 2 and 1 <= int(number) <= 50:
            inside[0][1].c = _circled(int(number))
            for other, c in inside[1:] + [(chars, ring)]:
                other[:] = [o for o in other if o is not c]
    raw[:] = [chars for chars in raw if chars]


def _digits_in(ring, raw):
    """동그라미 안에 놓인 숫자들과 그 숫자가 든 줄. 저장된 차례대로. 동그라미가 훨씬 크면 글 뒤에 깔린 무늬다."""
    return [(chars, c) for chars in raw for c in chars if c is not ring and c.c.isdecimal()
            and ring.x0 < c.cx < ring.x1 and ring.y0 < c.cy < ring.y1 and ring.style.size < 3 * c.style.size]


def _circled(n):
    """1~50을 두른 글자. 유니코드에서 세 곳에 나뉘어 있다."""
    return chr(0x2460 + n - 1 if n <= 20 else 0x3251 + n - 21 if n <= 35 else 0x32B1 + n - 36)


# ---------------------------------------------------------------- 조각 맞추기

def _by_height(raw):
    """기준선이 거의 같은 조각끼리 묶어 위에서부터 늘어놓는다."""
    rows = []
    for chars in sorted(raw, key=lambda cs: cs[0].base):
        if rows:
            above, first = rows[-1][-1][0], chars[0]
            if first.base - above.base < 0.25 * min(first.style.size, above.style.size):
                rows[-1].append(chars)
                continue
        rows.append([chars])
    return rows


def _untangle(raw):
    """글꼴마다 따로 저장되어 서로 끼어든 조각들을 놓인 순서대로 다시 늘어놓는다. '(건축:저소득)'의 괄호와 쌍점이 한 조각인 PDF가 있다."""
    out = []
    for row in _by_height(raw):
        for pieces in _overlapping(row):
            out += pieces if len(pieces) == 1 else _split_wide(_in_place(pieces))
    return [chars for chars in out if not all(is_blank(c.c) for c in chars)]


def _overlapping(row):
    """가로로 겹치는 조각끼리 묶는다."""
    groups, end = [], 0
    for chars in sorted(row, key=lambda cs: min(c.x0 for c in cs)):
        ink = ink_of(chars) or chars
        left, right = min(c.x0 for c in ink), max(c.x1 for c in ink)
        if groups and left < end - 0.3 * ink[0].style.size:
            groups[-1].append(chars)
            end = max(end, right)
        else:
            groups.append([chars])
            end = right
    return groups


def _in_place(pieces):
    """겹친 조각들의 글자를 가로 자리 순서로. 다른 조각의 글자가 놓인 자리의 빈칸은 진짜 띄어쓰기가 아니라서 뺀다."""
    chars = sorted((c for p in pieces for c in p), key=lambda c: c.cx)
    ink = ink_of(chars)
    return [c for c in chars if not c.c.isspace() or not any(o.x0 < c.cx < o.x1 for o in ink)]


def _split_wide(chars):
    """글자 하나보다 넓게 벌어진 자리에서 나눈다."""
    out = [[]]
    for c in chars:
        if out[-1] and c.x0 - out[-1][-1].x1 > 1.1 * c.style.size and not c.c.isspace():
            out.append([])
        out[-1].append(c)
    return out


def _rejoin(raw, spaced):
    """같은 높이에 바로 이어지는 조각들을 한 줄로 붙인다. 조각난 채로 두면 단이 나뉜 것처럼 보인다."""
    out = []
    for row in _by_height(raw):
        joined = []
        for chars in sorted(row, key=lambda cs: cs[0].x0):
            size = max(c.style.size for c in chars)
            if joined and -0.35 * size < chars[0].x0 - joined[-1][-1].x1 < 1.1 * size:
                a, b = joined[-1][-1], chars[0]
                if b.x0 - a.x1 > _piece_gap(a.c, b.c, spaced) * size and not a.c.isspace() and not b.c.isspace():
                    joined[-1].append(_space_between(a, b))
                joined[-1].extend(chars)
            else:
                joined.append(list(chars))
        out += joined
    return out


# ---------------------------------------------------------------- 띄어쓰기

def _piece_gap(a, b, spaced):
    """조각 사이를 띄어쓰기로 볼 가장 좁은 간격(글자 크기의 배수)."""
    if not spaced:
        return 0.15
    return 0.6 if a.isascii() != b.isascii() else 0.25


def _char_gap(a, b, spaced):
    """한 조각 안에서 띄어쓰기로 볼 가장 좁은 간격(글자 크기의 배수)."""
    if spaced:  # 워드는 한글과 숫자 사이나 문장 부호 옆을 저절로 벌린다. 진짜 띄어쓰기는 빈칸 글자로 들어 있다
        return 0.9
    return 0.15 if a.isascii() and b.isascii() else 0.13


def _fill_spaces(chars, spaced):
    """띄어쓰기 글자 없이 간격만 벌려 둔 PDF(한글에서 만든 것 등)에 빈칸을 채운다."""
    gaps = [b.x0 - a.x1 for a, b in _touching(chars)]
    if len(gaps) < 2:
        return chars
    usual, size = max(0, median(gaps)), median([c.style.size for c in chars])
    if len(gaps) >= 6 and usual > 0.12 * size:  # 글자 사이를 고르게 벌린 줄에서는 그만큼 벌어진 것은 빈칸이 아니다
        chars = _without_narrow_spaces(chars, usual + 0.15 * size)
    out = [chars[0]]
    for a, b in zip(chars, chars[1:]):
        if not a.c.isspace() and not b.c.isspace() and b.x0 - a.x1 > usual + _char_gap(a.c, b.c, spaced) * b.style.size:
            out.append(_space_between(a, b))
        out.append(b)
    return out


def _without_narrow_spaces(chars, least):
    """양옆 글자의 간격이 least보다 좁은 빈칸을 뺀다."""
    def narrow(i):
        return chars[i].c.isspace() and 0 < i < len(chars) - 1 and not chars[i - 1].c.isspace() \
            and not chars[i + 1].c.isspace() and chars[i + 1].x0 - chars[i - 1].x1 < least
    return [c for i, c in enumerate(chars) if not narrow(i)]
