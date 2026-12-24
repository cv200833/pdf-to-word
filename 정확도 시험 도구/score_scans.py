"""스캔본을 변환한 결과를, 글자가 들어 있는 원본 쪽을 변환한 결과와 견준다. 먼저 make_scans.py로 스캔본을 만들어 둔다.

    python score_scans.py dev     깨끗한 스캔. 프로그램을 고치면서 본다
    python score_scans.py hard    거친 스캔
    python score_scans.py test    다 고친 뒤에만 본다

원본 쪽을 변환한 결과는 처음에 한 번 만들어 scans/이름.ref.json에 두고 계속 쓴다. 자가 바뀌면 전과 견줄 수 없기 때문이다.
글자 PDF를 변환하는 코드를 고쳐서 새 자가 필요하면 그 파일들을 지운다.
"""
import os
import sys
import time
from collections import Counter

import make_scans
import workspace
from compare import compare, read_docx, summary

# 모양이 비슷해 스캔한 그림만으로는 가릴 수 없는 기호들은 같은 것으로 본다
_LOOKALIKE = str.maketrans({
    **dict.fromkeys("・･․ㆍ•‧∙", "·"), **dict.fromkeys("ᄋㅇ◦◯〇", "○"), **dict.fromkeys("▸‣►", "▶"),
    **dict.fromkeys("⇨➡", "→"), "▴": "▲", "▵": "△",
    **dict.fromkeys("❶➊", "①"), **dict.fromkeys("❷➋", "②"), **dict.fromkeys("❸➌", "③"), **dict.fromkeys("❹➍", "④"),
    **dict.fromkeys("❺➎", "⑤")})


def _reference(scan, group):
    """스캔본의 원본 쪽을 변환한 문단들. hard는 dev의 쪽을 스캔한 것이라 dev의 것을 쓴다."""
    from converter import convert_file
    name = os.path.basename(scan)[:-len(".pdf")].split("_")[-1]
    base = f"{workspace.WORK}/scans/{'dev' if group == 'hard' else group}/{name}"
    if not os.path.exists(base + ".ref.json"):
        convert_file(base + ".o.pdf", base + ".o.docx")
        workspace.save(read_docx(base + ".o.docx"), base + ".ref.json")
    return workspace.load(base + ".ref.json")


def _score(job):
    """(스캔본 이름, 센 값들, 틀린 곳들, 걸린 시간)"""
    from converter import convert_file
    scan, group = job
    name = os.path.basename(scan)[:-len(".pdf")]
    truth, out = _reference(scan, group), f"{workspace.folder('results', group)}/{name}.docx"
    began = time.time()
    convert_file(scan, out)
    seconds = time.time() - began
    same = lambda paragraphs: [p.translate(_LOOKALIKE) for p in paragraphs]
    count, bad = compare(same(truth), [], same(read_docx(out)))
    return name, dict(count), bad, seconds


def main(group):
    scans = make_scans.scans(group)
    if not scans:
        sys.exit("스캔본이 없습니다. 먼저 make_scans.py를 하세요")
    results, total = workspace.spread(_score, [(f, group) for f in scans]), Counter()
    for _, count, _, _ in results:
        total.update(count)
    print(f"{group} {len(results)}개 {sum(r[3] for r in results):.0f}초 {summary(total)}")
    worst = sorted(((c.get("char", 0) + c.get("missing", 0), c["n"], name) for name, c, _, _ in results), reverse=True)
    print("    가장 나쁜 것 (틀린 글자, 글자 수, 이름):", *worst[:6])
    print(f"    문서마다의 틀린 비율의 가운데 값 {sorted(100 * wrong / n for wrong, n, _ in worst)[len(worst) // 2]:.2f}%")
    workspace.save({name: (count, bad) for name, count, bad, _ in results}, workspace.place("results", f"{group}.json"))


if __name__ == "__main__":
    if sys.argv[1:] not in (["dev"], ["hard"], ["test"]):
        sys.exit(__doc__)
    main(sys.argv[1])
