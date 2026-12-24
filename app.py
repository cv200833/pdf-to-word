"""PDF 폴더를 워드 파일로 바꾸는 창."""
import multiprocessing
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import bundled
import runner
import windows
from report import CHECK, FAILED, OK, SKIPPED, write_report
from screen import look
from screen.stacks import Stacks

OUT_NAME = "워드 변환 결과"
NAME = "PDF를 워드로"


def friendly_time(seconds):
    minutes = -(-int(seconds) // 60)
    if minutes <= 1:
        return "1분 이내"
    if minutes < 60:
        return f"약 {minutes}분"
    hours, minutes = divmod(max(60, int(seconds) // 60), 60)
    return f"약 {hours}시간 {minutes}분" if minutes else f"약 {hours}시간"


def grown(now, y, need, screen):
    """높이가 now이고 위쪽 끝이 y인 창을 need만큼 늘린 (높이, 위쪽 끝). 화면을 벗어나면 위로 옮긴다."""
    height = max(now, min(need, screen))
    return height, max(0, min(y, screen - height))


class App:
    def __init__(self, root):
        self.root = root
        self.running = False
        self.asking = None  # 바꿀지 묻고 있는 폴더
        self.stop_event = threading.Event()
        self.events = queue.Queue()  # 변환하는 스레드가 넣고 창이 꺼낸다. tkinter는 창의 스레드에서만 만질 수 있다
        self.zoom = root.winfo_fpixels("1i") / 96  # 고해상도 화면에서는 그만큼 크게
        self.src, self.out = tk.StringVar(), tk.StringVar()
        self.status = tk.StringVar(value="PDF가 든 폴더를 골라 주세요")
        self.detail = tk.StringVar(value="폴더 안의 PDF를 모두 워드 파일로 바꿉니다. 원본 PDF는 그대로 둡니다.")
        self.counts = tk.StringVar()

        root.title(NAME)
        root.iconbitmap(bundled.path("screen/app.ico"))
        root.geometry(f"{self._px(680)}x{self._px(452)}")
        root.minsize(self._px(560), self._px(452))
        root.configure(background=look.PAPER)
        root.protocol("WM_DELETE_WINDOW", self.close)
        look.prepare(self.zoom)

        self._build_folders(root)
        box = ttk.Frame(root, padding=[self._px(n) for n in (28, 22, 28, 18)])
        box.pack(fill="both", expand=True)
        self._build_message(box)
        self._build_buttons(box)
        self._build_trouble(box)

    def _px(self, n):
        return int(n * self.zoom)

    # ---- 창 그리기
    def _build_message(self, box):
        ttk.Label(box, textvariable=self.status, style="Title.TLabel").pack(anchor="w")
        detail = ttk.Label(box, textvariable=self.detail, style="Quiet.TLabel")
        detail.pack(anchor="w", fill="x", pady=(self._px(4), self._px(6)))
        detail.bind("<Configure>", lambda e: detail.configure(wraplength=e.width))
        self.stacks = Stacks(box, self.zoom)
        self.stacks.pack(fill="x")
        ttk.Label(box, textvariable=self.counts, style="Quiet.TLabel").pack(anchor="w", pady=(self._px(4), self._px(10)))

    def _build_buttons(self, box):
        self.buttons = ttk.Frame(box)
        self.buttons.pack(fill="x")
        self.pick_button = ttk.Button(self.buttons, text="폴더 고르기", command=self.pick_source)
        self.start_button = ttk.Button(self.buttons, command=self.start)
        self.open_button = ttk.Button(self.buttons, text="워드 파일 보기", command=self.open_out)
        self.stop_button = ttk.Button(self.buttons, text="멈추기", command=self.stop, state="disabled")
        self._offer(self.pick_button)

    def _build_trouble(self, box):
        """직접 살펴볼 파일의 목록. 그런 파일이 생길 때 보인다."""
        self.trouble = ttk.Frame(box)
        ttk.Label(self.trouble, text="직접 살펴볼 파일", style="Head.TLabel").pack(anchor="w")
        ttk.Label(self.trouble, text="모든 파일의 결과는 저장할 곳에 생기는 엑셀 파일에 있습니다.", style="Quiet.TLabel").pack(
            anchor="w", pady=(0, self._px(6)))
        frame = ttk.Frame(self.trouble)
        frame.pack(fill="both", expand=True)
        self.table = ttk.Treeview(frame, columns=("name", "status", "note"), show="headings", height=4)
        for key, text, width in (("name", "파일", 220), ("status", "결과", 80), ("note", "이유", 300)):
            self.table.heading(key, text=text, anchor="w")
            self.table.column(key, width=self._px(width), stretch=key != "status")
        scroll = ttk.Scrollbar(frame, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)

    def _build_folders(self, root):
        tray = ttk.Frame(root, style="Tray.TFrame", padding=[self._px(n) for n in (28, 12)])
        tray.pack(side="bottom", fill="x")
        tray.columnconfigure(1, weight=1)
        self.pickers = []
        for row, (label, var, pick) in enumerate((("PDF 폴더", self.src, self.pick_source),
                                                  ("저장할 곳", self.out, self.pick_out))):
            ttk.Label(tray, text=label, style="Tray.TLabel").grid(row=row, column=0, sticky="w", pady=self._px(3))
            entry = ttk.Entry(tray, textvariable=var)
            entry.grid(row=row, column=1, sticky="ew", padx=self._px(10))
            button = ttk.Button(tray, text="고르기", style="Small.TButton", command=pick)
            button.grid(row=row, column=2, pady=self._px(3))
            self.pickers += [entry, button]

    def _say(self, status, detail=""):
        self.status.set(status)
        self.detail.set(detail)

    def _offer(self, main, *others, start="워드로 바꾸기"):
        """지금 쓸 단추만 보여 준다. main은 크게(없으면 None), 멈추기는 잘못 누르지 않게 오른쪽 끝에 떼어 놓는다."""
        self.start_button["text"] = start
        for b in self.buttons.pack_slaves():
            b.pack_forget()
        for b in filter(None, (main, *others)):
            b["style"] = "Main.TButton" if b is main else "Plain.TButton"
            b.pack(side="right" if b is self.stop_button else "left", padx=(0, 0 if b is self.stop_button else self._px(8)))

    def _show_trouble(self, on):
        """목록이 생기면 창을 그만큼 늘린다. 사용자가 창을 크게 해 두었으면 그대로 둔다."""
        if on == bool(self.trouble.winfo_manager()):
            return
        if not on:
            self.trouble.pack_forget()
            return
        self.trouble.pack(fill="both", expand=True, pady=(self._px(18), 0))
        now, need = self.root.winfo_height(), self._px(640)
        if self.root.state() != "zoomed" and now < need:
            height, y = grown(now, self.root.winfo_y(), need, self.root.winfo_screenheight() - self._px(90))
            self.root.geometry(f"{max(self.root.winfo_width(), self._px(680))}x{height}+{self.root.winfo_x()}+{y}")

    # ---- 폴더 고르기
    def set_source(self, path):
        path = os.path.normpath(path)
        self.src.set(path)
        self.out.set(os.path.join(path, OUT_NAME))
        self._say("이 폴더의 PDF를 워드로 바꿀까요?")
        self._offer(self.start_button)
        self.asking = path
        self._count(path, self._ready)

    def _count(self, folder, then):
        """folder의 PDF를 세어 then(폴더, 수)를 부른다. 느린 폴더에서도 창이 멈추지 않게 다른 스레드가 센다."""
        found = queue.Queue()

        def count():
            try:
                found.put(len(runner.find_pdfs(folder)))
            except OSError:
                pass  # 열 수 없는 폴더는 시작할 때 알려 준다

        def check():
            if not found.empty():
                then(folder, found.get())
            elif thread.is_alive() or not found.empty():
                self.root.after(50, check)

        thread = threading.Thread(target=count, daemon=True)
        thread.start()
        check()

    def _ready(self, folder, count):
        if self.asking != folder:  # 세는 사이에 시작했거나 다른 폴더를 골랐다
            return
        self.stacks.show(count, 0, 0, count)
        if count:
            self._say(f"PDF {count:,}개를 찾았습니다", "바꾼 워드 파일은 아래의 저장할 곳에 넣습니다. 원본 PDF는 그대로 둡니다.")
        else:
            self._no_pdf()

    def _no_pdf(self):
        self._say("이 폴더에는 PDF가 없습니다", "PDF가 바로 들어 있는 폴더를 골라 주세요. 폴더 속의 폴더까지 찾지는 않습니다.")
        self._offer(self.pick_button)

    def use_home(self, folder):
        """folder에 PDF가 있으면 그 폴더 전체를 바로 변환한다."""
        def begin(folder, count):
            if count and not self.src.get():  # 찾는 사이에 사용자가 직접 골랐으면 그쪽을 따른다
                self.set_source(folder)
                self.start()

        self._count(folder, begin)

    def pick_source(self):
        path = filedialog.askdirectory(title="PDF가 들어 있는 폴더")
        if path:
            self.set_source(path)

    def pick_out(self):
        path = filedialog.askdirectory(title="워드 파일을 저장할 폴더")
        if path:
            self.out.set(os.path.normpath(path))

    def open_out(self):
        if os.path.isdir(self.out.get()):
            os.startfile(self.out.get())
        else:
            self.detail.set("아직 만들어진 워드 파일이 없습니다.")

    # ---- 변환
    def start(self):
        src, out = self.src.get().strip(), self.out.get().strip()
        if self.running:
            return
        self.asking = None
        if not src or not os.path.isdir(src):
            self._say("폴더를 찾을 수 없습니다", "지워졌거나 이름이 바뀌었을 수 있습니다. PDF가 든 폴더를 다시 골라 주세요.")
            self._offer(self.pick_button)
            return
        if not out:
            out = os.path.join(src, OUT_NAME)
            self.out.set(out)
        claim = windows.claim(out)
        if not claim:
            self._say("다른 창에서 이 폴더를 이미 변환하고 있습니다", "그 창이 끝난 뒤에 다시 시작해 주세요.")
            return
        self.table.delete(*self.table.get_children())
        self.counts.set("")
        self._show_trouble(False)
        self._say("변환을 준비하고 있습니다", "몇 초쯤 걸립니다.")
        self.tally = dict.fromkeys((OK, CHECK, FAILED, SKIPPED), 0)
        self.began, self.running = time.monotonic(), True
        self.stop_event.clear()
        self._lock(True)
        self._offer(None, self.open_button, self.stop_button)
        self.thread = threading.Thread(target=self._run, args=(src, out, claim), daemon=True)
        self.thread.start()
        self._poll()

    def _run(self, src, out, claim):
        """변환하는 스레드. 창에는 events로만 알린다."""
        windows.keep_awake(True)
        try:
            rows = runner.run(src, out, on_file=lambda *a: self.events.put(("file", a)), stop=self.stop_event)
            if rows:
                write_report(rows, out)
            end = "end", len(rows)
        except Exception as e:
            end = "error", e
        windows.keep_awake(False)
        windows.release(claim)  # 끝났다고 알리기 전에 놓아야 바로 다시 시작할 수 있다
        self.events.put(end)

    def _poll(self):
        """변환하는 스레드가 보낸 소식을 0.1초마다 창에 옮긴다."""
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "file":
                    self._show(*value)
                else:
                    self._finish(kind, value)
        except queue.Empty:
            pass
        if self.running:
            self.root.after(100, self._poll)

    def _show(self, row, done, total):
        self.tally[row.status] += 1
        if row.status in (CHECK, FAILED):
            self.table.insert("", "end", values=(row.name, row.status, row.note))
            self._show_trouble(True)
        self.stacks.show(total - done, done - self.tally[FAILED], done, total)
        if self.tally[OK] < done:  # 모두 성공이면 그림에 적힌 수로 충분하다
            self.counts.set("    ".join(f"{k} {v:,}" for k, v in self.tally.items() if v))
        worked = done - self.tally[SKIPPED]
        if self.stop_event.is_set():
            return
        left = "남은 시간을 재고 있습니다"
        if worked >= 5:
            left = f"{friendly_time((time.monotonic() - self.began) / worked * (total - done))} 남았습니다"
        self._say(f"PDF {total:,}개 중 {done:,}개를 마쳤습니다", f"{left}. 그동안 다른 일을 하셔도 됩니다.")

    def _finish(self, kind, value):
        """value는 끝났으면(end) 처리한 파일 수, 문제가 생겼으면(error) 그 이유."""
        self.running = False
        self._lock(False)
        made, trouble = self.tally[OK] + self.tally[CHECK], self.tally[CHECK] + self.tally[FAILED]
        if kind == "error":
            self._say("문제가 생겨 멈췄습니다", f"{value}\n다시 하면 남은 파일부터 이어서 합니다.")
            self._offer(self.start_button, self.open_button, start="다시 하기")
        elif self.stop_event.is_set():
            self._say("멈췄습니다", "이어서 하면 남은 파일부터 바꿉니다. 이미 만든 워드 파일은 그대로 있습니다.")
            self._offer(self.start_button, self.open_button, start="이어서 하기")
        elif not value:
            self._no_pdf()
        else:
            if trouble:
                self._say("변환을 마쳤습니다", (f"{made:,}개를 워드로 바꿨습니다. " if made else "") + f"아래 {trouble:,}개는 직접 살펴봐 주세요.")
            elif made:
                self._say("모두 워드로 바꿨습니다", f"워드 파일 {made:,}개를 새로 만들었습니다.")
            else:
                self._say("이미 모두 바꿔 두었습니다", "새로 바꿀 PDF가 없습니다. 다시 바꾸려면 그 워드 파일을 지우고 다시 하기를 누르세요.")
            self._offer(self.open_button, self.start_button, start="다시 하기")

    def _lock(self, on):
        for w in (self.start_button, *self.pickers):
            w["state"] = "disabled" if on else "normal"
        self.stop_button["state"] = "normal" if on else "disabled"

    def stop(self):
        self.stop_event.set()
        if self.running:
            self.stop_button["state"] = "disabled"
            self._say("멈추는 중입니다", "하던 파일을 정리하고 있습니다.")

    def close(self):
        if self.running and not messagebox.askokcancel(
                NAME, "아직 바꾸는 중입니다. 그만하고 창을 닫을까요?\n다음에 켜면 남은 파일부터 이어서 합니다."):
            return
        self.stop_event.set()
        if self.running:
            self.thread.join(5)  # 만들다 만 파일을 치울 시간을 준다
        self.root.destroy()


def main():
    multiprocessing.freeze_support()  # 작업 프로세스는 여기서 갈라져 나가 창을 띄우지 않는다
    windows.sharp_text()
    root = tk.Tk()
    window = App(root)
    if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]):  # 폴더를 프로그램 아이콘에 끌어다 놓은 경우
        window.set_source(sys.argv[1])
        window.start()
    elif getattr(sys, "frozen", False):
        window.use_home(os.path.dirname(sys.executable))
    root.mainloop()


if __name__ == "__main__":
    main()
