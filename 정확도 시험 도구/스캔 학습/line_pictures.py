"""글자 인식 모델에 가르칠 글줄 그림을 만든다. 그림은 높이 48의 회색조이고 (그림, 글)로 짝지어 돌려준다.

    from_pdf    실제 PDF의 쪽을 스캔한 것처럼 찍어 글줄마다 오린다
    drawn       보도자료 글이나 지어낸 글을 여러 글꼴로 그린다. 드문 글자·한자·전화번호·주소를 많이 넣는다

직접 부르는 도구가 아니라 make_shards.py와 train.py가 쓴다. 같은 씨앗에서는 늘 같은 그림이 나온다. 그림을 바꾸고 싶지 않으면
난수(r)를 뽑는 차례와 횟수를 건드리지 않는다. r.choice에 넣는 목록 속의 말들도 고르기 전에 모두 만들어지며 난수를 쓴다.
글은 작업 폴더의 leads.json에서, 글꼴은 윈도우와 작업 폴더의 fonts에서 가져온다.
"""
import glob
import os
import pickle
import random
import re
import sys
from collections import Counter
from functools import lru_cache
from typing import NamedTuple

import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # workspace.py가 있는 폴더
import workspace  # noqa: E402

import alphabet  # noqa: E402
import make_scans  # noqa: E402
from reading.glyphs import upright_blocks  # noqa: E402
from reading.rawlines import raw_lines  # noqa: E402
from reading.stamps import find_stamps  # noqa: E402

TALL = 48  # 모델이 보는 그림의 높이
STEP = 8  # 모델의 답 한 칸의 너비. 글자마다 적어도 한 칸은 있어야 한다
WIDEST = 1300


def _to_height(gray):
    im = Image.fromarray(gray)
    return np.asarray(im.resize((max(16, round(im.width * TALL / im.height)), TALL), Image.BICUBIC))


def _readable(picture, text):
    return picture.shape[1] <= WIDEST and picture.shape[1] / STEP >= len(text) + 2


# ---------------------------------------------------------------- 실제 PDF에서

def from_pdf(pdf, seed, most):
    """pdf의 쪽을 most개까지 스캔한 것처럼 찍어 오린 글줄들. 난수의 씨앗에 PDF의 경로도 들어간다."""
    out, r = [], random.Random(pdf + str(seed))
    try:
        doc = pymupdf.open(pdf)
    except Exception:
        return out
    some = [doc[i] for i in r.sample(range(len(doc)), min(len(doc), most + 3))]
    for page in [p for p in some if not p.rotation and not find_stamps(p) and len(p.get_text()) > 150][:most]:
        try:
            lines = raw_lines(page, upright_blocks(page), 0)
        except Exception:
            continue
        scan = make_scans.rough_scan if r.random() < 0.45 else make_scans.clean_scan
        picture, angle, _ = scan(page, r)
        paper = pymupdf.open()
        paper.new_page(width=page.rect.width, height=page.rect.height).insert_image(page.rect, stream=picture)
        dpi = r.choice([150, 200, 200, 250])
        pix = paper[0].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
        gray = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
        center = page.rect.width / 2, page.rect.height / 2
        for chars in (piece for line in lines for piece in _pieces(line)):
            text = alphabet.label("".join(c.c for c in chars))
            if not text or len(text) > 60:
                continue
            box = _loose_box(chars, r)
            if box[2] - box[0] < 4 or box[3] - box[1] < 4:
                continue
            im = _to_height(_cut_out(gray, dpi / 72, box, np.radians(angle), center))
            if _readable(im, text):
                out.append((im, text))
    return out


def _pieces(line):
    """두 글자 넘게 벌어진 자리에서 나눈 글줄. 프로그램도 그런 곳에서는 글줄을 따로 찾는다."""
    out = [[]]
    for c in line:
        if out[-1] and not c.c.isspace():
            before = [x for x in out[-1] if not x.c.isspace()]
            if before and c.x0 - before[-1].x1 > 2.0 * c.style.size:
                out.append([])
        out[-1].append(c)
    return [p for p in out if any(not c.c.isspace() for c in p)]


def _loose_box(chars, r):
    """글자들을 둘러싼 상자. 프로그램이 찾는 자리가 조금씩 어긋나는 만큼 크기를 흔든다."""
    ink = [c for c in chars if not c.c.isspace()]
    size, base = max(c.style.size for c in ink), ink[0].base
    return (ink[0].x0 - r.uniform(0, 0.35) * size, base - (0.90 + r.uniform(-0.06, 0.36)) * size,
            ink[-1].x1 + r.uniform(0, 0.35) * size, base + (0.16 + r.uniform(-0.03, 0.36)) * size)


def _cut_out(gray, k, box, angle, center):
    """angle만큼 기운 사진에서 상자 자리를 기운 대로 오린다. k는 포인트 하나가 차지하는 칸 수."""
    (x0, y0, x1, y1), (cx, cy) = box, center

    def turned(x, y):
        return (cx + (x - cx) * np.cos(angle) + (y - cy) * np.sin(angle),
                cy - (x - cx) * np.sin(angle) + (y - cy) * np.cos(angle))

    xa, ya = turned(x0, (y0 + y1) / 2)
    xb, yb = turned(x1, (y0 + y1) / 2)
    wide, half = max(8, int((xb - xa) * k)), int(round((y1 - y0) * k / 2))
    xs = np.clip(np.round(np.linspace(xa * k, xb * k, wide)).astype(int), 0, gray.shape[1] - 1)
    middle, rows = np.linspace(ya * k, yb * k, wide), np.arange(-half, half + 1)
    return gray[np.clip(np.round(middle[None] + rows[:, None]).astype(int), 0, gray.shape[0] - 1), xs[None]]


# ---------------------------------------------------------------- 지어낸 글

AZ = "abcdefghijklmnopqrstuvwxyz"


class _Material(NamedTuple):
    texts: list  # 보도자료 글
    hangul: list  # 모델이 아는 모든 한글
    common: list  # 그중 글에 나오는 것
    rare: list  # 그중 드물게 나오는 것
    hanja: list
    symbols: list


@lru_cache(None)
def _material():
    path = f"{workspace.WORK}/leads.json"
    if not os.path.exists(path):
        raise FileNotFoundError(f"{path}이 없습니다. 먼저 '띄어쓰기 학습/download_texts.py'를 하세요")
    texts, added = list(workspace.load(path).values()), alphabet.added_letters()
    hangul, count = [c for c in alphabet.letters() if c and "가" <= c <= "힣"], Counter("".join(texts[:4000]))
    common, hanja = [c for c in hangul if count[c] > 0], [c for c in added if alphabet.is_hanja(c)]
    symbols = [c for c in added if c not in hanja] + list("□▪▶●※①②③④⑤⑥⑦⑧⑨⑩→·•~%&/()[]'\"‘’“”")
    return _Material(texts, hangul, common, [c for c in common if count[c] < 60] or hangul, hanja, symbols)


def _some_text(r, m):
    """가르칠 글 하나. 넷에 하나는 인터넷 말투이고, 나머지는 보도자료 글에 모델이 잘 틀리는 모양을 섞는다."""
    if r.random() < 0.27:
        return _chat(r, m)
    kind, text = r.random(), r.choice(m.texts)
    start = r.randrange(max(1, len(text) - 45))
    text = text[start:start + r.randint(3, 42)]
    if kind < 0.18:  # 뜻 없는 글자들. 말을 어림하지 않고 모양을 보게 한다
        return "".join(r.choice(m.common if r.random() < 0.8 else m.hangul) + (" " if r.random() < 0.2 else "")
                       for _ in range(r.randint(3, 22)))
    if kind < 0.42:
        if r.random() < 0.6:
            return r.choice(m.symbols) + r.choice([" ", ""]) + text
        return text[:len(text) // 2] + r.choice(m.symbols) + text[len(text) // 2:]
    if kind < 0.52:
        word = "".join(r.choice(m.hanja) for _ in range(r.randint(1, 4)))
        i = r.randrange(len(text))
        return text[:i] + r.choice([f"({word})", word, f"「{word}」"]) + text[i:]
    if kind < 0.60:
        pair = r.choice(["「」", "『』", "【】", "《》", "<>", "[]", "()", "‘’", "“”"])
        i = r.randrange(len(text)) + 2
        return pair[0] + text[:i] + pair[1] + text[i:]
    if kind < 0.72:
        return r.choice([_number, _percent, _date, _phone, _decrease, _model_name, _page_number])(r)
    if kind < 0.84:
        return _special(r, m.texts)
    if kind < 0.90:  # 드문 글자를 진짜 글 속에 섞는다
        chars = list(text)
        for _ in range(r.randint(1, 3)):
            chars[r.randrange(len(chars))] = r.choice(m.rare)
        return "".join(chars)
    return text


def _number(r):
    return f"{r.randint(0, 9999999):,}"


def _percent(r):
    return f"{r.uniform(0, 999):.{r.randint(1, 2)}f}%"


def _date(r):
    return (f"{r.randint(1990, 2030)}. {r.randint(1, 12)}. {r.randint(1, 31)}.({r.choice('월화수목금토일')}) "
            f"{r.randint(0, 23):02d}:{r.randint(0, 59):02d}")


def _phone(r):
    return f"(0{r.randint(2, 64)}-{r.randint(100, 9999)}-{r.randint(1000, 9999)})"


def _decrease(r):
    return f"△{r.uniform(0, 99):.1f}"


def _model_name(r):
    return (f"{r.choice('ABCDEFGHIKLMNOPRSTVWXYZ')}{r.choice(['', '-', '.'])}{r.randint(1, 99)} "
            f"{r.choice(['kg', '㎡', 'km', 'mm', '℃', 'ℓ', '㎎'])}")


def _page_number(r):
    return f"- {r.randint(1, 99)} -"


def _repeating_digits(r, n):
    """같은 숫자가 잇따르는 수. 11과 111은 모델이 잘 틀린다."""
    out = []
    while len(out) < n:
        out += [str(r.randint(0, 9))] * r.choice([1, 1, 2, 2, 3])
    return "".join(out[:n])


def _special(r, texts):
    """담당자 줄의 전자우편과 전화번호, 표 속의 숫자, 영문 약어, 가운뎃점으로 이은 말."""
    digits = lambda n: _repeating_digits(r, n)
    hangul = lambda n: "".join(c for c in r.choice(texts)[:60] if "가" <= c <= "힣")[:n]
    name = lambda: "".join(r.choice(AZ) for _ in range(r.randint(2, 9))) + r.choice(
        ["", "", str(r.randint(0, 9999)), "_" + r.choice(AZ), digits(2)])
    mail = lambda: name() + "@" + r.choice(
        ["korea.kr", "korea.kr", "korea.kr", "mcee.go.kr", "kostat.go.kr", name() + ".or.kr", "gmail.com", "naver.com"])
    kind = r.randrange(9)
    if kind == 0:
        return f"{hangul(3)} {hangul(3)} ({mail()})"
    if kind == 1:
        return r.choice([mail(), f"({mail()})", "www." + name() + ".go.kr", "https://" + name() + ".kr/" + name()])
    if kind == 2:
        return f"(0{r.choice(['2', '44', '44', '31', '33', '55', '62'])}-{digits(r.randint(3, 4))}-{digits(4)})"
    if kind == 3:
        v = int(digits(r.randint(4, 8)))
        return r.choice([f"{v:,}", f"{v:,}원", f"{v / 10:,.1f}", f"({v:,}억 원)", f"'{r.randint(10, 30)}년 {v:,}"])
    if kind == 4:
        return " ".join(r.choice([f"{r.uniform(0, 120):.1f}", f"{int(digits(r.randint(1, 5))):,}", "-", "0", "1", "00",
                                  "11", f"△{r.uniform(0, 30):.1f}"]) for _ in range(r.randint(1, 6)))
    if kind == 5:
        return (r.choice(["➊➋➌➍➎➏➐", "❶❷❸❹❺❻❼", "①②③④⑤⑥⑦⑧", "㉠㉡㉢", "ⅠⅡⅢⅣⅤ"])[r.randrange(3)]
                + r.choice([" ", "", "("]) + r.choice(texts)[:r.randint(3, 25)])
    if kind == 6:
        return f"({r.choice('ABCDabcd')}{r.choice(['', '-a', '-B', '/B'])}) " + r.choice(
            ["", hangul(4), digits(4) + "년", "'" + digits(2) + "년(" + r.choice("abAB") + ")"])
    if kind == 7:
        return " ".join(r.choice(["R&D", "AI", "TF", "IT", "(AI)", "TF팀", "ICT", "ESG", "IPEF", "mRNA", "UN",
                                  "LiveTalk", "WHO", "OECD", "GDP", "EU", "m²", "CO₂", "kWh", "K-" + hangul(2), "DNA",
                                  "ILO", "SW", "App"])
                        + r.choice(["", " "]) + hangul(r.randint(1, 5)) for _ in range(r.randint(1, 3)))
    words = hangul(2), hangul(2), hangul(3), hangul(2)
    return r.choice(["·", "·", "․", ", ", "/", "~"]).join(words[:r.randint(2, 4)]) + r.choice(
        ["", ")", " 등", "(" + hangul(3) + ")"])


# ---------------------------------------------------------------- 인터넷 말투

_LAUGH = "ㅋㅋㅋㅋㅎㅠㅜㅡ"  # 되풀이하는 낱자
_SHORT = """ㅇㅇ ㄴㄴ ㄷㄷ ㅇㅈ ㄱㄱ ㄱㅅ ㅈㅅ ㅎㅇ ㅂㅂ ㅊㅊ ㅁㅊ ㄹㅇ ㅅㄱ ㅇㅋ ㅈㅂ ㄱㅇㄷ ㅇㄱㄹㅇ ㅡㅡ ㅡㅡ; ㅠㅜ ㅜㅠ ㅜㅡ ㅡㅜ ㅎㄷㄷ ㅋㄷ ㅗㅜㅑ
^^ ^^; ^^* ;; ;;; -_- -.- :) :( ㅎㅎ; OTL orz TT T_T ㅠ.ㅠ ㅜ.ㅜ @@ ^오^ ><""".split()
_SLANG = """겜 뭔 뭥미 쀼 횽 됬 됐 랬 했랬 켘 쿸 헐 헠 핳 앜 읔 엌 ㅋㅋ엌 썰 꿀팁 짤 움짤 짤방 쩐다 쩔어 웹툰 존맛 존버 개꿀 개웃김 댕댕이 멍뭉이 냥이 갬성
띵작 띵언 뽐뿌 득템 핫딜 직구 직관 킹받네 갓생 꿀잼 노잼 핵노잼 빌런 뉴비 뇌피셜 팩폭 렙 레벨 딜러 탱커 힐러 뎀 쿨탐 템 파밍 렉 섭종 겜방 겜돌이 했뜸 했슴 읍니다
넵 넹 옙 엥 앗 얔 웬 왠 왠지 웬일 뵙 봬요 돼요 되요 안돼 굳 굿 쌩얼 쌉가능 쫌 넘 젤 걍 글고 근데 암튼 울집 머임 뭐임 뭡니까 갑툭튀 듣보 관종 찐 찐팬 찐따 쨋든 쩝
꺼억 꾸벅 털썩 후덜덜 뚱땡 뽀시래기 귀욤 쪼꼬미 뿜뿜 뀨 꺄 꺅 뽝 빡침 빡쳐 뼈때림 쏘맥 쐬주 횟집 겔겔 겸사겸사 켐핑 캠핑 윀 웩 읭 흐엌 뷁 햏 쟌 뤼 뎅 뽕 쮸 쬬 뻬 꿱 꽥 뷔페 쉐 쉑 숑 슝 뾰 뿅 쑝""".split()
_TAIL = ["..", "...", "....", "~", "~~", "~~~", "!", "!!", "!!!", "?", "??", "???", "?!", "!?", ";", ";;", ",,", ".", ":)", "^^", "ㅎ", "ㅋ"]


def _chat(r, m):
    """커뮤니티 글과 댓글. 되풀이하는 낱자(ㅋㅋㅋ), 줄임말, 겹친 부호는 보도자료에 없어 따로 가르쳐야 한다."""
    texts = _chat_texts() or m.texts
    text = r.choice(texts)
    start = r.randrange(max(1, len(text) - 35))
    text = text[start:start + r.randint(3, 34)].strip()
    laugh = lambda: r.choice(_LAUGH) * r.choice([1, 2, 2, 2, 3, 3, 4, 5, 6, 8, 11])
    kind = r.random()
    if kind < 0.22:
        return text
    if kind < 0.50:
        return text + r.choice(["", " "]) + r.choice([laugh(), laugh(), r.choice(_SHORT), r.choice(_TAIL)]) + r.choice(["", "", r.choice(_TAIL)])
    if kind < 0.60:
        return laugh() + r.choice(["", " "]) + text
    if kind < 0.68:
        return " ".join(r.choice([laugh(), r.choice(_SHORT), r.choice(_SLANG), text[:8]]) for _ in range(r.randint(1, 4)))
    words = text.split() or [text]
    if kind < 0.88:  # 말 사이에 신조어를 섞는다
        for _ in range(r.randint(1, 3)):
            words.insert(r.randrange(len(words) + 1), r.choice(_SLANG) + r.choice(["", "", "", r.choice(_TAIL), laugh()]))
        return " ".join(words)
    if kind < 0.94:
        return r.choice(["| ", "|", " | "]).join(w for w in words[:5]) or text
    return " ".join("#" + w for w in words[:4])


@lru_cache(None)
def _chat_texts():
    """작업 폴더의 chat.json에 모아 둔 커뮤니티 글. 없으면 보도자료 글에 말투만 섞는다."""
    path = f"{workspace.WORK}/chat.json"
    return workspace.load(path) if os.path.exists(path) else []


# ---------------------------------------------------------------- 글을 그림으로

_WINDOWS = "C:/Windows/Fonts/"
_HAND = "Brush|Pen|Poor|Gamja|HiMel|Gaegu|Yeon|Dokdo|Gaso|Moira|Dipl|Cute|Single|Grand|EastSea|Picture|Stylish|Orbit"


@lru_cache(None)
def _fonts():
    """(글꼴 파일과 그 속의 번호들, 그중 앞에서부터 몇 개가 인쇄용인지). 나머지는 손글씨처럼 별난 글꼴이라 드물게 쓴다."""
    printed = [(_WINDOWS + name, i) for name, i in (
        ("malgun.ttf", 0), ("malgunbd.ttf", 0), ("batang.ttc", 0), ("batang.ttc", 2), ("gulim.ttc", 0),
        ("gulim.ttc", 2), ("H2HDRM.TTF", 0), ("H2GTRM.TTF", 0), ("H2GTRE.TTF", 0), ("H2MJSM.TTF", 0), ("H2MJRE.TTF", 0),
        ("NotoSansKR-VF.ttf", 0), ("NotoSerifKR-VF.ttf", 0), ("NGULIM.TTF", 0), ("H2GPRM.TTF", 0))]
    more = [(f, 0) for f in glob.glob(f"{workspace.WORK}/fonts/*.ttf")]
    by_hand = [f for f in more if re.search(_HAND, os.path.basename(f[0]))]
    printed += [f for f in more if f not in by_hand]
    return printed + by_hand, len(printed)


def drawn(seed, count):
    """글꼴로 그린 글줄 count개."""
    r, out, m = random.Random(seed), [], _material()
    fonts, printed = _fonts()
    covered = {}

    @lru_cache(400)
    def font(i, size):
        file, index = fonts[i]
        f = ImageFont.truetype(file, size, index=index)
        if "VF" in os.path.basename(file):  # 굵기를 고를 수 있는 글꼴
            try:
                f.set_variation_by_axes([r.choice([350, 400, 500, 700])])
            except Exception:
                pass
        return f

    def has_all(i, text):
        """글꼴에 모든 글자가 있는가. 없는 글자는 빈 네모로 그려진다."""
        f = font(i, 40)
        for c in text:
            if c == " ":
                continue
            if (i, c) not in covered:
                mask, box = f.getmask(c), f.getmask("\ufffe")
                covered[i, c] = mask.getbbox() is not None and (mask.size != box.size or bytes(mask) != bytes(box))
            if not covered[i, c]:
                return False
        return True

    while len(out) < count:
        text = alphabet.label(_some_text(r, m))
        if not text:
            continue
        i = r.randrange(printed) if r.random() < 0.93 or printed == len(fonts) else r.randrange(printed, len(fonts))
        size = r.choice([30, 36, 44, 56])
        if not has_all(i, text):
            i = r.choice([0, 2, 4])
            if not has_all(i, text):
                continue
        clean = _print_line(r, text, font(i, size), size)
        if clean is not None:
            im = _to_height(_scan_line(r, clean))
            if _readable(im, text):
                out.append((im, text))
    return out


def _print_line(r, text, font, size):
    """흰 종이에 검게 찍은 글줄. 위아래와 양옆의 여백은 그때그때 다르다. 그려진 것이 없거나 너무 작으면 None."""
    spread, widths = r.choice([0, 0, 0, -1, -2, 2]), [font.getlength(c) for c in text]  # 글자 사이를 벌리거나 좁힌다
    im = Image.new("L", (int(sum(widths) + spread * len(text) + 2 * size), int(size * 2)), 255)
    draw, x = ImageDraw.Draw(im), size * r.uniform(0.05, 0.35)
    for c, w in zip(text, widths):
        draw.text((x, size * 0.35), c, font=font, fill=0)
        x += w + spread * size / 40
    g = np.asarray(im)
    if not (g < 128).any():
        return None
    base = size * 0.35 + font.getmetrics()[0]
    top = int(base - (0.92 + r.uniform(-0.06, 0.36)) * size)
    bottom = int(base + (0.16 + r.uniform(-0.03, 0.36)) * size)
    g = g[max(0, top):bottom, :int(x + size * r.uniform(0.02, 0.35))]
    return g if min(g.shape) >= 8 else None


def _scan_line(r, gray):
    """깨끗한 글줄을 스캔한 것처럼: 해상도, 흐림, 기울기, 농도, 잡음, 얼룩."""
    tall, im = r.choice([18, 24, 28, 32, 40, 48]), Image.fromarray(gray)
    im = im.resize((max(8, round(im.width * tall / im.height)), tall), Image.LANCZOS)
    im = im.filter(ImageFilter.GaussianBlur(r.uniform(0, 0.03) * tall))
    im = im.rotate(r.uniform(-0.4, 0.4), fillcolor=255, resample=Image.BICUBIC)
    a, noise = np.asarray(im).astype(np.float32), np.random.default_rng(r.randrange(10**9))
    low, high = r.uniform(0, 90), r.uniform(205, 255)
    a = low + (a / 255) ** r.uniform(0.8, 1.4) * (high - low)
    if r.random() < 0.12:  # 색 띠 위의 흰 글자
        a = 255 - a * r.uniform(0.6, 1)
    kind = r.random()
    if kind < 0.15:  # 흑백 2단계
        a = a + noise.normal(0, r.uniform(4, 20), a.shape)
        a = np.where(a < low + (high - low) * r.uniform(0.45, 0.75), 0, 255).astype(np.float32)
    else:
        a = a + noise.normal(0, r.uniform(1, 10), a.shape)
    if kind < 0.3:  # 얼룩 점
        for _ in range(r.randint(1, 10)):
            y, x = r.randrange(a.shape[0]), r.randrange(a.shape[1])
            wide = r.choice([1, 1, 1, 2, 2, 3]) if a.shape[0] > 26 else 1
            a[y:y + wide, x:x + wide] = r.choice([0, 20, 60, 255])
    return np.clip(a, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- 검사용 글줄

def check_lines():
    """학습이 잘되는지 재는 글줄들 (스캔본 dev의 쪽에서 오린 것, 그려 낸 것). 처음에 한 번 만들어 계속 쓴다."""
    path = workspace.place("recognizer", "check_lines.pkl")
    if not os.path.exists(path):
        pages = make_scans.originals("dev")
        if not pages:
            sys.exit("스캔본이 없습니다. 먼저 make_scans.py를 하세요")
        lines = [l for f in pages for l in from_pdf(f, 100, 2)], [l for i in range(6) for l in drawn(10**9 + i, 150)]
        with open(path, "wb") as f:
            pickle.dump(lines, f)
    with open(path, "rb") as f:
        return pickle.load(f)
