"""ONNX 모델 하나가 검사용 글줄을 얼마나 틀리게 읽는지 잰다. 학습하고, 합치고(fold), 줄일(quantize) 때마다 견준다.

    python score_model.py 모델.onnx [너비배율…]     배율을 적으면 그림을 그만큼 옆으로 늘이거나 줄여서도 재 본다

모델만 재므로 빠르다. 프로그램 전체의 정확도는 score_scans.py로 잰다.
"""
import os
import re
import sys

import numpy as np
import onnxruntime
from PIL import Image
from rapidfuzz.distance import Levenshtein

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # workspace.py가 있는 폴더
import workspace  # noqa: E402

import line_pictures  # noqa: E402

PARTS = 8


def _score(job):
    """(틀린 글자, 글자, 틀린 숫자, 숫자). 검사용 글줄의 part번째부터 여덟에 하나씩."""
    path, stretch, part = job
    options = onnxruntime.SessionOptions()
    options.log_severity_level = 4
    options.intra_op_num_threads = 1
    model = onnxruntime.InferenceSession(path, options)
    letters = [""] + model.get_modelmeta().custom_metadata_map["character"].split("\n")
    total = np.zeros(4, int)
    for picture, text in line_pictures.check_lines()[0][:3494][part::PARTS]:
        wide = max(16, round(picture.shape[1] * stretch / 8) * 8)
        x = np.asarray(Image.fromarray(picture).resize((wide, 48), Image.BILINEAR)).astype(np.float32) / 127.5 - 1
        best = model.run(None, {"x": np.repeat(x[None, None], 3, 1)})[0][0].argmax(1)
        read = "".join(letters[k] for i, k in enumerate(best) if k and (i == 0 or best[i - 1] != k))
        for i, drop in enumerate((r"\s", r"\D")):  # 빈칸을 뺀 글자, 숫자만
            a, b = re.sub(drop, "", read), re.sub(drop, "", text)
            total[2 * i:2 * i + 2] += Levenshtein.distance(a, b), len(b)
    return total


def main(path, stretches):
    line_pictures.check_lines()  # 여러 프로세스가 함께 만들지 않게 먼저 만들어 둔다
    for stretch in stretches:
        wrong, letters, wrong_digits, digits = sum(workspace.spread(_score, [(path, stretch, i) for i in range(PARTS)]))
        print(f"너비 {stretch}배: 틀린 글자 {wrong}/{letters} = {100 * wrong / letters:.3f}%, "
              f"틀린 숫자 {wrong_digits}/{digits} = {100 * wrong_digits / max(1, digits):.3f}%", flush=True)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], [float(v) for v in sys.argv[2:]] or [1.0])
