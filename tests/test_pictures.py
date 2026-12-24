"""사진과 그래프, 그 속의 글."""
import pymupdf
import pytest
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml.ns import qn

from helpers import BODY, BOLD, FONT, convert, convert_text, media, para, photo, texts
from ocr.photo import Word
from reading import pictures, scan
from reading.pictures import _is_readable


def test_본문_속_그림의_글자도_글로_넣는다(pdf, tmp_path):
    pic = pymupdf.open()
    pg = pic.new_page(width=300, height=120)
    pg.insert_font(fontname="kr", fontfile=FONT)
    pg.insert_text((20, 60), "그림 속 안내 문구입니다", fontname="kr", fontsize=20)
    q = pdf().page().text(72, 100, "본문 첫 문장이다.").text(72, 400, "본문 끝 문장이다.")
    q.p.insert_image(pymupdf.Rect(72, 150, 372, 270), pixmap=pg.get_pixmap(dpi=200))
    res, paras, _ = convert_text(q.save())
    assert paras[0] == "본문 첫 문장이다." and paras[-1] == "본문 끝 문장이다."
    assert "안내 문구입니다" in " ".join(paras[1:-1])
    assert res.ocr_pages == 1


def test_사진은_제자리에_가운데로_넣는다(pdf):
    q = pdf().page().lines(72, 80, BODY)
    q.p.insert_image(pymupdf.Rect(172, 170, 422, 330), pixmap=photo(250, 160))
    d = convert(q.text(72, 370, "사진 아래 문장이다.").save())
    pic = d.inline_shapes[0]
    assert len(media(d)) == 1 and pic.width / pic.height == pytest.approx(250 / 160, abs=.02)
    kinds = ["그림" if p._p.findall(".//" + qn("w:drawing")) else p.text[:2] for p in d.paragraphs if p.text or p._p.findall(".//" + qn("w:drawing"))]
    assert kinds == ["정부", "그림", "사진"]
    assert next(p for p in d.paragraphs if p._p.findall(".//" + qn("w:drawing"))).alignment == AL.CENTER


def test_사진_속_글은_사진_아래에_글로도_넣는다(pdf):
    pic = pymupdf.open()
    pg = pic.new_page(width=400, height=220)
    pg.insert_image(pg.rect, pixmap=photo(400, 220))
    pg.draw_rect((0, 0, 400, 220), color=(0, .1, .4), width=24)
    pg.insert_font(fontname="kr", fontfile=BOLD)
    pg.insert_text((90, 120), "직장가입자 안내", fontname="kr", fontsize=30, color=(1, 1, 1))
    q = pdf().page().text(72, 80, "사진 위 문장이다.")
    q.p.insert_image(pymupdf.Rect(97, 100, 497, 320), pixmap=pg.get_pixmap(dpi=150))
    d = convert(q.text(72, 360, "사진 아래 문장이다.").save())
    assert len(media(d)) == 1 and "직장가입자" in "".join(texts(d)[1:-1]).replace(" ", "")


def test_그래프는_그림으로_넣는다(pdf):
    q = pdf().page().text(72, 80, "도표 위 문장이다.")
    q.p.draw_line((150, 120), (150, 280))
    q.p.draw_line((150, 280), (420, 280))
    for i, h in enumerate((60, 90, 130)):
        q.p.draw_rect((180 + i * 80, 280 - h, 220 + i * 80, 280), color=None, fill=(.2, .4, .7))
        q.text(186 + i * 80, 294, f"{2021 + i}", 9)
    q.p.draw_bezier((150, 250), (220, 160), (300, 240), (420, 130), color=(1, 0, 0))
    d = convert(q.text(72, 330, "도표 아래 문장이다.").save())
    assert len(media(d)) == 1 and [texts(d)[0], texts(d)[-1]] == ["도표 위 문장이다.", "도표 아래 문장이다."] and "2021 / " in texts(d)[1]
    assert "2021" in d.element.body.find(".//" + qn("wp:docPr")).get("descr")


def test_작은_그림으로_들어간_번호도_글자로_살린다(pdf):
    num = pymupdf.open().new_page(width=12, height=8)
    num.insert_text((1, 7), "1.1", fontname="helv", fontsize=8)
    q = pdf().page().text(120, 100, "번호가 그림으로 들어 있는 조항이다.")
    q.p.insert_image(pymupdf.Rect(100, 92, 112, 100), pixmap=num.get_pixmap(dpi=200))
    d = convert(q.save())
    assert not media(d) and texts(d)[0].split()[0] == "1.1"


def test_사진_속_글은_한_문단으로_짧게_적는다(pdf):
    pic = pymupdf.open()
    pg = pic.new_page(width=400, height=220)
    pg.insert_image(pg.rect, pixmap=photo(400, 220))
    pg.insert_font(fontname="kr", fontfile=BOLD)
    for i, s in enumerate(("신용카드 매입 조회", "사업용 카드 등록", "나의 세무대리 관리")):
        pg.insert_text((60, 60 + i * 50), s, fontname="kr", fontsize=22, color=(1, 1, 1))
    q = pdf().page().text(72, 80, "사진 위 문장이다.")
    q.p.insert_image(pymupdf.Rect(97, 100, 497, 320), pixmap=pg.get_pixmap(dpi=150))
    t = texts(convert(q.text(72, 360, "사진 아래 문장이다.").save()))
    assert len(t) == 3 and " / " in t[1]


def spoken(*words):
    """(글, 확률)들로 된 글줄."""
    words = [Word(20 * i, 0, 20 * i + 15, 10, text, (0,) * len(text), sure if isinstance(sure, tuple) else (sure,) * len(text)) for i, (text, sure) in enumerate(words)]
    return scan.make_line(words, 10, .95)


@pytest.mark.parametrize("words, want", [
    ([("전", .1), ("가입사실현황조회", .99), ("서비스", .99)], "가입사실현황조회 서비스"),  # 체크 표시
    ([("◎", .5), ("118(한국인터넷진흥원)", .98)], "118(한국인터넷진흥원)"),
    ([("추계값", .99), ("-●-", .6), ("지표값", .99), ("-◆-", .8), ("평균", .98)], "추계값 지표값 평균"),  # 그래프의 범례
    ([("총", .9), ("(조", .5), ("3,312억", .97), ("원", .99)], "총 (조 3,312억 원"),  # 가운데 낱말은 흐려도 둔다
    ([("⑨월", (.4, .99)), ("독서의", .99), ("달", .99)], "⑨월 독서의 달"),  # 한 글자라도 또렷하면 글이다
    ([("-도소매", (.2, .98, .99, .99)), ("--운수창고", (.2, .3, .99, .98, .99, .97))], "-도소매 --운수창고"),
    ([("aE", .3), ("ooon", .4), ("possible", .9), ("to", .8), ("koep", .4)], None),
    ([("7", .97)], "7")])
def test_사진_속의_아이콘과_알아보지_못한_글은_뺀다(words, want):
    line = pictures._without_icons(spoken(*words))
    assert (line.text if line else None) == want


def test_띄어_쓴_글자는_남기고_흩어진_외톨이_글자는_뺀다():
    at = lambda text, x, y: scan.make_line([Word(x, y, x + 12 * len(text), y + 12, text, (0,) * len(text), (.99,) * len(text))], 12, .99)
    spaced = [at(c, 100 + 40 * i, 300 + i % 2) for i, c in enumerate("특허청장")]
    loose = [at("에", 20, 50), at("권", 20, 80), at("T", 400, 120)]
    body = at("특허결정서를 보냅니다", 50, 200)
    assert pictures._without_loose(spaced + loose + [body]) == spaced + [body]


def test_글이_없이_숫자_몇_개뿐인_사진에는_글을_달지_않는다():
    assert not pictures._is_readable("2 / 2 / 4 / 12") and not pictures._is_readable("2000 / 1800 / 1600")
    assert pictures._is_readable("2023년 / 1,200 / 1,300 / 2024년")


def test_알아볼_수_없는_사진_글은_적지_않는다():
    assert _is_readable("신용카드 매입 / 사업용 신용카드 등록 및 조회")
    assert not _is_readable("표시를 설침하Aje격면 / 검대터키기 / 賣가뜩된 S암賣 / 카드번호 입력 / 2賣")


def test_도형_그림_속의_글도_글자로_남긴다(pdf):
    q = pdf().page().lines(72, 80, BODY, 11)
    for i, t in enumerate(("설비투자시", "기술취득시", "부동산구입시")):
        s = q.p.new_shape()
        s.draw_bezier((100 + i * 120, 300), (120 + i * 120, 250), (170 + i * 120, 250), (190 + i * 120, 300))
        s.draw_bezier((190 + i * 120, 300), (170 + i * 120, 350), (120 + i * 120, 350), (100 + i * 120, 300))
        s.finish(fill=(0.6, 0.7, 0.9), color=(0, 0, 0.5))
        s.commit()
        q.text(115 + i * 120, 304, t, 11)
    whole = " ".join(texts(convert(q.save())))
    assert all(t in whole for t in ("설비투자시", "기술취득시", "부동산구입시"))


def logo(q, box, s, dpi=400):
    """또렷한 그림으로 넣은 글씨 로고."""
    r = pymupdf.Rect(box)
    pic = pymupdf.open().new_page(width=r.width, height=r.height)
    pic.insert_font(fontname="kr", fontfile=FONT)
    pic.draw_rect(pic.rect, fill=(0.1, 0.3, 0.6))
    pic.insert_text((8, r.height * 0.7), s, fontname="kr", fontsize=r.height * 0.5, color=(1, 1, 1))
    q.p.insert_image(r, pixmap=pic.get_pixmap(dpi=dpi))
    return q


def test_로고를_글자_조각으로_착각하지_않는다(pdf):
    q = pdf().page().lines(72, 200, BODY).text(260, 72, "보도자료", 20)
    logo(logo(logo(q, (60, 50, 211, 82), "고용노동부"), (420, 50, 520, 80), "대한민국"), (150, 760, 425, 795), "가벼운 증상은 동네 병원으로")
    d = convert(q.save())
    assert para(d, "보도자료").text == "보도자료" and len(media(d)) == 3


def test_문서_끝에_나란히_놓인_사진도_왼쪽부터_놓는다(pdf):
    q = pdf().page().text(72, 100, "나란히 놓인 사진이다.")
    q.p.insert_image(pymupdf.Rect(72, 304, 280, 440), pixmap=photo(300, 200))
    q.p.insert_image(pymupdf.Rect(300, 300, 420, 380), pixmap=photo(120, 80))
    wide = [int(e.get("cx")) for e in convert(q.save()).element.body.iter(qn("wp:extent"))]
    assert len(wide) == 2 and wide[0] > wide[1]
