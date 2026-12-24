"""도구들이 함께 쓰는 자리와 작은 도우미. 어느 도구든 이것부터 불러온다.

    PROGRAM   시험할 프로그램. 이 도구 폴더를 담고 있는 폴더다
    PDFS      실제 보도자료 PDF가 든 폴더. 읽기만 한다
    WORK      도구가 만들거나 내려받은 것을 모두 쌓는 폴더. 통째로 지워도 다시 만들 수 있다

프로그램 폴더는 OneDrive가 통째로 올리므로 그 안에는 아무것도 쓰지 않는다.
"""
import glob
import json
import os
import shutil
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor

TOOLS = os.path.dirname(os.path.abspath(__file__))
PROGRAM = os.path.dirname(TOOLS)
PDFS = os.environ.get("PDF2WORD_PDFS") or os.path.expanduser("~").replace("\\", "/") + "/OneDrive/Desktop/pdf"
WORK = os.path.abspath(os.environ.get("PDF2WORD_WORK") or os.path.join(tempfile.gettempdir(), "pdf2word-tools"))
PROCESSES = int(os.environ.get("PDF2WORD_PROCESSES") or max(1, os.cpu_count() - 4))  # 함께 돌릴 프로세스의 수

if PROGRAM not in sys.path:
    sys.path.insert(0, PROGRAM)

# 파이썬이 저절로 만드는 __pycache__도 남기지 않는다
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"  # 도구가 띄우는 프로세스들도
shutil.rmtree(os.path.join(TOOLS, "__pycache__"), ignore_errors=True)  # 이 파일을 불러올 때 벌써 생긴 것

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # 프로세스를 여럿 띄우니 계산 라이브러리는 하나씩만 쓰게 한다


def place(*names):
    """작업 폴더 안의 자리. 그 위의 폴더까지 만들어 준다."""
    path = os.path.join(WORK, *names)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def folder(*names):
    """작업 폴더 안의 폴더. 없으면 만든다."""
    path = os.path.join(WORK, *names)
    os.makedirs(path, exist_ok=True)
    return path


def pdfs():
    """실제 PDF들의 경로. 경로를 그림의 씨앗으로 쓰는 도구가 있어 글자 하나까지 늘 같아야 한다."""
    found = sorted(glob.glob(PDFS + "/*.pdf"))
    if not found:
        sys.exit(f"실제 PDF가 없습니다: {PDFS}\n다른 곳에 있으면 환경 변수 PDF2WORD_PDFS로 알려 주세요")
    return found


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(data, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def spread(job, items, start=None, args=()):
    """items를 여러 프로세스에 나누어 맡기고 job의 결과를 items의 차례대로 모은다. start는 프로세스마다 처음에 한 번 부른다."""
    items, out, told = list(items), [], time.time()
    with ProcessPoolExecutor(PROCESSES, initializer=start, initargs=args) as pool:
        for result in pool.map(job, items):
            out.append(result)
            if time.time() - told > 30:
                told = time.time()
                print(f"    {len(out)}/{len(items)}", flush=True)
    return out
