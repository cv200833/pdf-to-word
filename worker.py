"""PDF를 하나씩 맡아 처리하는 작업 프로세스.

파일마다 별도 프로세스에서 처리하므로, 어떤 파일이 멈추거나 프로세스를 죽여도 그 파일만 실패한다.
"""
import hashlib
import os
import time
from multiprocessing import get_context
from typing import NamedTuple

import windows

# 계산 라이브러리가 프로세스마다 메모리를 크게 잡지 않게 한다. numpy를 불러오기 전에 정해야 듣는다
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

LONG = 24  # 이보다 쪽이 많은 PDF는 나누어 읽자고 되돌려 준다


class Job(NamedTuple):
    kind: str  # file(통째로 바꾸기), part(몇 쪽만 읽기), write(읽은 쪽들을 쓰기)
    name: str
    src: str
    dst: str
    value: object = None  # part면 (시작 쪽, 끝 쪽), write면 읽은 쪽들

    @property
    def temp(self):
        """다 쓰기 전까지의 이름. 만들다 만 파일이 결과로 남지 않게 한다. 이름이 길면 '.tmp'도 못 붙이므로 짧게 새로 짓는다."""
        folder, name = os.path.split(self.dst)
        return os.path.join(folder, hashlib.sha256(name.encode("utf-8", "surrogatepass")).hexdigest() + ".tmp")


def _work(conn, convert):
    """작업 프로세스: 한 건씩 받아 처리하고 (종류, 값)을 돌려준다. convert는 시험할 때 바꿔 끼우는 변환 함수."""
    windows.step_aside()
    from converter import ConvertError  # 무거운 부품은 창을 띄우는 프로세스가 아니라 여기서 불러온다
    alive = lambda: conn.send(("alive", None))
    conn.send(("ready", None))
    while True:
        try:
            job = conn.recv()
        except (EOFError, OSError):
            return
        try:
            conn.send(_do(job, convert, alive))
        except ConvertError as e:
            conn.send(("fail", str(e)))
        except Exception as e:
            conn.send(("fail", f"변환 중 오류: {type(e).__name__}: {e}"))


def _do(job, convert, alive):
    import converter
    if job.kind == "part":
        return "part", (job.value[0], converter.read_pages(job.src, *job.value, alive))
    if job.kind == "file" and not convert:
        pages = converter.page_count(job.src)
        if pages > LONG:
            return "long", pages
    if job.kind == "write":
        result = converter.write_file(job.value, job.temp)
    else:
        result = (convert or converter.convert_file)(job.src, job.temp, alive)
    try:
        os.replace(job.temp, job.dst)
    except PermissionError:
        raise converter.ConvertError("워드 파일이 열려 있어 저장하지 못했습니다. 닫고 다시 시작해 주세요") from None
    return "done", result


class Worker:
    """작업 프로세스 하나를 부리는 쪽."""

    def __init__(self, convert):
        ctx = get_context("spawn")
        self.conn, child = ctx.Pipe()
        self.process = ctx.Process(target=_work, args=(child, convert), daemon=True)
        self.process.start()
        child.close()
        self.ready = False  # 일을 받을 준비가 됐는가
        self.job = None  # 지금 맡은 일
        self.count = 0  # 지금까지 맡은 일의 수
        self.seen = time.monotonic()  # 마지막으로 소식을 들은 때

    def give(self, job):
        self.job, self.count, self.seen = job, self.count + 1, time.monotonic()
        try:
            self.conn.send(job)
        except OSError:
            pass  # 그새 죽은 프로세스는 다음 확인 때 실패로 처리된다

    def close(self):
        self.conn.close()
        self.process.kill()
        self.process.join()
        if self.job and self.job.kind != "part":
            remove(self.job.temp)


def remove(path):
    try:
        os.remove(path)
    except OSError:
        pass
