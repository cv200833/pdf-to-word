"""시험에서 함께 쓰는 도우미: PDF를 만들고, 바꾸고, 결과를 들여다본다."""
import zipfile
from functools import lru_cache

import docx
import pymupdf
from docx.oxml.ns import qn

from converter import convert_file

FONT, BOLD = "C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/malgunbd.ttf"
BODY = ["정부는 디지털 전환을 가속화하기 위하여 공공 데이터의 개방 범위를 확대하고 민간",
        "의 기업이 이를 활용하여 새로운 서비스를 만들 수 있도록 제도적 기반을 마련하고",
        "이를 널리 알리기 위하여 전국의 모든 지방자치단체와 협력하기로 하였으며 관련한",
        "의견을 폭넓게 듣기로 하였다."]
TWO = ["정부는 디지털 전환을 가속화하기 위하여 공공 데이터", "의 개방 범위를 확대하고 민간 기업이 이를 활용하여"] * 9  # 두 단짜리 글


# ---------------------------------------------------------------- PDF 만들기

class Pdf:
    """시험용 PDF. 이어 부르며 쪽을 채우고 save()로 저장한다. 자리는 포인트이고 글은 기준선에 놓인다."""

    def __init__(self, path):
        self.path, self.doc = path, pymupdf.open()

    def page(self, w=595, h=842):
        self.p = self.doc.new_page(width=w, height=h)
        self.p.insert_font(fontname="kr", fontfile=FONT)
        return self

    def text(self, x, y, s, size=11, **kw):
        """kw는 pymupdf의 insert_text에 그대로 넘긴다(color, rotate, render_mode…)."""
        self.p.insert_text((x, y), s, fontname="kr", fontsize=size, **kw)
        return self

    def lines(self, x, y, items, size=11, pitch=18):
        for i, s in enumerate(items):
            self.text(x, y + i * pitch, s, size)
        return self

    def grid(self, xs, ys, cells, size=10):
        """xs, ys 자리에 선을 긋고 칸마다 글을 넣은 표."""
        for x in xs:
            self.p.draw_line((x, ys[0]), (x, ys[-1]))
        for y in ys:
            self.p.draw_line((xs[0], y), (xs[-1], y))
        for r, row in enumerate(cells):
            for c, s in enumerate(row):
                if s:
                    self.text(xs[c] + 4, ys[r] + 15, s, size)
        return self

    def scan(self, rotate=0):
        """지금 쪽을 사진으로 바꾼다(글자 정보가 사라진 스캔본)."""
        n, r, pix = self.p.number, self.p.rect, self.p.get_pixmap(dpi=200)
        self.doc.delete_page(n)
        w, h = (r.height, r.width) if rotate in (90, 270) else (r.width, r.height)
        self.p = self.doc.new_page(n, width=w, height=h)
        self.p.insert_image(self.p.rect, pixmap=pix, rotate=rotate)
        return self

    def save(self, **kw):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(str(self.path), **kw)
        return self.path


@lru_cache
def _font():
    return pymupdf.Font(fontfile=FONT)


def width(s, size=11):
    """맑은 고딕으로 쓴 s의 너비."""
    return _font().text_length(s, size)


def bold(q, x, y, s, size=11, color=None):
    q.p.insert_font(fontname="bd", fontfile=BOLD)
    q.p.insert_text((x, y), s, fontname="bd", fontsize=size, color=color)
    return q


def put(q, x, y, s, size=11, gap=0.0, right=None):
    """글자를 하나씩 놓는다. gap은 한글과 숫자 사이를 저절로 벌리는 폭, right는 양쪽 맞춤의 오른쪽 끝."""
    wide = lambda c: _font().glyph_advance(ord(c)) * size
    auto = lambda a, b: gap * size if a.isdigit() != b.isdigit() and " " not in (a, b) and (a + b).isalnum() else 0
    extra = 0
    if right:
        extra = (right - x - sum(map(wide, s)) - sum(auto(a, b) for a, b in zip(s, s[1:]))) / s.count(" ")
    for a, b in zip(s, s[1:] + " "):
        q.text(x, y, a, size)
        x += wide(a) + auto(a, b) + (extra if a == " " else 0)
    return q


def photo(w=300, h=200):
    """글자가 없는 색 사진."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, w, h))
    for y in range(0, h, 4):
        pix.set_rect(pymupdf.IRect(0, y, w, y + 4), (40 + y // 2, 120, 220 - y // 2))
    return pix


# ---------------------------------------------------------------- 바꾸고 들여다보기

def convert(path):
    """path의 PDF를 바꾼 워드 문서."""
    return convert_text(path, pictures=True)[2]


def convert_text(path, pictures=False):
    """(변환 결과, 글이 있는 문단들, 워드 문서). pictures가 거짓이면 그림이 하나도 없어야 한다."""
    out = str(path.with_suffix(".docx"))
    result, d = convert_file(str(path), out), docx.Document(out)
    with zipfile.ZipFile(out) as z:
        drawn = b"<w:drawing" in z.read("word/document.xml") or any("/media/" in n for n in z.namelist())
    assert pictures or not drawn, "워드에 이미지가 들어감"
    return result, texts(d), d


def tables(path):
    return convert(path).tables


def texts(d):
    return [p.text for p in d.paragraphs if p.text.strip()]


def para(d, start):
    """start로 시작하는 첫 문단."""
    return next(p for p in d.paragraphs if p.text.strip().startswith(start))


def media(d):
    return [r for r in d.part.rels.values() if "image" in r.reltype]


def fill(cell):
    """칸에 깔린 색."""
    e = cell._tc.tcPr.find(qn("w:shd"))
    return None if e is None else e.get(qn("w:fill"))
