"""아이콘(app.ico)을 그린다. 모양을 바꿀 때만 쓴다. pillow가 필요하다.

    python screen/draw_icon.py

붉은 PDF 종이 앞에, 진짜 글자(가)가 적힌 파란 종이가 나와 있는 그림이다. 작은 크기는 줄이지 않고 따로 그려서 또렷하다.
"""
import os

from PIL import Image, ImageDraw

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
FINE = 16  # 이만큼 크게 그린 뒤 줄인다
RED, PALE, BLUE, WHITE = "#D8503F", "#F3B4AA", "#2458B3", "#FFFFFF"


def draw(size):
    big = size * FINE
    image = Image.new("RGBA", (big, big))
    pen = ImageDraw.Draw(image)
    snap = lambda v: round(v * size) * FINE  # 화면의 칸에 맞추어 가장자리가 흐려지지 않게 한다
    small = size < 32
    back, front = ((.06, 0, .72, .82), (.24, .16, 1, 1)) if small else ((.09, .03, .67, .80), (.29, .20, .92, .97))
    corner = .05 * big
    pen.rounded_rectangle([snap(v) for v in back], corner, fill=RED)
    if not small:  # PDF 종이의 글줄
        pen.rectangle([snap(.16), snap(.10), snap(.58), snap(.10) + max(FINE, snap(.03))], fill=PALE)
    x0, y0, x1, y1 = (snap(v) for v in front)
    gap = max(FINE, snap(.025))
    pen.rounded_rectangle([x0 - gap, y0 - gap, x1, y1], corner, fill=(0, 0, 0, 0))  # 두 종이 사이의 틈
    pen.rounded_rectangle([x0, y0, x1, y1], corner, fill=BLUE)
    # '가'를 획으로 그린다. 수는 앞 종이 안에서의 자리다
    w, h, thick = x1 - x0, y1 - y0, max(2 * FINE if size >= 20 else 1.6 * FINE, .085 * big)
    at = lambda x, y: (x0 + x * w, y0 + y * h)
    pen.line([at(.17, .29), at(.50, .29), at(.47, .50), at(.37, .64), at(.19, .75)], fill=WHITE, width=round(thick), joint="curve")
    pen.line([at(.69, .19), at(.69, .83)], fill=WHITE, width=round(thick))
    pen.line([at(.69, .49), at(.87, .49)], fill=WHITE, width=round(thick))
    return image.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    pictures = [draw(s) for s in SIZES]
    pictures[-1].save(os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.ico"), sizes=[(s, s) for s in SIZES],
                      append_images=pictures[:-1])
