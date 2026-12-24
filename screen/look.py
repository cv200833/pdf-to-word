"""창의 색, 글꼴, 단추."""
import tkinter as tk
from tkinter import ttk

FONT = "맑은 고딕"  # 모든 윈도우에 들어 있다

PAPER = "#FFFFFF"
TRAY = "#EEF2F7"  # 폴더 자리를 적는 아래쪽 띠
INK = "#1B2533"
QUIET = "#566274"  # 덜 중요한 글
LINE = "#C3CCD8"
PDF, PDF_PALE = "#D8503F", "#F6D5CF"
WORD, WORD_PALE = "#2458B3", "#CFDDF4"

_images = []  # tkinter는 그림을 붙들고 있지 않아서 여기서 붙들지 않으면 사라진다


def prepare(zoom):
    """단추와 글의 모양을 정한다. 창을 여러 개 만들어도 된다. zoom은 화면 배율이다."""
    style = ttk.Style()
    style.configure(".", font=(FONT, 10), background=PAPER, foreground=INK)
    style.configure("Treeview", rowheight=int(26 * zoom), background=PAPER, fieldbackground=PAPER)
    style.configure("Title.TLabel", font=(FONT, 19, "bold"))
    style.configure("Quiet.TLabel", foreground=QUIET)
    style.configure("Head.TLabel", font=(FONT, 11, "bold"))
    style.configure("Tray.TFrame", background=TRAY)
    style.configure("Tray.TLabel", background=TRAY, foreground=QUIET)
    # 이름: (평소 색, 가리켰을 때, 눌렀을 때, 테두리, 글자 색, 바탕, 글꼴, 안쪽 여백)
    _button(style, "Main", zoom, (WORD, "#1D4A9B", "#173C80"), None, "#FFFFFF", PAPER, (FONT, 12, "bold"), (22, 9))
    _button(style, "Plain", zoom, (PAPER, "#F1F5FA", "#E2E9F2"), LINE, INK, PAPER, (FONT, 11), (18, 9))
    _button(style, "Small", zoom, (PAPER, "#F8FAFC", "#E2E9F2"), LINE, INK, TRAY, (FONT, 9), (10, 3))


def _button(style, name, zoom, fills, edge, ink, back, font, room):
    """모서리가 둥근 단추. 윈도우의 단추는 색을 바꿀 수 없어서 바탕을 그림으로 깐다."""
    part, whole = f"{name}.face", f"{name}.TButton"
    if part not in style.element_names():
        r = round(6 * zoom)
        normal, over, down = (_rounded(r, f, edge or f, back) for f in fills)
        off = _rounded(r, "#E4E8EE", "#E4E8EE", back)
        ring = _rounded(r, fills[0], INK, back, thick=2)  # 글쇠판으로 옮겨 다닐 때 어디인지 보이게
        style.element_create(part, "image", normal, ("disabled", off), ("pressed", down), ("active", over), ("focus", ring),
                             border=r, sticky="nsew")
    style.layout(whole, [(part, {"sticky": "nsew", "children": [("Button.padding", {"sticky": "nsew", "children": [
        ("Button.label", {"sticky": "nsew"})]})]})])
    style.configure(whole, font=font, foreground=ink, background=back, padding=[int(n * zoom) for n in room], anchor="center")
    style.map(whole, foreground=[("disabled", "#8A94A3")], background=[])


def _rounded(r, fill, edge, back, thick=1):
    """모서리의 반지름이 r인 네모 그림. 가운데 칸을 늘여 어떤 크기의 단추에도 쓴다."""
    size, steps = 2 * r + 2, (0.125, 0.375, 0.625, 0.875)
    colors = [[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (fill, edge, back)]

    def color(x, y):
        """칸 하나를 열여섯 군데 찍어 본 색의 평균. 모서리가 계단처럼 보이지 않는다."""
        hits = [0, 0, 0]
        for dx in steps:
            for dy in steps:
                deep = _depth(x + dx, y + dy, r, size)
                hits[2 if deep < 0 else 1 if deep < thick else 0] += 1
        return "#%02x%02x%02x" % tuple(round(sum(n * c[k] for n, c in zip(hits, colors)) / 16) for k in range(3))

    image = tk.PhotoImage(width=size, height=size)
    image.put(" ".join("{" + " ".join(color(x, y) for x in range(size)) + "}" for y in range(size)))
    _images.append(image)
    return image


def _depth(x, y, r, size):
    """둥근 네모의 가장자리에서 안으로 들어온 거리. 밖이면 음수."""
    dx, dy = (max(r - v, v - (size - r), 0) for v in (x, y))
    return r - (dx * dx + dy * dy) ** 0.5 if dx or dy else min(x, y, size - x, size - y)
