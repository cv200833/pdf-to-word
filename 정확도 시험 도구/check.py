"""안전망: 프로그램을 고친 뒤에도 변환 결과가 그대로인지 본다. 결과를 바꾸지 않고 코드만 정리할 때 쓴다.

    python check.py record       고치기 전에. 지금 코드의 결과를 기준으로 적어 둔다 (처음에는 넣을 PDF부터 만든다)
    python check.py fast         고칠 때마다. 코드의 갈림길을 모두 지나가는 적은 수의 PDF만 견준다
    python check.py full         다 고친 뒤에. 모든 PDF를 견준다
    python check.py shake        글자와 선의 자리를 조금씩 흔든 PDF로 견준다
    python check.py full real    저장해 둔 답 대신 진짜 모델로 견준다. 느리다 (fast real, shake real도 된다)

달라진 것이 있으면 처음 달라진 문단을 보여 주고 종료 코드 1로 끝난다. 기준과 지금의 워드 파일은 작업 폴더의
check/record와 check/now에 같은 이름으로 있으니 나란히 열어 볼 수 있다.
"""
import contextlib
import glob
import hashlib
import importlib
import os
import pickle
import random
import re
import runpy
import shutil
import sys
import time
import zipfile
import zlib
from functools import lru_cache

import numpy as np
import pymupdf

import make_odd
import make_scans
import workspace

HOME = os.path.join(workspace.WORK, "check")
RECORD, NOW, ANSWERS = (os.path.join(HOME, name) for name in ("record", "now", "answers"))
SHAKES = ("shake1", "shake2", "shake3")  # 흔드는 방법. 이름이 잡음의 씨앗이다


def program_files():
    """변환에 쓰이는 코드 파일들. 창을 띄우고 프로세스를 부리는 코드는 뺀다."""
    names = ("converter", "model", "letters", "art", "bundled", "reading/*", "ocr/*", "layout/*", "writing/*")
    return [os.path.normpath(f) for name in names for f in sorted(glob.glob(f"{workspace.PROGRAM}/{name}.py"))]


# ---------------------------------------------------------------- 넣을 PDF. 이름은 '묶음/파일'이다

def _inputs():
    """안전망에 넣는 모든 PDF: 실제 PDF, 스캔본, 특이한 PDF."""
    if not os.path.isdir(f"{workspace.WORK}/scans"):
        make_scans.make()
    if not os.path.isdir(f"{workspace.WORK}/odd"):
        make_odd.make()
    scans = [f"{g}/{os.path.basename(f)}" for g in ("dev", "test", "hard", "turn", "more") for f in make_scans.scans(g)]
    odd = [f"odd/{f}" for f in sorted(os.listdir(f"{workspace.WORK}/odd"))]
    return [f"실제/{os.path.basename(f)}" for f in workspace.pdfs()] + scans + odd


def _path(name):
    group, file = name.split("/", 1)
    return f"{workspace.PDFS}/{file}" if group == "실제" else \
        f"{workspace.WORK}/{'odd' if group == 'odd' else 'scans/' + group}/{file}"


# ---------------------------------------------------------------- 저장해 둔 모델의 답

class SavedAnswers:
    """onnxruntime.InferenceSession 대신 끼운다. 전에 본 그림이면 저장해 둔 답을 내준다.

    변환 시간의 대부분이 글자 인식 모델의 계산이라, 답을 저장해 두면 모두 견주는 데 15분 걸리던 것이 2분이면 된다.
    그림이 점 하나라도 다르면 처음 보는 그림이므로 진짜로 계산하고 그 수를 센다. 결과를 바꾸지 않는 정리였다면 이 수는
    0이어야 한다. 0이 아니면 변환 결과가 같더라도 그림을 만드는 계산이 달라진 것이고, 다른 PDF에서는 글이 달라질 수 있다.
    """
    open = None  # 진짜 InferenceSession
    new = 0  # 이 프로세스가 진짜로 계산한 그림의 수

    def __init__(self, path, *args, **kw):
        self._make = lambda: SavedAnswers.open(path, *args, **kw)
        self._model = None
        with open(path, "rb") as f:  # 모델 파일을 바꾸면 옛 답을 쓰지 않게 한다
            self._id = hashlib.sha256(f.read()).digest()

    def __getattr__(self, name):
        """글자 목록처럼 답이 아닌 것은 진짜 모델에 묻는다."""
        if self._model is None:
            self._model = self._make()
        return getattr(self._model, name)

    def run(self, outputs, feed):
        (x,) = feed.values()
        path = f"{ANSWERS}/{hashlib.sha256(self._id + repr(x.shape).encode() + x.tobytes()).hexdigest()[:32]}"
        if os.path.exists(path):
            with open(path, "rb") as f:
                return [_unpack(pickle.loads(zlib.decompress(f.read())))]
        SavedAnswers.new += 1
        answer = self.__getattr__("run")(outputs, feed)[0]
        with open(f"{path}.{os.getpid()}", "wb") as f:
            f.write(zlib.compress(pickle.dumps(_pack(answer), 5), 3))
        os.replace(f.name, path)  # 다른 프로세스가 쓰다 만 파일을 읽지 않게 한다
        return [answer]


def _pack(y):
    """프로그램이 보는 값만 남긴다. 글줄 지도(4차원)는 0.3이 넘는 곳만, 글자의 확률은 칸마다 가장 큰 것만 본다."""
    if y.ndim == 4:
        return y.shape, np.where(y > 0.25, y, 0).astype(np.float32)
    best = y.argmax(2)
    return y.shape, best.astype(np.uint16), np.take_along_axis(y, best[..., None], 2)[..., 0]


def _unpack(saved):
    shape, *values = saved
    if len(values) == 1:
        return values[0]
    y = np.zeros(shape, np.float32)
    np.put_along_axis(y, values[0][..., None].astype(np.int64), values[1][..., None], 2)
    return y


# ---------------------------------------------------------------- 흔들기

_get_text, _get_drawings = pymupdf.Page.get_text, pymupdf.Page.get_drawings
_noise = None  # 지금 바꾸는 문서를 흔드는 씨앗. None이면 흔들지 않는다


def _dice(page, what):
    """쪽마다 늘 같은 난수. 프로그램이 무엇을 몇 번째로 읽는지와는 상관없다."""
    return random.Random(f"{_noise} {page.number} {what}")


def _shaken_text(page, option="text", *args, **kw):
    """글자의 자리와 크기를 조금씩 흔든다. 기준값 언저리의 경우가 많이 생겨, 부등호 하나만 달라져도 드러난다."""
    out = _get_text(page, option, *args, **kw)
    if _noise is None or option != "rawdict":
        return out
    r = _dice(page, "글")
    for line in (l for block in out["blocks"] for l in block.get("lines", [])):
        dy, dx = r.gauss(0, 0.5) * (r.random() < 0.4), r.gauss(0, 0.8) * (r.random() < 0.4)
        for span in line["spans"]:
            if r.random() < 0.15:
                span["size"] *= r.uniform(0.85, 1.2)
            for c in span["chars"]:
                x = dx + r.gauss(0, 0.12) + (r.uniform(0, 3) if r.random() < 0.01 else 0)
                x0, y0, x1, y1 = c["bbox"]
                c["bbox"] = x0 + x, y0 + dy, x1 + x, y1 + dy
                c["origin"] = c["origin"][0] + x, c["origin"][1] + dy
    return out


def _shaken_drawings(page, *args, **kw):
    """선과 도형의 절반을 1포인트쯤 옮긴다."""
    out = _get_drawings(page, *args, **kw)
    if _noise is not None:
        r = _dice(page, "선")
        for g in out:
            if r.random() < 0.5:
                dx, dy = r.gauss(0, 1), r.gauss(0, 1)
                g["rect"] = _moved(g["rect"], dx, dy)
                g["items"] = [(kind, *[_moved(v, dx, dy) for v in values]) for kind, *values in g["items"]]
    return out


def _moved(v, dx, dy):
    if isinstance(v, pymupdf.Rect):
        return v + (dx, dy, dx, dy)
    if isinstance(v, pymupdf.Quad):  # 꼭짓점마다 더해야 한다. 통째로 더하면 오류가 나서 그 쪽의 그림을 모두 잃는다
        return v + (pymupdf.Point(dx, dy),) * 4
    return v + pymupdf.Point(dx, dy) if isinstance(v, pymupdf.Point) else v


# ---------------------------------------------------------------- 변환하기

def _start(real):
    """작업 프로세스마다 처음에 한 번."""
    pymupdf.Page.get_text, pymupdf.Page.get_drawings = _shaken_text, _shaken_drawings
    if not real:
        import onnxruntime
        SavedAnswers.open, onnxruntime.InferenceSession = onnxruntime.InferenceSession, SavedAnswers
    importlib.import_module("converter")  # 미리 불러 두어야 갈림길을 잴 때 불러오면서 지나간 줄이 섞이지 않는다


def _convert(job):
    """PDF 하나를 바꾼다. (결과, 계산한 시간, 모델에 들어간 새 그림의 수). 결과는 {워드 파일 속의 파일: 해시}이다."""
    global _noise
    name, kind, where = job
    from converter import convert_file
    from layout import spacing
    spacing.learn("")  # 앞 문서에서 배운 띄어쓰기가 남으면, 어느 프로세스가 무엇을 먼저 맡았는지에 따라 결과가 달라진다
    _noise = None if kind == "plain" else f"{kind} {name}"
    path = f"{where}/{kind}/{name[:-4]}.docx"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    began, before = time.process_time(), SavedAnswers.new
    try:
        got = {"결과": str(convert_file(_path(name), path))}
        with zipfile.ZipFile(path) as z:
            got |= {part: hashlib.sha256(z.read(part)).hexdigest() for part in z.namelist()}
    except Exception as e:  # 열 수 없는 PDF도 늘 같은 이유로 실패해야 한다
        got = {"결과": f"{type(e).__name__}: {e}"}
    return got, time.process_time() - began, SavedAnswers.new - before


def _convert_all(jobs, where, real=False):
    """({(이름, 종류): 결과}, 새 그림의 수)"""
    os.makedirs(ANSWERS, exist_ok=True)
    shutil.rmtree(where, ignore_errors=True)
    done = workspace.spread(_convert, [(name, kind, where) for name, kind in jobs], _start, (real,))
    return {job: got for job, (got, _, _) in zip(jobs, done)}, sum(new for _, _, new in done)


# ---------------------------------------------------------------- 기준 적기

def record():
    names, began = _inputs(), time.time()
    # 스캔본에는 흔들 글자도 선도 없다
    jobs = [(n, "plain") for n in names] + [(n, k) for k in SHAKES for n in names if n.split("/")[0] in ("실제", "odd")]
    results, _ = _convert_all(jobs, RECORD)
    failed = [(n, r["결과"]) for (n, k), r in results.items() if len(r) == 1 and k == "plain"]
    print(f"기준을 적었다: PDF {len(names)}개, {time.time() - began:.0f}초. 열지 못한 것 {len(failed)}개")
    for name, why in failed:
        print("   ", name, why)
    fast = _choose_fast(names)
    workspace.save({"fast": fast, "results": [[*job, r] for job, r in results.items()]}, f"{RECORD}/results.json")
    print(f"빠른 묶음 {len(fast)}개를 골랐다. 어느 PDF도 지나가지 않는 줄은 uncovered.txt에 있다: {RECORD}")


@lru_cache(None)
def _watch():
    import coverage
    return coverage.Coverage(data_file=None, branch=True, config_file=False, include=program_files())


def _measure(name):
    """(이름, 계산한 시간, 변환하며 지나간 갈림길들). 갈림길은 (파일, 떠난 줄, 다음 줄)이다."""
    watch, seconds = _watch(), 0
    watch.erase()
    watch.start()
    if name:
        seconds = _convert((name, "plain", NOW))[1]
    else:  # 변환할 때는 지나가지 않는 def와 상수 줄
        for file in program_files():
            runpy.run_path(file)
    watch.stop()
    data = watch.get_data()
    return name, seconds, {(file, *arc) for file in data.measured_files() for arc in data.arcs(file)}


def _choose_fast(names):
    """걸리는 시간에 비해 새 갈림길을 많이 지나가는 PDF부터 욕심껏 골라, 모든 갈림길을 덮는 적은 수의 PDF."""
    (*_, loading), *measured = workspace.spread(_measure, [None, *names], _start, (False,))
    every = set().union(*(arcs for *_, arcs in measured))
    _report_uncovered(every | loading)
    fast, left = [], every
    while left:
        name, _, arcs = max(measured, key=lambda m: len(m[2] & left) / (m[1] + 0.35))  # 0.35초는 파일마다 드는 품
        fast.append(name)
        left -= arcs
    return fast


def _report_uncovered(arcs):
    """어느 PDF도 지나가지 않는 줄을 적어 둔다. 그런 줄을 고칠 때는 안전망이 지켜 주지 못한다."""
    import coverage
    files = {}
    for file, *arc in arcs:
        files.setdefault(file, []).append(tuple(arc))
    data = coverage.CoverageData(f"{HOME}/coverage")
    data.erase()
    data.add_arcs(files)
    data.write()
    # 프로그램 폴더로 옮겨 가야 파일 이름이 그 폴더에서부터 짧게 적힌다
    with open(f"{RECORD}/uncovered.txt", "w", encoding="utf-8") as f, contextlib.chdir(workspace.PROGRAM):
        watch = coverage.Coverage(data_file=f"{HOME}/coverage", branch=True, config_file=False)
        watch.load()
        watch.report(show_missing=True, file=f)


# ---------------------------------------------------------------- 견주기

def compare(what, real=False):
    """기준과 다르거나 모델에 새 그림이 들어갔으면 참."""
    if not os.path.exists(f"{RECORD}/results.json"):
        sys.exit("기준이 없습니다. 고치기 전의 코드로 먼저 python check.py record를 하세요")
    saved, began = workspace.load(f"{RECORD}/results.json"), time.time()
    old = {(name, kind): r for name, kind, r in saved["results"]
           if (kind in SHAKES if what == "shake" else kind == "plain" and (what == "full" or name in saved["fast"]))}
    now, new = _convert_all(list(old), NOW, real)
    different = [job for job in old if now[job] != old[job]]
    for job in different[:6]:
        _explain(*job, old[job], now[job])
    print(f"{f'다른 것 {len(different)}개' if different else '모두 같음'}: PDF {len(old)}개, {time.time() - began:.0f}초")
    if new:
        print(f"모델에 새 그림이 {new}번 들어갔다. 글자 인식에 넣는 그림이 달라졌다는 뜻이다 (모델 파일을 바꾸었다면 당연하다)")
    return bool(different or new)


def _explain(name, kind, old, now):
    """처음 달라진 곳을 보여 준다."""
    print(f"다름: {name}{'' if kind == 'plain' else f' ({kind})'}")
    if old["결과"] != now["결과"]:
        print(f"    결과  기준: {old['결과']}\n          지금: {now['결과']}")
    if len(old) == 1 or len(now) == 1:  # 한쪽은 변환하지 못했다
        return
    parts = sorted(k for k in old.keys() | now.keys() if k != "결과" and old.get(k) != now.get(k))
    print("    달라진 파일:", ", ".join(parts))
    paths = [os.path.normpath(f"{where}/{kind}/{name[:-4]}.docx") for where in (RECORD, NOW)]
    a, b = map(_paragraphs, paths)
    i = next((i for i, (x, y) in enumerate(zip(a + [None], b + [None])) if x != y), None)
    if i is not None:
        x, y = (p[i] if i < len(p) else "(없음)" for p in (a, b))
        print(f"    {i + 1}번째 문단부터 다르다 (문단과 표와 칸을 센 수: 기준 {len(a)}, 지금 {len(b)})")
        if _words(x) == _words(y):
            print(f"      글은 같고 모양이 다르다: {_words(x)[:60]!r}")
        else:
            x, y = _words(x), _words(y)
        at = max(0, len(os.path.commonprefix([x, y])) - 50)  # 처음 달라진 글자의 조금 앞에서부터
        print(f"      기준: {x[at:at + 110]!r}\n      지금: {y[at:at + 110]!r}")
    print("    워드 파일:", *paths, sep="\n      ")


def _paragraphs(path):
    """문단, 표의 머리, 칸의 머리마다의 XML."""
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode()
    return re.findall(r"<w:p>.*?</w:p>|<w:tblPr>.*?</w:tblGrid>|<w:tcPr>.*?</w:tcPr>", xml)


def _words(xml):
    return "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", xml))


if __name__ == "__main__":
    what, *more = sys.argv[1:] or [""]
    if what == "record" and not more:
        record()
    elif what in ("fast", "full", "shake") and more in ([], ["real"]):
        sys.exit(compare(what, real=bool(more)))
    else:
        sys.exit(__doc__)
