"""korea.kr 보도자료에서 PDF와 한글 원본(hwpx)이 함께 있는 것을 아무 날이나 골라 내려받는다. score_pdfs.py가 쓴다.

    python download_pairs.py 모을개수 씨앗 제한시간(초)     이미 받은 것에 이어서 모은다

작업 폴더의 pairs에 번호.pdf, 번호.hwpx, 그리고 부처와 제목을 적은 meta.json이 생긴다.
"""
import html
import io
import os
import random
import re
import sys
import time
import urllib.request
import zipfile
from collections import Counter

import workspace

SITE = "https://www.korea.kr"
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
MOST = 8  # 한 부처에서 이보다 많이 받지 않는다. 부처마다 문서의 모양이 달라 고루 모아야 한다


class Skip(Exception):
    """이 보도자료를 쓰지 않는 까닭."""


def get(url, limit=20_000_000):
    time.sleep(0.25)
    with urllib.request.urlopen(urllib.request.Request(url, headers=BROWSER), timeout=40) as r:
        return r.read(limit)


def page(url):
    return get(SITE + url).decode("utf8", "replace")


def released_on(day, number):
    """그날 목록의 number쪽에 있는 보도자료들. ([번호], {번호: 부처})"""
    text = page(f"/briefing/pressReleaseList.do?pageIndex={number}&startDate={day}&endDate={day}&period=direct")
    offices = {}
    for part in re.split(r"pressReleaseView\.do\?newsId=", text)[1:]:
        office = re.search(r"<span>\s*\d{4}\.\d{2}\.\d{2}\s*</span>\s*<span>([^<]+)</span>", part)
        if office:
            offices[re.match(r"\d+", part)[0]] = html.unescape(office[1]).strip()
    return sorted(set(re.findall(r"pressReleaseView\.do\?newsId=(\d+)", text))), offices


def pair_of(news_id):
    """(제목, PDF, 한글 원본). 짝이 갖춰지지 않았으면 Skip."""
    text = page(f"/briefing/pressReleaseView.do?newsId={news_id}")
    title = html.unescape(re.search(r'<meta property="og:title" content="([^"]*)"', text)[1])
    files = {}
    for file_id, name in re.findall(r'download\.do\?fileId=(\d+)&amp;tblKey=GMN"[^>]*>\s*(?:<[^>]*>\s*)*'
                                    r"([^<]+?\.(?:pdf|hwpx|hwp|odt|zip|jpg))", text, re.I):
        stem, kind = html.unescape(name).rsplit(".", 1)
        files.setdefault(kind.lower(), []).append((file_id, re.sub(r"\W", "", stem)))
    if not files.get("pdf") or not files.get("hwpx"):
        raise Skip("짝없음")
    pair = next(((a, b) for a, stem in files["pdf"] for b, other in files["hwpx"] if stem == other), None)
    if not pair:
        raise Skip("이름다름")
    pdf, hwpx = (get(f"{SITE}/common/download.do?fileId={i}&tblKey=GMN") for i in pair)
    if pdf[:5] != b"%PDF-" or hwpx[:2] != b"PK" or b"/Encrypt" in pdf:
        raise Skip("형식")
    zipfile.ZipFile(io.BytesIO(hwpx)).getinfo("Contents/section0.xml")
    return title, pdf, hwpx


def main(want, seed, seconds):
    r, began, skipped = random.Random(seed), time.time(), Counter()
    folder = workspace.folder("pairs")
    meta = workspace.load(f"{folder}/meta.json") if os.path.exists(f"{folder}/meta.json") else {}
    offices = Counter(m["dept"] for m in meta.values())
    while len(meta) < want and time.time() - began < seconds:
        day = f"{r.randint(2022, 2026)}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}"
        try:
            ids, office_of = released_on(day, r.randint(1, 4))
        except Exception:
            skipped["목록"] += 1
            continue
        r.shuffle(ids)
        for i in ids[:3]:
            office = office_of.get(i, "기타")
            if i in meta or offices[office] >= MOST or len(meta) >= want:
                continue
            try:
                title, pdf, hwpx = pair_of(i)
            except Exception as e:  # 한 건이 잘못되어도 다음 것으로 넘어간다
                skipped[str(e) if isinstance(e, Skip) else type(e).__name__] += 1
                continue
            for kind, data in (("pdf", pdf), ("hwpx", hwpx)):
                with open(f"{folder}/{i}.{kind}", "wb") as f:
                    f.write(data)
            meta[i] = {"dept": office, "title": title, "date": day}
            offices[office] += 1
            workspace.save(meta, f"{folder}/meta.json")
    print(f"{len(meta)}개, 부처 {len(offices)}곳 {offices.most_common(12)}, 건너뛴 까닭 {dict(skipped)}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]))
