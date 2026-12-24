"""실제 PDF의 쪽들을 스캔본처럼 만든다. 같은 PDF에서는 언제 만들어도 같은 그림이 나온다.

    python make_scans.py          시험에 쓰는 스캔본을 모두 만든다
    python make_scans.py train    학습에 쓰는 문서들도 scans/train에 만든다 (글자 목록을 새로 고를 때만 쓴다)

작업 폴더의 scans 아래에 묶음마다 폴더가 생긴다.
    dev, test   깨끗한 스캔. 이름.pdf는 스캔, 이름.o.pdf는 원본 쪽, 이름.json은 글줄의 자리와 글
    hard        dev의 원본 쪽을 거칠게 스캔한 것
    turn        dev의 스캔을 눕히거나 거꾸로 놓은 것
    more        dev와 test에 들지 않은 문서에서 한 쪽씩 거칠게 스캔한 것

그림을 바꾸고 싶지 않으면 난수를 뽑는 차례와 횟수를 건드리지 않는다. 하나만 달라져도 그 뒤가 모두 달라진다.
"""
import glob
import hashlib
import io
import os
import random
import sys

import numpy as np
import pymupdf
from PIL import Image, ImageFilter

import workspace

from reading.glyphs import upright_blocks
from reading.rawlines import raw_lines
from reading.stamps import find_stamps

KINDS = ("흑백", "저해상", "기움", "얼룩", "사진", "복사")  # 거친 스캔의 종류

pymupdf.TOOLS.mupdf_display_errors(False)  # 조금 잘못 만든 PDF가 많지만 읽는 데는 지장이 없다


# ---------------------------------------------------------------- 쪽 하나를 스캔한 것처럼

def clean_scan(page, r):
    """보통 스캐너: 해상도·흐림·잡음·기울기·농도·압축이 조금씩 다르다. (그림 파일, 기운 각도, 해상도)"""
    dpi = r.choice([150, 200, 200, 300])
    angle = r.uniform(-0.5, 0.5)
    g = _photograph(page, dpi, angle, r.uniform(0.1, 0.35))
    noise = np.random.default_rng(r.randrange(10**9))
    low, high = r.uniform(0, 60), r.uniform(225, 255)
    g = low + (g / 255) ** r.uniform(0.8, 1.3) * (high - low)
    if r.random() < 0.3:  # 한쪽이 어둡다
        g = g + np.linspace(0, r.uniform(-25, 5), g.shape[1])[None]
    g = g + noise.normal(0, r.uniform(1, 9), g.shape)
    return _jpeg(_picture(g), r.choice([50, 70, 85])), angle, dpi


def rough_scan(page, r, kind=None):
    """거친 스캔. kind가 없으면 KINDS에서 아무것이나 고른다. (그림 파일, 기운 각도, 해상도)"""
    kind = kind or r.choice(KINDS)
    # 쓰지 않을 값까지 모두 뽑아야 난수의 차례가 맞는다
    dpis = {"흑백": r.choice([200, 200, 300]), "저해상": r.choice([100, 110, 120]), "사진": r.choice([150, 200])}
    dpi = dpis.get(kind, r.choice([150, 200]))
    angle = r.uniform(-2, 2) if kind == "기움" else r.uniform(-0.7, 0.7)
    g = _photograph(page, dpi, angle, r.uniform(0.12, 0.4))
    noise = np.random.default_rng(r.randrange(10**9))
    h, w = g.shape
    grain = r.uniform(2, 8)
    if kind == "흑백":
        g = g + noise.normal(0, r.uniform(5, 22), g.shape)
        g = np.where(g < r.uniform(120, 190), 0, 255).astype(np.float32)
        dots = noise.random(g.shape) < r.uniform(0, 0.0015)
        g[dots] = 255 - g[dots]
        out = io.BytesIO()
        _picture(g).convert("1", dither=0).save(out, "PNG")
        return out.getvalue(), angle, dpi
    if kind == "사진":  # 휴대폰으로 찍어 한쪽이 어둡다
        y, x = np.mgrid[0:h, 0:w]
        light = 1 - r.uniform(0.1, 0.4) * ((x / w - r.random()) ** 2 + (y / h - r.random()) ** 2)
        g = (r.uniform(20, 70) + g / 255 * r.uniform(130, 180)) * light + noise.normal(0, r.uniform(3, 9), g.shape)
    elif kind == "얼룩":
        small = (noise.random((max(4, h // 60), max(4, w // 60))) * 255).astype(np.uint8)
        stain = np.asarray(Image.fromarray(small).resize((w, h), Image.BICUBIC)).astype(np.float32)
        g = g * 0.85 + 20 + (stain - 128) * r.uniform(0.08, 0.22) + noise.normal(0, grain, g.shape)
    elif kind == "복사":  # 여러 번 복사해 진하고 번졌다
        g = np.clip((g - r.uniform(60, 110)) * r.uniform(1.6, 3), 0, 255)
        g = np.asarray(Image.fromarray(g.astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.5))).astype(np.float32)
        g = g + noise.normal(0, grain, g.shape)
        g[noise.random(g.shape) < 0.0006] = 30
    else:
        g = r.uniform(0, 50) + g / 255 * r.uniform(180, 215) + noise.normal(0, grain, g.shape)
    return _jpeg(_picture(g), r.choice([35, 50, 75])), angle, dpi


def _photograph(page, dpi, angle, blur):
    """쪽을 조금 돌리고 흐리게 찍은 회색조 사진. blur는 100dpi일 때의 흐린 정도다."""
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    im = im.rotate(angle, fillcolor=255, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(blur * dpi / 100))
    return np.asarray(im).astype(np.float32)


def _picture(g):
    return Image.fromarray(np.clip(g, 0, 255).astype(np.uint8))


def _jpeg(im, quality):
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality)
    return out.getvalue()


# ---------------------------------------------------------------- 문서 하나를 스캔본으로

def short_name(pdf):
    """PDF 이름에서 만든 열 글자. 어느 묶음에 넣을지도 이것으로 정하므로 언제나 같다."""
    return hashlib.md5(os.path.basename(pdf).encode()).hexdigest()[:10]


def group_of(name):
    """문서의 열에 둘은 test, 둘은 dev, 나머지는 학습에 쓴다."""
    h = int(name, 16) % 10
    return "test" if h < 2 else "dev" if h < 4 else "train"


def _add(doc, page, picture):
    """page와 같은 크기의 쪽을 doc에 더하고 그림으로 채운다."""
    doc.new_page(width=page.rect.width, height=page.rect.height).insert_image(page.rect, stream=picture)


def _clean(pdf):
    """글이 많은 쪽 두 개(학습용은 여섯 개)를 골라 깨끗하게 스캔한다."""
    name = short_name(pdf)
    group, r = group_of(name), random.Random(name)
    source = pymupdf.open(pdf)
    good = [i for i, p in enumerate(source) if not p.rotation and p.rect.width <= p.rect.height
            and not find_stamps(p) and len(p.get_text()) >= 250]
    r.shuffle(good)
    good = sorted(good[:6 if group == "train" else 2])
    if not good:
        return
    original, scan, notes = pymupdf.open(), pymupdf.open(), []
    for i in good:
        original.insert_pdf(source, from_page=i, to_page=i)
    for p in original:
        lines = raw_lines(p, upright_blocks(p), 0)  # 쪽을 찍기 전에 읽는다. 옆으로 누운 쪽은 이때 바로 선다
        picture, angle, dpi = clean_scan(p, r)
        _add(scan, p, picture)
        notes.append({"angle": angle, "dpi": dpi, "lines": [
            [min(c.x0 for c in l), min(c.y0 for c in l), max(c.x1 for c in l), max(c.y1 for c in l),
             "".join(c.c for c in l).strip()] for l in lines if any(not c.c.isspace() for c in l)]})
    where = workspace.folder("scans", group)
    original.save(f"{where}/{name}.o.pdf")
    scan.save(f"{where}/{name}.pdf")
    workspace.save(notes, f"{where}/{name}.json")


def _hard(_):
    """dev의 원본 쪽을 여섯 가지로 돌아가며 거칠게. 난수 하나를 문서들이 이어 쓰므로 차례대로 만들어야 한다."""
    r, where = random.Random(3), workspace.folder("scans", "hard")
    for i, path in enumerate(originals("dev")):
        kind, scan = KINDS[i % 6], pymupdf.open()
        for p in pymupdf.open(path):
            _add(scan, p, rough_scan(p, r, kind)[0])
        scan.save(f"{where}/{kind}_{os.path.basename(path)[:-len('.o.pdf')]}.pdf")


def _turn(job):
    i, path = job
    angle, scan = (90, 180, 270)[i % 3], pymupdf.open()
    for p in pymupdf.open(path):
        w, h = (p.rect.width, p.rect.height) if angle == 180 else (p.rect.height, p.rect.width)
        page = scan.new_page(width=w, height=h)
        page.insert_image(page.rect, pixmap=p.get_pixmap(dpi=150), rotate=angle)
    scan.save(f"{workspace.folder('scans', 'turn')}/{angle}_{os.path.basename(path)}")


def _more(job):
    """표나 그림이 있는 쪽을 먼저 고른다."""
    i, pdf = job
    source, r = pymupdf.open(pdf), random.Random(hashlib.md5(os.path.basename(pdf).encode()).hexdigest())
    order = sorted(range(len(source)), key=lambda k: -(len(source[k].get_cdrawings()) > 8) - r.random())
    page, kind, scan = source[order[0]], KINDS[i % 6], pymupdf.open()
    _add(scan, page, rough_scan(page, r, kind)[0])
    scan.save(f"{workspace.folder('scans', 'more')}/{kind}_{short_name(pdf)}.pdf")


# ---------------------------------------------------------------- 만든 것 찾기

def scans(group):
    """묶음의 스캔본들."""
    return [f for f in sorted(glob.glob(f"{workspace.WORK}/scans/{group}/*.pdf")) if not f.endswith(".o.pdf")]


def originals(group):
    """묶음의 스캔본들을 만든 원본 쪽들."""
    return sorted(glob.glob(f"{workspace.WORK}/scans/{group}/*.o.pdf"))


def make(train=False):
    """시험에 쓰는 스캔본을 모두 만든다. train이면 학습용 문서들도."""
    pdfs = workspace.pdfs()
    _spread(_clean, [f for f in pdfs if train or group_of(short_name(f)) != "train"])
    _spread(_hard, [None])
    _spread(_turn, enumerate(scans("dev")[:18]))
    _spread(_more, [(i, f) for i, f in enumerate(pdfs) if group_of(short_name(f)) == "train"])
    print("스캔본", {g: len(scans(g)) for g in ("dev", "test", "train", "hard", "turn", "more")})


def _spread(make_one, items):
    for problem in filter(None, workspace.spread(_try, [(make_one, i) for i in items])):
        print("    만들지 못함:", problem)


def _try(job):
    """읽지 못하는 PDF 하나 때문에 나머지까지 멈추지 않게 한다. 실패했으면 그 이유."""
    make_one, item = job
    try:
        make_one(item)
    except Exception as e:
        return f"{item} {type(e).__name__}: {e}"


if __name__ == "__main__":
    make("train" in sys.argv[1:])
