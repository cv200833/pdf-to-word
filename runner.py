"""폴더 안의 PDF를 여러 작업 프로세스로 나누어 모두 변환한다. 어떤 파일이 실패해도 나머지는 계속한다."""
import os
import time
from collections import deque
from multiprocessing.connection import wait

import windows
from report import CHECK, FAILED, OK, SKIPPED, Row
from windows import long_path
from worker import Job, Worker, remove

PART = 12  # 긴 PDF는 이만큼씩 나누어 여러 프로세스가 함께 읽는다
RECYCLE = 200  # 메모리가 쌓이지 않도록 이만큼 처리한 프로세스는 새로 띄운다


def find_pdfs(src):
    """src 바로 안에 있는 PDF 이름 목록. 하위 폴더는 보지 않는다."""
    with os.scandir(long_path(src)) as entries:
        return sorted(e.name for e in entries if e.name.lower().endswith(".pdf") and e.is_file())


def _is_done(src, dst):
    try:
        return os.path.getsize(dst) > 0 and os.path.getmtime(dst) >= os.path.getmtime(src)
    except OSError:
        return False


def _describe(name, r):
    notes = []
    if r.ocr_pages:
        notes.append(f"스캔·그림 {r.ocr_pages}쪽은 글자 인식으로 읽음 (오타가 있을 수 있음)")
    if r.unread_pages:
        notes.append(f"{r.unread_pages}쪽에서 글자를 읽지 못함")
    if not r.chars:
        notes.append("글자가 없는 문서")
    status = CHECK if r.unread_pages or not r.chars else OK
    return Row(name, status, r.pages, r.ocr_pages, r.chars, ", ".join(notes))


def _default_workers():
    """CPU의 4분의 3까지, 프로세스 하나에 메모리 0.6GB를 잡고 정한다. 많아도 12개."""
    return max(1, min(12, (os.cpu_count() or 2) * 3 // 4, int(windows.free_memory() / 2**30 / 0.6)))


class _Board:
    """남은 일과 끝난 일. 긴 PDF는 몇 쪽씩 나누어 읽고, 다 모이면 한 번에 쓴다."""

    def __init__(self, total, on_file):
        self.total, self.on_file = total, on_file
        self.todo, self.rows = deque(), []
        self.parts = {}  # 나누어 읽는 PDF: 이름 -> {시작 쪽: 읽은 쪽들, 아직이면 None}

    def finish(self, row):
        self.rows.append(row)
        if self.on_file:
            self.on_file(row, len(self.rows), self.total)

    def fail(self, name, note):
        """이 PDF는 실패로 적는다. 나누어 읽던 것이면 나머지 부분도 그만둔다."""
        self.parts.pop(name, None)
        self.todo = deque(j for j in self.todo if j.name != name)
        self.finish(Row(name, FAILED, note=note))

    def is_moot(self, job):
        """다른 부분이 이미 실패해서 결과가 필요 없어진 일인가."""
        return job.kind == "part" and job.name not in self.parts

    def receive(self, job, kind, value):
        """작업 프로세스가 job을 마치고 보낸 답 (종류, 값)을 처리한다."""
        if self.is_moot(job):
            return
        if kind == "long":
            starts = range(0, value, PART)
            self.parts[job.name] = dict.fromkeys(starts)
            self.todo.extendleft(job._replace(kind="part", value=(s, min(s + PART, value))) for s in reversed(starts))
        elif kind == "part":
            start, pages = value
            read = self.parts[job.name]
            read[start] = pages
            if None not in read.values():
                del self.parts[job.name]
                self.todo.appendleft(job._replace(kind="write", value=[p for s in sorted(read) for p in read[s]]))
        else:
            remove(job.temp)
            if kind == "done":
                self.finish(_describe(job.name, value))
            else:
                self.fail(job.name, value)


def _plan(names, src, out, board):
    """할 일을 늘어놓는다. 이미 변환해 둔 것은 건너뛴다."""
    mixed = os.path.normcase(src) == os.path.normcase(out)
    for name in names:
        a, b = os.path.join(src, name), os.path.join(out, os.path.splitext(name)[0] + ".docx")
        if _is_done(a, b):
            board.finish(Row(name, SKIPPED))
        elif mixed and os.path.exists(b):  # PDF의 원본일 수 있다
            board.fail(name, "같은 이름의 워드 파일이 이미 있어 덮어쓰지 않았습니다. 저장할 폴더를 따로 골라 주세요")
        else:
            board.todo.append(Job("file", name, a, b))


class _Pool:
    """작업 프로세스들. 죽거나 멈춘 것은 갈아 치우고, 노는 것에는 다음 일을 준다."""

    def __init__(self, board, limit, timeout, convert):
        self.board, self.limit, self.timeout, self.convert = board, limit, timeout, convert
        self.broken_starts = 0
        self.checked = time.monotonic()  # 마지막으로 돌아본 때
        self.workers = []
        self._grow()

    def _grow(self):
        free = sum(not w.job for w in self.workers)  # 켜지는 중이거나 노는 프로세스가 먼저 가져간다
        n = min(self.limit - len(self.workers), len(self.board.todo) - free)
        self.workers += [Worker(self.convert) for _ in range(n)]

    def turn(self):
        """한 바퀴 돌며 소식을 듣고 일을 나누어 준다. 소식이 없으면 0.2초까지 기다린다."""
        ready = set(wait([w.conn for w in self.workers], timeout=0.2))
        self._forgive_sleep()
        for i, w in enumerate(self.workers):
            if not self._listen(w, w.conn in ready):
                self.workers[i] = self._bury(w)
            elif w.ready and not w.job:  # 방금 끝낸 프로세스에도 곧바로 다음 파일을 준다
                self.workers[i] = self._feed(w)
        self.workers = [w for w in self.workers if w]
        if self.board.parts:  # 긴 PDF를 나누어 읽을 때는 손을 더 늘린다
            self._grow()

    def _forgive_sleep(self):
        """PC가 잠들어 있던 시간은 작업 프로세스가 늦은 탓이 아니다. 깨어난 때부터 다시 잰다."""
        now = time.monotonic()
        if now - self.checked > 30:  # 깨어 있으면 1초에도 몇 번씩 돈다
            for w in self.workers:
                w.seen = now
        self.checked = now

    def _is_late(self, w):
        return time.monotonic() - w.seen > self.timeout

    def _listen(self, w, spoke):
        """w가 보낸 소식을 하나 듣는다. 죽었거나 너무 오래 조용하면 거짓."""
        if not spoke:
            return not (self._is_late(w) and (w.job or not w.ready))
        try:
            kind, value = w.conn.recv()
        except (EOFError, OSError):
            return False
        w.seen = time.monotonic()
        if kind == "ready":
            w.ready = True
        elif kind != "alive":
            job, w.job = w.job, None
            self.board.receive(job, kind, value)
        return True

    def _bury(self, w):
        """죽은 w를 치우고, 할 일이 남았으면 대신할 프로세스를 띄운다. 맡고 있던 파일은 실패로 적는다."""
        late, job = self._is_late(w), w.job
        w.close()
        if not job:
            self.broken_starts += 1
            if self.broken_starts > 10:
                raise RuntimeError("변환기를 시작할 수 없습니다")
        elif not self.board.is_moot(job):
            self.board.fail(job.name, "한 쪽을 읽는 데 너무 오래 걸려 건너뛰었습니다" if late else "이 파일을 처리하다 변환기가 멈췄습니다")
        return Worker(self.convert) if self.board.todo else None

    def _feed(self, w):
        """노는 w에 다음 일을 준다. 일이 다 끝났으면 치우고, 일을 많이 한 것은 새로 띄운다."""
        if not self.board.todo:
            if any(o and o.job for o in self.workers):  # 긴 PDF가 나뉘면 일이 더 생긴다
                return w
            w.close()
            return None
        if w.count >= RECYCLE:
            w.close()
            return Worker(self.convert)
        job = self.board.todo.popleft()
        os.makedirs(os.path.dirname(job.dst), exist_ok=True)
        w.give(job)
        return w

    def close(self):
        for w in self.workers:
            if w:
                w.close()


def run(src, out, workers=None, timeout=300, on_file=None, stop=None, convert=None):
    """src의 PDF를 모두 변환해 out에 넣고 파일별 결과(Row) 목록을 돌려준다.

    on_file(row, 끝난 수, 전체 수)는 파일이 하나 끝날 때마다 불린다.
    timeout은 한 쪽도 나아가지 못한 채 기다리는 최대 시간(초)이다.
    """
    names = find_pdfs(src)
    board = _Board(len(names), on_file)
    _plan(names, long_path(src), long_path(out), board)
    pool = _Pool(board, workers or _default_workers(), timeout, convert)
    try:
        while pool.workers and not (stop and stop.is_set()):
            pool.turn()
    finally:
        pool.close()
    return board.rows
