"""학습한 값(.pt)을 처음 모델의 자리에 되돌려 넣어 ONNX 모델로 만든다. 학습한 것과 답이 같은지도 견준다.

    python export.py 학습한값.pt 저장할.onnx     다음 차례는 fold.py이다. train.py처럼 torch와 onnx2torch가 필요하다
"""
import os
import sys

import numpy as np
import onnx
import onnxruntime
import torch
from onnx import numpy_helper

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # workspace.py가 있는 폴더

import alphabet  # noqa: E402
import train  # noqa: E402


def main(trained, out):
    model, letters = train.build()
    first = {name: p.detach().numpy().copy() for name, p in model.named_parameters()}
    model.load_state_dict(torch.load(trained, map_location="cpu"))
    onnx_model = onnx.load(alphabet.FIRST_MODEL)
    places = {i.name: i for i in onnx_model.graph.initializer}
    values, used = {name: numpy_helper.to_array(i) for name, i in places.items()}, set()
    # torch로 옮기면서 이름이 바뀌었다. 학습하기 전의 값이 같은 자리를 찾아 넣는다
    for name, p in model.named_parameters():
        place = next((k for k, v in values.items() if k not in used and _same(v, first[name])), None)
        if place is None:
            print("짝 없음", name, tuple(p.shape))
            continue
        used.add(place)
        places[place].CopyFrom(numpy_helper.from_array(p.detach().numpy().astype(np.float32), place))
    del onnx_model.metadata_props[:]
    onnx_model.metadata_props.add(key="character", value="\n".join(letters[1:]))  # 프로그램이 여기서 글자 목록을 읽는다
    for o in onnx_model.graph.output:  # 글자 수가 늘어 적혀 있던 크기가 맞지 않는다
        o.type.tensor_type.ClearField("shape")
    onnx.save(onnx_model, out)

    x = np.random.rand(2, 3, 48, 320).astype(np.float32) * 2 - 1
    ours = onnxruntime.InferenceSession(out).run(None, {"x": x})[0]
    model.eval()
    theirs = model(torch.from_numpy(x)).softmax(2).detach().numpy()
    print(f"{len(used)}개를 옮겼다. 답의 모양 {ours.shape}, 학습한 모델과의 가장 큰 차이 {abs(ours - theirs).max()}")


def _same(old, first):
    """같은 자리인가. 마지막 층은 새 글자만큼 넓어졌으므로 원래 글자까지만 견준다."""
    classes = len(alphabet.first_letters()) + 1
    if old.shape in ((120, classes), (classes,)) and first.shape[:-1] == old.shape[:-1] and first.shape[-1] > classes:
        return np.array_equal(first[..., :classes], old)
    return old.shape == first.shape and np.array_equal(old, first)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
