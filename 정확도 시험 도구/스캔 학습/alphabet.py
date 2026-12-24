"""글자 인식 모델이 아는 글자 목록과, 정답 글을 그 글자들로만 적는 규칙.

    python alphabet.py               첫 모델이 모르는 글자가 스캔본에 얼마나 나오는지 보여 준다
    python alphabet.py 저장할파일    더할 글자를 새로 골라 적는다. 지금 쓰는 것은 이 폴더의 vocab.json이다

글자 목록은 첫 모델(처음 모델.onnx)의 글자에 vocab.json의 글자를 이은 것이다. 목록을 바꾸면 모델 마지막 층의 크기가 달라져
'학습한 값.pt'를 이어받을 수 없고 처음부터 다시 학습해야 한다. 새로 고를 때는 leads.json(띄어쓰기 학습/download_texts.py)과
scans/train까지 만든 스캔본(make_scans.py train)이 있어야 한다.
"""
import glob
import os
import re
import sys
from collections import Counter
from functools import lru_cache

import onnxruntime

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # workspace.py가 있는 폴더
import workspace  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIRST_MODEL = os.path.join(HERE, "처음 모델.onnx")

# 모양이 거의 같은 글자는 한 가지로만 가르친다
_SAME = str.maketrans({
    **dict.fromkeys("｢˹", "「"), **dict.fromkeys("｣˼", "」"), "≪": "《", "≫": "》",
    **dict.fromkeys("❬〈", "<"), **dict.fromkeys("❭〉", ">"), "〔": "[", "〕": "]",
    **dict.fromkeys("･・ㆍ‧∙⋅", "·"), "⦁": "•", "￭": "▪", **dict.fromkeys("～∼〜", "~"), "＊": "*", "：": ":", "８": "8",
    **dict.fromkeys("–—―‐‑‒−－", "-"), **dict.fromkeys("´`′", "'"), "ʼ": "’", "″": '"',
    **dict.fromkeys("ㅇ◯❍", "○"), "∘": "◦", **dict.fromkeys("☐❏", "□"), **dict.fromkeys("▮∎", "■"),
    **dict.fromkeys("⇒➡➜", "⇨"), "⇩": "↓", "►": "▶", "▵": "△", "▴": "▲", "\xa0": " ", "\t": " "})
_SYMBOLS = "○◦△▲▸▷◇◆■◎◈「」『』【】《》㈜℃㎡㎜㎎㎏㎞㎝㎥⇨☞☎➤★☆ℓ‱⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳▼▽◀◁"  # 보도자료에 많은 기호


@lru_cache(None)
def first_letters():
    """첫 모델의 글자들. 마지막은 빈칸의 자리인데 이름이 비어 있다."""
    return onnxruntime.InferenceSession(FIRST_MODEL).get_modelmeta().custom_metadata_map["character"].split("\n")


def added_letters():
    return workspace.load(os.path.join(HERE, "vocab.json"))["add"]


@lru_cache(None)
def letters():
    """모델의 답 번호마다의 글자. 0번은 글자가 없는 칸이다."""
    return [""] + first_letters()[:-1] + [" "] + added_letters()


@lru_cache(None)
def _known():
    return set(letters())


def label(text):
    """그림에 붙일 정답 글. 모델이 모르는 글자가 있으면 None."""
    text = re.sub(r"\s+", " ", text.replace("...", "…").translate(_SAME)).strip()
    return text if all(c in _known() for c in text) else None


# ---------------------------------------------------------------- 더할 글자 고르기

def is_hanja(c):
    return "\u4e00" <= c <= "\u9fff"


def unknown_in_scans():
    """스캔본의 글에 나오지만 첫 모델이 모르는 글자들 [(글자, 나온 수)]. 글꼴에만 있는 기호는 뺀다."""
    count = Counter()
    for path in glob.glob(f"{workspace.WORK}/scans/*/*.json"):
        if ".ref." not in path:
            count.update("".join(line[4] for page in workspace.load(path) for line in page["lines"]))
    first = set(first_letters())
    return [(c, n) for c, n in count.most_common()
            if c not in first and not c.isspace() and not 0xE000 <= ord(c) < 0xF900 and ord(c) < 0xF0000]


def choose(path):
    """기호와, 보도자료 글에 많은 한자 420자, 스캔본에 나온 한자를 고른다."""
    count = Counter(c for text in workspace.load(f"{workspace.WORK}/leads.json").values() for c in text if is_hanja(c))
    hanja = [c for c, _ in count.most_common(420)]
    hanja += [c for c, _ in unknown_in_scans() if is_hanja(c) and c not in hanja]
    first = set(first_letters())
    add = [c for c in [*_SYMBOLS, *hanja] if c not in first]
    workspace.save({"base": len(first_letters()), "add": add}, path)
    print(f"첫 모델의 글자 {len(first_letters())}개에 {len(add)}개를 더한다: {''.join(add)[:200]}")


def show():
    unknown = unknown_in_scans()
    symbols = [(c, n) for c, n in unknown if not is_hanja(c) and not "\uf900" <= c <= "\ufaff"]
    hanja = [(c, n) for c, n in unknown if is_hanja(c)]
    print("첫 모델의 글자", len(first_letters()), "| 지금 쓰는 글자", len(letters()) - 1)
    print("첫 모델이 모르는 기호", len(symbols), symbols[:140])
    print("첫 모델이 모르는 한자", len(hanja), hanja[:100])


if __name__ == "__main__":
    if len(sys.argv) > 1:
        choose(sys.argv[1])
    else:
        show()
