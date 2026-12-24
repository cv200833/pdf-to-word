"""파일 하나를 처음부터 끝까지: 결과 보고와 열 수 없는 파일."""
import pymupdf
import pytest

from converter import ConvertError, convert_file
from helpers import BODY, convert, convert_text, texts
from layout import spacing


def test_글자_PDF는_글자_그대로_옮긴다(pdf):
    res, paras, _ = convert_text(pdf().page().text(72, 100, "계약금액은 1,250,000원 (VAT 포함)이다.").save())
    assert paras == ["계약금액은 1,250,000원 (VAT 포함)이다."]
    assert (res.pages, res.ocr_pages) == (1, 0)


def test_빈_문서는_글자수_0으로_알린다(pdf):
    assert convert_text(pdf().page().save())[0].chars == 0


def test_암호가_걸린_파일은_이유를_알려준다(pdf, tmp_path):
    p = pdf().page().text(72, 100, "비밀").save(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="5678")
    with pytest.raises(ConvertError, match="암호"):
        convert_file(str(p), str(tmp_path / "o.docx"))


def test_PDF가_아닌_파일은_이유를_알려준다(tmp_path):
    p = tmp_path / "fake.pdf"
    p.write_text("<html>404 Not Found</html>")
    with pytest.raises(ConvertError, match="PDF가 아닙니다"):
        convert_file(str(p), str(tmp_path / "o.docx"))
    assert not (tmp_path / "o.docx").exists()


def test_앞서_바꾼_문서가_다음_문서에_영향을_주지_않는다(pdf):
    p = pdf().page().lines(72, 100, BODY).save()
    alone = texts(convert(p))
    seen, score = [], spacing.score
    spacing.learn("앞 문서의 글 " * 50)
    spacing.score = lambda a, b: seen.append(spacing.known) or score(a, b)
    try:
        assert texts(convert(p)) == alone and not any("앞 문서의 글" in k for k in seen)
    finally:
        spacing.score = score
