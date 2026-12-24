"""PDF에서 읽은 내용을 담는 그릇. 자리와 길이의 단위는 모두 포인트이고, 아래로 갈수록 y가 크다."""
from dataclasses import dataclass, field
from typing import NamedTuple

from letters import solid


# ---------------------------------------------------------------- 자리

@dataclass
class Box:
    """쪽 위의 네모난 자리. 왼쪽 위가 (x0, y0), 오른쪽 아래가 (x1, y1)이다."""
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def box(self):
        return self.x0, self.y0, self.x1, self.y1

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2


def center_in(item, box):
    """item의 가운데가 box 안(경계 포함)에 있는가."""
    return box[0] <= (item.x0 + item.x1) / 2 <= box[2] and box[1] <= (item.y0 + item.y1) / 2 <= box[3]


def area(box):
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1])


def hull(items):
    return min(p.x0 for p in items), min(p.y0 for p in items), max(p.x1 for p in items), max(p.y1 for p in items)


# ---------------------------------------------------------------- 글

@dataclass(frozen=True)
class Style:
    """글자 모양. 모양이 같은 글자끼리 한 Run으로 묶으므로 값이 같으면 같은 것이다."""
    size: float  # 그림 아래에 덧붙인 글(pictures._note)은 0이고, 워드에서 작은 글씨로 쓴다
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    color: int | None = None  # 0xRRGGBB, 검정이면 None
    shade: int | None = None  # 형광펜처럼 글자 뒤에 깔린 색
    rise: int = 0  # 위첨자 1, 아래첨자 -1


@dataclass
class Run:
    """모양이 같은 글자들."""
    text: str
    style: Style
    base: float = 0  # 글자가 놓인 기준선


class Tab(NamedTuple):
    """줄 가운데의 넓은 빈자리."""
    x: float  # 그 뒤 조각이 시작하는 자리
    dots: bool  # 차례의 점선으로 이어졌는가


@dataclass
class Item(Box):
    """읽는 순서로 늘어놓는 것: 글줄·표·그림. 아래 값들은 순서를 정하면서 채운다."""
    page: int = field(default=0, kw_only=True)
    column: int = field(default=0, kw_only=True)
    left: float = field(default=0, kw_only=True)  # 속한 단의 왼쪽·오른쪽 끝
    right: float = field(default=0, kw_only=True)
    leaf: tuple | None = field(default=None, kw_only=True)  # 웹페이지 뼈대에서의 자리


@dataclass
class Line(Item):
    # 쪽을 읽으면서 채우는 것
    runs: list
    base: float = 0  # 기준선
    starts: tuple = ()  # 첫 낱말을 뺀 낱말들과, 쌍점이나 닫는 괄호 뒤의 글이 시작하는 자리
    dots: bool = False  # 차례의 점선만 있는 조각
    quote: bool = False  # 왼쪽에 세로줄이 있는 인용문
    words: list = ()  # 글자 인식으로 읽은 줄의 낱말들(ocr.photo.Word)
    sure: float = 0  # 글자 인식으로 읽은 글이 맞을 확률
    path: tuple | None = None  # 웹페이지에서 이 줄이 속한 덩어리(문단·제목·칸)
    follows: bool | None = None  # 웹페이지에서 앞줄과 한 문단인가. 뼈대만으로 모르거나 웹페이지가 아니면 None
    glued: bool = False  # 줄 끝에 빈칸이 없으면 낱말 가운데서 넘어간 것이 확실한 웹페이지의 줄
    # 순서를 정하면서 채우는 것
    tabs: list = field(default_factory=list)  # 글 속의 탭마다 하나씩 Tab
    pitch: float = 0  # 그 단의 보통 줄 간격
    full: bool = True  # 쪽 전체 너비를 쓰는 글인가 (다단의 한쪽 단이면 False)
    even: bool = False  # 오른쪽 끝이 가지런한(양쪽 맞춤) 단인가
    spare: float = 0  # 가운데 놓인 줄의 왼쪽에 남은 자리
    apart: bool = False  # 칸 안에 짧은 말을 줄마다 하나씩 늘어놓은 것
    snug: bool = False  # 낱말 가운데서도 줄을 바꾸는 글인가

    @property
    def text(self):
        return "".join(r.text for r in self.runs)

    @property
    def main(self):
        """글자가 가장 많은 Run. 같으면 앞의 것."""
        return max(self.runs, key=lambda r: len(r.text.strip()))

    @property
    def size(self):
        return self.main.style.size

    @property
    def bold(self):
        return all(r.style.bold for r in self.runs if r.text.strip())

    @property
    def room(self):
        """줄 끝에 남은 자리. 가운데 놓인 줄은 양쪽에 남은 자리를 더한다."""
        return self.right + self.spare - self.x1


# ---------------------------------------------------------------- 표와 그림

@dataclass
class Cell:
    """표의 r0~r1행, c0~c1열을 차지하는 칸. r1과 c1은 포함하지 않는다."""
    r0: int
    c0: int
    r1: int
    c1: int
    box: tuple
    items: list = field(default_factory=list)
    shade: int | None = None  # 칸에 깔린 색


@dataclass
class Table(Item):
    xs: list  # 세로줄들의 자리
    rows: int
    cells: list

    @property
    def cols(self):
        return len(self.xs) - 1


@dataclass
class Picture(Item):
    data: bytes
    alt: str
    key: str  # 같은 그림인지 비교하는 값


# ---------------------------------------------------------------- 쪽과 문서

@dataclass
class Result:
    """문서 하나를 바꾼 결과. 작업 프로세스가 창에 돌려주는 값이라 무거운 부품을 불러오지 않는 여기에 둔다."""
    pages: int
    ocr_pages: int
    chars: int
    unread_pages: int = 0


@dataclass
class Page:
    width: float
    height: float
    items: list
    ocr: bool
    unread: bool  # 내용은 있는데 글자를 하나도 얻지 못한 쪽
    web: bool = False  # 웹페이지의 뼈대대로 읽어 이미 차례가 맞는 쪽


def all_lines(items):
    """표 안까지 모든 글줄."""
    out = []
    for i in items:
        if isinstance(i, Line):
            out.append(i)
        elif isinstance(i, Table):
            for c in i.cells:
                out += all_lines(c.items)
    return out


def count_letters(lines):
    """글줄들에 든 글자 수. 빈칸은 세지 않는다."""
    return sum(len(solid(l.text)) for l in lines)
