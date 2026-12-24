"""글을 띄어쓰기 모델이 보는 숫자로 바꾼다. 프로그램의 layout/spacing.py가 한 자리씩 하는 계산을 수만 자리에서 한꺼번에 한다.

    python features.py     프로그램의 계산과 똑같은지 확인한다

둘이 조금이라도 다르면 학습한 점수가 엉뚱한 칸에 들어간다. 그래서 상수를 프로그램에서 가져다 쓰고, 학습을 시작할 때마다 확인한다.
"""
import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # workspace.py가 있는 폴더
import workspace  # noqa: E402

from layout import spacing  # noqa: E402

NEAR, BITS, PAIRS = spacing.NEAR, spacing._BITS, spacing._PAIRS
PRIME = np.uint64(spacing._PRIME)
END = 1  # 글의 처음과 끝을 채우는 글자 번호


def prepare(texts):
    """글들을 이어 (빈칸을 뺀 글자 번호들, 그 글자 뒤에 빈칸이 있는지)로. 글과 글 사이는 END로 채운다.

    프로그램과 다른 곳이 하나 있다. 프로그램은 글의 마지막 글자와 끝 표시 사이가 떨어져 있다고 보는데 여기서는 붙어 있다.
    지금의 spacing.bin이 이렇게 학습한 것이라 그대로 두었다. 새로 학습할 때 맞추려면 아래 이음매를 " " + END 여덟 개 + " "로
    바꾸고 check()의 '끝 근처' 조건을 뺀다.
    """
    a = _codes(("\x01" * NEAR + " ").join([""] + texts + [""]))
    at = np.flatnonzero(a != 32)
    return a[at], np.append(np.diff(at) > 1, False).astype(np.int64)


def _codes(s):
    """글자 번호들. 숫자끼리, 영문자끼리, 한자끼리는 구별하지 않는다."""
    a = np.frombuffer(s.encode("utf-32-le"), np.uint32).astype(np.int64).copy()
    a[(a >= 48) & (a <= 57)] = 48
    a[((a >= 65) & (a <= 90)) | ((a >= 97) & (a <= 122))] = 65
    a[(a >= 0x4E00) & (a <= 0x9FFF)] = 0x4E00
    return a


def places(c):
    """배울 자리들: 한글이 닿아 있고 글의 끝이 아닌 두 글자 사이. k는 k번째와 k+1번째 글자의 사이다."""
    hangul = (c >= 0xAC00) & (c <= 0xD7A3)
    ok = np.zeros(len(c), bool)
    ok[8:-9] = (hangul[8:-9] | hangul[9:-8]) & (c[8:-9] > END) & (c[9:-8] > END)
    return np.flatnonzero(ok)


def slots(c, gap, k):
    """k 자리마다의 글자 조합들이 점수표에서 차지하는 칸 번호 [자리, 조합]."""
    u = np.uint64
    with np.errstate(over="ignore"):  # 64비트를 넘는 자리는 버리는 것이 해시의 계산법이다
        left = [(c[k] * 2 + 1).astype(u)] + [(c[k - i] * 2 + gap[k - i]).astype(u) for i in range(1, NEAR)]
        right = [(c[k + 1] * 2).astype(u)] + [(c[k + 1 + i] * 2 + gap[k + i]).astype(u) for i in range(1, NEAR)]
        lh, rh = _prefixes(left, 1), _prefixes(right, 2)
        lw, ll = _word([c[k - i] for i in range(NEAR)], [gap[k - i] for i in range(NEAR)], 3)
        rw, rl = _word([c[k + 1 + i] for i in range(NEAR)], [gap[k + i] for i in range(NEAR)], 4)
        mixed = [lh[i] * u(31) + rh[j] * u(1000003) for i, j in PAIRS]
        mixed += [lw, rw, lw * u(31) + rw, (ll * 16 + rl).astype(u),
                  lw * u(31) + rl.astype(u), rw * u(31) + ll.astype(u),
                  lw * u(31) + rh[1], rw * u(31) + lh[1], lw * u(31) + rh[2], rw * u(31) + lh[2]]
        return np.stack([_slot(h, n) for n, h in enumerate(mixed, 1)], 1)


def _prefixes(side, plus):
    """경계에서 가까운 0글자, 1글자, 2글자…의 해시."""
    out = [np.zeros(len(side[0]), np.uint64)]
    for x in side:
        out.append((out[-1] ^ x) * PRIME + np.uint64(plus))
    return out


def _word(chars, gaps, plus):
    """경계에 닿은 낱말의 (해시, 글자 수)."""
    h, n = np.zeros(len(chars[0]), np.uint64), np.zeros(len(chars[0]), np.int64)
    inside = np.ones(len(chars[0]), bool)
    for i, (c, gap) in enumerate(zip(chars, gaps)):
        if i:
            inside = inside & (gap == 0)
        h = np.where(inside, (h ^ c.astype(np.uint64)) * PRIME + np.uint64(plus), h)
        n += inside
    return h, n


def _slot(h, n):
    u = np.uint64
    h = (h + u(n * 7919)) * PRIME
    h = (h ^ (h >> u(29))) * u(0xBF58476D1CE4E5B9)
    return (h >> u(64 - BITS)).astype(np.int64)


def window(c, gap, k, vocab):
    """신경망에 넣는 값: 왼쪽 여덟 글자와 오른쪽 여덟 글자의 번호 × 2 + 앞 글자와 떨어져 있는지."""
    v = vocab[np.minimum(c, 0xFFFF)]
    left = [v[k] * 2] + [v[k - i] * 2 + gap[k - i] for i in range(1, NEAR)]
    right = [v[k + 1] * 2] + [v[k + 1 + i] * 2 + gap[k + i] for i in range(1, NEAR)]
    return np.stack(left + right, 1)


# ---------------------------------------------------------------- 프로그램과 견주기

SAMPLES = ["정부는 디지털 전환을 가속화하기 위하여 공공 데이터의 개방 범위를 확대하고 2024년 3월 15일까지 추진한다.",
           "담당 부서는 A4용지 10장 이내로 서류를 내야 한다(문의: 02-1234-5678).", "금년도 예산案을 國會에 냈다. 끝",
           "ㅇ 'R&D' 예산 1,234억 원을 「지방자치법」 제3조에 따라 나눈다", "가 나 다라마바사아자차카타파하 갸냐댜"]


def check():
    """프로그램의 계산과 다르면 멈춘다. 견준 자리의 수."""
    c, gap = prepare(SAMPLES)
    k = places(c)
    table = np.arange(65536) % 5000  # 아무 글자 번호표
    ours, ours_window, same = slots(c, gap, k), window(c, gap, k, table), 0
    # 프로그램은 글을 받는다. 자리마다 앞뒤의 글을 되살려 넣는다
    back = [chr(x) + (" " if g else "") for x, g in zip(c, gap)]
    for row, near, i in zip(ours, ours_window, k):
        before = "".join(back[max(0, i - 40):i + 1]).split("\x01")[-1]
        after = "".join(back[i + 1:i + 41]).split("\x01")[0]
        if len("".join(after.split())) < NEAR:  # 끝 근처는 다르다(prepare의 설명)
            continue
        left, right = spacing._side(before[:-41:-1].lstrip()), spacing._side(after[:40].lstrip())
        ids = [table[x] * 2 + (g if n else 0) for side in (left, right) for n, (x, g) in enumerate(side)]
        if list(row) != spacing._slots(left, right) or list(near) != ids:
            sys.exit(f"띄어쓰기 특징이 {workspace.PROGRAM}의 layout/spacing.py와 다릅니다: {before[-10:]!r} | {after[:10]!r}")
        same += 1
    return same


if __name__ == "__main__":
    print(f"{check()}자리에서 프로그램과 같다")
