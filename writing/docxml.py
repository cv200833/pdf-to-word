"""워드 파일(.docx)을 직접 쓴다. 이 프로그램이 쓰는 것(문단·글자 모양·표·그림)만 다룬다.

무엇을 어떤 모양으로 쓸지는 writer, textlook, tablelook이 정하고, 여기서는 워드의 XML로 옮기기만 한다.
원소가 놓이는 차례는 워드 규격이 정한 것이다. 바꾸면 워드가 파일을 열지 못한다.
"""
import zipfile
from dataclasses import dataclass, field
from typing import NamedTuple
from xml.sax.saxutils import escape, quoteattr

_FORMATS = "http://schemas.openxmlformats.org/"
_NS = (f'xmlns:w="{_FORMATS}wordprocessingml/2006/main" xmlns:r="{_FORMATS}officeDocument/2006/relationships" '
       f'xmlns:wp="{_FORMATS}drawingml/2006/wordprocessingDrawing" xmlns:a="{_FORMATS}drawingml/2006/main" '
       f'xmlns:pic="{_FORMATS}drawingml/2006/picture"')
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_REL = _FORMATS + "officeDocument/2006/relationships/"
_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml."


def twips(pt):
    """포인트를 워드의 길이 단위(1/20포인트)로."""
    return round(pt * 20)


def tag(name, /, **attrs):
    """<w:이름 w:속성="값"/>. 속성은 적은 차례대로 나온다."""
    return f"<w:{name}" + "".join(f' w:{k}="{v}"' for k, v in attrs.items()) + "/>"


# ---------------------------------------------------------------- 글자와 문단

def _fonts(name):
    return tag("rFonts", ascii=name, hAnsi=name, eastAsia=name, cs=name)


def _sizes(pt):
    return tag("sz", val=round(pt * 2)) + tag("szCs", val=round(pt * 2))


def _shading(color):
    return tag("shd", val="clear", color="auto", fill=f"{color:06X}")


def run_props(font, size, *, bold, italic, strike, color, underline, shade, rise):
    """글자 모양 XML. size는 포인트, 색은 0xRRGGBB이고 없으면 None, rise는 위첨자 1·아래첨자 -1."""
    return "".join((
        _fonts(font),
        tag("b") + tag("bCs") if bold else "",
        tag("i") if italic else "",
        tag("strike") if strike else "",
        tag("color", val=f"{color:06X}") if color is not None else "",
        _sizes(size),
        tag("u", val="single") if underline else "",
        _shading(shade) if shade is not None else "",
        tag("vertAlign", val="superscript" if rise > 0 else "subscript") if rise else ""))


def run(props, text):
    """글자 조각 하나. props는 글자 모양 XML."""
    body = "<w:tab/>".join(f'<w:t xml:space="preserve">{escape(t)}</w:t>' if t else "" for t in text.split("\t"))
    return f"<w:r><w:rPr>{props}</w:rPr>{body}</w:r>"


class TabStop(NamedTuple):
    """탭이 멈추는 자리. 이 차례대로 견주어 왼쪽 것부터 적는다."""
    at: float
    kind: str  # left나 right
    dots: bool  # 차례의 점선으로 채우는가

    def xml(self):
        return tag("tab", val=self.kind, **({"leader": "dot"} if self.dots else {}), pos=twips(self.at))


@dataclass(slots=True)
class Paragraph:
    """문단 하나. 길이는 모두 포인트이고, None이면 적지 않아 스타일을 따른다."""
    style: str | None = None
    align: str | None = None
    tabs: list = field(default_factory=list)
    left: float = 0
    before: float | None = None
    after: float | None = None
    line: float | None = None  # 줄 간격(배수)
    exact: float | None = None  # 줄 높이를 이만큼으로 못 박는다
    bar: int | None = None  # 왼쪽 세로줄의 색
    runs: list = field(default_factory=list)

    def xml(self):
        props = self._props()
        return "<w:p>" + (f"<w:pPr>{props}</w:pPr>" if props else "") + "".join(self.runs) + "</w:p>"

    def _props(self):
        out = []
        if self.style:
            out.append(tag("pStyle", val=self.style))
        if self.bar:
            out.append("<w:pBdr>" + tag("left", val="single", sz=18, space=8, color=f"{self.bar:06X}") + "</w:pBdr>")
        if self.tabs:
            out.append("<w:tabs>" + "".join(t.xml() for t in sorted(self.tabs)) + "</w:tabs>")
        spacing = self._spacing()
        if spacing:
            out.append(tag("spacing", **spacing))
        if self.left:
            out.append(tag("ind", left=twips(self.left)))
        if self.align:
            out.append(tag("jc", val=self.align))
        return "".join(out)

    def _spacing(self):
        out = {}
        if self.before is not None:
            out["before"] = twips(self.before)
        if self.after is not None:
            out["after"] = twips(self.after)
        if self.exact:
            out |= {"line": twips(self.exact), "lineRule": "exact"}
        elif self.line:
            out |= {"line": round(self.line * 240), "lineRule": "auto"}
        return out


# ---------------------------------------------------------------- 표

_BORDERS = "<w:tblBorders>" + "".join(
    tag(side, val="single", sz=4, space=0, color="7F7F7F")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV")) + "</w:tblBorders>"


def table(rows, widths, place, side):
    """rows는 행들의 XML, widths는 열 너비, side는 칸 양옆의 여백(모두 1/20포인트). place가 None이면 본문 왼쪽 끝에 맞춘다."""
    return ("<w:tbl><w:tblPr>" + tag("tblW", w=sum(widths), type="dxa")
            + (tag("jc", val=place) if place else tag("tblInd", w=side, type="dxa"))
            + _BORDERS + tag("tblLayout", type="fixed")
            + "<w:tblCellMar>" + tag("left", w=side, type="dxa") + tag("right", w=side, type="dxa") + "</w:tblCellMar>"
            + "</w:tblPr><w:tblGrid>" + "".join(tag("gridCol", w=w) for w in widths) + "</w:tblGrid>"
            + "".join(rows) + "</w:tbl>")


def row(cells, whole, repeat):
    """whole이면 쪽이 바뀌는 자리에서 행을 나누지 않고, repeat이면 다음 쪽에도 되풀이한다."""
    props = (tag("cantSplit") if whole else "") + (tag("tblHeader") if repeat else "")
    return "<w:tr>" + (f"<w:trPr>{props}</w:trPr>" if props else "") + "".join(cells) + "</w:tr>"


def cell(paragraphs, width, span, merge, shade, middle):
    """칸 하나. span은 걸친 열 수, merge는 세로로 합친 칸의 처음(restart)·이어짐(continue)이고 아니면 None."""
    return ("<w:tc><w:tcPr>" + tag("tcW", w=width, type="dxa")
            + (tag("gridSpan", val=span) if span > 1 else "")
            + (tag("vMerge", val=merge) if merge else "")
            + (_shading(shade) if shade is not None else "")
            + (tag("vAlign", val="center") if middle else "")
            + "</w:tcPr>" + "".join(paragraphs) + "</w:tc>")


# ---------------------------------------------------------------- 문서

class ParagraphStyle(NamedTuple):
    """문단 스타일. 문서의 첫 번째 것이 기본 스타일이고, 나머지는 거기서 갈라져 나온 제목들이다."""
    key: str
    name: str
    font: str
    size: float
    after: float  # 문단 뒤 간격(포인트)
    line: float  # 줄 간격(배수)

    def xml(self, level, base):
        """level은 제목의 단계(1부터)이고 기본 스타일이면 0, base는 기본 스타일의 key."""
        head = tag("basedOn", val=base) + tag("next", val=base) + tag("uiPriority", val=9) if level else ""
        return ('<w:style w:type="paragraph"' + ("" if level else ' w:default="1"') + f' w:styleId="{self.key}">'
                + tag("name", val=self.name) + head + tag("qFormat")
                + "<w:pPr>" + (tag("keepNext") + tag("keepLines") if level else "")
                + tag("autoSpaceDE", val=0) + tag("autoSpaceDN", val=0)  # 한글과 숫자 사이를 저절로 벌리지 않게
                + tag("spacing", before=0, after=twips(self.after), line=round(self.line * 240), lineRule="auto")
                + (tag("outlineLvl", val=level - 1) if level else "")
                + "</w:pPr><w:rPr>" + _fonts(self.font) + tag("color", val="000000") + _sizes(self.size)
                + "</w:rPr></w:style>")


_LANGUAGE = ("<w:docDefaults><w:rPrDefault><w:rPr>" + tag("lang", val="en-US", eastAsia="ko-KR", bidi="ar-SA")
             + "</w:rPr></w:rPrDefault><w:pPrDefault/></w:docDefaults>")
_PLAIN_TABLE = ('<w:style w:type="table" w:default="1" w:styleId="TableNormal">' + tag("name", val="Normal Table")
                + tag("uiPriority", val=99) + tag("semiHidden") + tag("unhideWhenUsed")
                + "<w:tblPr>" + tag("tblInd", w=0, type="dxa") + "<w:tblCellMar>"
                + tag("top", w=0, type="dxa") + tag("left", w=108, type="dxa")
                + tag("bottom", w=0, type="dxa") + tag("right", w=108, type="dxa")
                + "</w:tblCellMar></w:tblPr></w:style>")
_SETTINGS = (f"{_HEAD}<w:settings {_NS}>" + tag("zoom", percent=100) + tag("defaultTabStop", val=800)
             + tag("characterSpacingControl", val="compressPunctuation")
             + "<w:compat>"
             + tag("compatSetting", name="compatibilityMode", uri="http://schemas.microsoft.com/office/word", val=15)
             + "</w:compat></w:settings>")
_CONTENT_TYPES = (
    f'{_HEAD}<Types xmlns="{_FORMATS}package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/><Default Extension="jpg" ContentType="image/jpeg"/>'
    f'<Override PartName="/word/document.xml" ContentType="{_MAIN}document.main+xml"/>'
    f'<Override PartName="/word/styles.xml" ContentType="{_MAIN}styles+xml"/>'
    f'<Override PartName="/word/settings.xml" ContentType="{_MAIN}settings+xml"/></Types>')


def _relations(items):
    """items는 (id, 종류, 가리키는 파일)들."""
    return (f'{_HEAD}<Relationships xmlns="{_FORMATS}package/2006/relationships">'
            + "".join(f'<Relationship Id="{i}" Type="{_REL}{kind}" Target="{to}"/>' for i, kind, to in items)
            + "</Relationships>")


class Document:
    """문서 하나. body에 문단과 표의 XML을 차례로 담고 save로 파일을 쓴다."""

    def __init__(self, width, height, margin_x, margin_y, styles):
        self.body, self.media = [], []
        paragraphs = "".join(s.xml(level, styles[0].key) for level, s in enumerate(styles))
        self.styles = f"{_HEAD}<w:styles {_NS}>{_LANGUAGE}{paragraphs}{_PLAIN_TABLE}</w:styles>"
        x, y = twips(margin_x), twips(margin_y)
        landscape = {"orient": "landscape"} if width > height else {}
        self.end = ("<w:sectPr>" + tag("pgSz", w=twips(width), h=twips(height), **landscape)
                    + tag("pgMar", top=y, right=x, bottom=y, left=x, header=720, footer=720, gutter=0) + "</w:sectPr>")

    def picture(self, data, width, height, text):
        """그림을 문서에 담고, 그 그림이 든 글자 조각을 돌려준다. 부를 때마다 번호가 하나씩 는다. 크기는 포인트."""
        self.media.append(data)
        n, cx, cy = len(self.media), round(width * 12700), round(height * 12700)
        return (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
                f'<wp:docPr id="{n}" name="그림 {n}" descr={quoteattr(text)}/>'
                '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
                f'<a:graphic><a:graphicData uri="{_FORMATS}drawingml/2006/picture"><pic:pic>'
                f'<pic:nvPicPr><pic:cNvPr id="{n}" name="image{n}.jpg"/><pic:cNvPicPr/></pic:nvPicPr>'
                f'<pic:blipFill><a:blip r:embed="rIdP{n}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
                '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')

    def save(self, path):
        used = [("rId1", "styles", "styles.xml"), ("rId2", "settings", "settings.xml")]
        used += [(f"rIdP{n}", "image", f"media/image{n}.jpg") for n in range(1, len(self.media) + 1)]
        body = "".join(self.body)
        parts = {
            "[Content_Types].xml": _CONTENT_TYPES,
            "_rels/.rels": _relations([("rId1", "officeDocument", "word/document.xml")]),
            "word/_rels/document.xml.rels": _relations(used),
            "word/settings.xml": _SETTINGS,
            "word/styles.xml": self.styles,
            "word/document.xml": f"{_HEAD}<w:document {_NS}><w:body>{body}{self.end}</w:body></w:document>"}
        with open(path, "wb") as f, zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
            for name, text in parts.items():
                z.writestr(name, text)
            for n, data in enumerate(self.media, 1):
                z.writestr(f"word/media/image{n}.jpg", data, zipfile.ZIP_STORED)
