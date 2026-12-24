"""워드로 쓰는 규칙. 읽은 쪽을 손으로 만들어 넣으므로 PDF가 필요 없다."""
import re
import zipfile

import pytest

from converter import write_file
from model import Cell, Line, Page, Picture, Run, Style, Table


def line(x0, y0, x1, text, **look):
    return Line(x0, y0, x1, y0 + 13, [Run(text, Style(11, **look), y0 + 11)], y0 + 11)


def photo(x0, y0, x1, y1):
    return Picture(x0, y0, x1, y1, b"jpeg", "사진", "")


def table(rows, cols, missing=None, tall=None):
    """칸마다 짧은 글을 가운데 놓은 표. missing은 칸이 없는 자리, tall은 아래 칸까지 차지하는 칸."""
    out = []
    for r in range(rows):
        for c in range(cols):
            if (r, c) != missing and (r - 1, c) != tall:
                box = 60 + 80 * c, 100 + 20 * r, 140 + 80 * c, 120 + 20 * r + (20 if (r, c) == tall else 0)
                text = line(box[0] + 30, box[1] + 3, box[0] + 50, f"{r}{c}")
                out.append(Cell(r, c, r + 1 + ((r, c) == tall), c + 1, box, [text]))
    return Table(60, 100, 60 + 80 * cols, 100 + 20 * rows, [60 + 80 * c for c in range(cols + 1)], rows, out)


@pytest.fixture
def xml(tmp_path):
    """xml(쪽마다의 항목들)로 쓴 워드 문서의 XML."""
    def write(*pages, size=(595, 842)):
        write_file([Page(*size, list(items), False, False) for items in pages], str(tmp_path / "a.docx"))
        with zipfile.ZipFile(tmp_path / "a.docx") as z:
            return z.read("word/document.xml").decode()
    return write


def test_눕힌_종이에_열이_많은_표가_있을_때만_가로_문서로_쓴다(xml):
    assert 'w:orient="landscape"' in xml([table(4, 8)], size=(842, 595))
    assert "landscape" not in xml([table(4, 3)], size=(842, 595)) + xml([table(4, 8)])


def test_기울인_글자를_유지한다(xml):
    assert xml([line(72, 100, 200, "기울인 글", italic=True), line(72, 200, 200, "바로 선 글")]).count("<w:i/>") == 1


def test_칸이_빠진_자리에도_빈_칸을_쓴다(xml):
    x = xml([table(3, 3, missing=(1, 1))])
    assert [r.count("<w:tc>") for r in x.split("<w:tr>")[1:]] == [3, 3, 3]


def test_세로로_합친_칸은_이어진_행까지_하나로_쓴다(xml):
    assert re.findall(r'<w:vMerge w:val="(\w+)"/>', xml([table(3, 2, tall=(0, 0))])) == ["restart", "continue"]


def test_긴_표의_제목_행만_쪽마다_되풀이한다(xml):
    assert xml([table(9, 3)]).count("<w:tblHeader/>") == 1 and "tblHeader" not in xml([table(8, 3)])


def test_같은_쪽에_나란히_놓인_사진만_한_문단에_둔다(xml):
    left, right = photo(80, 100, 200, 200), photo(300, 100, 420, 200)
    drawn = lambda x: [p.count("<w:drawing>") for p in x.split("<w:p>") if "<w:drawing>" in p]
    assert drawn(xml([left, right])) == [2]
    assert drawn(xml([photo(80, 100, 200, 200)], [photo(300, 100, 420, 200)])) == [1, 1]


def test_쪽이_바뀐_자리는_떨어진_문단으로_보지_않는다(xml):
    blanks = lambda x: x.count('w:lineRule="exact"')
    first, second = "첫째 문장을 마친다.", "둘째 문장을 마친다."
    assert blanks(xml([line(72, 100, 180, first), line(72, 300, 180, second)])) == 1
    assert blanks(xml([line(72, 100, 180, first)], [line(72, 300, 180, second)])) == 0
