"""글자 인식 모델을 이어서 학습시킨다. torch, onnx2torch와 엔비디아 그래픽 카드가 필요하다.

    python train.py 이어받을것 분 학습률 이름     이어받을것은 전에 저장한 .pt 파일이거나 base(처음 모델부터)

학습 자료는 make_shards.py가 옆에서 만들어 준다. 5분마다 검사용 글줄의 틀린 비율을 재서, 가장 좋았던 값을 작업 폴더의
recognizer/이름.pt에, 마지막 값을 이름.last.pt에, 틀리게 읽은 글줄들을 이름.bad에 적는다.
"""
import ctypes
import glob
import math
import os
import pickle
import queue
import random
import shutil
import sys
import threading
import time

import numpy as np
import torch

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # workspace.py가 있는 폴더
import workspace  # noqa: E402

import alphabet  # noqa: E402
import line_pictures  # noqa: E402
from compare import normalize  # noqa: E402
from line_pictures import STEP, TALL  # noqa: E402

CHUNK = 3000  # 한 번에 섞어 쓰는 글줄의 수
AREA = 64 * 300  # 한 묶음의 (글줄 수 × 가장 넓은 너비)


# ---------------------------------------------------------------- 모델

def build():
    """(처음 모델을 torch로 옮기고 새 글자의 자리를 더한 것, 글자 목록)"""
    import onnx
    from onnx2torch import convert
    m = onnx.load(alphabet.FIRST_MODEL)
    last = m.graph.node[-1]
    assert last.op_type == "Softmax"
    score = last.input[0]
    m.graph.node.remove(last)  # 학습에는 확률이 되기 전의 점수를 쓴다
    m.graph.output[0].name = score
    model, letters = convert(m), alphabet.letters()
    old, new = len(alphabet.first_letters()) + 1, len(letters)  # 0번은 글자가 없는 칸

    tensors = dict([*model.named_parameters(), *model.named_buffers()])
    weight = next(name for name, v in tensors.items() if v.shape == (120, old))
    bias = next(name for name, v in tensors.items() if v.shape == (old,))
    w, b = tensors[weight].detach(), tensors[bias].detach()
    noise = torch.randn(120, new - old, generator=torch.Generator().manual_seed(0)) * w.std() * 0.5
    _replace(model, weight, torch.cat([w, noise], 1))
    _replace(model, bias, torch.cat([b, torch.full((new - old,), float(b.min()))]))  # 새 글자는 처음에는 잘 나오지 않게
    for name, v in list(model.named_buffers()):  # 고정값으로 들어온 가중치도 학습시킨다
        if v.is_floating_point() and v.dim() >= 2 and v.numel() > 200:
            _replace(model, name, v.detach())
    return model, letters


def _replace(model, name, value):
    """이름이 name인 값을 학습할 수 있는 value로 바꾼다."""
    *path, last = name.split(".")
    for part in path:
        model = getattr(model, part)
    model._parameters.pop(last, None)
    model._buffers.pop(last, None)
    model.register_parameter(last, torch.nn.Parameter(value.clone()))


# ---------------------------------------------------------------- 자료

class Feed:
    """shards에서 아무 파일이나 골라 미리 읽어 둔다. 절반은 새로 만든 것에서 고른다."""

    def __init__(self):
        self.ready, self.on = queue.Queue(12), True
        for i in range(3):
            threading.Thread(target=self._read, args=(i,), daemon=True).start()

    def _read(self, i):
        r = random.Random(time.time_ns() + i)
        while self.on:
            files = sorted(glob.glob(f"{workspace.WORK}/shards/*.pkl"))
            if len(files) < 20:
                time.sleep(5)
                continue
            file = r.choice(files[-150:]) if r.random() < 0.5 else r.choice(files)
            try:
                with open(file, "rb") as f:
                    self.ready.put(pickle.load(f))
            except Exception:  # 그사이에 지워졌다
                time.sleep(0.2)

    def next(self):
        return self.ready.get(timeout=900)


def batches(lines, r):
    """너비가 비슷한 글줄끼리 묶는다. 넓은 글줄은 적게, 좁은 글줄은 많이."""
    lines.sort(key=lambda line: line[0].shape[1] + r.random() * 30)
    out, batch = [], []
    for line in lines:
        if batch and (len(batch) + 1) * line[0].shape[1] > AREA or len(batch) >= 160:
            out.append(batch)
            batch = []
        batch.append(line)
    if batch:
        out.append(batch)
    r.shuffle(out)
    return out


def _stack(pictures, wide):
    """그림들을 너비 wide의 배열 하나로. 남는 자리는 0(중간 회색)이다."""
    x = np.zeros((len(pictures), 1, TALL, wide), np.float32)
    for i, g in enumerate(pictures):
        x[i, 0, :, :g.shape[1]] = g / 127.5 - 1
    return x


def shaken(x, r):
    """밝기와 대비, 잡음, 위아래 자리를 그때그때 바꾼 그림."""
    one = lambda: torch.rand(len(x), 1, 1, 1, device=x.device)
    x = x * (1 + 0.25 * (one() - 0.5)) + 0.2 * (one() - 0.5) + torch.randn_like(x) * 0.06 * one()
    if r.random() < 0.5:
        x = torch.roll(x, r.randint(-2, 2), 2)
    return x.clamp(-1.2, 1.2)


# ---------------------------------------------------------------- 재기

def errors(model, lines, letters, device):
    """(틀린 글자 수, 모든 글자 수, 어긋난 빈칸 수, 틀린 글줄들). 글자는 모양을 맞추고 빈칸을 뺀 뒤에 센다."""
    from rapidfuzz.distance import Levenshtein
    bare = lambda s: "".join(normalize(s).split())
    wrong = total = blanks = 0
    bad = []
    model.eval()
    lines = sorted(lines, key=lambda line: line[0].shape[1])
    with torch.no_grad():
        for i in range(0, len(lines), 48):
            batch = lines[i:i + 48]
            x = torch.from_numpy(_stack([g for g, _ in batch], max(g.shape[1] for g, _ in batch)))
            best = model(x.to(device).expand(-1, 3, -1, -1)).argmax(2).cpu().numpy()
            for (g, text), ids in zip(batch, best):
                ids = ids[:max(1, g.shape[1] // STEP + 1)]
                read = "".join(letters[k] for j, k in enumerate(ids) if k and (j == 0 or k != ids[j - 1]))
                d = Levenshtein.distance(bare(text), bare(read))
                wrong, total = wrong + d, total + len(bare(text))
                blanks += abs(read.count(" ") - text.count(" "))
                if d:
                    bad.append((text, read))
    return wrong, total, blanks, bad


# ---------------------------------------------------------------- 학습

def main(start, minutes, rate, name):
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x8000)  # 자료를 만드는 프로세스들보다 앞세운다
    device, save_as = "cuda", workspace.place("recognizer", name)
    model, letters = build()
    number = {c: i for i, c in enumerate(letters) if c}
    print("글자 종류", len(letters), flush=True)
    if start != "base":
        model.load_state_dict(torch.load(start, map_location="cpu"))
    model.to(device)
    model.eval()  # 학습하는 동안에도 켜 두어 첫 모델의 BatchNorm 값을 그대로 쓴다
    weights = [p for p in model.parameters() if p.is_floating_point()]
    print(sum(p.numel() for p in weights) / 1e6, "M")
    optimizer = torch.optim.AdamW(weights, lr=rate, weight_decay=1e-4, betas=(0.9, 0.98))
    ctc = torch.nn.CTCLoss(blank=0, zero_infinity=True)
    smooth = {k: p.detach().clone() for k, p in model.named_parameters()}  # 걸음마다의 값을 고르게 평균한 것. 이것을 저장한다
    real, drawn = line_pictures.check_lines()
    first = [errors(model, lines, letters, device)[:3] for lines in (real, drawn)]
    print("검사용", len(real), len(drawn), "처음", first, flush=True)

    feed, r, waiting, losses = Feed(), random.Random(0), [], []
    step = seen = 0
    best, began, measured = 1e9, time.time(), time.time()
    while time.time() - began < minutes * 60:
        t0 = time.time()
        while len(waiting) < 9000:
            waiting += feed.next()
        if len(waiting) < 30000:
            waiting += feed.next()
        t1 = time.time()
        r.shuffle(waiting)
        chunk, waiting = waiting[:CHUNK], waiting[CHUNK:]
        groups = batches(chunk, r)
        for batch in groups:
            done = min(1, (time.time() - began) / (minutes * 60))
            for group in optimizer.param_groups:  # 처음 300걸음은 천천히 올리고, 끝으로 갈수록 줄인다
                group["lr"] = rate * min(1, step / 300 + 0.02) * (0.5 + 0.5 * math.cos(math.pi * done)) + rate * 0.01
            wide = (max(g.shape[1] for g, _ in batch) + 63) // 64 * 64
            x, truth = _stack([g for g, _ in batch], wide), [[number[c] for c in text] for _, text in batch]
            steps = [min(wide // STEP, g.shape[1] // STEP + 1) for g, _ in batch]
            try:
                x = shaken(torch.from_numpy(x).to(device, non_blocking=True), r)
                scores = model(x.expand(-1, 3, -1, -1))
                loss = ctc(scores.float().log_softmax(2).transpose(0, 1),
                           torch.tensor([i for ids in truth for i in ids], device=device),
                           torch.tensor(steps), torch.tensor([len(ids) for ids in truth]))
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(weights, 5.0)
                optimizer.step()
            except torch.OutOfMemoryError:
                optimizer.zero_grad(set_to_none=True)
                torch.cuda.empty_cache()
                print("메모리 부족, 건너뜀", len(batch), wide, flush=True)
                continue
            step += 1
            seen += len(batch)
            losses.append(loss.detach())
            if step % 10 == 0:
                keep = 0.99 if step < 3000 else 0.999
                with torch.no_grad():
                    for k, p in model.named_parameters():
                        smooth[k].lerp_(p, 1 - keep)
        if step < 700:
            print("묶음", len(groups), "자료 대기", round(t1 - t0, 1), "계산", round(time.time() - t1, 1), flush=True)
        if time.time() - measured > 300 or time.time() - began >= minutes * 60:
            measured = time.time()
            torch.cuda.empty_cache()
            now = {k: p.detach().clone() for k, p in model.named_parameters()}
            _put(model, smooth)
            a, b = errors(model, real, letters, device), errors(model, drawn, letters, device)
            free, loss = shutil.disk_usage(workspace.WORK).free, float(torch.stack(losses).mean())
            print(f"{(time.time() - began) / 60:.0f}분 {step}걸음 {seen / 1e3:.0f}천줄 loss {loss:.4f} "
                  f"실제 {a[0]}/{a[1]}={100 * a[0] / a[1]:.3f}% 합성 {100 * b[0] / b[1]:.2f}% 빈칸 {a[2]} "
                  f"여유 {free / 1e9:.0f}GB", flush=True)
            losses = []
            torch.save(model.state_dict(), save_as + ".last.pt")
            score = a[0] / a[1] + b[0] / b[1] * 0.3
            if score < best:
                best = score
                torch.save(model.state_dict(), save_as + ".pt")
                with open(save_as + ".bad", "wb") as f:
                    pickle.dump((a[3], b[3]), f)
            _put(model, now)
            if free < 30e9:
                print("디스크 부족으로 멈춤")
                break
    feed.on = False
    print("끝", best)


def _put(model, values):
    with torch.no_grad():
        for k, p in model.named_parameters():
            p.copy_(values[k])


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4])
