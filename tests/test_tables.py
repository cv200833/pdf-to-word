"""표를 바르게 찾고 옮기는지."""
import pytest
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml.ns import qn

from helpers import convert, convert_text, fill, tables, texts, width


def test_표는_워드_표로_옮기고_본문에_중복하지_않는다(pdf):
    p = pdf().page().text(72, 80, "아래 표를 참고한다.").grid(
        [72, 200, 330, 460], [100, 125, 150, 175],
        [["품목", "수량", "단가"], ["사과", "10", "1,000"], ["배", "20", "2,500"]]).text(72, 220, "표 아래 문장이다.").save()
    _, paras, d = convert_text(p)
    assert paras == ["아래 표를 참고한다.", "표 아래 문장이다."]
    assert [[c.text for c in r.cells] for r in d.tables[0].rows] == [
        ["품목", "수량", "단가"], ["사과", "10", "1,000"], ["배", "20", "2,500"]]


def test_병합된_칸도_내용이_남는다(pdf):
    q = pdf().page()
    for a, b in [((72, 100), (330, 100)), ((72, 125), (330, 125)), ((72, 150), (330, 150)),
                 ((72, 100), (72, 150)), ((330, 100), (330, 150)), ((200, 125), (200, 150))]:
        q.p.draw_line(a, b)
    p = q.text(76, 115, "합친 제목 칸", 10).text(76, 140, "왼쪽", 10).text(204, 140, "오른쪽", 10).save()
    t = convert_text(p)[2].tables[0]
    assert [c.text for c in t.rows[0].cells] == ["합친 제목 칸", "합친 제목 칸"]  # python-docx는 병합 칸을 두 번 돌려준다
    assert [c.text for c in t.rows[1].cells] == ["왼쪽", "오른쪽"]


def test_표는_본문_너비로_펴고_칸_비율과_정렬을_유지한다(pdf):
    q = pdf().page().grid([72, 132, 372, 472], [100, 130, 190], [["", "", ""], ["", "", ""]])
    q.text(92, 119, "번호", 10).text(242, 119, "제목", 10).text(410, 119, "금액", 10)
    q.text(97, 164, "1", 10).text(136, 164, "왼쪽에 붙은 글", 10).text(432, 164, "12,500", 10)
    d = convert(q.save())
    t, s = d.tables[0], d.sections[0]
    w = [c.width.pt for c in t.columns]
    assert sum(w) == pytest.approx((s.page_width - s.left_margin - s.right_margin) / 12700, abs=2)
    assert w[1] / w[0] == pytest.approx(4, abs=.3)
    al = lambda r, c: t.cell(r, c).paragraphs[0].alignment
    assert al(0, 0) == AL.CENTER and al(1, 1) in (None, AL.LEFT) and al(1, 2) == AL.RIGHT
    assert fill(t.cell(0, 0)) == "F2F2F2" and fill(t.cell(1, 0)) is None  # 제목 행은 옅은 회색


def test_표의_원래_색을_유지한다(pdf):
    q = pdf().page()
    q.p.draw_rect((72, 100, 472, 130), color=None, fill=(0, .2, .4))
    q.grid([72, 272, 472], [100, 130, 160], [["", ""], ["사과", "배"]])
    q.text(80, 119, "흰 제목", 10, color=(1, 1, 1))
    c = convert(q.save()).tables[0].cell(0, 0)
    assert fill(c) == "003366" and str(c.paragraphs[0].runs[0].font.color.rgb) == "FFFFFF"


def test_넓은_글상자는_한_칸짜리_표로_만든다(pdf):
    q = pdf().page().text(72, 80, "상자 위 문장이다.")
    q.p.draw_rect((72, 100, 472, 160), color=(0, 0, 1), fill=(.9, .95, 1), width=1)
    d = convert(q.text(84, 122, "상자 안 첫째 줄").text(84, 144, "- 상자 안 둘째 줄").text(72, 200, "상자 아래 문장이다.").save())
    c = d.tables[0].cell(0, 0)
    assert len(d.tables[0]._cells) == 1 and [p.text for p in c.paragraphs] == ["상자 안 첫째 줄", "상자 안 둘째 줄"]
    assert fill(c) in ("E5F2FF", "E6F2FF") and texts(d) == ["상자 위 문장이다.", "상자 아래 문장이다."]


def test_다음_쪽으로_이어지는_표는_하나로_잇는다(pdf):
    q = pdf()
    head = ["번호", "내용"]
    for k in range(2):
        q.page().grid([72, 172, 472], [100 + 30 * i for i in range(4)], [head, [f"{k}1", "가"], [f"{k}2", "나"]])
    d = convert(q.save())
    assert len(d.tables) == 1
    assert [r.cells[0].text for r in d.tables[0].rows] == ["번호", "01", "02", "11", "12"]


def test_점선으로_나눈_행을_따로_나눈다(pdf):
    q = pdf().page()
    for x in (72, 272, 472):
        q.p.draw_line((x, 100), (x, 160))
    for y in (100, 160):
        q.p.draw_line((72, y), (472, y))
    for i in range(330):
        q.p.draw_line((73 + i * 1.2, 130), (73.4 + i * 1.2, 130), width=.4)
    q.text(80, 120, "사과").text(280, 120, "배").text(80, 150, "감").text(280, 150, "귤")
    assert [c.text for c in convert(q.save()).tables[0]._cells] == ["사과", "배", "감", "귤"]


def test_행_사이에_선이_없는_숫자_표를_줄마다_나눈다(pdf):
    q = pdf().page().grid([72, 172, 272, 372], [100, 120, 200], [["시도", "2021년", "2022년"]])
    for k, (a, b, c) in enumerate((("서울", "1,358", "1,271"), ("부산", "450", "505"), ("대구", "368", "335"), ("인천", "603", "614"))):
        q.text(80, 136 + 18 * k, a).text(180, 136 + 18 * k, b).text(280, 136 + 18 * k, c)
    t = convert(q.save()).tables[0]
    assert len(t.rows) == 5 and [c.text for c in t.rows[2].cells] == ["부산", "450", "505"]


def test_쪽_끝에서_가로줄이_없는_표도_찾는다(pdf):
    q = pdf().page()
    for x in (72, 272, 472):
        q.p.draw_line((x, 72), (x, 140))
    q.p.draw_line((72, 140), (472, 140))
    q.text(80, 90, "앞쪽에서 이어진 칸").text(280, 90, "오른쪽 칸의 글")
    assert [c.text for c in convert(q.save()).tables[0]._cells] == ["앞쪽에서 이어진 칸", "오른쪽 칸의 글"]


def test_좁은_칸의_글이_꺾이지_않게_글자_크기를_줄인다(pdf):
    q = pdf().page().grid([72, 122, 172, 222, 272, 322, 372, 422, 472, 522], [100, 120, 140], [[""] * 9] * 2)
    for i in range(9):
        q.text(74 + i * 50, 114, "종합소득세", 9).text(74 + i * 50, 134, "124,720,893", 8.5)
    c = convert(q.save()).tables[0].cell(1, 0).paragraphs[0].runs[0]
    assert c.font.size.pt <= 8


def test_두_줄에_칠한_형광펜을_표로_보지_않는다(pdf):
    q = pdf().page()
    for y, s in ((90, "형광펜으로 칠한 문장이 길어서"), (106, "두 줄에 걸쳐 있다.")):
        q.p.draw_rect((72, y, 72 + width(s), y + 16), color=None, fill=(1, 1, 0))
        q.text(72, y + 12, s)
    d = convert(q.save())
    assert not d.tables and "".join(texts(d)).replace(" ", "") == "형광펜으로칠한문장이길어서두줄에걸쳐있다."
    assert all(r._r.xpath("w:rPr/w:shd") for r in d.paragraphs[0].runs if r.text.strip())


def test_다음_쪽의_첫_자료_행이_앞쪽과_같아도_남긴다(pdf):
    head, same = ["지역", "수량", "비고"], ["서울", "1", "신규"]
    q = pdf().page().grid([72, 200, 330, 460], [700, 722, 744, 766], [head, same, ["부산", "2", "유지"]])
    q.page().grid([72, 200, 330, 460], [72, 94, 116, 138], [head, same, ["대구", "3", "유지"]])
    t, = tables(q.save())
    assert [[c.text for c in r.cells] for r in t.rows] == [head, same, ["부산", "2", "유지"], same, ["대구", "3", "유지"]]


def test_글이_없는_쪽에_놓인_작은_표도_제자리에_둔다(pdf):
    def place(x):
        d = convert(pdf().page().grid([x, x + 100, x + 200], [100, 122, 144], [["가나", "1"], ["다라", "2"]]).save())
        jc = d.tables[0]._tbl.tblPr.find(qn("w:jc"))
        return None if jc is None else jc.get(qn("w:val"))
    assert [place(x) for x in (72, 197.5, 340)] == [None, "center", "right"]


def test_거꾸로_돌아가며_그린_네모_틀도_상자로_본다(pdf):
    found = []
    for corners in ([(72, 100), (472, 100), (472, 160), (72, 160)], [(72, 100), (72, 160), (472, 160), (472, 100)]):
        q = pdf().page().text(72, 80, "안내").text(84, 135, "네모 틀 안에 적은 글이다.").text(72, 200, "본문이 이어진다.")
        s = q.p.new_shape()
        s.draw_polyline(corners + corners[:1])
        s.finish(color=(0, 0, 0), closePath=True)
        s.commit()
        found.append(len(convert(q.save()).tables))
    assert found == [1, 1]


def lined_fill(q, x0, y0, x1, y1, color):
    """한글(HWP)처럼 선 넷을 이어 그려 칠한 네모."""
    s = q.p.new_shape()
    s.draw_polyline([(x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)])
    s.finish(color=None, fill=color, closePath=False)
    s.commit()


def test_선_넷으로_칠한_칸의_색도_옮긴다(pdf):
    xs, ys, blue, navy = [72, 200, 330], [100, 122, 144, 166], (0.9, 0.93, 0.97), (0.1, 0.2, 0.4)
    q = pdf().page()
    lined_fill(q, 72, 100, 200, 122, blue)
    lined_fill(q, 200, 100, 330, 122, navy)
    lined_fill(q, 72, 144, 330, 166, blue)  # 칸 둘에 걸쳐 칠했다가 한 칸은 흰색으로 덮었다
    lined_fill(q, 200, 144, 330, 166, (1, 1, 1))
    q.grid(xs, ys, [["지역", ""], ["서울", "1"], ["부산", "2"]]).text(204, 115, "수량", 10, color=(1, 1, 1))
    t, = tables(q.save())
    assert [[fill(c) for c in r.cells] for r in t.rows] == [["E5EDF7", "1A3366"], [None, None], ["E5EDF7", None]]
    assert str(t.cell(0, 1).paragraphs[0].runs[0].font.color.rgb) == "FFFFFF"  # 짙은 칸의 흰 글자는 그대로 둔다


def test_선_넷으로_칠한_작은_칸의_글자를_윤곽선으로_보지_않는다(pdf):
    q = pdf().page()
    lined_fill(q, 72, 100, 92, 114, (0.9, 0.93, 0.97))
    q.grid([72, 92, 200], [100, 114, 128], [["", "내용"], ["", "내용"]]).text(79, 111, "1", 10).text(79, 125, "2", 10)
    t, = tables(q.save())
    assert [fill(r.cells[0]) for r in t.rows] == ["E5EDF7", None]


def test_짙은_칸의_안_보일_글자는_흰색으로_쓴다(pdf):
    q = pdf().page()
    lined_fill(q, 72, 100, 200, 122, (0.1, 0.2, 0.34))
    q.grid([72, 200, 330], [100, 122, 144], [["", "제목"], ["가나", "다라"]])
    q.text(100.5, 115.5, "붙임", 10, color=(0.3, 0.3, 0.3)).text(100, 115, "붙임", 10, color=(1, 1, 1))  # 그림자를 깐 흰 글자
    cell = tables(q.save())[0].cell(0, 0)
    assert cell.text == "붙임" and str(cell.paragraphs[0].runs[0].font.color.rgb) == "FFFFFF"
