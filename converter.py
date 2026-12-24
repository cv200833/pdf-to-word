"""PDF 한 개를 '복사할 수 있는 글자'로 된, 읽기 좋은 워드 파일로 바꾼다.

읽기(reading, 스캔본은 ocr) → 순서와 문단 정리(layout) → 워드로 쓰기(writing)의 차례로 부른다.
"""
from itertools import count

import pymupdf

from layout import spacing
from layout.long_tables import join_tables
from layout.order import arrange, widen_edges
from layout.paragraphs import mark_snug
from layout.running_heads import drop_running_heads
from layout.webflow import in_web_order
from model import Result, Table, all_lines, count_letters
from reading import page as page_reader
from reading import webpage
from writing.writer import Writer

pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)


class ConvertError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 실패 이유."""


def convert_file(src, dst, progress=lambda: None):
    """src PDF를 dst 워드 파일로 바꾼다."""
    return write_file(read_pages(src, progress=progress), dst)


# ---------------------------------------------------------------- 읽기

def _open(src):
    with open(src, "rb") as f:
        data = f.read()
    if not data:
        raise ConvertError("빈 파일입니다 (0바이트)")
    if b"%PDF" not in data[:1024]:
        raise ConvertError("PDF가 아닙니다 (다운로드가 잘못됐을 수 있습니다)")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise ConvertError("PDF가 손상되어 열 수 없습니다") from None
    if doc.needs_pass:
        raise ConvertError("암호가 걸려 있어 열 수 없습니다")
    if not doc.page_count:
        raise ConvertError("PDF가 손상되어 쪽을 찾을 수 없습니다")
    return doc


def page_count(src):
    return _open(src).page_count


def read_pages(src, start=0, stop=None, progress=lambda: None):
    """src의 start쪽부터 stop쪽 앞까지 읽는다. progress는 한 쪽을 마칠 때마다 부른다."""
    doc, out = _open(src), []
    web = webpage.is_webpage(doc)
    for i in range(start, doc.page_count if stop is None else stop):
        out += [webpage.read_page(doc[i])] if web else page_reader.read_pages(doc[i])
        progress()
    return out


# ---------------------------------------------------------------- 쓰기

def write_file(read, dst):
    """읽은 쪽들을 dst 워드 파일로 쓴다."""
    spacing.learn("")  # 앞서 바꾼 문서의 낱말을 잊는다
    items = _in_order(read)
    Writer(items, landscape=_is_wide(read, items)).save(dst, [p.width for p in read])
    return Result(pages=len(read), ocr_pages=sum(p.ocr for p in read), unread_pages=sum(p.unread for p in read),
                  chars=count_letters(all_lines(items)))


def _in_order(read):
    """모든 쪽의 줄·표·그림을 읽는 순서로 늘어놓은 한 목록. 쪽을 넘어 이어지는 것을 여기서 정리한다."""
    if any(p.web for p in read):
        return in_web_order(read)
    pages, columns = [], count(1)  # 단 번호는 문서 전체에서 겹치지 않아야 한다
    for i, page in enumerate(read):
        rows = arrange(page.items, columns)
        for r in rows:
            r.page = i
        pages.append(rows)
    # 머리글·바닥글을 먼저 빼야 단의 끝을 제대로 잰다
    drop_running_heads(pages, [p.height for p in read])
    widen_edges(pages, [p.width for p in read])
    items = join_tables([r for rows in pages for r in rows])
    mark_snug(items)
    return items


def _is_wide(read, items):
    """눕힌 종이에 열이 많은 표를 담은 문서인가."""
    lying = sum(p.width > p.height for p in read)
    big = sum(isinstance(t, Table) and t.cols >= 7 for t in items)
    return lying > len(read) / 2 and big > 0.2 * len(read)
