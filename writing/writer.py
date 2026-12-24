"""정리한 내용을 읽기 좋고 블로그에 옮기기 좋은 워드 문서로 쓴다.

글꼴과 글자 크기, 줄 간격, 여백은 통일하고 제목·굵기·색·밑줄·정렬·표·사진은 원본을 따른다.
블로그 편집기는 워드의 스타일·문단 간격·탭을 버리므로 모양은 글자마다 직접 적고, 간격은 빈 줄로 둔다.
"""
import re
from collections import Counter
from dataclasses import replace

from layout import spacing
from layout.paragraphs import group_lines, keeps_line_end_space, merge_runs
from layout.symbols import drop_symbol
from model import Picture, Table, all_lines
from writing import docxml
from writing.tablelook import cell_align, table_look
from writing.textlook import BODY, FONT, HEADING, TITLE, body_size, run_look

A4 = (595.3, 841.9)
MARGIN_X, MARGIN_Y = 62, 58
LINE = 1.15
HEAD_GRAY, QUOTE_GRAY = 0xF2F2F2, 0xBFBFBF

_BLANK = docxml.Paragraph(after=0, exact=10).xml()
# 목록의 항목. 제목으로 보지 않는다
_ITEM = re.compile(r"\s*([○●◦•·∙▪\-–—*※▶▷→➔✓☑□]\s*\S|[①-⑳])")
_NUMBERED = re.compile(r"(\s*\S{0,5}[\d.)])\s*\t\s*([^\s\d].*)", re.S)


def _styles():
    """스타일은 일부러 글자의 모양과 다르게 둔다. 워드는 스타일과 같은 모양을 복사할 때 적어 주지 않는다."""
    other = "맑은 고딕" if FONT != "맑은 고딕" else "굴림"
    return (docxml.ParagraphStyle("Normal", "Normal", other, BODY - 0.5, 4, LINE),
            docxml.ParagraphStyle("Heading1", "heading 1", other, TITLE - 0.5, 0, LINE),
            docxml.ParagraphStyle("Heading2", "heading 2", other, HEADING - 0.5, 0, LINE))


class Writer:
    def __init__(self, items, landscape=False):
        spacing.learn("\n".join(l.text for l in all_lines(items)))
        self.groups = group_lines(items)
        self.keeps_space = keeps_line_end_space(self.groups)
        in_tables = [x for t in items if isinstance(t, Table) for c in t.cells for x in c.items]
        self.size = body_size(items) or body_size(in_tables) or BODY  # 원본의 본문 글자 크기. 워드에서의 크기는 BODY다
        w, h = A4[::-1] if landscape else A4
        self.width, self.height = w - 2 * MARGIN_X, h - 2 * MARGIN_Y
        self.doc = docxml.Document(w, h, MARGIN_X, MARGIN_Y, _styles())
        self.last = None  # 바로 앞에 쓴 것: "제목", "글", "그림", "표", "빈 줄"

    def save(self, path, page_widths):
        """page_widths는 원본 쪽마다의 너비."""
        before, row = None, []  # row는 나란히 놓인 사진들
        for g in self.groups:
            if row and not (isinstance(g, Picture) and _beside(row[-1], g)):
                self.pictures(row, page_widths[row[0].page])
                row = []
            if isinstance(g, Picture):
                row.append(g)
            elif isinstance(g, Table):
                self.table(g, max(g.x1 - g.x0, g.right - g.left, 0.7 * page_widths[g.page]))
            else:
                self.text(g, isinstance(before, list) and _apart(before[-1], g[0]))
            before = g
        if row:
            self.pictures(row, page_widths[row[0].page])
        self.doc.save(path)

    def blank(self):
        """문단 사이의 빈 줄. 맨 앞에는 두지 않고, 두 줄을 겹쳐 두지도 않는다."""
        if self.last not in (None, "빈 줄"):
            self._add(_BLANK, "빈 줄")

    def _add(self, xml, kind):
        self.doc.body.append(xml)
        self.last = kind

    # ------------------------------------------------------------ 글

    def text(self, lines, apart):
        """문단 하나. apart는 원본에서 앞 문단과 떨어져 있었는지."""
        lines = _number_space(lines)
        level = _heading(lines, self.size)
        if level or apart or self.last in ("제목", "그림"):
            self.blank()
        lines, runs = drop_symbol(lines, merge_runs(lines, self.keeps_space))
        p, l = docxml.Paragraph(f"Heading{level}" if level else None), lines[0]
        _fill(p, runs, self.size, (BODY, TITLE, HEADING)[level], bool(level))
        _set_tabs(p, l, l.left, l.right, self.width)
        width, indent = l.right - l.left, l.x0 - l.left
        if indent < 0.9 * width:
            p.align = _align(lines, l.left, l.right)
        if l.quote:
            p.left, p.bar = 16, QUOTE_GRAY
        elif p.align is None and not level and indent < 0.4 * width and (not l.tabs or l.tabs[-1].dots):
            step = 1.4 * (l.size or BODY)
            p.left = 11 * max(0, min(4, int((min(x.x0 for x in lines) - l.left) / step)))
        self._add(p.xml(), "제목" if level else "글")

    # ------------------------------------------------------------ 그림

    def pictures(self, row, page_width):
        """나란히 놓인 사진들을 왼쪽부터 한 문단에."""
        row = sorted(row, key=lambda i: i.x0)
        self.blank()
        p = docxml.Paragraph()
        k = min(1.15, self.width / max(1, page_width - 2 * MARGIN_X))
        widths = [max(40, (i.x1 - i.x0) * k) for i in row]
        fit = min(1, (self.width - 6 * (len(row) - 1)) / sum(widths))
        for n, (pic, w) in enumerate(zip(row, widths)):
            if n:
                p.runs.append(docxml.run("", " "))
            p.runs.append(self._picture(pic, w * fit))
        p.align = "center" if (row[-1].x1 - row[0].x0) > 0.2 * page_width else None
        self._add(p.xml(), "그림")

    def _picture(self, pic, width):
        height, limit = width * (pic.y1 - pic.y0) / max(1, pic.x1 - pic.x0), 0.55 * self.height
        if height > limit:
            width, height = width * limit / height, limit
        return self.doc.picture(pic.data, width, height, pic.alt[:900])

    # ------------------------------------------------------------ 표

    def table(self, t, source_width):
        """source_width는 원본에서 표가 놓인 단의 너비."""
        self.blank()
        self._add(self._table(t, table_look(t, source_width, self.width, self.size)), "표")
        self.blank()  # 표끼리 붙어 하나로 합쳐지는 것도 막는다

    def _table(self, t, look):
        owner = {(r, c): x for x in t.cells for r in range(x.r0, x.r1) for c in range(x.c0, x.c1)}
        load = Counter()  # 행마다 든 글의 양
        for x in t.cells:
            load[x.r0] += len(x.items)
        rows = []
        for r in range(t.rows):
            cells, c = [], 0
            while c < t.cols:
                x = owner.get((r, c))
                end = x.c1 if x else c + 1
                cells.append(self._cell(x, r, look.widths[c:end], look))
                c = end
            rows.append(docxml.row(cells, whole=load[r] <= 25, repeat=look.head and r == 0 and t.rows > 8))
        return docxml.table(rows, look.widths, look.place, look.side)

    def _cell(self, x, r, widths, look):
        """r행에 놓인 칸 하나. 위에서 이어진 칸과 칸이 없는 자리(x가 None)는 빈 문단만 둔다."""
        shade = x.shade if x and x.shade is not None else HEAD_GRAY if look.head and r == 0 else None
        merge = None if not x or x.r1 - x.r0 == 1 else "restart" if r == x.r0 else "continue"
        inside, middle = [], False
        if x and x.items and r == x.r0:
            inside = self._cell_paragraphs(x, sum(widths) / 20, look)
            middle = not x.box[3] - x.items[-1].y1 > 2 * (x.items[0].y0 - x.box[1]) + 8
        return docxml.cell(inside or [_cell_paragraph(look).xml()], sum(widths), len(widths), merge, shade, middle)

    def _cell_paragraphs(self, c, width, look):
        """칸에 든 문단들의 XML. width는 칸의 너비(포인트)."""
        out = []
        for g in group_lines(c.items):
            p = _cell_paragraph(look)
            if isinstance(g, Picture):
                shown = max(16, min(width - 12, (g.x1 - g.x0) * width / (c.box[2] - c.box[0])))
                p.runs.append(self._picture(g, shown))
                p.align = "center"
            else:
                g = _number_space(g)
                g, runs = drop_symbol(g, merge_runs(g, self.keeps_space))
                _fill(p, runs, look.base, look.plain)
                _set_tabs(p, g[0], c.box[0], c.box[2], width)
                p.align = cell_align(g, c)
            out.append(p.xml())
        return out


# ---------------------------------------------------------------- 자리와 모양

def _beside(a, b):
    """사진 b가 a 옆에 나란히 놓였는가."""
    both = min(b.y1, a.y1) - max(b.y0, a.y0)
    return b.page == a.page and both > 0.5 * min(b.y1 - b.y0, a.y1 - a.y0)


def _apart(a, b):
    """원본에서 보통 줄 간격보다 눈에 띄게 떨어져 있는가."""
    if (a.page, a.column) != (b.page, b.column):
        return False
    return b.y0 - a.y0 > 1.55 * max(a.pitch, 1.25 * a.size)


def _number_space(lines):
    """'1.<탭>글'의 탭을 한 칸으로 바꾼다. 블로그에서는 탭이 사라지거나 넓게 벌어진다."""
    l = lines[0]
    if len(l.tabs) != 1 or l.tabs[0].dots or not _NUMBERED.fullmatch(l.text):
        return lines
    runs, after = [], False
    for r in l.runs:
        text = r.text
        if after:
            text = text.lstrip()
            after = not text
        elif "\t" in text:
            a, _, b = text.partition("\t")
            text, after = a.rstrip() + " " + b.lstrip(), not b.strip()
        if text:
            runs.append(replace(r, text=text))
    return [replace(l, runs=runs, tabs=[])] + lines[1:]


def _heading(lines, body):
    """제목이면 1(큰 제목)이나 2(작은 제목), 아니면 0. body는 원본의 본문 글자 크기."""
    text, first = "".join(l.text for l in lines), lines[0]
    ratio = first.size / body
    if len(lines) > 2 or len(text) > 70 or first.quote or first.tabs or not first.full:
        return 0
    if not any(c.isalpha() for c in text):
        return 0
    if _ITEM.match(text) and not (text.lstrip()[0] == "□" and ratio >= 1.18):  # 목록의 항목. 큰 □는 제목에도 쓴다
        return 0
    if ratio >= 1.55:
        return 1
    if first.bold and ratio >= 1.08:
        return 2
    return 2 if ratio >= 1.25 and len(text) <= 45 and not re.search(r"다\.?\s*$", text) else 0


def _align(lines, left, right):
    """원본에서 놓인 자리로 본 정렬. 왼쪽이면 None."""
    first = lines[0]
    size = first.size or BODY
    if first.tabs or first.quote:
        return None
    if len(lines) > 1:
        starts, ends = [l.x0 for l in lines], [l.x1 for l in lines]
        mid = [(a + b) / 2 for a, b in zip(starts, ends)]
        even = max(mid) - min(mid) < size and abs(mid[0] - (left + right) / 2) < 1.5 * size
        ragged = min(max(v) - min(v) for v in (starts, ends)) > size  # 양 끝이 모두 들쭉날쭉한가
        return "center" if even and min(starts) - left > 2 * size and ragged else None
    a, b = first.x0 - left, right - first.x1
    if a > 2 * size and abs(a - b) < 1.5 * size:
        return "center"
    return "right" if a > 0.35 * (right - left) and b < 1.2 * size else None


def _set_tabs(p, l, left, right, width):
    """원본에서 탭 뒤의 글이 시작한 자리를 너비 width에 맞춰 옮긴다. 오른쪽 끝에 닿은 글은 오른쪽에 맞춘다."""
    if not l.tabs:
        return
    span = right - left
    ends_right = right - l.x1 < 1.2 * (l.size or BODY)
    for k, (x, dots) in enumerate(l.tabs):
        at = width * min(1, (x - left) / max(1, span))
        if dots:
            p.tabs.append(docxml.TabStop(width, "right", True))
        elif k == len(l.tabs) - 1 and ends_right and l.x1 - x < 0.4 * span and x - left > 0.4 * span:
            p.tabs.append(docxml.TabStop(width, "right", False))
        elif at > 12:
            p.tabs.append(docxml.TabStop(at, "left", False))


def _fill(p, runs, base, plain, heading=False):
    """base는 원본의 보통 크기, plain은 워드에서의 보통 크기."""
    for r in runs:
        style = r.style if r.text.strip() or not r.style.underline else replace(r.style, underline=False)
        p.runs.append(docxml.run(run_look(style, base, plain, heading), r.text))


def _cell_paragraph(look):
    return docxml.Paragraph(before=look.pad, after=look.pad, line=1)
