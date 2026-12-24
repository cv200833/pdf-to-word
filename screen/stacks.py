"""진행 그림. 왼쪽 PDF 더미가 줄어들고 오른쪽 워드 더미가 쌓인다."""
import tkinter as tk

from screen.look import FONT, INK, LINE, PAPER, PDF, PDF_PALE, QUIET, TRAY, WORD, WORD_PALE

MOST = 7  # 더미에 그리는 종이의 최대 장수
WIDE, TALL, STEP = 66, 86, 4  # 종이의 너비와 높이, 겹친 종이가 어긋나는 만큼


def sheets(count, total):
    """total개 가운데 count개를 몇 장으로 그릴까. 하나라도 있으면 한 장은 그린다."""
    return min(MOST, -(-MOST * count // total)) if total else 0


class Stacks(tk.Canvas):
    def __init__(self, parent, zoom):
        self.zoom = zoom
        self.left = self.right = self.done = self.total = 0
        super().__init__(parent, height=self._px(TALL + STEP * MOST + 34), background=PAPER, highlightthickness=0)
        self.bind("<Configure>", lambda e: self._draw())

    def _px(self, n):
        return round(n * self.zoom)

    def show(self, left, right, done, total):
        """left는 남은 PDF, right는 만들어 둔 워드 파일, done은 처리를 마친 PDF의 수."""
        self.left, self.right, self.done, self.total = left, right, done, total
        self._draw()

    def _draw(self):
        self.delete("all")
        wide, px = self.winfo_width(), self._px
        paper = px(WIDE + STEP * (MOST - 1))  # 더미 하나가 차지하는 너비
        self._stack(1, self.left, "PDF", 17, PDF, PDF_PALE, f"남은 PDF {self.left:,}개" if self.total else "PDF")
        self._stack(wide - paper - 2, self.right, "가", 26, WORD, WORD_PALE, f"워드 {self.right:,}개" if self.total else "워드")
        a, b, y = paper + px(26), wide - paper - px(28), px(STEP * MOST + TALL / 2)
        if b > a:
            self.create_rectangle(a, y - px(3), b, y + px(3), fill=TRAY, width=0)
            if self.done:
                self.create_rectangle(a, y - px(3), a + (b - a) * self.done / self.total, y + px(3), fill=WORD, width=0)
                self.create_text((a + b) / 2, y - px(16), text=f"{100 * self.done // self.total}%", font=(FONT, 11, "bold"), fill=INK)

    def _stack(self, x, count, mark, size, color, pale, label):
        px, n = self._px, sheets(count, self.total)
        top, bottom = px(STEP * MOST), px(STEP * MOST + TALL)
        for i in reversed(range(n)):
            move = px(STEP * i)
            self.create_rectangle(x + move, top - move, x + move + px(WIDE), bottom - move, fill=pale if i else color,
                                  outline=color, width=1)
        if not n:
            self.create_rectangle(x, top, x + px(WIDE), bottom, outline=LINE, dash=(4, 3))
        self.create_text(x + px(WIDE / 2), (top + bottom) / 2, text=mark, font=(FONT, size, "bold"), fill="#FFFFFF" if n else LINE)
        self.create_text(x, bottom + px(8), text=label, anchor="nw", font=(FONT, 10), fill=INK if n else QUIET)
