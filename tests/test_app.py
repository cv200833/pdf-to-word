import time
import tkinter as tk

import pytest

import app
from screen import stacks


@pytest.fixture(scope="module")
def tk_root():
    # 한 프로세스에서 tk.Tk()를 여러 번 만들면 Tcl 파일 읽기가 가끔 실패해서 하나만 만든다(실제 프로그램도 하나만 만든다)
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def window(tk_root):
    top = tk.Toplevel(tk_root)
    top.withdraw()
    w = app.App(top)
    yield w
    w.stop()
    top.destroy()


def pump(w, until, limit=10):
    """until이 참이 될 때까지 창을 돌린다."""
    end = time.time() + limit
    while not until() and time.time() < end:
        w.root.update()
        time.sleep(0.02)
    assert until()


def shown(w):
    """보이는 단추들의 글. 큰 단추가 먼저다."""
    return [b["text"] for b in w.buttons.pack_slaves()]


def wait_done(w, limit=60):
    end = time.time() + limit
    while w.running and time.time() < end:
        w.root.update()
        time.sleep(0.02)
    assert not w.running


def test_폴더를_고르고_시작하면_변환하고_결과를_보여준다(window, pdf, tmp_path):
    pdf("문서/a.pdf").page().text(72, 100, "첫 문서이다.").save()
    (tmp_path / "문서/깨짐.pdf").write_text("<html>")
    window.set_source(str(tmp_path / "문서"))
    assert window.out.get() == str(tmp_path / "문서" / "워드 변환 결과")
    window.start()
    assert str(window.start_button["state"]) == "disabled" and shown(window) == ["워드 파일 보기", "멈추기"]
    wait_done(window)
    assert (tmp_path / "문서/워드 변환 결과/a.docx").exists()
    assert list((tmp_path / "문서/워드 변환 결과").glob("변환 결과*.xlsx"))
    assert "성공 1" in window.counts.get() and "실패 1" in window.counts.get()
    rows = [window.table.item(i, "values") for i in window.table.get_children()]
    assert [r[0] for r in rows] == ["깨짐.pdf"] and "PDF가 아닙니다" in rows[0][2] and window.trouble.winfo_manager()
    assert window.status.get() == "변환을 마쳤습니다" and "1개를 워드로" in window.detail.get() and "1개는" in window.detail.get()
    assert shown(window) == ["워드 파일 보기", "다시 하기"]


def test_문제가_없으면_살펴볼_파일_칸을_보여주지_않는다(window, pdf, tmp_path):
    pdf("문서/a.pdf").page().text(72, 100, "첫 문서이다.").save()
    window.set_source(str(tmp_path / "문서"))
    window.start()
    wait_done(window)
    assert window.status.get() == "모두 워드로 바꿨습니다" and not window.trouble.winfo_manager() and not window.counts.get()
    window.start()  # 새로 바꿀 것이 없다
    wait_done(window)
    assert window.status.get() == "이미 모두 바꿔 두었습니다" and "지우고" in window.detail.get()


def test_폴더를_고르면_PDF가_몇_개인지_알려주고_누를_때까지_기다린다(window, pdf, tmp_path):
    assert shown(window) == ["폴더 고르기"]
    for n in ("모음/a.pdf", "모음/b.pdf"):
        pdf(n).page().save()
    window.set_source(str(tmp_path / "모음"))
    pump(window, lambda: "2개" in window.status.get())
    assert not window.running and shown(window) == ["워드로 바꾸기"]


def test_목록이_생겨_창이_길어져도_화면_밖으로_나가지_않는다(window):
    screen = window.root.winfo_screenheight()
    for y, now in ((screen - 300, 200), (0, 200)):
        height, top = app.grown(now, y, 5000, screen)
        assert now <= height and top >= 0 and top + height <= screen
    assert app.grown(300, 40, 500, 1000) == (500, 40)  # 자리가 넉넉하면 옮기지 않는다


def test_멈추면_이어서_할_수_있다고_알려준다(window, pdf, tmp_path):
    pdf("모음/a.pdf").page().text(72, 100, "문서").save()
    window.set_source(str(tmp_path / "모음"))
    window.start()
    window.stop()
    wait_done(window)
    assert window.status.get() == "멈췄습니다" and shown(window)[0] == "이어서 하기"


def test_종이_더미는_남은_만큼_줄고_끝난_만큼_쌓인다():
    assert stacks.sheets(0, 100) == 0 and stacks.sheets(1, 1000) == 1  # 하나라도 있으면 보인다
    assert stacks.sheets(100, 100) == stacks.MOST > stacks.sheets(50, 100) > stacks.sheets(10, 100)
    assert stacks.sheets(0, 0) == 0


@pytest.mark.parametrize("make,message", [(False, "폴더를 찾을 수 없습니다"), (True, "이 폴더에는 PDF가 없습니다")])
def test_잘못된_폴더면_이유를_알려준다(window, tmp_path, make, message):
    if make:
        (tmp_path / "빈").mkdir()
    window.set_source(str(tmp_path / "빈"))
    window.start()
    wait_done(window)
    assert message in window.status.get()


def test_남은_시간을_읽기_쉽게_보여준다():
    assert app.friendly_time(40) == "1분 이내"
    assert app.friendly_time(150) == "약 3분"
    assert app.friendly_time(5000) == "약 1시간 23분"


def test_실행하면_프로그램이_있는_폴더를_누르지_않아도_바로_변환한다(window, pdf, tmp_path):
    for n in ("모음/a.pdf", "모음/하위/b.pdf"):
        pdf(n).page().text(72, 100, "문서").save()
    window.use_home(str(tmp_path / "모음"))
    end = time.time() + 10
    while not window.running and time.time() < end:
        window.root.update()
        time.sleep(0.02)
    assert window.running
    wait_done(window)
    out = tmp_path / "모음/워드 변환 결과"
    assert (out / "a.docx").exists() and not (out / "하위").exists()


def test_같은_폴더를_두_창에서_동시에_변환하지_않는다(window, tk_root, pdf, tmp_path):
    pdf("모음/a.pdf").page().text(72, 100, "문서").save()
    top = tk.Toplevel(tk_root)
    top.withdraw()
    other = app.App(top)
    try:
        window.set_source(str(tmp_path / "모음"))
        other.set_source(str(tmp_path / "모음"))
        window.start()
        other.start()
        assert not other.running and "이미 변환하고 있습니다" in other.status.get()
        wait_done(window)
        other.start()  # 먼저 하던 창이 끝나면 다시 할 수 있다
        assert other.running
        wait_done(other)
        assert "이미 변환됨 1" in other.counts.get()
    finally:
        other.stop()
        top.destroy()


def test_프로그램_폴더에_PDF가_없으면_직접_고르게_한다(window, tmp_path):
    before = window.status.get()
    window.use_home(str(tmp_path))
    end = time.time() + 1
    while time.time() < end:
        window.root.update()
    assert window.src.get() == "" and window.status.get() == before and not window.running


def test_자동으로_찾는_사이_직접_고른_폴더를_덮어쓰지_않는다(window, pdf, tmp_path):
    pdf("모음/a.pdf").page().save()
    (tmp_path / "다른곳").mkdir()
    window.use_home(str(tmp_path / "모음"))
    window.set_source(str(tmp_path / "다른곳"))
    end = time.time() + 1
    while time.time() < end:
        window.root.update()
    assert window.src.get() == str(tmp_path / "다른곳") and not window.running


def test_한_시간에_가까운_남은_시간을_0시간으로_적지_않는다():
    assert app.friendly_time(3559) == "약 1시간" and app.friendly_time(3541) == "약 1시간"
    assert app.friendly_time(3600) == "약 1시간" and app.friendly_time(5000) == "약 1시간 23분"
