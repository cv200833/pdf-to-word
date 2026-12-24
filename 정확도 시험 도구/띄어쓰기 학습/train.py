"""띄어쓰기 모델을 학습시킨다. 글자 조합의 점수표(지금 프로그램의 값에서 시작)와 작은 신경망을 함께 고친다.

    python train.py 바퀴수     학습 글 전체를 몇 번 볼지(3까지). 0.1처럼 조금만 돌려 볼 수도 있다

먼저 download_texts.py로 글을 받아 둔다. 학습한 값은 작업 폴더의 spacing/trained.npz에 쌓이고, pack.py가 프로그램에 넣을
파일로 줄인다. torch가 필요하다.
"""
import os
import random
import re
import sys
import time
from collections import Counter

import numpy as np
import torch

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # workspace.py가 있는 폴더
import workspace  # noqa: E402
import features  # noqa: E402

DOCS = 250  # 한 번에 섞어 배우는 문서의 수
BATCH = 4096  # 한 걸음에 보는 자리의 수
# 신경망의 크기: 글자마다의 값, 첫째 층, 둘째 층. 지금 프로그램에 든 spacing.bin은 이보다 큰 (32, 320, 64)로 학습한 것이다
SIZES = 24, 128, 48


class Net(torch.nn.Module):
    """앞뒤 여덟 글자씩을 보는 신경망. 처음에는 늘 0을 내어 점수표만 쓰는 것과 같다. 층의 이름을 프로그램이 그대로 쓴다."""

    def __init__(self, letters):
        super().__init__()
        d, first, second = SIZES
        self.e = torch.nn.Embedding(letters * 2, d)
        torch.nn.init.normal_(self.e.weight, std=0.1)
        self.a = torch.nn.Linear(2 * features.NEAR * d, first)
        self.b = torch.nn.Linear(first, second)
        self.o = torch.nn.Linear(second, 1)
        torch.nn.init.zeros_(self.o.weight)
        torch.nn.init.zeros_(self.o.bias)

    def forward(self, x):
        return self.o(torch.relu(self.b(torch.relu(self.a(self.e(x).flatten(1))))))[:, 0]


def sentences(text):
    """첫머리 글을 글머리표와 마침표에서 나눈 토막들. 짧거나 띄어쓰기가 거의 없는 것은 뺀다."""
    parts = re.split(r"[□■○●◇◆▲▴▶▷※❍◦ㅇ]\s|(?<=[.])(?=[가-힣])|\*+ ", text)
    return [p for p in (x.strip() for x in parts) if len(p) > 25 and p.count(" ") > len(p) / 14]


def read_texts():
    """(문서마다의 학습 글, 검사 글). 1200편은 검사에만 쓴다."""
    leads = workspace.load(f"{workspace.WORK}/leads.json")
    ids = list(leads)
    random.Random(0).shuffle(ids)
    learn = [s for s in (sentences(leads[i]) for i in ids[1200:]) if s]
    return learn, [s for i in ids[:1200] for s in sentences(leads[i])]


def number_letters(learn):
    """(신경망이 아는 글자들, 글자 번호 -> 신경망의 번호). 0은 모르는 글자, 1은 글의 끝이다."""
    count = Counter("".join(s for doc in learn[:15000] for s in doc))
    letters = [c for c, _ in count.most_common(2400) if ord(c) < 65536 and c != " "]
    table = np.zeros(65536, np.int64)
    for i, c in enumerate(letters, 2):
        table[ord(c)] = i
    for digit in range(48, 58):
        table[digit] = table[48] or 2
    table[features.END] = 1
    table[65] = table[ord("A")] or 2
    return letters, table


def main(epochs):
    features.check()
    learn, dev = read_texts()
    print("문서", len(learn), "글자", sum(len(s) for doc in learn for s in doc), flush=True)
    letters, numbers = number_letters(learn)
    table = torch.nn.EmbeddingBag(1 << features.BITS, 1, mode="sum", sparse=True)
    now = np.frombuffer(features.spacing._model().table, np.int8).astype(np.float32) * 0.25
    table.weight.data[:, 0] = torch.from_numpy(now)
    net = Net(len(letters) + 2)
    by_table = torch.optim.Adagrad(table.parameters(), lr=0.08, initial_accumulator_value=0.5)
    by_net = torch.optim.Adam(net.parameters(), lr=2e-3)

    c, gap = features.prepare(dev)
    k = features.places(c)
    inside = ((c[k] >= 0xAC00) & (c[k + 1] >= 0xAC00))[::3]  # 한글과 한글 사이
    k = k[::3]
    dev_slots = torch.from_numpy(features.slots(c, gap, k))
    dev_window, truth = torch.from_numpy(features.window(c, gap, k, numbers)), gap[k]

    def wrong():
        """검사 글에서 틀린 비율(%)."""
        with torch.no_grad():
            a, b = table(dev_slots)[:, 0].numpy(), net(dev_window).numpy()
        rate = lambda score, where: round(100 * np.mean((score > 0)[where] != truth[where]), 2)
        return f"한글 사이: 점수표만 {rate(a, inside)} 함께 {rate(a + b, inside)} | 모든 자리: 함께 {rate(a + b, slice(None))}"

    def save():
        layers = {name: p.detach().numpy() for name, p in net.named_parameters()}
        np.savez(workspace.place("spacing", "trained.npz"), w=table.weight.detach().numpy()[:, 0],
                 vocab=np.array([ord(c) for c in letters]), **layers)

    print("시작", wrong(), flush=True)
    rng, began, total = np.random.default_rng(0), time.time(), int(len(learn) * epochs)
    for i in range(0, total, DOCS):
        c, gap = features.prepare([s for doc in (learn * 3)[i:i + DOCS] for s in doc])
        k = rng.permutation(features.places(c))
        x, near, y = features.slots(c, gap, k), features.window(c, gap, k, numbers), gap[k].astype(np.float32)
        slower = 1 - 0.92 * i / total  # 갈수록 조금씩 고친다
        by_table.param_groups[0]["lr"], by_net.param_groups[0]["lr"] = 0.08 * slower, 2e-3 * slower
        for j in range(0, len(k), BATCH):
            score = table(torch.from_numpy(x[j:j + BATCH]))[:, 0] + net(torch.from_numpy(near[j:j + BATCH]))
            loss = torch.nn.functional.binary_cross_entropy_with_logits(score, torch.from_numpy(y[j:j + BATCH]))
            by_table.zero_grad()
            by_net.zero_grad()
            loss.backward()
            by_table.step()
            by_net.step()
        if i // DOCS % 20 == 0:
            print(i, wrong(), round(time.time() - began), "초", flush=True)
            save()
    save()
    print("끝", wrong())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(float(sys.argv[1]))
