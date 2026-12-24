"""파일별 결과와, 그것을 적은 엑셀 목록."""
import os
from dataclasses import dataclass
from datetime import datetime

from windows import long_path

OK, CHECK, FAILED, SKIPPED = "성공", "확인 필요", "실패", "이미 변환됨"
_ORDER = (FAILED, CHECK, OK, SKIPPED)  # 살펴봐야 할 파일이 위로 온다
_COLORS = {FAILED: "F8CBAD", CHECK: "FFE699"}
_COLUMNS = (("파일", 60), ("결과", 13), ("쪽수", 8), ("글자 인식 쪽수", 15), ("글자 수", 10), ("비고", 70))


@dataclass
class Row:
    name: str
    status: str
    pages: int | None = None
    ocr_pages: int | None = None
    chars: int | None = None
    note: str = ""


def write_report(rows, out):
    """파일별 결과를 엑셀 목록으로 남긴다. 만든 파일의 자리를 돌려준다."""
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font, PatternFill
    book = Workbook()
    sheet = book.active
    sheet.title = "변환 결과"
    sheet.append([title for title, _ in _COLUMNS])
    for c in sheet[1]:
        c.font = Font(bold=True)
    for r in sorted(rows, key=lambda r: (_ORDER.index(r.status), not r.ocr_pages, r.name)):
        sheet.append([None, r.status, r.pages, r.ocr_pages, r.chars, None])
        for column, text in ((1, r.name), (6, r.note)):
            cell = sheet.cell(sheet.max_row, column)
            cell.value = ILLEGAL_CHARACTERS_RE.sub("", text)
            cell.data_type = "s"  # '='로 시작하는 파일 이름이 수식이 되지 않게 한다
        if r.status in _COLORS:
            sheet.cell(sheet.max_row, 2).fill = PatternFill("solid", fgColor=_COLORS[r.status])
    for letter, (_, width) in zip("ABCDEF", _COLUMNS):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    path = os.path.join(out, f"변환 결과 {datetime.now():%Y-%m-%d %H%M%S}.xlsx")
    os.makedirs(long_path(out), exist_ok=True)
    book.save(long_path(path))
    return path
