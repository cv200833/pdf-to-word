"""사진 한 장(스캔한 쪽이나 그림)에서 글자를 읽는다.

글줄의 자리를 찾고(strips), 표의 선을 찾아 지우고(rules), 글줄마다 글자를 읽는다(networks의 모델).
윈도우의 글자 인식 기능에 기대지 않으므로 어느 PC에서나 똑같이 읽는다.
"""
import re
from dataclasses import dataclass
from itertools import groupby
from statistics import median
from typing import NamedTuple

import numpy as np

from art import Art
from ocr import networks, rules
from ocr.networks import CASUAL, FORMAL, STEP, TALL
from ocr.strips import Strip, add_left_out, cut_at_rules, find_strips, rows_in

TIGHT = 1.20  # 글자를 자를 때의 높이. 글자 키의 몇 배인가
NARROW = 0.65  # 글줄의 높이를 재지 못하면 이만큼 좁혀서 다시 본다
KEEP = 60  # 읽은 사진을 이만큼 기억해 두고, 같은 사진은 다시 읽지 않는다
_seen = {}

_DOUBT = 0.95  # 확률이 이보다 낮은 글자가 있으면 헷갈린 줄이다
_ALONE = re.compile(r"\(?[%℃‰]\)?|[⇨⇒➔➜➡→←⇦⇩⇧↓↑↔]+")  # 글자나 숫자 없이도 뜻이 있는 것: 표의 단위와 화살표
_LAUGHS = re.compile("[ㅋㅎㅠㅜ]")
# recognize.onnx는 웃음과 울음을 거의 배우지 못해 모양이 비슷한 다른 글자로, 그것도 자신 있게 읽는다
_LIKE_LAUGHS = re.compile("크크|흥흥|(?<![A-Za-z])TT(?![A-Za-z])|ㅜㅜ|[ㅋㅎㅠ]")


class Letter(NamedTuple):
    char: str
    sure: float  # 0~1
    x: float  # 가운데 자리


class Word(NamedTuple):
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    at: tuple  # 글자마다의 가운데 자리
    sure: tuple = ()  # 글자마다의 확률


@dataclass
class OcrLine:
    size: float  # 글자 크기
    text: str
    sure: float  # 0~1
    words: list


@dataclass
class Sheet:
    """읽은 사진 한 장. 기억해 두고 다시 쓰므로 고치지 않는다.

    lines의 자리는 바로 세우고 기울기를 바로잡은 사진의 칸이고, art의 자리는 포인트다.
    """
    width: int
    height: int
    lines: list
    angle: int  # 바로 세우려고 돌린 각도
    art: Art  # 사진에서 찾은 표의 선
    dark_art: Art | None  # 짙게 칠한 칸의 가장자리까지 넣어 찾은 선. 짙은 칸이 없으면 None
    slope: float  # 바로잡은 기울기. 오른쪽으로 1 갈 때 아래로 내려가는 만큼


class _Reading(NamedTuple):
    gray: np.ndarray
    strips: list
    letters: list  # 글줄마다의 글자들
    art: Art
    dark_art: Art | None
    slope: float


def read(gray, turn, dpi):
    """회색조 사진에서 글줄을 읽는다. turn이 거짓이면 돌려 보지 않는다."""
    key = hash(gray.tobytes()), gray.shape, turn, dpi
    if key not in _seen:
        sheet = _read(gray, turn, dpi)
        if len(_seen) >= KEEP:
            _seen.clear()
        _seen[key] = sheet
    return _seen[key]


def _read(gray, turn, dpi):
    found = find_strips(gray, dpi)
    angle, sure, reading = 0, 0, None
    if not (turn and found.lying):
        reading = _read_upright(found, dpi)
        sure = _sureness(reading.strips, reading.letters)
    if turn and sure < 0.8 and (found.lying or found.strips):  # 옆으로 눕거나 거꾸로 놓인 쪽
        angle, better = _best_turn(gray, dpi, found.lying, sure)
        if better or not reading:
            reading = _read_upright(better or found, dpi)
    lines = [l for l in map(_to_line, reading.strips, reading.letters) if l]
    usual = median([l.size for l in lines for _ in l.text] or [1])
    height, width = reading.gray.shape
    good = [l for l in lines if _believable(l, usual)]
    return Sheet(width, height, good, angle, reading.art, reading.dark_art, reading.slope)


def _read_upright(found, dpi):
    k = 72 / dpi
    art = rules.find(found.gray, dpi)
    strips = add_left_out(found.plain, cut_at_rules(found.strips, art, k), art, k)
    clean = rules.erase(found.plain, art, k)
    strips, letters = _split_rows(clean, *_read_strips(clean, strips))
    letters = [_trim(l) for l in letters]
    return _Reading(found.gray, strips, letters, art, rules.find_around_dark(found.gray, dpi), found.slope)


def _read_strips(gray, rough):
    """글줄의 높이를 재서 읽는다. (바로잡은 글줄들, 글줄마다의 글자들)

    높이를 재지 못한 줄은 좁게도 읽어 보고, 헷갈린 글자가 있는 줄은 조금 넓게 잘라 한 번 더 읽어서 더 확실한 쪽을 쓴다.
    그래도 헷갈리는 줄과 웃음이나 울음을 잘못 읽은 듯한 줄은 말투를 더 배운 모델로도 읽어 본다. 처음부터 그 모델로 읽으면
    공문서의 숫자와 부호를 더 틀린다.
    """
    fitted = [_fit(gray, s) for s in rough]
    strips = [f or s for f, s in zip(fitted, rough)]
    out = _recognize(gray, strips)
    again = [i for i, letters in enumerate(out) if not fitted[i] or _doubtful(letters)]
    others = [strips[i]._replace(size=(1.15 if fitted[i] else NARROW) * strips[i].size) for i in again]
    for i, other, letters in zip(again, others, _recognize(gray, others)):
        if _ink(letters) and (not _ink(out[i]) or _trust(letters) > _trust(out[i])):
            out[i] = letters
            if not fitted[i]:
                strips[i] = other
    again = [i for i, letters in enumerate(out) if _doubtful(letters) or _LIKE_LAUGHS.search(_text(letters))]
    for i, letters in zip(again, _recognize(gray, [strips[i] for i in again], CASUAL)):
        if _LAUGHS.search(_text(letters)) and _trust(letters) > -0.3:
            out[i] = letters
        elif _ink(letters) and _trust(letters) > _trust(out[i]):  # 이 모델은 무늬도 자신 있게 읽으므로 확률의 평균은 처음 것에 맞춘다
            first, second = (sum(_ink(l)) / len(_ink(l)) for l in (out[i], letters))
            out[i] = [l._replace(sure=min(1.0, l.sure * first / second)) for l in letters]
    return strips, out


def _split_rows(gray, strips, letters):
    """위아래로 붙은 줄들을 한 줄로 찾았으면 나누어 읽는다. 줄마다 더 또렷하게 읽힐 때만 나눈다. 큰 글자 하나도 획 사이가 비어 있다."""
    parts = [rows_in(gray, s) for s in strips]
    read = iter(_read_strips(gray, [p for rows in parts for p in rows])[1])
    out = []
    for strip, whole, rows in zip(strips, letters, parts):
        new = [(row, next(read)) for row in rows]
        clearer = new and all(_ink(l) for _, l in new) and (not _ink(whole) or min(_trust(l) for _, l in new) > _trust(whole))
        out += new if clearer else [(strip, whole)]
    out.sort(key=lambda pair: pair[0].middle)
    return [s for s, _ in out], [l for _, l in out]


def _trim(letters):
    """또렷한 몇 글자의 양옆에서 흐린 글자를 뗀다. 좁은 칸에서는 빈 곳이나 점선을 글자로 읽기도 한다."""
    ink = [i for i, l in enumerate(letters) if l.char != " "]
    clear = [i for i in ink if letters[i].sure > _DOUBT]
    if not 1 <= len(clear) <= 4 or any(letters[i].sure >= 0.5 for i in ink if i not in clear):
        return letters
    if any(clear[0] < i < clear[-1] for i in ink if i not in clear):
        return letters
    return letters[clear[0]:clear[-1] + 1]


def _best_turn(gray, dpi, lying, sure):
    """sure보다 더 확실하게 읽히는 (각도, 찾은 글줄). 없으면 (0, None). 누운 쪽은 눕힐 수 있는 두 방향만 본다."""
    angle, best = 0, None
    for a in ((90, 270) if lying else (180, 90, 270)):
        other = find_strips(np.ascontiguousarray(np.rot90(gray, -a // 90)), dpi)
        if other.lying:
            continue
        strips = [other.strips[i] for i in _longest(other.strips)]
        s = _sureness(strips, _recognize(other.plain, strips))
        if s > sure + 0.1:
            sure, angle, best = s, a, other
    return angle, best


def read_line(gray):
    """한 줄만 찍힌 사진을 읽는다. (글, 확률)"""
    h, w = gray.shape
    letters, = _recognize(gray, [Strip(0, w, h / 2, h / 2, 0.8 * h)])
    ink = _ink(letters)
    return _text(letters).strip(), sum(ink) / len(ink) if ink else 0


# ---------------------------------------------------------------- 글자 읽기

def _columns(gray, strip):
    """글줄이 차지하는 세로 칸들의 처음과 끝."""
    return max(0, int(strip.x0)), min(gray.shape[1], int(np.ceil(strip.x1)))


def _along(gray, strip, above, below):
    """기운 글줄을 따라, 가운데에서 위로 above칸 아래로 below칸까지 펴서 오려 낸 그림."""
    a, b = _columns(gray, strip)
    middle, rows = np.linspace(strip.left_y, strip.right_y, b - a), np.arange(-above, below + 1)
    return gray[np.clip(np.rint(middle[None] + rows[:, None]).astype(int), 0, gray.shape[0] - 1), np.arange(a, b)[None]]


def _fit(gray, strip):
    """글자의 실제 위아래 끝을 재서 글줄의 자리와 크기를 바로잡는다. 옆줄이나 그림과 맞닿아 잴 수 없으면 None.

    숫자나 영문만 있는 줄은 두께로 어림한 크기가 많이 틀린다.
    """
    a, b = _columns(gray, strip)
    if b - a < 3:
        return strip
    for thick in (strip.size, NARROW * strip.size):  # 옆줄까지 보았으면 좁혀서 한 번 더 본다
        r, top, bottom = _ink_span(gray, strip._replace(size=thick))
        if top != 0 and bottom != 2 * r:
            break
    else:
        return None
    if top is None or bottom - top + 1 < 0.3 * thick:  # 줄표만 있다
        return strip
    size = (bottom - top + 1) * TIGHT / 1.14
    move = (top + bottom) / 2 - r - 0.03 * size
    return Strip(strip.x0, strip.x1, strip.left_y + move, strip.right_y + move, size)


def _ink_span(gray, strip):
    """글줄 가운데에서 위아래로 r칸씩 보았을 때 (r, 글자가 시작하는 줄, 끝나는 줄). 글자가 없으면 줄이 None."""
    r = int(round(0.8 * strip.size))
    part = _along(gray, strip, r, r).astype(np.float32)
    core = part[r // 2:-(r // 2) or None]
    paper = float(np.median(core))
    low, high = np.percentile(core, (1, 99))
    deep = np.abs(part - paper) > 0.4 * max(paper - low, high - paper, 25)
    count = deep.sum(1)
    count[deep.mean(1) > 0.85] = 0  # 밑줄이나 표의 선
    full = count >= max(1, 0.004 * part.shape[1])
    inside = np.flatnonzero(full[r - r // 3:r + r // 3 + 1])
    if not len(inside):
        return r, None, None
    top = bottom = r - r // 3 + int(inside[len(inside) // 2])
    gap = max(1, round(0.14 * strip.size))  # 받침처럼 조금 떨어진 획도 한 글자다
    while top > 0 and full[max(0, top - gap):top].any():
        top -= 1
    while bottom < 2 * r and full[bottom + 1:bottom + 1 + gap].any():
        bottom += 1
    return r, top, bottom


def _crop(gray, strip):
    """모델에 넣을 글줄의 그림. 너무 작으면 None."""
    # 글줄 가운데에서. 더한 값 1.14와 차이의 절반 0.03을 _fit과 _to_line에서도 쓴다. 함께 바꾼다
    above, below = 0.54 * strip.size, 0.60 * strip.size
    y0, y1 = sorted((strip.left_y, strip.right_y))
    if y1 - y0 > 0.12 * strip.size:  # 혼자 기운 줄
        part = _along(gray, strip, int(round(above)), int(round(below)))
    else:
        a, b = _columns(gray, strip)
        top, bottom = int(round(y0 - above)), int(round(y1 + below))
        part = gray[max(0, top):min(gray.shape[0], bottom + 1), a:b]
    h, w = part.shape
    return None if h < 4 or w < 3 else networks.resize(part, TALL, max(16, round(w * TALL / h)))


def _recognize(gray, strips, model=FORMAL):
    """글줄마다 읽은 글자들."""
    crops = [_crop(gray, s) for s in strips]
    out = [[] for _ in strips]
    for batch in _batches(crops):
        for i, odds in zip(batch, networks.letter_odds([crops[i] for i in batch], model)):
            a, b = _columns(gray, strips[i])
            wide = crops[i].shape[1]
            step = (b - a) / wide * STEP  # 읽기 결과 한 칸이 사진에서 차지하는 너비
            out[i] = [Letter(c, sure, a + (t + 0.5) * step) for c, sure, t in _decode(odds) if t < wide / STEP + 1]
    return out


def _batches(crops):
    """너비가 비슷한 그림끼리 여섯 개까지 묶은 번호들. 함께 넣는 그림이 바뀌면 빈자리의 너비가 달라져 답도 달라진다."""
    order = sorted((i for i, c in enumerate(crops) if c is not None), key=lambda i: crops[i].shape[1])
    while order:
        batch = [i for i in order[:6] if crops[i].shape[1] <= 1.15 * crops[order[0]].shape[1] + 16]
        yield batch
        order = order[len(batch):]


def _decode(odds):
    """칸마다의 확률을 글자들로. 같은 번호가 이어지는 칸들이 글자 하나다. x는 아직 칸 번호다."""
    alphabet, best = networks.alphabet(), odds.argmax(1)
    out, t = [], 0
    while t < len(best):
        k, start = best[t], t
        while t < len(best) and best[t] == k:
            t += 1
        if k:
            out.append(Letter(alphabet[k], float(odds[start:t, k].max()), (start + t - 1) / 2))
    return out


def _text(letters):
    return "".join(l.char for l in letters)


def _doubtful(letters):
    return min(_ink(letters), default=1) < _DOUBT


def _ink(letters):
    """빈칸이 아닌 글자들의 확률."""
    return [l.sure for l in letters if l.char != " "]


def _trust(letters):
    ink = _ink(letters)
    return sum(np.log(max(1e-6, s)) for s in ink) / max(1, len(ink))


def _longest(strips):
    """가장 긴 글줄 여섯 개의 번호."""
    return sorted(range(len(strips)), key=lambda i: strips[i].x0 - strips[i].x1)[:6]


def _sureness(strips, letters):
    """긴 줄 몇 개의 확률 평균. 거꾸로 놓였는지 알아보는 데 쓴다. 몇 자뿐이면 모두 또렷할 때만 믿는다."""
    ink = [s for i in _longest(strips) for s in _ink(letters[i])]
    return sum(ink) / len(ink) if len(ink) >= 4 or min(ink, default=0) > 0.9 else 0


# ---------------------------------------------------------------- 글줄로 묶기

def _to_line(strip, letters):
    """읽은 글자들을 낱말로 묶는다. 글자가 없으면 None."""
    chars, ink = [l.char for l in letters], _ink(letters)
    if not ink:
        return None
    size = strip.size * 1.14 / TIGHT / _height(chars)  # 자를 때의 높이에서 글자의 키로, 다시 글자 크기로
    y = strip.middle + 0.03 * size
    top, bottom = y - 0.46 * size, y + 0.50 * size
    words = []
    for blank, part in groupby(letters, key=lambda l: l.char == " "):
        if not blank:
            part = list(part)
            x0 = max(strip.x0, part[0].x - size * _wide(part[0].char) / 2)
            x1 = max(x0 + 1, min(strip.x1, part[-1].x + size * _wide(part[-1].char) / 2))
            words.append(Word(x0, top, x1, bottom, "".join(l.char for l in part), tuple(l.x for l in part),
                              tuple(l.sure for l in part)))
    return OcrLine(size, " ".join(w.text for w in words), sum(ink) / len(ink), words)


def _height(chars):
    """글자 크기가 1일 때의 키. 한글과 줄 아래로 내려오는 글자는 0.92, 숫자와 대문자는 0.72."""
    if any("\u2e80" <= c or c in "()[]{}|gjpqy" for c in chars):
        return 0.92
    return 0.72 if any(c.isalnum() for c in chars) else 0.9


def _wide(c):
    """글자 크기가 1일 때의 어림한 너비."""
    return 0.95 if "\u2e80" <= c else 0.3 if c in ".,:;'`|!·‘’“”()[]" else 0.55


def _believable(line, usual):
    """무늬나 그림을 글자로 잘못 읽은 줄이 아닌가. 짧은 줄일수록 확실해야 한다. usual은 쪽의 보통 글자 크기."""
    text = line.text.replace(" ", "")
    if not any(c.isalnum() for c in text):
        if line.sure > 0.9 and _ALONE.fullmatch(text):
            return True
        return text in "-–―" and line.sure > 0.9 \
            or line.sure > 0.95 and len(set(text)) == 1 and text[0] in "○●□■△▲▽▼◇◆☆★※√∨✓→"
    if line.size < 0.66 * usual and line.sure < 0.95:  # 로고에 딸린 깨알 같은 글씨
        return False
    return line.sure > (0.9 if len(text) == 1 else 0.82 if len(text) == 2 else 0.72 if len(text) <= 8 else 0.6)
