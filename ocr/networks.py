"""글자 인식 모델 셋. detect.onnx는 글줄의 자리를 찾고, recognize.onnx는 글줄의 글자를 읽는다.
casual.onnx는 recognize.onnx에 커뮤니티 글의 말투(ㅋㅋ, ㅠㅠ)를 더 가르친 것이다. 글자 목록은 둘이 같다.

크기와 값을 모델에 맞추는 일은 여기서, 글줄을 자르는 일은 photo._crop이 한다. 점 하나만 달라져도 읽은 글이 달라질 수 있다.
"""
from functools import lru_cache

import numpy as np

import bundled

LONG = 1280  # 글줄을 찾을 때 쪽의 긴 변
TALL = 48  # 글자를 읽을 때 글줄 그림의 높이
STEP = 8  # 글자 읽기 결과 한 칸의 너비
FORMAL, CASUAL = "recognize.onnx", "casual.onnx"  # 글자를 읽는 모델들


@lru_cache(None)
def _session(name):
    import onnxruntime  # 큰 부품이라 사진을 읽을 때에야 부른다
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1  # 여러 프로세스가 함께 돌기 때문에 하나씩만 쓴다
    options.log_severity_level = 3
    options.enable_mem_pattern = False
    if name == "detect.onnx":  # 쪽 전체를 다루어 메모리를 많이 쓴다. 다 쓰면 돌려준다
        options.enable_cpu_mem_arena = False
    return onnxruntime.InferenceSession(bundled.path("ocr/" + name), options, providers=["CPUExecutionProvider"])


@lru_cache(None)
def alphabet():
    """번호마다의 글자. 0번은 글자가 없는 칸이다."""
    return [""] + _session(FORMAL).get_modelmeta().custom_metadata_map["character"].split("\n")


def line_map(gray):
    """글줄일 가능성(0~1)의 지도와, 지도 한 칸이 사진에서 차지하는 너비와 높이."""
    h, w = gray.shape
    k = min(LONG / max(h, w), 2.0)
    tall, wide = max(32, round(h * k / 32) * 32), max(32, round(w * k / 32) * 32)
    a = resize(gray, tall, wide) / 255
    x = np.stack([(a - m) / d for m, d in ((.485, .229), (.456, .224), (.406, .225))])[None].astype(np.float32)
    return _session("detect.onnx").run(None, {"x": x})[0][0, 0], w / wide, h / tall


def letter_odds(crops, model=FORMAL):
    """높이를 TALL로 맞춘 글줄 그림들을 한꺼번에 넣어, 그림마다 [칸, 글자]의 확률을 얻는다."""
    wide = -(-max(c.shape[1] for c in crops) // STEP) * STEP
    x = np.zeros((len(crops), 3, TALL, wide), np.float32)  # 남는 자리는 0(중간 회색)
    for k, crop in enumerate(crops):
        x[k, :, :, :crop.shape[1]] = crop / 127.5 - 1
    return _session(model).run(None, {"x": x})[0]


def resize(a, h, w):
    """2차원 사진의 크기를 매끄럽게 바꾼다. 값은 반올림하지 않는다."""
    return np.clip(_resize_rows(_resize_rows(a.astype(np.float32), h).T, w).T, 0, 255)


def _resize_rows(a, n):
    """세제곱 보간. 줄일 때는 그만큼 넓게 보아 획이 끊기지 않게 한다."""
    m = a.shape[0]
    if n == m:
        return a
    wide = max(1.0, m / n)
    at = (np.arange(n) + 0.5) * m / n - 0.5
    taps = np.arange(int(np.ceil(2 * wide)) * 2 + 1)
    index = np.floor(at - 2 * wide).astype(int)[:, None] + taps + 1
    d = np.abs(index - at[:, None]) / wide
    weight = np.where(d < 1, 1.5 * d ** 3 - 2.5 * d ** 2 + 1,
                      np.where(d < 2, -0.5 * d ** 3 + 2.5 * d ** 2 - 4 * d + 2, 0))
    weight = (weight / weight.sum(1, keepdims=True)).astype(np.float32)
    index = np.clip(index, 0, m - 1)
    out = a[index[:, 0]] * weight[:, :1]
    for t in taps[1:]:
        out += a[index[:, t]] * weight[:, t:t + 1]
    return out
