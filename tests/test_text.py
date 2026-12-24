"""PDF에 적힌 글자를 바르게 읽는지: 띄어쓰기, 기호, 조각난 줄, 글자 모양."""
import unicodedata

import numpy as np
import pymupdf
import pytest

from helpers import FONT, convert, convert_text, media, para, put, texts, width
from letters import clean, from_wingdings, solid, symbols
from model import Style
from reading.glyphs import Char
from reading.rawlines import _align_marks, _circle_numbers, _untangle
from reading.textlines import build


def test_자모가_풀린_한글을_합친다():
    assert clean(unicodedata.normalize("NFD", "한글 문서")) == "한글 문서"


def test_워드가_못_여는_제어문자를_지운다():
    assert clean("가\x00나\x0b다\ufffe라\u00a0마") == "가나다라 마"


def test_글꼴에_없는_기호는_보이는_기호로_바꾼다():
    assert symbols("\uf0a7 항목 \uf0fc 확인 \uf0d8 다음") == "▪ 항목 ✓ 확인 ▶ 다음"


@pytest.mark.parametrize("page_angle", [0, 90, 180, 270])
@pytest.mark.parametrize("text_angle", [0, 90, 180, 270])
def test_회전된_쪽도_바르게_읽는다(pdf, page_angle, text_angle):
    q = pdf().page()
    step = {0: (0, 20), 90: (20, 0), 180: (0, -20), 270: (-20, 0)}[text_angle]
    for i, s in enumerate(["첫째 줄이다.", "둘째 줄이다."]):
        q.text(300 + step[0] * i, 400 + step[1] * i, s, rotate=text_angle)
    q.p.set_rotation(page_angle)
    assert convert_text(q.save())[1] == ["첫째 줄이다.", "둘째 줄이다."]


def test_한글과_숫자_사이를_저절로_벌린_것은_띄어쓰기가_아니다(pdf):
    q = pdf().page()
    put(q, 72, 100, "이 법은 1953년 4월 7일에 처음 만들었고 제5조제1항을 고쳤다.", gap=.25)
    assert texts(convert(q.save())) == ["이 법은 1953년 4월 7일에 처음 만들었고 제5조제1항을 고쳤다."]


def test_한글_PDF의_벌어진_간격은_띄어쓰기로_읽는다(pdf):
    """한글(HWP) PDF는 같은 쪽에서도 어떤 줄은 빈칸 글자가 있고 어떤 줄은 간격만 벌려 둔다."""
    q = pdf().page()
    put(q, 72, 100, "이 줄에는 빈칸 글자가 그대로 들어 있어서 잘 읽힌다.")
    x = 72
    for w in "고령친화도시는 기초지방정부 단위로 지정하되 산하에 없는 곳은 2027년 이후에 한다".split():
        put(q, x, 130, w)
        x += width(w) + 4
    q.doc.set_metadata({"producer": "Hancom PDF 1.3.0.550", "creator": "Hwp 2022"})
    assert texts(convert(q.save()))[1] == "고령친화도시는 기초지방정부 단위로 지정하되 산하에 없는 곳은 2027년 이후에 한다"


def test_띄어쓰기_글자_없이_간격만_벌어진_글도_띄어_쓴다(pdf):
    q, x = pdf().page(), 72
    for w in ("외국인환자", "유치", "활성화", "및", "시장", "투명성", "제고"):  # 한글(HWP)이 만든 PDF의 모양
        q.text(x, 100, w, 15)
        x += width(w, 15) + 7
    assert texts(convert(q.save())) == ["외국인환자 유치 활성화 및 시장 투명성 제고"]


def test_자간을_벌린_줄에_없는_빈칸을_넣지_않는다(pdf):
    q, x = pdf().page(), 72
    for c in "받은 날부터 30일 이내에 과세전적부심사청구":
        if c == " ":
            x += 6
            continue
        q.text(x, 100, c, 10)
        x += (5.5 if c.isdigit() else 9.2) + 2.8
    assert texts(convert(q.save())) == ["받은 날부터 30일 이내에 과세전적부심사청구"]


def test_글꼴마다_조각나서_저장된_줄을_자리_순서로_맞춘다(pdf):
    q = pdf().page()
    x, late = 72, []
    for w, latin in (("주식회사 ", 0), ("0000", 1), ("트루먼트는 ", 0), ("2007. 9. 22.", 1), (" 대주주인 원고에게", 0)):
        if latin:
            late.append((x, w))
        else:
            q.text(x, 100, w)
        x += pymupdf.get_text_length(w, "tiro", 11) if latin else width(w)
    for x, w in late:
        q.p.insert_text((x, 100), w, fontname="tiro", fontsize=11)
    assert texts(convert(q.save())) == ["주식회사 0000트루먼트는 2007. 9. 22. 대주주인 원고에게"]


def test_끼어든_조각을_제자리에_맞춘다():
    make = lambda x, s: [Char(c, x + i * 10, 90, x + i * 10 + 10, 100, 98, Style(10)) for i, c in enumerate(s)]
    got = _untangle([make(0, "가나") + make(60, "다라"), make(20, "0000")])
    assert sorted("".join(c.c for c in l) for l in got) == ["가나0000다라"]


def test_따로_저장된_괄호와_쌍점을_제자리에_끼운다():
    make = lambda *cs: [Char(c, x, 90, x + w, 100, 98, Style(10)) for c, x, w in cs]
    got = _untangle([make(("건", 0, 10), ("축", 10, 10)), make(("저", 23, 10), ("소", 33, 10)), make((":", 20, 3), (")", 43, 3))])
    assert "".join(c.c for l in got for c in l) == "건축:저소)"


def test_그림자로_겹친_글자는_하나만_남기고_나란한_글자는_지키다(pdf):
    q = pdf().page().text(72, 100, "붙임").text(72.6, 100.6, "붙임").text(72, 140, "Pulling 당기기... 끝")
    assert texts(convert(q.save())) == ["붙임", "Pulling 당기기... 끝"]


def test_한자가_섞인_진짜_글은_로고로_보고_버리지_않는다(pdf):
    s = "(時/所) 23.6.8.(목), 11:30~12:05 / 원주 인터불고 호텔"
    assert texts(convert(pdf().page().text(72, 100, s).save())) == [s]


def test_테두리를_덧칠해_굵게_만든_글자도_굵게(pdf):
    q = pdf().page()
    q.p.insert_font(fontname="kr2", fontfile=FONT)
    q.p.insert_text((72, 100), "제목", fontname="kr2", fontsize=11, render_mode=2, border_width=0.03)
    q.text(100, 100, "교육 안내", 11)
    p = convert(q.save()).paragraphs[0]
    assert [(r.text.strip(), bool(r.bold)) for r in p.runs] == [("제목", True), ("교육 안내", False)]


def test_글자_윤곽선을_글머리표나_밑줄로_보지_않는다(pdf):
    q = pdf().page().text(72, 100, "대구지방법원 판결", 15)
    for x in (74, 89, 104):
        s = q.p.new_shape()
        s.draw_bezier((x, 90), (x + 4, 86), (x + 8, 86), (x + 11, 90))
        s.draw_line((x + 11, 90), (x + 11, 98))
        s.draw_bezier((x + 11, 98), (x + 8, 101), (x + 4, 101), (x, 98))
        s.draw_bezier((x, 98), (x - 1, 95), (x - 1, 93), (x, 90))
        s.finish(fill=(0, 0, 0), color=None)
        s.commit()
    p = para(convert(q.save()), "대구")
    assert p.text == "대구지방법원 판결" and not any(r.underline or r.font.strike for r in p.runs)


def test_직선으로만_그린_글자_윤곽선도_밑줄로_보지_않는다(pdf):
    q = pdf().page().text(72, 100, "대한민국", 15)
    s = q.p.new_shape()
    for a, b in (((74, 101), (86, 101)), ((86, 101), (86, 102)), ((86, 102), (74, 102)), ((74, 102), (74, 88))):
        s.draw_line(a, b)
    s.finish(fill=(0, 0, 0), color=None)
    s.commit()
    assert not any(r.underline for r in para(convert(q.save()), "대한민국").runs)


def test_글자_획_하나만_한_짧은_선은_밑줄이_아니다(pdf):
    q = pdf().page().text(72, 100, "대한민국에 주소를 둔 법인", 15)
    q.p.draw_line((88, 101.5), (98, 101.5), width=1)
    assert not any(r.underline for r in para(convert(q.save()), "대한민국").runs)


def test_그려진_글머리표와_네모칸을_글자로_살린다(pdf):
    q = pdf().page().text(90, 100, "동그라미 항목이다.").text(90, 130, "네모 칸 항목이다.")
    q.p.draw_circle((80, 96), 1.8, color=None, fill=(0, 0, 0))
    q.p.draw_rect((74, 121, 83, 130), color=(0, 0, 0), width=.7)
    t = texts(convert(q.save()))
    assert t[0].split() == ["동그라미", "항목이다."] and t[1].split() == ["네모", "칸", "항목이다."]


def test_선이_섞인_동그라미_글머리표도_살린다(pdf):
    q = pdf().page().text(90, 84, "조사 개요이다").text(90, 100, "조사 대상: 전국 공공기관")
    s = q.p.new_shape()
    s.draw_oval((76, 94, 80, 98))
    s.draw_line((76, 96), (76, 96.01))
    s.finish(fill=(0, 0, 0), color=None)
    s.commit()
    assert texts(convert(q.save())) == ["조사 개요이다", "조사 대상: 전국 공공기관"]


def test_넓은_빈칸이_여러_번_있는_줄에서_글자를_잃지_않는다(pdf):
    s = "신청인      홍길동      생년월일      1990년 1월 1일"
    assert solid("".join(texts(convert(pdf().page().text(72, 100, s).save())))) == solid(s)


@pytest.mark.parametrize("s", ["韓·美·日", "美·中 갈등", "(男·女)", "大·中·小", "甲과 乙은 丙에게"])
def test_한자가_섞인_짧은_줄을_버리지_않는다(pdf, s):
    assert texts(convert(pdf().page().text(72, 100, s).save())) == [s]


def test_동그라미_속의_원문자를_만나도_멈추지_않는다():
    raw = [[Char("○", 0, 0, 30, 30, 28, Style(30))], [Char("①", 8, 8, 20, 20, 19, Style(12))]]
    _circle_numbers(raw)
    assert [[c.c for c in chars] for chars in raw] == [["○"], ["①"]]


def test_글_뒤에_깔린_큰_동그라미가_숫자를_삼키지_않는다():
    letters = [Char(c, 12 * i, 0, 12 * i + 11, 12, 11, Style(12)) for i, c in enumerate("제1조2항")]
    raw = [[Char("○", -5, -30, 80, 45, 40, Style(80))], letters]
    _circle_numbers(raw)
    assert "".join(c.c for c in raw[1]) == "제1조2항"


def test_말줄임표를_차례의_점선으로_보지_않는다(pdf):
    d = convert(pdf().page().text(72, 100, "그래서…… 그는 어떻게 되었습니까?").text(72, 130, "제1장 총칙………… 3").save())
    assert texts(d) == ["그래서…… 그는 어떻게 되었습니까?", "제1장 총칙\t3"]


def test_줄_끝의_안_보이는_글자는_띄어쓰기가_아니다():
    line = lambda s: build([Char(c, 10 * i, 0, 10 * i + 9, 10, 9, Style(10)) for i, c in enumerate(s)]).text
    assert (line("발표하였으\u200b"), line("발표하였으 "), line("발표하였으 \u200b")) == ("발표하였으", "발표하였으 ", "발표하였으 ")


def stamp(q, x, y, s, size=12):
    """글자 대신 인쇄기의 해상도로 찍은 흑백 그림 조각을 놓는다."""
    page = pymupdf.open().new_page(width=width(s, size), height=16)
    page.insert_text((0, 12.5), s, fontname="kr", fontfile=FONT, fontsize=size)
    pix = page.get_pixmap(dpi=600, colorspace=pymupdf.csGRAY)
    ink = (np.frombuffer(pix.samples, np.uint8) > 128).astype(np.uint8) * 255
    piece = pymupdf.Pixmap(pymupdf.csGRAY, pix.width, pix.height, ink.tobytes(), False)
    q.p.insert_image((x, y - 12.5, x + width(s, size), y + 3.5), pixmap=piece)


def test_그림_조각으로_찍힌_글자를_제자리에_끼운다(pdf):
    lines = ("신청 기간은", "2024", "년부터이다."), ("지원 금액은", "350", "만 원이다."), ("접수 번호는", "7718", "번이다.")
    q = pdf().page()
    for i, (a, n, b) in enumerate(lines):
        y, x = 100 + 40 * i, 77 + width(a, 12)
        q.text(72, y, a, 12).text(x + width(n, 12) + 1, y, b, 12)
        stamp(q, x, y, n)
    d = convert(q.save())
    assert all(s in "".join(texts(d)) for s in ("2024년부터", "350만 원", "7718번")) and not media(d)


def test_한_쪽에_하나뿐인_조각도_글자로_읽는다(pdf):
    """한글(HWP)은 가운뎃점만 그림으로 넣기도 한다."""
    q = pdf().page().text(72, 100, "효력발생 및 변경", 12).text(72 + width("효력발생 및 변경·", 12), 100, "해지에 관한 조항이다.", 12)
    stamp(q, 72 + width("효력발생 및 변경", 12), 100, "·")
    assert texts(convert(q.save())) == ["효력발생 및 변경·해지에 관한 조항이다."]


def test_숫자를_두른_동그라미를_한_글자로(pdf):
    q = pdf().page().text(72, 100, "○", 20).text(79, 97, "3", 9).text(100, 97, "번 항목의 내용이다.")
    assert texts(convert(q.save()))[0].split()[0] == "③"


def test_기호_글꼴의_보통_글자를_기호로_읽는다():
    assert [symbols(from_wingdings(c)) for c in "§üØ가A"] == ["▪", "✓", "▶", "가", "A"]


def test_다른_글꼴로_놓인_부호를_글줄의_기준선에_맞춘다():
    make = lambda x, oy, s: [Char(c, x + 10 * i, oy - 8, x + 10 * i + 9, oy + 2, oy, Style(10)) for i, c in enumerate(s)]
    line, near, far = make(0, 100, "건축 저소득"), make(20, 97, ":"), make(20, 90, ":")
    _align_marks([line, near, far])
    assert [chars[0].base for chars in (line, near, far)] == [100, 100, 90]


def test_넓은_빈칸에서_글줄을_나누되_벌려_쓴_제목은_그대로_둔다(pdf):
    q = pdf().page().text(72, 100, "성명" + " " * 12 + "홍길동").text(72, 200, "신" + " " * 8 + "청" + " " * 8 + "서", 15)
    assert texts(convert(q.save())) == ["성명\t홍길동", "신 청 서"]


@pytest.mark.parametrize("x,s,want", [(50.9, "다라", ["가나00다라"]), (51.1, "다라", ["가나00", "다라"]), (60, " 다라", ["가나00 다라"])])
def test_끼어든_조각도_글자_하나보다_넓게_벌어진_자리에서는_나눈다(x, s, want):
    make = lambda x, s: [Char(c, x + i * 10, 90, x + i * 10 + 10, 100, 98, Style(10)) for i, c in enumerate(s)]
    got = _untangle([make(0, "가나") + make(x, s), make(20, "00")])
    assert ["".join(c.c for c in l) for l in got] == want
