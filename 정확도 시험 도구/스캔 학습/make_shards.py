"""학습 자료를 계속 만들어 작업 폴더의 shards에 쌓는다. 학습(train.py)하는 동안 다른 창에서 함께 돌린다.

    python make_shards.py 프로세스수 분     작업 폴더에 stop이라는 파일을 만들면 그 전에 멈춘다

파일 하나에 글줄 1500개쯤이 들어간다. 파일이 1300개(약 40GB)가 되거나 디스크에 60GB도 남지 않으면 오래된 것부터 지운다.
학습용 PDF가 더 있으면 작업 폴더의 more에 넣는다. 많이 넣을수록 실제 PDF보다 자주 쓴다.
"""
import glob
import multiprocessing
import os
import pickle
import random
import shutil
import sys
import time

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # workspace.py가 있는 폴더
import workspace  # noqa: E402

import line_pictures  # noqa: E402
import make_scans  # noqa: E402
import windows  # noqa: E402

LINES = 1500  # 파일 하나에 담는 글줄의 수
MOST = 1300  # 파일의 수
ROOM = 60e9  # 디스크에 남겨 둘 자리(바이트)


def _pdfs():
    """(시험에 쓰지 않는 실제 PDF들, more에 넣은 PDF들)"""
    real = [f for f in workspace.pdfs() if make_scans.group_of(make_scans.short_name(f)) == "train"]
    return real, glob.glob(f"{workspace.WORK}/more/*.pdf")


def _tasks(seed):
    """끝없이 이어지는 일감. 열에 여섯은 PDF에서 오리고 넷은 그린다."""
    r, n = random.Random(seed), 0
    real, more = _pdfs()
    while True:
        n += 1
        if n % 200 == 0:  # 그사이에 더 넣은 PDF가 있을 수 있다
            real, more = _pdfs()
        if r.random() < 0.62:
            pdfs = more if more and r.random() < min(0.75, len(more) / 600) else real
            yield line_pictures.from_pdf, (r.choice(pdfs), r.randrange(10**9), 2)
        else:
            yield line_pictures.drawn, (r.randrange(10**9), 120)


def _work(seed, minutes):
    windows.step_aside()
    folder, began, lines = workspace.folder("shards"), time.time(), []
    for make, args in _tasks(seed):
        if time.time() - began > minutes * 60 or os.path.exists(f"{workspace.WORK}/stop"):
            return
        try:
            lines += make(*args)
        except Exception as e:  # 이상한 PDF 하나 때문에 멈추지 않는다
            print(f"건너뜀 {args}: {type(e).__name__}: {e}", flush=True)
        if len(lines) >= LINES:
            _make_room(folder)
            name = f"{folder}/{time.time_ns()}_{seed}"
            with open(name + ".tmp", "wb") as f:
                pickle.dump(lines, f, protocol=5)
            os.replace(name + ".tmp", name + ".pkl")  # 학습하는 쪽이 쓰다 만 파일을 읽지 않게 한다
            lines = []


def _make_room(folder):
    files = sorted(glob.glob(folder + "/*.pkl"))
    if len(files) >= MOST or shutil.disk_usage(folder).free < ROOM:
        for f in files[:2]:
            try:
                os.remove(f)
            except OSError:
                pass  # 다른 프로세스가 먼저 지웠거나 학습하는 쪽이 읽고 있다


def main(processes, minutes):
    line_pictures.drawn(0, 1)  # 글이나 글꼴이 빠졌으면 여기서 바로 드러난다
    seed = time.time_ns() % 10**9
    jobs = [multiprocessing.Process(target=_work, args=(seed + i * 7919, minutes)) for i in range(processes)]
    for job in jobs:
        job.start()
    for job in jobs:
        job.join()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(int(sys.argv[1]), float(sys.argv[2]))
