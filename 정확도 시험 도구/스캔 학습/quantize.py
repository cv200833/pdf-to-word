"""ONNX 모델의 값을 한 바이트로 줄인다(양자화). 크기가 3분의 2로 줄고 CPU에서 훨씬 빨라진다.

    python quantize.py 넣을.onnx 저장할.onnx [방법…]

방법을 여럿 적을 수 있다. 정확도가 방법마다 다르므로 몇 가지로 만들어 score_model.py로 견준다.
    nofirst   첫 Conv는 그대로 둔다          nolast   글자를 고르는 마지막 MatMul은 그대로 둔다
    conv      MatMul을 모두 그대로 둔다      pct      값의 범위를 잴 때 드물게 큰 값(만에 하나)을 무시한다
    avg       값의 범위를 그림마다의 범위의 평균으로 잡는다
지금 프로그램의 모델은 nofirst와 nolast로 만든 것이다. 프로그램의 모델을 바꾸려면 저장할 곳에 프로그램의
ocr/recognize.onnx를 적는다. 값의 범위는 shards의 글줄로 잰다(make_shards.py로 파일을 24개 넘게 만들어 둔다).
"""
import glob
import os
import pickle
import random
import sys

import numpy as np
import onnx
from onnxruntime.quantization import CalibrationDataReader, CalibrationMethod, QuantFormat, QuantType, quantize_static
from onnxruntime.quantization.shape_inference import quant_pre_process

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # workspace.py가 있는 폴더
import workspace  # noqa: E402

METHODS = ("nofirst", "nolast", "conv", "pct", "avg")


class Samples(CalibrationDataReader):
    """값의 범위를 재려고 모델에 넣어 볼 글줄들."""

    def __init__(self, lines, wide=None):
        self.lines, self.wide = iter(lines), wide

    def get_next(self):
        line = next(self.lines, None)
        if line is None:
            return None
        g, _ = line
        x = np.zeros((1, 3, 48, self.wide or (g.shape[1] + 7) // 8 * 8), np.float32)
        x[0, :, :, :g.shape[1]] = g / 127.5 - 1
        return {"x": x}


def sample_lines(count):
    r = random.Random(5)
    files = sorted(glob.glob(f"{workspace.WORK}/shards/*.pkl"))
    if len(files) < 24:
        sys.exit("shards의 파일이 모자랍니다. 먼저 make_shards.py로 24개 넘게 만드세요")
    out = []
    for file in r.sample(files, 24):
        try:
            with open(file, "rb") as f:
                out += r.sample(pickle.load(f), 25)
        except OSError:
            pass  # make_shards.py가 그사이에 지웠다
    return [line for line in out if line[0].shape[1] > 60][:count]


def main(source, target, methods):
    source, target = os.path.abspath(source), os.path.abspath(target)
    os.chdir(workspace.folder("recognizer"))
    ready = "before_quantize.onnx"  # onnx의 일부는 한글이 든 경로를 열지 못하므로 폴더 없이 이름만 준다
    quant_pre_process(source, ready, skip_symbolic_shape=True)
    nodes = onnx.load(ready).graph.node
    conv, matmul = ([n.name for n in nodes if n.op_type == kind] for kind in ("Conv", "MatMul"))
    skip = conv[:1] if "nofirst" in methods else []
    skip += matmul if "conv" in methods else matmul[-1:] if "nolast" in methods else []
    pct = "pct" in methods  # 이 방법은 넣는 그림의 크기가 모두 같아야 한다
    quantize_static(
        ready, target, Samples(sample_lines(240 if pct else 500), 1312 if pct else None),
        quant_format=QuantFormat.QDQ, per_channel=True, reduce_range=False,
        activation_type=QuantType.QUInt8, weight_type=QuantType.QInt8,
        op_types_to_quantize=["Conv", "MatMul"], nodes_to_exclude=skip,
        calibrate_method=CalibrationMethod.Percentile if pct else CalibrationMethod.MinMax,
        extra_options={"CalibPercentile": 99.99, "CalibMovingAverage": "avg" in methods, "WeightSymmetric": True})
    os.remove(ready)
    print(f"{target} {os.path.getsize(target) / 1e6:.1f}MB")


if __name__ == "__main__":
    if len(sys.argv) < 3 or set(sys.argv[3:]) - set(METHODS):
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
