"""워드에서 보이는 모양: 글꼴, 제목, 색, 정렬, 빈 줄, 탭."""
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml.ns import qn

from helpers import BODY, bold, convert, para, tables, texts, width


def test_글꼴과_글자_크기를_통일하고_제목을_구분한다(pdf):
    q = pdf().page()
    q.p.insert_font(fontname="ba", fontfile="C:/Windows/Fonts/batang.ttc")
    bold(q, 72, 80, "문서의 큰 제목", 20)
    bold(q, 72, 120, "1. 작은 제목", 13)
    for i, s in enumerate(BODY):
        q.p.insert_text((72, 145 + i * 16), s, fontname="ba", fontsize=9.5)
    d = convert(q.text(72, 240, "* 아주 작은 설명", 7).save())
    assert para(d, "문서의").style.name == "Heading 1" and para(d, "1. 작은").style.name == "Heading 2"
    body = para(d, "정부는")
    assert body.style.name == "Normal" and all(r.font.size.pt == 11 and r.font.name == "Noto Sans KR" for r in body.runs)
    assert para(d, "* 아주").runs[0].font.size.pt < 11


def test_글자_색_굵기_밑줄_취소선_형광펜_위첨자를_유지한다(pdf):
    q = pdf().page().text(72, 100, "앞말 ").text(100, 100, "밑줄말").text(140, 100, "뒷말")
    q.p.draw_line((100, 102), (133, 102), width=.6)
    q.p.draw_rect((72, 128, 105, 143), color=None, fill=(1, 1, 0))
    q.text(72, 140, "강조한").text(110, 140, "글이다").text(72, 180, "취소한글자").text(72, 220, "넓이는 5m").text(121, 216, "2", 7)
    q.p.draw_line((72, 176), (127, 176), width=.6)
    q.text(72, 260, "빨간 글이다", color=(.8, 0, 0))
    bold(q, 72, 300, "굵은 글이다")
    d = convert(q.save())
    assert [r.text.strip() for r in para(d, "앞말").runs if r.underline] == ["밑줄말"]
    assert [r.text.strip() for r in para(d, "강조한").runs if r._r.rPr is not None and r._r.rPr.find(qn("w:shd")) is not None] == ["강조한"]
    assert all(r.font.strike for r in para(d, "취소한").runs)
    assert [r.text for r in para(d, "넓이는").runs if r.font.superscript] == ["2"]
    assert str(para(d, "빨간").runs[0].font.color.rgb) == "CC0000"
    assert para(d, "굵은").runs[0].bold and not para(d, "빨간").runs[0].bold


def test_떨어진_문단_사이만_한_줄_띄운다(pdf):
    q = pdf().page().lines(72, 100, ["- 첫째 항목이다", "- 둘째 항목이다"]).text(72, 160, "멀리 떨어진 문단이다.").text(72, 178, "바로 붙은 문단이다.")
    assert [p.text for p in convert(q.save()).paragraphs] == ["첫째 항목이다", "둘째 항목이다", "", "멀리 떨어진 문단이다.", "바로 붙은 문단이다."]


def test_가운데와_오른쪽_정렬을_유지한다(pdf):
    q = pdf().page().lines(72, 100, BODY, 11)
    right = max(72 + width(t) for t in BODY)
    for y, s, k in ((200, "가운데 놓인 글", 2), (240, "오른쪽 끝에 놓인 글", 1)):
        q.text(72 + (right - 72 - width(s)) / k, y, s)
    d = convert(q.save())
    assert para(d, "정부는").alignment in (None, AL.LEFT)
    assert para(d, "가운데").alignment == AL.CENTER and para(d, "오른쪽").alignment == AL.RIGHT


def test_인용문의_세로줄을_유지한다(pdf):
    q = pdf().page().text(72, 80, "본문이다.").text(90, 120, "인용한 문장이다.").text(90, 138, "- 인용한 항목이다.").text(72, 180, "다시 본문이다.")
    q.p.draw_rect((74, 105, 76, 145), color=None, fill=(.7, .7, .7))
    d = convert(q.save())
    bar = lambda s: para(d, s)._p.pPr is not None and para(d, s)._p.pPr.find(qn("w:pBdr")) is not None
    assert [bar(s) for s in ("본문", "인용한 문장", "인용한 항목", "다시")] == [False, True, True, False]


def test_바탕이_사라져_안_보일_흰_글자는_보이게_한다(pdf):
    q = pdf().page()
    q.text(72, 100, "흰 글자이다", 12, color=(1, 1, 1))
    assert para(convert(q.save()), "흰 글자").runs[0].font.color.rgb is None


def test_차례의_점선을_유지한다(pdf):
    q = pdf().page()
    for i, (a, n) in enumerate((("제1장 서론", "1"), ("제2장 본론", "23"))):
        q.text(72, 100 + i * 20, a).text(140, 100 + i * 20, "." * 100).text(500, 100 + i * 20, n)
    d = convert(q.save())
    assert texts(d) == ["제1장 서론\t1", "제2장 본론\t23"]
    t = d.paragraphs[0]._p.find(".//" + qn("w:tab"))
    assert (t.get(qn("w:val")), t.get(qn("w:leader"))) == ("right", "dot")


def test_조금만_작은_위첨자도_알아본다(pdf):
    d = convert(pdf().page().text(72, 100, "그쳤다.", 10.5).text(107, 95.8, "1)", 8.7).save())
    assert [r.text for r in para(d, "그쳤다").runs if r.font.superscript and r.text.strip()] in (["1)"], [" 1)"])


def test_숫자와_한글_사이를_저절로_벌리지_않는다(pdf):
    ppr = convert(pdf().page().text(72, 100, "2024년").save()).styles["Normal"].element.pPr
    assert [ppr.find(qn("w:" + k)).get(qn("w:val")) for k in ("autoSpaceDE", "autoSpaceDN")] == ["0", "0"]


def test_줄_오른쪽_끝에_놓인_글은_오른쪽에_맞춘다(pdf):
    q = pdf().page().lines(72, 100, BODY, 11)
    right = max(72 + width(t) for t in BODY)
    d = convert(q.text(72, 240, "왼쪽 글").text(right - width("오른쪽 글"), 240, "오른쪽 글").save())
    assert para(d, "왼쪽 글")._p.find(".//" + qn("w:tab")).get(qn("w:val")) == "right"


def test_조금_큰_본문과_항목은_제목으로_만들지_않는다(pdf):
    q = pdf().page().lines(72, 100, ["○ 의료기관에서는 확인서를 발급한다", "○ 환자의 여권 정보를 확인한다"], 14, 24)
    q.lines(72, 180, BODY * 2, 11)
    d = convert(q.text(72, 340, "2. 환급 절차", 14).save())
    assert para(d, "의료").style.name == "Normal" and para(d, "2. 환급").style.name == "Heading 2"


def test_벌려_쓴_제목을_탭으로_가르지_않는다(pdf):
    q = pdf().page().lines(72, 200, BODY, 11).text(232, 100, "판", 15).text(302, 100, "결", 15)
    p = convert(q.save()).paragraphs[0]
    assert p.text == "판 결" and p.alignment == AL.CENTER


def test_제목과_표_사이에는_빈_줄을_하나만_둔다(pdf):
    q = pdf().page().lines(72, 200, BODY, 11)
    bold(q, 72, 90, "3. 현장 사례", 14).grid([72, 272, 472], [100, 130, 160], [["사과", "배"], ["감", "귤"]])
    b = [e.tag.split("}")[1] for e in convert(q.save()).element.body]
    assert b[:3] == ["p", "p", "tbl"]


def test_표지의_가운데_글을_가운데에_둔다(pdf):
    q = pdf()
    q.page()
    for y, t, s in ((200, "외국인환자 미용성형 의료용역", 22), (300, "2016. 3.", 16), (400, "보건복지부", 20)):
        w = width(t, s)
        q.text(297.5 - w / 2, y, t, s)
    for _ in range(3):
        q.page().lines(72, 80, BODY * 4, 11)
    d = convert(q.save())
    assert [para(d, t).alignment for t in ("외국인환자", "2016", "보건복지부")] == [AL.CENTER] * 3


def test_내어_쓴_문단을_가운데로_옮기지_않는다(pdf):
    q = pdf().page().lines(72, 60, BODY, 11)
    end = 72 + width(BODY[0]) - 24
    for i, s in enumerate(("시행령은 환급대상 의료용역을 공급받은 날부터 세액을 환급하거나", "송금한 경우에는 그 증명서를 의료기관에 송부하여야 한다고 정하고")):
        q.text(end - width(s), 200 + i * 16, s)
    assert para(convert(q.save()), "시행령은").alignment is not AL.CENTER


def test_블로그에_붙여도_남게_글자마다_모양을_직접_적는다(pdf):
    """스타일이나 문단 간격에만 적힌 모양은 블로그에 붙여 넣을 때 사라진다."""
    red, blue = (0.88, 0.1, 0.1), (0, 0.44, 0.75)
    q = bold(bold(pdf().page(), 72, 80, "문서의 큰 제목", 20, blue), 72, 120, "1. 작은 제목", 14)
    q.lines(72, 150, BODY, 11)
    q.text(72, 260, "빨간 글자로 강조한 문장이다.", color=red)
    d = convert(q.grid([72, 272, 472], [300, 330, 360], [["사과", "배"], ["감", "귤"]]).save())
    runs = [r for p in d.paragraphs for r in p.runs] + [r for c in d.tables[0]._cells for p in c.paragraphs for r in p.runs]
    assert runs and all(r.font.size and r.font.name == "Noto Sans KR" and r._r.rPr.rFonts.get(qn("w:eastAsia")) == "Noto Sans KR" for r in runs)
    for r in runs:  # 워드는 스타일과 똑같은 모양을 복사할 때 적어 주지 않는다
        st = r._parent.style
        assert st.font.size != r.font.size and st.font.name != r.font.name and not st.font.bold
    for start, size in (("문서의", 18), ("1. 작은", 14)):
        assert all(r.font.bold and r.font.size.pt == size for r in para(d, start).runs)
    assert str(para(d, "문서의").runs[0].font.color.rgb) == "0070BF"
    assert str(para(d, "빨간").runs[0].font.color.rgb) == "E01A1A" and para(d, "정부는").runs[0].font.color.rgb is None


def test_제목_앞뒤에_진짜_빈_줄을_둔다(pdf):
    q = bold(pdf().page(), 72, 80, "문서의 큰 제목", 20).lines(72, 110, BODY, 11)
    q = bold(q, 72, 240, "1. 작은 제목", 14).text(72, 262, "제목 아래 문장이다.")
    got = [p.text for p in convert(q.save()).paragraphs]
    assert got[:2] == ["문서의 큰 제목", ""] and got[-4:] == ["", "1. 작은 제목", "", "제목 아래 문장이다."]
    assert not any(a == b == "" for a, b in zip(got, got[1:]))


def test_번호와_글_사이는_탭이_아니라_한_칸이다(pdf):
    q = pdf().page().lines(72, 80, BODY, 11)
    for i, s in enumerate(("신청서를 작성한다.", "서류를 제출한다.")):
        q.text(72, 200 + 18 * i, f"{i + 1}.").text(108, 200 + 18 * i, s)
    d = convert(q.save())
    assert texts(d)[-2:] == ["1. 신청서를 작성한다.", "2. 서류를 제출한다."]
    assert not para(d, "1. ").paragraph_format.first_line_indent


def test_흰_바탕에서_안_보일_밝은_강조색은_같은_계열의_진한_색으로_남긴다(pdf):
    q = pdf().page().lines(72, 100, BODY, 11)
    for y, s, c in ((220, "노란 강조 글자", (1, 1, 0)), (260, "흰 글자", (.97, .97, .97))):
        q.text(72, y, s, color=c)
    d = convert(q.save())
    c = para(d, "노란").runs[0].font.color.rgb
    assert c[0] == c[1] and 90 < c[0] < 200 and c[2] == 0
    assert para(d, "흰").runs[0].font.color.rgb is None


def test_음수의_줄표는_목록_기호가_아니다(pdf):
    cells = [["구분", "증감"], ["수출", "- 5.2"], ["수입", "–  1,200"], ["비고", "- 잠정치"], ["합계", "- -"]]
    t = tables(pdf().page().grid([72, 200, 330], [100, 122, 144, 166, 188, 210], cells).save())[0]
    assert [r.cells[1].text for r in t.rows] == ["증감", "- 5.2", "– 1,200", "잠정치", "- -"]


def test_고른_칸의_표시를_남긴다(pdf):
    cells = [["동의", "■ 예  □ 아니오"], ["확인", "□ 예  ■ 아니오"], ["비고", "■ 참고 사항"]]
    t = tables(pdf().page().grid([72, 200, 400], [100, 122, 144, 166], cells).save())[0]
    assert [r.cells[1].text for r in t.rows] == ["■ 예 □ 아니오", "□ 예 ■ 아니오", "참고 사항"]


def test_네모_속에_네모를_그린_칸도_살린다(pdf):
    q = pdf().page().text(90, 100, "남자").text(190, 100, "여자")
    for x in (75, 175):
        q.p.draw_rect((x, 90.5, x + 10, 100.5), width=0.7)
        q.p.draw_rect((x + 1, 91.5, x + 9, 99.5), width=0.4)
    assert texts(convert(q.save())) == ["□ 남자\t□ 여자"]


def test_다_비치는_선은_밑줄이_아니다(pdf):
    q = pdf().page().text(72, 100, "밑줄이 보이지 않는 문장이다.")
    q.p.draw_line((72, 102), (200, 102), stroke_opacity=0)
    assert not any(r.underline for r in convert(q.save()).paragraphs[0].runs)
