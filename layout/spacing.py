"""줄이 바뀐 자리가 띄어 쓸 곳인지 판단하는 작은 모델.

앞뒤 글자의 조합마다 점수를 매겨 더하고(점수표), 앞뒤 여덟 글자씩을 보는 작은 신경망의 점수를 보탠다.
둘 다(spacing.bin) 공개된 한국어 글과 보도자료로 학습했고, 문서의 다른 곳에서 같은 말을 어떻게 썼는지도 함께 본다.
"""
import io
import lzma
import math
from functools import lru_cache
from typing import NamedTuple

import numpy as np

import bundled

NEAR = 8  # 앞뒤로 보는 글자 수
known = ""  # 지금 바꾸는 문서의 글. mark_snug는 learn보다 먼저 불려서 그때는 비어 있다

# 점수표의 자리를 정하는 해시. 학습할 때('정확도 시험 도구/띄어쓰기 학습/features.py')와 한 글자도 다르면 안 된다
_BITS = 22
_MASK = (1 << 64) - 1
_PRIME = 0x9E3779B97F4A7C15
# (앞에서 볼 글자 수, 뒤에서 볼 글자 수)
_PAIRS = ((1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (0, 1), (0, 2), (0, 3), (0, 4), (0, 5),
          (1, 1), (1, 2), (2, 1), (2, 2), (1, 3), (3, 1), (2, 3), (3, 2), (3, 3), (4, 2), (2, 4), (4, 4))


class _Model(NamedTuple):
    table: memoryview  # 점수표. 0.25가 1
    vocab: dict  # 글자 번호 -> 신경망이 아는 번호
    e: np.ndarray  # 글자마다의 벡터
    a: np.ndarray  # 첫째 층과 그 치우침
    a0: np.ndarray
    b: np.ndarray  # 둘째 층
    b0: np.ndarray
    o: np.ndarray  # 마지막 층
    o0: float


@lru_cache(1)
def _model():
    with open(bundled.path("layout/spacing.bin"), "rb") as f:
        data = np.load(io.BytesIO(lzma.decompress(f.read())))
    full = lambda name: data[name] * data[name + ".s"][:, None]  # 줄마다 배율을 따로 두고 한 바이트로 줄여 둔 값
    vocab = {int(c): i for i, c in enumerate(data["vocab"], 2)}
    vocab.update({1: 1, 65: vocab.get(65, 2), 48: vocab.get(48, 2)})
    return _Model(memoryview(data["table"].tobytes()).cast("b"), vocab, full("e.weight"),
                  full("a.weight"), data["a.bias"], full("b.weight"), data["b.bias"],
                  full("o.weight")[0], float(data["o.bias"][0]))


def learn(text):
    """지금 바꾸는 문서의 글. 같은 말을 다른 곳에서 어떻게 썼는지 찾아보는 데 쓴다."""
    global known
    known = text[:100000]
    _seen.cache_clear()


def score(before, after):
    """0보다 크면 띄어 쓴다."""
    m = _model()
    left, right = _side(before[:-41:-1].lstrip()), _side(after[:40].lstrip())
    s = sum(m.table[i] for i in _slots(left, right)) * 0.25 + _guess(m, left, right)
    if known:
        s += _usage(before.split()[-1][-3:], after.split()[0][:3])
    return s


def _usage(a, b):
    """앞 낱말의 끝 a와 뒤 낱말의 처음 b를 문서의 다른 곳에서는 띄어 썼는지(+) 붙여 썼는지(-)."""
    for n in (3, 2):
        x, y = a[-n:], b[:n]
        if len(x) + len(y) >= 3:
            apart, joined = _seen(x, y)
            if apart or joined:
                return 2 * (math.log1p(apart) - math.log1p(joined))
    return 0


@lru_cache(20000)
def _seen(x, y):
    return known.count(f"{x} {y}"), known.count(x + y)


def _side(text):
    """이웃한 여덟 글자의 (글자 번호, 그 글자와 앞 글자 사이가 떨어져 있는지)."""
    out, gap = [], 0
    for c in text:
        if c.isspace():
            gap = 1
        else:
            out.append((_code(c), gap))
            gap = 0
            if len(out) == NEAR:
                return out
    return (out + [(1, 1)] + [(1, 0)] * 7)[:NEAR]  # 모자라면 글의 끝이라는 표시(1)로 채운다


def _code(c):
    """글자 번호. 숫자끼리, 영문자끼리, 한자끼리는 구별하지 않는다."""
    n = ord(c)
    if 48 <= n <= 57:
        return 48
    if 65 <= n <= 90 or 97 <= n <= 122:
        return 65
    return 0x4E00 if 0x4E00 <= n <= 0x9FFF else n


def _guess(m, left, right):
    """신경망의 점수."""
    ids = [m.vocab.get(c, 0) * 2 + (gap if i else 0) for side in (left, right) for i, (c, gap) in enumerate(side)]
    x = np.maximum(0, m.a @ m.e[ids].ravel() + m.a0)
    return float(m.o @ np.maximum(0, m.b @ x + m.b0) + m.o0)


# ---------------------------------------------------------------- 점수표의 자리

def _slots(left, right):
    """이 자리의 글자 조합들이 점수표에서 차지하는 칸 번호."""
    lh, rh = _prefixes(left, 1, 1), _prefixes(right, 0, 2)
    (lw, ll), (rw, rl) = _word(left, 3), _word(right, 4)
    mixed = [lh[i] * 31 + rh[j] * 1000003 for i, j in _PAIRS]
    mixed += [lw, rw, lw * 31 + rw, ll * 16 + rl, lw * 31 + rl, rw * 31 + ll,
              lw * 31 + rh[1], rw * 31 + lh[1], lw * 31 + rh[2], rw * 31 + lh[2]]
    return [_slot(h, n) for n, h in enumerate(mixed, 1)]


def _prefixes(side, first, plus):
    """경계에서 가까운 0글자, 1글자, 2글자…의 해시."""
    out = [0]
    for i, (c, gap) in enumerate(side):
        out.append(((out[-1] ^ (c * 2 + (gap if i else first))) * _PRIME + plus) & _MASK)
    return out


def _word(side, plus):
    """경계에 닿은 낱말의 (해시, 글자 수)."""
    h = n = 0
    for i, (c, gap) in enumerate(side):
        if i and gap:
            break
        h, n = ((h ^ c) * _PRIME + plus) & _MASK, n + 1
    return h, n


def _slot(h, n):
    h = (h + n * 7919) * _PRIME & _MASK
    h ^= h >> 29
    return (h * 0xBF58476D1CE4E5B9 & _MASK) >> 64 - _BITS
