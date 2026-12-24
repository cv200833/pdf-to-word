import os
import threading
import time
from types import SimpleNamespace

import docx
import openpyxl
import pytest

import report
import runner
import worker
from converter import convert_file
from fake_convert import convert as fake
from windows import long_path
from worker import Job


def make(root, *names):
    for n in names:
        p = root / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"%PDF-")
    return root


def go(root, out, **kw):
    kw.setdefault("convert", fake)
    rows = runner.run(str(root), str(out), workers=2, **kw)
    return {r.name.replace("\\", "/"): r for r in rows}


def test_고른_폴더_바로_안의_PDF만_변환하고_하위_폴더는_건드리지_않는다(tmp_path):
    src, out = make(tmp_path / "in", "a.pdf", "b.PDF", "2023년/c.pdf", "2023년/깊은/d.pdf", "메모.txt"), tmp_path / "out"
    (src / "폴더.pdf").mkdir()  # 이름만 .pdf인 폴더
    rows = go(src, out)
    assert set(rows) == {"a.pdf", "b.PDF"}
    assert sorted(p.name for p in out.rglob("*")) == ["a.docx", "b.docx"]


def test_이미_변환한_파일은_건너뛰고_PDF가_새로_바뀌면_다시_한다(tmp_path):
    src, out = make(tmp_path / "in", "a.pdf", "b.pdf"), tmp_path / "out"
    go(src, out)
    later = time.time() + 100
    os.utime(src / "b.pdf", (later, later))
    rows = go(src, out)
    assert rows["a.pdf"].status == report.SKIPPED and rows["b.pdf"].status == report.OK


@pytest.mark.parametrize("name,reason", [("bad.pdf", "손상된 파일"), ("bug.pdf", "뜻밖의 오류"), ("crash.pdf", "멈췄습니다"), ("hang.pdf", "너무 오래")])
def test_문제_파일이_있어도_나머지는_끝까지_한다(tmp_path, name, reason):
    src, out = make(tmp_path / "in", name, *[f"ok{i}.pdf" for i in range(5)]), tmp_path / "out"
    rows = go(src, out, timeout=2)
    assert rows[name].status == report.FAILED and reason in rows[name].note
    assert sum(r.status == report.OK for r in rows.values()) == 5
    assert sorted(p.name for p in out.glob("*")) == [f"ok{i}.docx" for i in range(5)]  # 만들다 만 파일이 남지 않는다


def test_오래_걸려도_진행_중이면_기다린다(tmp_path):
    src = make(tmp_path / "in", "slow.pdf")
    assert go(src, tmp_path / "out", timeout=2)["slow.pdf"].status == report.OK


def test_스캔본과_빈_결과는_확인이_필요하다고_표시한다(tmp_path):
    src = make(tmp_path / "in", "scan.pdf", "empty.pdf", "ok.pdf")
    rows = go(src, tmp_path / "out")
    assert "글자 인식" in rows["scan.pdf"].note and rows["scan.pdf"].status == report.OK
    assert rows["empty.pdf"].status == report.CHECK
    assert rows["ok.pdf"].note == ""


def test_중지하면_남은_파일은_하지_않는다(tmp_path):
    src = make(tmp_path / "in", *[f"slow{i}.pdf" for i in range(20)])
    stop = threading.Event()
    seen = []

    def on_file(row, done, total):
        seen.append((done, total))
        stop.set()

    start = time.time()
    rows = go(src, tmp_path / "out", on_file=on_file, stop=stop)
    assert 1 <= len(rows) <= 4 and time.time() - start < 15
    assert seen[0] == (1, 20)


def test_매우_긴_경로도_처리한다(tmp_path):
    deep = "/".join(["아주 긴 폴더 이름 " + "가" * 40] * 6)
    src = tmp_path / "in"
    os.makedirs(long_path(str(src / deep)))
    with open(long_path(str(src / deep / "a.pdf")), "wb") as f:
        f.write(b"%PDF-")
    rows = go(src / deep, tmp_path / "out" / deep)
    assert [r.status for r in rows.values()] == [report.OK]
    assert os.path.exists(long_path(str(tmp_path / "out" / deep / "a.docx")))


def test_결과_목록은_문제_있는_파일이_먼저_나온다(tmp_path):
    src, out = make(tmp_path / "in", "a.pdf", "bad.pdf", "empty.pdf", "=수식.pdf"), tmp_path / "out"
    path = report.write_report(list(go(src, out).values()), str(out))
    rows = list(openpyxl.load_workbook(path).active.iter_rows(values_only=True))
    assert rows[0][:2] == ("파일", "결과")
    assert [r[0] for r in rows[1:3]] == ["bad.pdf", "empty.pdf"]
    assert ("=수식.pdf", report.OK) in [r[:2] for r in rows]
    assert openpyxl.load_workbook(path).active.cell(4, 1).data_type == "s"


def test_진짜_PDF를_진짜_변환기로_끝까지_돌린다(pdf, tmp_path):
    pdf("in/글.pdf").page().text(72, 100, "글자로 된 문서이다.").save()
    pdf("in/스캔.pdf").page().text(72, 120, "스캔으로 된 문서이다.", 16).scan().save()
    rows = {r.name: r for r in runner.run(str(tmp_path / "in"), str(tmp_path / "out"), workers=2)}
    assert rows["글.pdf"].status == rows["스캔.pdf"].status == report.OK
    assert docx.Document(str(tmp_path / "out/글.docx")).paragraphs[0].text == "글자로 된 문서이다."
    assert "스캔으로 된 문서" in docx.Document(str(tmp_path / "out/스캔.docx")).paragraphs[0].text


def test_긴_PDF는_나누어_읽어도_통째로_바꾼_것과_같다(pdf, tmp_path):
    q = pdf("긴/long.pdf")
    for i in range(40):
        q.page().text(72, 100, f"{i + 1}번째 쪽의 첫 문장이다.").text(72, 130, "다음 문장이 이어진다.").text(290, 815, str(i + 1), 9)
    q.save()
    pdf("긴/short.pdf").page().text(72, 100, "짧은 문서이다.").save()
    rows = {r.name: r for r in runner.run(str(tmp_path / "긴"), str(tmp_path / "out"), workers=4)}
    assert {r.status for r in rows.values()} == {report.OK} and rows["long.pdf"].pages == 40
    convert_file(str(tmp_path / "긴/long.pdf"), str(tmp_path / "one.docx"))
    read = lambda p: [x.text for x in docx.Document(str(p)).paragraphs]
    assert read(tmp_path / "out/long.docx") == read(tmp_path / "one.docx") and len(read(tmp_path / "one.docx")) >= 80
    assert not list((tmp_path / "out").glob("*.tmp"))


def test_남이_만든_워드_파일은_덮어쓰지_않는다(pdf, tmp_path):
    import docx
    pdf("in/계획서.pdf").page().text(72, 100, "PDF로 내보낸 계획서이다.").save()
    mine = docx.Document()
    mine.add_paragraph("내가 쓴 원본")
    mine.save(tmp_path / "in/계획서.docx")
    old = time.time() - 600
    os.utime(tmp_path / "in/계획서.docx", (old, old))
    row, = runner.run(str(tmp_path / "in"), str(tmp_path / "in"), workers=1)
    assert docx.Document(str(tmp_path / "in/계획서.docx")).paragraphs[0].text == "내가 쓴 원본"
    assert row.status == report.FAILED and "이미 있" in row.note


def test_우리가_만든_워드_파일은_PDF가_바뀌면_다시_만든다(pdf, tmp_path):
    p = pdf("in/a.pdf").page().text(72, 100, "처음 내용이다.").save()
    runner.run(str(tmp_path / "in"), str(tmp_path / "out"), workers=1)
    later = time.time() + 100
    os.utime(p, (later, later))
    row, = runner.run(str(tmp_path / "in"), str(tmp_path / "out"), workers=1)
    assert row.status == report.OK


def test_이름이_아주_긴_파일도_바꾼다(pdf, tmp_path):
    name = "가" * 248
    src = tmp_path / "in"
    src.mkdir()
    p = pdf().page().text(72, 100, "긴 이름의 문서이다.").save()
    os.replace(p, runner.long_path(str(src / f"{name}.pdf")))
    row, = runner.run(str(src), str(tmp_path / "o"), workers=1)
    assert row.status == report.OK, row.note


def test_결과_목록은_제어문자가_섞인_이유도_적는다(tmp_path):
    path = report.write_report([report.Row("a.pdf", report.FAILED, note="변환 중 오류: \x02뜻밖")], str(tmp_path))
    assert openpyxl.load_workbook(path).active.cell(2, 6).value == "변환 중 오류: 뜻밖"


def test_PC가_잠들었던_시간은_늦은_것으로_치지_않는다(tmp_path, monkeypatch):
    (tmp_path / "slow.pdf").write_bytes(b"%PDF-")
    began, real = time.monotonic(), time.monotonic
    clock = SimpleNamespace(monotonic=lambda: real() + 1000 * int((real() - began) / 0.5))  # 0.5초마다 1000초씩 잠든다
    monkeypatch.setattr(runner, "time", clock)
    monkeypatch.setattr(worker, "time", clock)
    row, = runner.run(str(tmp_path), str(tmp_path / "o"), workers=1, timeout=20, convert=fake)
    assert row.status == report.OK, row.note


def test_시작하자마자_자꾸_죽으면_그만두고_알린다():
    pool = runner._Pool(runner._Board(1, None), 1, 300, None)
    dead = lambda: SimpleNamespace(job=None, seen=time.monotonic(), close=lambda: None)
    for _ in range(10):
        assert pool._bury(dead()) is None
    with pytest.raises(RuntimeError, match="시작할 수 없습니다"):
        pool._bury(dead())


def test_나누어_읽던_PDF의_한_부분이_실패하면_한_번만_실패로_적는다():
    told = []
    board = runner._Board(1, lambda *a: told.append(a))
    board.receive(Job("file", "a.pdf", "a.pdf", "a.docx"), "long", 30)
    first, second = board.todo.popleft(), board.todo.popleft()  # 두 부분은 이미 맡겼고 하나는 남았다
    board.receive(first, "fail", "이유")
    board.receive(second, "part", (12, ["쪽"]))  # 뒤늦게 온 답은 버린다
    assert not board.todo and [(r.status, r.note) for r in board.rows] == [(report.FAILED, "이유")] and len(told) == 1


def test_나누어_읽던_프로세스가_죽으면_그_PDF는_실패로_적는다():
    board = runner._Board(1, None)
    pool = runner._Pool(board, 1, 300, None)
    board.receive(Job("file", "a.pdf", "a.pdf", "a.docx"), "long", 30)
    dead = SimpleNamespace(job=board.todo.popleft(), seen=time.monotonic(), close=lambda: None)
    assert pool._bury(dead) is None and [r.status for r in board.rows] == [report.FAILED]


def test_오래_일한_프로세스를_새로_띄워도_빠뜨리는_파일이_없다(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RECYCLE", 2)
    src = make(tmp_path / "in", *[f"ok{i}.pdf" for i in range(9)])
    assert [r.status for r in go(src, tmp_path / "out").values()] == [report.OK] * 9


def test_열려_있는_워드_파일은_닫으라고_알려준다(tmp_path):
    src, out = make(tmp_path / "in", "a.pdf"), tmp_path / "out"
    out.mkdir()
    (out / "a.docx").touch()  # 빈 파일은 아직 변환하지 않은 것으로 본다
    with open(out / "a.docx", "rb"):
        row = go(src, out)["a.pdf"]
    assert row.status == report.FAILED and "닫고 다시 시작" in row.note
