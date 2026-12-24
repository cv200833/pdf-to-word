"""ONNX 모델에서 Conv 바로 뒤의 곱셈·덧셈·BatchNorm을 Conv 속으로 합친다. 답은 같고 더 빠르며, 양자화해도 덜 틀린다.

    python fold.py 넣을.onnx 저장할.onnx     다음 차례는 quantize.py이다
"""
import sys
from collections import Counter

import numpy as np
import onnx
import onnxruntime
from onnx import numpy_helper


def fold(model):
    """model을 고치고 합친 수를 돌려준다."""
    graph, outputs = model.graph, {o.name for o in model.graph.output}
    values = {i.name: numpy_helper.to_array(i) for i in graph.initializer}
    values.update({n.output[0]: numpy_helper.to_array(n.attribute[0].t) for n in graph.node if n.op_type == "Constant"})
    _drop_identities(graph, outputs)
    count = 0
    while _fold_one(graph, values, outputs, count):
        count += 1
    # 쓰지 않게 된 값들을 지운다
    used = {name for n in graph.node for name in n.input} | outputs
    keep = [i for i in graph.initializer if i.name in used]
    del graph.initializer[:]
    graph.initializer.extend(keep)
    for n in [n for n in graph.node if n.op_type == "Constant" and n.output[0] not in used]:
        graph.node.remove(n)
    del graph.value_info[:]
    return count


def _drop_identities(graph, outputs):
    """받은 것을 그대로 내보내는 마디를 뺀다."""
    for n in [n for n in graph.node if n.op_type == "Identity" and n.output[0] not in outputs]:
        for other in graph.node:
            for i, name in enumerate(other.input):
                if name == n.output[0]:
                    other.input[i] = n.input[0]
        graph.node.remove(n)


def _fold_one(graph, values, outputs, count):
    """Conv와 그 뒤의 마디 하나를 합친다. 합칠 것이 없으면 거짓."""
    users = Counter(name for n in graph.node for name in n.input)
    made = {name: n for n in graph.node for name in n.output}
    for n in graph.node:
        if n.op_type not in ("Mul", "Add", "BatchNormalization"):
            continue
        x = next((name for name in n.input if name in made and made[name].op_type == "Conv"), None)
        if x is None or users[x] != 1 or x in outputs:  # Conv의 답을 다른 곳에서도 쓴다
            continue
        conv = made[x]
        weight = values[conv.input[1]]
        bias = values[conv.input[2]] if len(conv.input) > 2 else np.zeros(weight.shape[0], np.float32)
        change = _scale_and_shift(n, x, values, weight.shape[0])
        if change is None:
            continue
        scale, shift = change
        names = f"fw{count + 1}", f"fb{count + 1}"
        values[names[0]] = (weight * scale.reshape(-1, *[1] * (weight.ndim - 1))).astype(np.float32)
        values[names[1]] = (bias * scale + shift).astype(np.float32)
        graph.initializer.extend([numpy_helper.from_array(values[name], name) for name in names])
        del conv.input[1:]
        conv.input.extend(names)
        conv.output[0] = n.output[0]
        graph.node.remove(n)
        return True
    return False


def _scale_and_shift(n, x, values, channels):
    """마디 n이 x에 곱하고 더하는 값을 채널마다 하나씩. 그런 꼴이 아니면 None."""
    if n.op_type == "BatchNormalization":
        if n.input[0] != x:
            return None
        scale, shift, mean, variance = (values[name] for name in n.input[1:5])
        small = next((a.f for a in n.attribute if a.name == "epsilon"), 1e-5)
        scale = scale / np.sqrt(variance + small)
        return scale, shift - mean * scale
    other = [name for name in n.input if name != x]
    if len(other) != 1 or other[0] not in values:
        return None
    v = values[other[0]]
    if v.size == 1:
        v = np.full(channels, v.reshape(-1)[0])
    elif v.size == channels and v.ndim >= 3 and v.shape[-3] == channels:
        v = v.reshape(-1)
    else:
        return None
    return (v, np.zeros(channels)) if n.op_type == "Mul" else (np.ones(channels), v)


def main(source, target):
    model = onnx.load(source)
    print("합친 수", fold(model))
    onnx.save(model, target)
    options = onnxruntime.SessionOptions()
    options.log_severity_level = 4
    x = np.random.rand(1, 3, 48, 480).astype(np.float32) * 2 - 1
    a, b = (onnxruntime.InferenceSession(f, options).run(None, {"x": x})[0] for f in (source, target))
    print("답의 가장 큰 차이", abs(a - b).max(), "| 남은 마디", Counter(n.op_type for n in model.graph.node).most_common(8))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
