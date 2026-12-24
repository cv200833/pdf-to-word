"""학습한 띄어쓰기 모델을 한 바이트짜리 값으로 줄여 프로그램이 읽는 파일로 만든다.

    python pack.py 학습한값.npz 저장할파일

학습한 값은 작업 폴더의 spacing/trained.npz에 있다. 프로그램의 모델을 바꾸려면 저장할파일에 프로그램의 layout/spacing.bin을
적는다. 바꾸기 전에 다른 곳에 만들어 두고 정확도부터 재는 것이 좋다.
"""
import io
import lzma
import sys

import numpy as np


def pack(trained):
    w = trained["w"]
    w = np.where(np.abs(w) < 0.3, 0, w)  # 아주 작은 점수는 0으로 하여 잘 줄어들게 한다
    out = {"table": np.clip(np.round(w / 0.25), -127, 127).astype(np.int8), "vocab": trained["vocab"].astype(np.uint16)}
    for name in trained.files:
        if name in ("w", "vocab"):
            continue
        a = trained[name]
        if a.ndim == 1:
            out[name] = a.astype(np.float32)
        else:  # 줄마다 배율을 따로 둔다
            scale = np.abs(a).max(axis=1, keepdims=True) / 127 + 1e-9
            out[name], out[name + ".s"] = np.round(a / scale).astype(np.int8), scale[:, 0].astype(np.float32)
    file = io.BytesIO()
    np.savez(file, **out)
    return lzma.compress(file.getvalue(), preset=9 | lzma.PRESET_EXTREME)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    data = pack(np.load(sys.argv[1]))
    with open(sys.argv[2], "wb") as f:
        f.write(data)
    print(f"{sys.argv[2]} {len(data) / 1e6:.1f}MB")
