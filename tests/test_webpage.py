"""크롬으로 인쇄한 웹페이지. web.pdf는 web.html을 크롬(머리글과 바닥글을 켠 채)으로 인쇄한 것이다."""
import shutil
import pathlib

import pymupdf
import pytest
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml.ns import qn

from helpers import convert, para, texts
from reading.webpage import is_webpage

PDF = pathlib.Path(__file__).with_name("web.pdf")


@pytest.fixture(scope="module")
def web(tmp_path_factory):
    path = tmp_path_factory.mktemp("web") / "web.pdf"
    shutil.copyfile(PDF, path)
    return convert(path)


def test_뼈대가_든_웹페이지만_웹페이지로_읽는다(pdf):
    assert is_webpage(pymupdf.open(PDF)) and not is_webpage(pymupdf.open(pdf().page().text(72, 100, "보통 문서").save()))


def test_옆_메뉴와_본문이_섞이지_않는다(web):
    assert texts(web)[1:8] == ["전체글보기", "자유게시판", "질문과 답변", "캠핑 장비", "맛집 이야기", "중고 장터", "출석 체크"]
    assert texts(web)[8] == "첫 캠핑 다녀왔어요 ㅋㅋㅋ"


def test_저절로_넘어간_줄은_잇고_글쓴이가_바꾼_줄은_나눈다(web):
    assert para(web, "지난 주말에").text.endswith("사진을 스무 장은 찍은 것 같아요.")
    assert para(web, "고기는 역시").text.endswith("정말 고마운 분이었어요.")
    at = texts(web).index("짧게 끊어 쓴 줄")
    assert texts(web)[at:at + 3] == ["짧게 끊어 쓴 줄", "두 번째 줄도 짧아요", "세 번째 줄 ㅠㅠ"]


def test_가운데_맞춘_줄과_강조를_유지한다(web):
    assert [para(web, s).alignment for s in ("가운데 맞춘", "조금 더 긴", "끝!")] == [AL.CENTER] * 3
    p = para(web, "이 부분은")
    assert any(r.bold and "굵은 글씨" in r.text for r in p.runs) and "이어져야 합니다." in p.text
    assert any(str(r.font.color.rgb) == "DD0000" for r in p.runs if r.font.color.rgb)


def test_그림은_글_사이의_제자리에_들어간다(web):
    kinds = ["그림" if p._p.findall(".//" + qn("w:drawing")) else p.text for p in web.paragraphs]
    kinds = [k for k in kinds if k.strip()]
    assert kinds[kinds.index("그림") - 1:kinds.index("그림") + 2] == ["끝!", "그림", "사진 아래에 적은 설명입니다."]


def test_웹페이지의_표도_표로(web):
    t, = web.tables
    assert [[c.text for c in r.cells] for r in t.rows] == [
        ["준비물", "가격", "평점"], ["텐트", "120,000원", "좋음"], ["침낭", "45,000원", "보통"]]


def test_크롬이_찍은_날짜와_주소를_빼고_쪽을_넘은_문단을_잇는다(web):
    whole = "\n".join(texts(web))
    assert "file:" not in whole and "1/2" not in whole and "캠핑 후기 - 동네" not in whole and whole.count("공감 24") == 1
    assert para(web, "쪽이 바뀌는").text.endswith("의자도 두 개 더 사야겠습니다.") and texts(web)[-1] == "마지막 문단입니다."
