"""글줄을 어떤 높이로 잘라야 잘 읽는지 잰다. ocr/photo.py의 TIGHT(글자 키의 몇 배로 자르는가)를 정할 때 쓴다.

    python score_crops.py     먼저 make_scans.py로 스캔본을 만들어 둔다

프로그램이 스캔본(dev)에서 찾은 글줄과 원본의 글줄을 짝지은 뒤, 자르는 높이마다 읽어서 틀린 글자를 센다. 줄을 못 찾은 것은 세지
않는다. 지금 높이로 틀리게 읽은 글줄은 작업 폴더의 results/crops.json에 적힌다.
"""
import os
import re
import sys
from collections import Counter

import pymupdf
from rapidfuzz.distance import Levenshtein

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # workspace.py가 있는 폴더
import workspace  # noqa: E402

import alphabet  # noqa: E402
import make_scans  # noqa: E402
from ocr import photo, rules, strips  # noqa: E402
from reading import scan  # noqa: E402

DPI = 200
NOW = photo.TIGHT
HEIGHTS = {"맞추지 않음": None, **{t: t for t in sorted({NOW, 1.15, 1.25, 1.35, 1.45, 1.6})}}


def _bare(text):
    return "".join((alphabet.label(text) or "").split())


def _score(path):
    """({높이: 센 값들}, 지금 높이로 틀리게 읽은 (정답, 읽은 글)들)"""
    truth, k = workspace.load(path[:-len(".pdf")] + ".json"), 72 / DPI
    counts, wrong = {name: Counter() for name in HEIGHTS}, []
    for page, lines in zip(pymupdf.open(path), truth):
        found = strips.find_strips(scan.gray(page, page.rect, DPI), DPI)
        art = rules.find(found.gray, DPI)
        mine = strips.add_left_out(found.gray, strips.cut_at_rules(found.strips, art, k), art, k)
        pairs = _pairs(mine, lines["lines"], k)
        for name, tight in HEIGHTS.items():
            photo.TIGHT = tight or NOW
            cut = [tight and photo._fit(found.gray, s) or s for s, _ in pairs]  # 높이를 재지 못한 줄은 그대로 자른다
            for letters, (_, text) in zip(photo._recognize(found.gray, cut), pairs):
                read = "".join(l.char for l in letters if l.char != " ")
                digits, right = re.sub(r"\D", "", read), re.sub(r"\D", "", text)
                counts[name].update({"틀림": Levenshtein.distance(read, text), "글자": len(text),
                                     "숫자틀림": Levenshtein.distance(digits, right), "숫자": len(right)})
                if tight == NOW and read != text:
                    wrong.append((text[:40], read[:40]))
        photo.TIGHT = NOW
    return counts, wrong


def _pairs(mine, lines, k):
    """프로그램이 찾은 글줄과 원본 글줄의 짝 [(글줄, 정답 글)]. 높이와 양끝이 모두 맞는 것만."""
    out = []
    for x0, y0, x1, y1, text in lines:
        tall = y1 - y0
        near = [s for s in mine if abs(s.middle * k - (y0 + y1) / 2) < 0.35 * tall
                and min(s.x1 * k, x1) - max(s.x0 * k, x0) > 0]
        fits = len(near) == 1 and abs(near[0].x0 * k - x0) < 0.6 * tall and abs(near[0].x1 * k - x1) < 0.6 * tall
        if fits and _bare(text):
            out.append((near[0], _bare(text)))
    return out


def main():
    scans = make_scans.scans("dev")
    if not scans:
        sys.exit("스캔본이 없습니다. 먼저 make_scans.py를 하세요")
    total, wrong = {name: Counter() for name in HEIGHTS}, []
    for counts, some in workspace.spread(_score, scans):
        wrong += some
        for name, count in counts.items():
            total[name].update(count)
    for name, count in total.items():
        print(f"{name}{' (지금)' if name == NOW else ''}: {dict(count)}")
    workspace.save(wrong, workspace.place("results", "crops.json"))
    for pair in wrong[:25]:
        print("  ", *pair, sep=" | ")


if __name__ == "__main__":
    main()
