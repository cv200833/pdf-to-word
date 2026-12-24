"""쪽에 그려진 것(선·색칠·도형)을 담는 그릇과 색."""
from dataclasses import dataclass, field

from model import Box


@dataclass
class Drawn(Box):
    """그려진 것 하나.

    used는 밑줄·형광펜·표·상자·인용문으로 이미 옮겼다는 표시다. 끝까지 남은 것이 모여 있으면 그래프로 본다.
    """
    used: bool = field(default=False, kw_only=True)


@dataclass
class Stroke(Drawn):
    """가로줄이나 세로줄."""
    width: float
    color: int

    def along(self, across):
        """(놓인 자리, 시작, 끝). across는 가로줄인가."""
        return (self.y0, self.x0, self.x1) if across else (self.x0, self.y0, self.y1)


def stroke(across, at, a, b, width, color):
    """at 자리에 a부터 b까지 그은 가로줄(across)이나 세로줄."""
    return Stroke(*((a, at, b, at) if across else (at, a, at, b)), width, color)


@dataclass
class Fill(Drawn):
    """색칠한 네모. 흰색도 담는다: 아래에 깔린 색을 덮어 지우기 때문이다."""
    color: int


@dataclass
class Shape(Drawn):
    """곡선이나 빗금처럼 표·밑줄이 될 수 없는 것."""


@dataclass
class Mark(Box):
    """글머리표나 네모 칸처럼 작은 도형."""
    char: str


@dataclass
class Art:
    """한 쪽에 그려진 것 모두. fills는 그린 순서대로 담는다(나중에 칠한 것이 위에 덮인다). h와 v는 이은 점선이 뒤로 간다."""
    h: list = field(default_factory=list)  # 가로줄
    v: list = field(default_factory=list)  # 세로줄
    fills: list = field(default_factory=list)
    shapes: list = field(default_factory=list)
    marks: list = field(default_factory=list)

    def _usable(self):
        return self.h + self.v + self.fills + self.shapes

    def unused(self):
        """아직 아무것도 되지 않은 것."""
        return [p for p in self._usable() if not p.used]

    def background(self, box):
        """칸 전체에 깔린 색. 없거나 흰색이면 None."""
        x0, y0, x1, y1 = box
        color = None
        for f in self.fills:  # 나중에 칠한 것이 위에 덮인다
            w, h = min(f.x1, x1) - max(f.x0, x0), min(f.y1, y1) - max(f.y0, y0)
            if w > 0 and h > 0 and w * h >= 0.7 * (x1 - x0) * (y1 - y0):
                color = f.color
        return None if color is None or is_white(color) else color

    def use_inside(self, box):
        """표나 상자가 된 부분의 선과 색칠을 쓴 것으로 표시한다."""
        x0, y0, x1, y1 = box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3
        for p in self._usable():
            if p.x0 >= x0 and p.x1 <= x1 and p.y0 >= y0 and p.y1 <= y1:
                p.used = True


# ---------------------------------------------------------------- 색 (0xRRGGBB)

def rgb(color):
    return color >> 16, color >> 8 & 255, color & 255


def from_rgb(r, g, b):
    return r << 16 | g << 8 | b


def light(color):
    """0(검정)~255(흰색)의 밝기. 색이 없으면(None) 흰 종이다."""
    if color is None:
        return 255
    r, g, b = rgb(color)
    return 0.3 * r + 0.59 * g + 0.11 * b


def is_white(color):
    return min(rgb(color)) >= 247
