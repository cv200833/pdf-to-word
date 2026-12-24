"""실제 보도자료 PDF를 변환해 한글 원본과 견준다. 먼저 download_pairs.py로 짝을 내려받아 둔다.

    python score_pdfs.py dev     프로그램을 고치면서 본다
    python score_pdfs.py test    다 고친 뒤에만 본다. 자꾸 보면서 고치면 이 문서들에만 맞는 프로그램이 된다
    python score_pdfs.py all

틀린 곳은 작업 폴더의 results/pdfs_dev.json 등에 문서마다 적힌다.
"""
import hashlib
import os
import sys
import time
import traceback
from collections import Counter

import workspace
from compare import compare, read_docx, read_hwpx, summary


def half_of(news_id):
    return "test" if int(hashlib.md5(news_id.encode()).hexdigest(), 16) % 2 else "dev"


def _score(news_id):
    """(보도자료 번호, 센 값들, 틀린 곳들). 변환하지 못했으면 센 값들이 None이고 틀린 곳 대신 이유."""
    from converter import convert_file
    pairs, out = f"{workspace.WORK}/pairs", f"{workspace.folder('results', 'pdfs')}/{news_id}.docx"
    try:
        r = convert_file(f"{pairs}/{news_id}.pdf", out)
        truth, optional = read_hwpx(f"{pairs}/{news_id}.hwpx")
        count, bad = compare(truth, optional, read_docx(out))
        count["pages"], count["ocr"] = r.pages, r.ocr_pages
        return news_id, dict(count), bad
    except Exception:
        return news_id, None, traceback.format_exc()[-400:]


def main(which):
    pairs = f"{workspace.WORK}/pairs"
    if not os.path.exists(f"{pairs}/meta.json"):
        sys.exit("내려받은 짝이 없습니다. 먼저 download_pairs.py를 하세요")
    # PDF와 한글 원본의 내용이 다른 문서의 번호를 drop.json에 적어 두면 뺀다
    drop = workspace.load(f"{pairs}/drop.json") if os.path.exists(f"{pairs}/drop.json") else []
    ids = [i for i in workspace.load(f"{pairs}/meta.json") if which in ("all", half_of(i)) and i not in drop]
    began, results = time.time(), workspace.spread(_score, ids)
    total = Counter()
    for _, count, _ in results:
        total.update(count or {})
    print(f"{which} {len(ids)}개 {total['pages']}쪽 {time.time() - began:.0f}초 {summary(total)}")
    for news_id, count, why in results:
        if count is None:
            print("오류", news_id, why)
    found = {i: (count, bad) for i, count, bad in results if count}
    workspace.save(found, workspace.place("results", f"pdfs_{which}.json"))


if __name__ == "__main__":
    if sys.argv[1:] not in (["dev"], ["test"], ["all"]):
        sys.exit(__doc__)
    main(sys.argv[1])
