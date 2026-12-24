"""korea.kr 보도자료 목록에 실린 첫머리 글들을 내려받는다. 띄어쓰기 모델과 글자 인식 모델을 학습시킬 글이다.

    python download_texts.py 제한시간(초)     작업 폴더에 leads.json {보도자료 번호: 글}이 생긴다

시험에 쓰는 문서의 글은 뺀다. 본 적이 있는 글로 시험하면 실력보다 좋게 나온다.
"""
import html
import os
import random
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # workspace.py가 있는 폴더
import workspace  # noqa: E402

SITE = "https://www.korea.kr"
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def page(url):
    time.sleep(0.2)
    with urllib.request.urlopen(urllib.request.Request(SITE + url, headers=BROWSER), timeout=30) as r:
        return r.read().decode("utf8", "replace")


def used_for_tests():
    """시험에 쓰는 보도자료의 번호들. 실제 PDF는 이름 끝에 번호가 붙어 있다."""
    ids = {m[1] for f in workspace.pdfs() if (m := re.search(r"_(\d+)\.pdf$", f))}
    pairs = f"{workspace.WORK}/pairs/meta.json"
    return ids | set(workspace.load(pairs) if os.path.exists(pairs) else ())


def leads_of(day, skip, until):
    """그날 나온 보도자료들의 첫머리 {번호: 글}. until 뒤에는 새로 시작하지 않는다."""
    out = {}
    for number in (1, 2, 3):
        if time.time() > until:
            break
        try:
            text = page(f"/briefing/pressReleaseList.do?pageIndex={number}&startDate={day}&endDate={day}&period=direct")
        except Exception:
            break
        found = 0
        for part in re.split(r"pressReleaseView\.do\?newsId=", text)[1:]:
            news_id = re.match(r"\d+", part)[0]
            lead = re.search(r'<span class="lead">(.*?)</span>', part, re.S)
            if lead and news_id not in skip:
                lead = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", lead[1]))).strip()
                if len(lead) > 120:
                    out[news_id] = lead
                    found += 1
        if found < 8:  # 마지막 쪽이다
            break
    return out


def main(seconds):
    days = [f"{y}-{m:02d}-{d:02d}" for y in range(2017, 2027) for m in range(1, 13) for d in range(1, 29)]
    random.Random(6).shuffle(days)
    skip, until, leads = used_for_tests(), time.time() + seconds, {}
    with ThreadPoolExecutor(3) as pool:
        for found in pool.map(lambda day: leads_of(day, skip, until), days):
            leads.update(found)
    workspace.save(leads, workspace.place("leads.json"))
    print(f"{len(leads)}편, {sum(map(len, leads.values()))}자. 보기: {next(iter(leads.values()), '')[:200]}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(float(sys.argv[1]))
