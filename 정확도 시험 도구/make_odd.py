"""실제 PDF에는 드문 모양을 담은 PDF를 만들어 작업 폴더의 odd에 모은다. 안전망(check.py)이 쓴다.

    python make_odd.py     x_이름.pdf는 여기서 그린 것, test_이름.pdf는 프로그램의 시험(tests)이 만드는 것

실제 PDF만으로는 지나가지 않는 코드가 있다. 그런 곳을 밟는 PDF가 더 필요하면 여기에 함수를 하나 더하고 DRAWINGS에 적는다.
"""
import glob
import os
import random
import re
import shutil

import pymupdf

import workspace

FONT, BOLD = "C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/malgunbd.ttf"
BODY = ["이 문서는 정리한 뒤에도 결과가 똑같은지 확인하려고 만든 것이며 여러 줄에 걸쳐 이어지는",
        "본문이 들어 있다. 줄이 바뀌어도 한 문단으로 이어져야 하고 다음 문단은 따로 있어야 한다.",
        "담당 부서는 접수된 서류를 살펴보고 결과를 신청인에게 알려야 한다."]


class Pdf:
    """이어 부르며 쪽을 채우는 PDF. 글은 기준선의 자리(x, y)에 놓는다."""

    def __init__(self):
        self.doc = pymupdf.open()

    def page(self, w=595, h=842):
        self.p = self.doc.new_page(width=w, height=h)
        self.p.insert_font(fontname="kr", fontfile=FONT)
        self.p.insert_font(fontname="kb", fontfile=BOLD)
        return self

    def text(self, x, y, s, size=11, **kw):
        self.p.insert_text((x, y), s, fontname="kr", fontsize=size, **kw)
        return self

    def body(self, x=60, y=100, lines=BODY, size=11, pitch=18):
        for i, s in enumerate(lines):
            self.text(x, y + i * pitch, s, size)
        return self

    def line(self, a, b, **kw):
        self.p.draw_line(a, b, **kw)
        return self

    def photo(self, box, draw, dpi=200):
        """draw가 그린 작은 쪽을 사진으로 찍어 box 자리에 넣는다."""
        r, doc = pymupdf.Rect(box), pymupdf.open()
        small = doc.new_page(width=r.width, height=r.height)
        small.insert_font(fontname="kr", fontfile=FONT)
        draw(small)
        self.p.insert_image(r, pixmap=small.get_pixmap(dpi=dpi))
        return self

    def save(self, name, **kw):
        self.doc.save(f"{workspace.folder('odd')}/x_{name}.pdf", **kw)


# ---------------------------------------------------------------- 글

def makers():
    """만든 프로그램마다 띄어쓰기를 넣는 버릇이 다르다."""
    for maker in ("Microsoft® Word 2019", "Hancom PDF 1.3.0", "어떤 프로그램"):
        q = Pdf().page().body(lines=["제 3 조 2항에 따라 10 일 안에 신청서 를 내야 한다. (주)한국 은 2024 년에 세웠다.", *BODY])
        q.doc.set_metadata({"producer": maker, "creator": maker})
        q.save("만든곳_" + "".join(c for c in maker if c.isalnum())[:8])


def hyphens():
    """영어 하이픈과 부드러운 하이픈, 나뉜 전화번호와 연도, 한자."""
    q = Pdf().page().body(lines=[
        "The converter should keep every word of the document and join a hyphen-",
        "ated word when the line breaks in the middle of it, so that the reader can copy re-",
        "sults without any trouble. A soft hyphen may also appear at the end of a li\u00ad",
        "ne like this one, and the Korean-", "Chinese dictionary stays the same."])
    q.body(y=220, lines=[
        "자세한 내용은 담당자에게 문의하시기 바랍니다. 사무실 전화번호는 다음과 같으며 전화 02-1234-",
        "5678 로 연락하면 된다. 이 내용은 2024", "년 3월까지 유효하고 그 뒤에는 다시 정한다. 今年度豫算案槪要說明資料目次別添參考資料一覽表收",
        "錄內容確認要望事項整理結果報告書作成"])
    q.save("하이픈")


def quote():
    q = Pdf().page().body().body(80, 220)
    q.line((66, 208), (66, 262), color=(0.6, 0.6, 0.6), width=2).body(60, 320).save("인용")


def picture_numbers():
    """글 앞에 그림으로 놓인 번호."""
    q = Pdf().page()
    for i in range(3):
        y = 100 + 60 * i
        q.photo((60, y - 12, 76, y + 4),
                lambda p: p.insert_text((3, 13), str(i + 1), fontname="kr", fontsize=13), dpi=600)
        q.text(84, y, f"그림 번호가 붙은 {i + 1}번째 항목의 내용이다.")
    q.save("그림번호")


# ---------------------------------------------------------------- 색

def colors():
    """회색·CMYK·반투명 색과 색 없는 도형."""
    q = Pdf().page().body()
    for i, c in enumerate(((0.2,), (0.85,), (0, 0.8, 0.9, 0.1), (0.1, 0, 0, 0), (0.9, 0.2, 0.2), (1, 1, 1))):
        y = 200 + 40 * i
        q.p.draw_rect((60, y, 300, y + 26), color=None, fill=c)
        q.text(70, y + 17, f"색칠한 띠 {i}번 글", color=(1, 1, 1) if i in (0, 2, 4) else (0, 0, 0))
        q.line((320, y + 10), (500, y + 10), color=c, width=1)
    s = q.p.new_shape()
    s.draw_rect((60, 460, 300, 490))
    s.finish(color=None, fill=(0, 0.3, 0.8), fill_opacity=0.25)
    s.draw_rect((60, 500, 300, 530))
    s.finish(color=(0, 0, 0), fill=None, stroke_opacity=0.02)
    s.draw_rect((60, 540, 300, 570))
    s.finish(color=None, fill=(0.5, 0.5, 0.5), fill_opacity=0.03)
    s.commit()
    q.text(70, 480, "반투명 띠 위의 글").text(70, 556, "거의 안 보이는 띠").save("색")


def light_text():
    """밝은 바탕을 옮기지 못하면 안 보이게 될 글자들."""
    q = Pdf().page().body().text(60, 220, "밝은 노란 글자이다.", 12, color=(1, 1, 0.3))
    q.text(60, 250, "밝은 회색 글자이다.", 12, color=(0.95, 0.95, 0.95))
    q.text(60, 280, "연한 하늘색 글자이다.", 12, color=(0.6, 1, 1)).save("밝은글자")


# ---------------------------------------------------------------- 그림

def crowded_map():
    """선이 아주 많은 지도."""
    r = random.Random(1)
    q = Pdf().page().body()
    s = q.p.new_shape()
    for _ in range(6600):
        x, y = r.uniform(60, 530), r.uniform(200, 700)
        s.draw_line((x, y), (x + r.uniform(-9, 9), y + r.uniform(4, 9)))
        s.finish(color=(r.random() * 0.6,) * 3, width=0.3)
    s.draw_rect((60, 200, 530, 700))
    s.finish(color=(0, 0, 0))
    s.commit()
    q.save("지도")


def charts():
    """선으로 그린 그래프. 하나는 그래프 바로 옆까지 글이 이어진다."""
    for name, near in (("그래프", None), ("그래프와글", "그래프 옆까지 이어지는 아주 긴 설명 글이 이렇게 놓여 있다")):
        q = Pdf().page().body()
        s = q.p.new_shape()
        s.draw_line((100, 260), (100, 420))
        s.draw_line((100, 420), (420, 420))
        s.finish(color=(0, 0, 0))
        points = [(100 + 40 * i, 400 - (i * 37) % 110) for i in range(9)]
        for a, b in zip(points, points[1:]):
            s.draw_curve(a, ((a[0] + b[0]) / 2, a[1] - 12), b)
            s.finish(color=(0.1, 0.3, 0.8), width=1.5, closePath=False)
        for i in range(6):
            s.draw_rect((120 + 50 * i, 420 - 20 * (i + 1) / 2, 140 + 50 * i, 420))
            s.finish(fill=(0.4, 0.6, 0.9), color=None)
        s.commit()
        for i in range(5):
            q.text(66, 424 - 40 * i, f"{i * 25}", 8)
        for i in range(8):
            q.text(112 + 40 * i, 434, f"{2016 + i}", 8)
        if near:
            q.text(300, 340, near, 9)
        q.body(60, 500).save(name)


def photos():
    """가로로 잘려 이어 붙은 사진, 나란한 사진 둘, 칸 속의 사진."""
    q = Pdf().page().body()
    for i in range(5):
        q.photo((100, 200 + 30 * i, 400, 230 + 30 * i),
                lambda p: p.draw_rect((0, 0, 300, 30), color=None, fill=(0.2 + 0.1 * i, 0.5, 0.7)))
    for x in (100, 320):
        q.photo((x, 420, x + 180, 540), lambda p: p.draw_circle((90, 60), 40, fill=(0.8, 0.3, 0.3)))
    for y in (580, 700):
        q.line((60, y), (500, y))
    for x in (60, 280, 500):
        q.line((x, 580), (x, 700))
    q.photo((80, 590, 260, 690), lambda p: p.draw_oval((20, 10, 160, 90), fill=(0.3, 0.7, 0.4)))
    q.text(300, 640, "오른쪽 칸의 설명").save("사진들")


# ---------------------------------------------------------------- 스캔본

def _written(lines):
    """글이 찍힌 사진을 그리는 함수."""
    def draw(p):
        for i, s in enumerate(lines):
            p.insert_text((60, 100 + 20 * i), s, fontname="kr", fontsize=12)
    return draw


def scanned():
    """글자를 숨겨 둔 스캔본, 글이 없는 사진, 진짜 글자를 한 줄 얹은 스캔본."""
    q = Pdf().page().photo((0, 0, 595, 842), _written(BODY))
    for i, s in enumerate(BODY * 3):
        q.text(60, 100 + 20 * i, s, 12, render_mode=3)
    q.save("숨은글자")

    def circles(p):
        for i in range(5):
            p.draw_circle((150 + 60 * i, 300), 25, color=(0.3, 0.3, 0.3), fill=(0.7, 0.7, 0.7))
    Pdf().page().photo((0, 0, 595, 842), circles).save("글없는사진")
    q = Pdf().page().text(60, 60, "스캔본에 얹은 진짜 글자 한 줄이다.")
    q.photo((0, 80, 595, 842), _written(BODY * 2)).save("일부만글자")


# ---------------------------------------------------------------- 쪽의 모양

def headings():
    """되풀이되는 머리글: 장 제목이 본문에도 있는 것, 색 띠 속의 쪽 번호, 쪽을 넘어 이어지는 표."""
    q = Pdf()
    for i in range(5):
        q.page().text(60, 40, "제1장 총칙과 목적", 9).body(lines=["제1장 총칙과 목적", *BODY] if i == 0 else BODY)
        q.text(200, 420, f"{i + 1}번째 쪽의 다른 글이다.")
        q.p.draw_rect((270, 800, 325, 822), color=None, fill=(0.8, 0.88, 0.95))
        q.text(293, 815, str(i + 1), 10)
        ys = [500 + 24 * k for k in range(5)]
        for y in ys:
            q.line((60, y), (500, y))
        for x in (60, 200, 350, 500):
            q.line((x, ys[0]), (x, ys[-1]))
        for k, row in enumerate([("구분", "수량", "비고")] + [(f"품목 {i}-{m}", str(100 * i + m), "없음") for m in range(3)]):
            for x, s in zip((60, 200, 350), row):
                q.text(x + 8, ys[k] + 16, s, 10)
    q.save("머리글과표")
    q = Pdf()
    for i in range(4):
        title = f"제{i + 1}장 업무 안내"
        q.page().text(60, 40, title, 9).body(lines=[title, *BODY]).text(480, 815, f"- {i + 11} -", 9)
    q.save("장제목")


def two_up():
    """두 쪽을 한 장에 모아 찍은 것과, 비슷하지만 아닌 것(가운데를 넘는 선, 좁은 틈)."""
    for name, gap, crossing in (("모아찍기", 595, False), ("모아찍기아님", 595, True), ("모아찍기좁음", 556, False)):
        q = Pdf().page(1190, 842)
        for off, side in ((0, "왼쪽"), (gap, "오른쪽")):
            for i in range(17):
                q.text(60 + off, 90 + 22 * i, f"{side} {i}번째 줄의 글이 여기에 놓여 있고 " + BODY[i % 3][:26])
        if crossing:
            q.line((400, 600), (800, 600))
        q.save(name)


def two_columns():
    """두 단 문서. 마지막 쪽은 한 단만 찼다."""
    q, column = Pdf(), ["두 단으로 나뉜 글의 왼쪽 단이며", "줄마다 단의 끝까지 글이 차서",
                        "다음 줄로 이어지는 모양을 갖춘", "본문을 여러 줄 넣어 두 단으로"] * 5
    for i in range(3):
        q.page().body(50, 90, column, 11, 17)
        if i < 2:
            q.body(320, 90, column, 11, 17)
    q.save("두단")


def turned():
    """돌아간 쪽, 누운 글자, 빈 쪽, 표만 있는 가로 문서."""
    for angle in (90, 180, 270):
        q = Pdf().page().body()
        q.p.set_rotation(angle)
        q.save(f"회전{angle}")
    q = Pdf().page()
    for i, s in enumerate(BODY):
        q.text(300 + 20 * i, 200, s, rotate=270)
    q.save("누운글자")
    Pdf().page().save("빈쪽")
    q = Pdf().page(842, 595)
    for y in range(60, 500, 24):
        q.line((40, y), (800, y))
    for x in range(40, 801, 95):
        q.line((x, 60), (x, 492))
    for r in range(18):
        for c in range(8):
            s = f"항목{c}" if not r else f"{r * c * 37:,}" if c else f"행{r}"
            q.text(46 + 95 * c, 76 + 24 * r, s, 9)
    q.save("가로표")


def broken():
    """열 수 없는 파일들."""
    for name, data in (("깨짐", b"%PDF-1.4 broken"), ("빈파일", b""), ("아님", b"<html>")):
        with open(f"{workspace.folder('odd')}/x_{name}.pdf", "wb") as f:
            f.write(data)
    Pdf().page().text(60, 100, "비밀").save("암호", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="1", owner_pw="2")


DRAWINGS = (makers, hyphens, quote, picture_numbers, colors, light_text, crowded_map, charts, photos, scanned,
            headings, two_up, two_columns, turned, broken)


# ---------------------------------------------------------------- 시험이 만드는 PDF

class _Collector:
    """프로그램의 시험이 PDF를 저장할 때마다 한 벌씩 챙겨 두는 pytest 도우미."""

    def __init__(self):
        self.test, self.count = "", 0

    def pytest_runtest_setup(self, item):
        self.test, self.count = re.sub(r"[^\w\[\]-]+", "_", item.name)[:70], 0

    def keep(self, path):
        self.count += 1
        shutil.copy(path, f"{workspace.folder('odd')}/{self.test}_{self.count}.pdf")


def collect_from_tests():
    """프로그램의 시험을 돌리며 그 시험들이 만드는 PDF를 모은다. 창과 작업 프로세스를 띄우는 시험은 PDF와 상관없어 뺀다."""
    import pytest
    collector, save = _Collector(), pymupdf.Document.save

    def save_and_keep(doc, where, *args, **kw):
        result = save(doc, where, *args, **kw)
        if isinstance(where, (str, os.PathLike)) and str(where).lower().endswith(".pdf"):
            collector.keep(where)
        return result

    pymupdf.Document.save = save_and_keep
    try:
        tests = [f for f in sorted(glob.glob(workspace.PROGRAM + "/tests/test_*.py"))
                 if os.path.basename(f) not in ("test_app.py", "test_runner.py")]
        pytest.main(["-q", "-p", "no:cacheprovider", *tests], plugins=[collector])
    finally:
        pymupdf.Document.save = save


def make():
    for draw in DRAWINGS:
        draw()
    collect_from_tests()
    print("특이한 PDF", len(glob.glob(workspace.WORK + "/odd/*.pdf")), "개")


if __name__ == "__main__":
    make()
