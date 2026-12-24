"""정답 글과 변환 결과를 견주어 틀린 글자·띄어쓰기·문단을 센다. score_pdfs.py와 score_scans.py가 함께 쓴다.

정답의 문단마다 결과 글에서 같은 곳을 찾아 짝짓는다. 문단의 차례가 달라진 것은 틀렸다고 보지 않는다.
"""
import re
import unicodedata
import zipfile
from collections import Counter
from typing import NamedTuple

import docx
from docx.oxml.ns import qn
from lxml import etree
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

# ---------------------------------------------------------------- 글 고르기

# 모양만 다르고 뜻이 같은 글자는 한 가지로 맞춘다
_SAME = str.maketrans({
    **dict.fromkeys("“”″", '"'), **dict.fromkeys("‘’´`′", "'"), **dict.fromkeys("‧ㆍ・∙•˙⋅", "·"),
    **dict.fromkeys("–—―－", "-"), **dict.fromkeys("～∼〜", "~"), "‣": "▸", "‥": "..", "…": "...",
    "〈": "<", "〉": ">", "《": "<<", "》": ">>",
    **dict.fromkeys("\u00ad\u200b\ufeff", ""), **dict.fromkeys("\u3000\xa0", " ")})
# 글꼴에만 있는 기호와 제어문자
_UNKNOWN = re.compile("[\u2776-\u277f\ue000-\uf8ff\U000f0000-\U0010ffff\ufffd\x00-\x08\x0b-\x1f]")
_BULLET = re.compile(
    "^[^\\w(\\[{<\"'①-⑳㉠-㉿\\d※*「『【+\\-△▲~]+|^-\\s+|^[oοㅇ\u110b]\\s*(?=[가-힣A-Z\\d(「『\\[<'\"])")


def normalize(s):
    """견주기 전에 글자의 모양을 맞춘다."""
    return _UNKNOWN.sub("", unicodedata.normalize("NFKC", s.translate(_SAME)))


def bare(paragraph):
    """글자의 모양을 맞추고 글머리표를 뗀 문단."""
    p = normalize(paragraph).strip()
    if p.startswith("-"):  # '- 3 -' 같은 쪽 번호
        p = re.sub(r"\s*-$", "", p)
    for _ in range(3):
        p = _BULLET.sub("", p).strip()
    return re.sub(r"(?<=[^\s-])\s+-$", "", p)


# ---------------------------------------------------------------- 한글 원본(hwpx) 읽기

_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
_INLINE = {"fwSpace": " ", "nbSpace": " ", "tab": " ", "lineBreak": "\n", "hyphen": "-"}
_SIDE = "\x05"  # 표의 칸 끝에 붙이는 표시: 오른쪽에 다른 칸이 있다


def read_hwpx(path):
    """한글 원본의 (본문 문단들, 머리글처럼 있어도 그만인 문단들). 문단 속의 강제 줄바꿈은 \\n이다."""
    body, optional = [], []
    with zipfile.ZipFile(path) as z:
        sections = [m for m in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", m)]
        for name in sorted(sections, key=lambda m: int(re.findall(r"\d+", m)[0])):
            root = etree.fromstring(z.read(name), etree.XMLParser(resolve_entities=False, huge_tree=True))
            for p in root.findall(_HP + "p"):
                _walk(p, body, optional)
    return [p for p in body if bare(p)], [p for p in optional if bare(p)]


def _walk(p, out, optional):
    """문단 p의 글을 out에 넣는다. 그 문단에 딸린 표·각주·글상자의 문단들을 먼저 넣는다."""
    own, nested = "", []
    for item in (i for run in p if run.tag == _HP + "run" for i in run):
        kind = _kind(item)
        if kind == "t":
            own += _text(item)
        elif kind == "tab":
            own += "\t"
        elif kind in ("compose", "dutmal"):  # 겹친 글자와 덧말
            own += item.get("composeText", "")
        elif kind == "ctrl":
            for c in item:
                if _kind(c) in ("header", "footer", "footNote", "endNote"):
                    for q in c.iter(_HP + "p"):
                        if q.getparent().getparent() is c:
                            _walk(q, optional if _kind(c) in ("header", "footer") else nested, optional)
        elif kind == "tbl":
            nested += _table(item, optional)
        else:  # 글상자나 묶인 도형 속의 문단
            for q in item.iter(_HP + "p"):
                if next(a for a in q.iterancestors() if a is item or a.tag == _HP + "p") is item:
                    _walk(q, nested, optional)
    out += nested if nested and not own.strip() else nested + [own]


def _table(table, optional):
    out = []
    for row in table.findall(_HP + "tr"):
        cells = row.findall(_HP + "tc")
        for i, tc in enumerate(cells):
            cell = []
            for part in tc.findall(_HP + "subList"):
                for q in part.findall(_HP + "p"):
                    _walk(q, cell, optional)
            cell = [q for q in cell if bare(q)]
            if cell and i < len(cells) - 1:
                cell[-1] += _SIDE
            out += cell
    return out


def _text(t):
    """글 사이에 낀 빈칸·탭·줄바꿈 표시를 글자로 바꾼다."""
    return (t.text or "") + "".join(_INLINE.get(_kind(c), "") + (c.tail or "") for c in t)


def _kind(element):
    return element.tag.split("}")[1]


# ---------------------------------------------------------------- 변환 결과(docx) 읽기

def read_docx(path):
    """글이 있는 문단들. 그림을 대신해 적어 둔 회색 메모('… / …')는 원본에 없는 글이라 뺀다."""
    out = []
    for p in docx.Document(path).element.body.iter(qn("w:p")):
        runs = [r for r in p.iter(qn("w:r")) if r.getparent() is p]
        text = "".join(e.text or "" if e.tag == qn("w:t") else "\t"
                       for r in runs for e in r.iter(qn("w:t"), qn("w:tab")))
        colors = [r.find(qn("w:rPr") + "/" + qn("w:color")) for r in runs]
        note = {None if c is None else c.get(qn("w:val")) for c in colors} == {"595959"} and " / " in text
        if text.strip() and not note:
            out.append(text)
    return out


# ---------------------------------------------------------------- 견주기

SPACE, PARAGRAPH, BREAK, TAB, NEXT_CELL = 1, 2, 3, 4, 5  # 두 글자 사이에 있는 것. 없으면 0


class _Part(NamedTuple):
    """정답의 문단 하나."""
    i: int
    text: str  # 빈칸을 뺀 글
    gaps: dict  # {글자의 차례: 그 앞에 있는 것}

    @property
    def end(self):
        return self.gaps.get(len(self.text))


def _flat(paragraphs):
    """(빈칸 없이 이어 붙인 글, {글자의 차례: 그 앞에 있는 것})"""
    out, gaps, at = [], {}, 0
    for p in paragraphs:
        end = NEXT_CELL if _SIDE in p else PARAGRAPH
        p = bare(p)
        if not p:
            continue
        for i, line in enumerate(p.split("\n")):
            if i:
                line = bare(line)
            first, tabs = True, line.count("\t")
            for t, piece in enumerate(line.split("\t")):
                for word in piece.split():
                    if first and i:
                        gaps[at] = BREAK
                    elif not first:
                        gaps[at] = max(gaps.get(at, 0), SPACE)
                    out.append(word)
                    at += len(word)
                    first = False
                if not first and t < tabs:
                    gaps[at] = TAB
        gaps[at] = end
    return "".join(out), gaps


def compare(truth, optional, got):
    """정답 문단들(truth)과 결과 문단들(got)을 견준다. (센 값들, 틀린 곳들)

    센 값: n 글자 수, paras 문단 수, char 틀린 글자, missing 빠진 글자, added 더해진 글자, space 띄어쓰기, para 문단 나눔.
    optional은 결과에 있어도 틀렸다고 보지 않을 문단들이다.
    """
    m = _Matching(truth, got)
    longest = sorted(m.parts, key=lambda p: -len(p.text))
    for part in [p for p in longest if not m.match_exactly(p)]:  # 똑같은 곳을 모두 찾은 뒤에 비슷한 곳을 찾는다
        m.match_roughly(part)
    m.count_added("".join(_flat([p])[0] for p in optional))
    return m.count, m.bad


class _Matching:
    def __init__(self, truth, got):
        self.parts = [_Part(i, *_flat([p])) for i, p in enumerate(truth)]
        self.got, self.gaps = _flat(got)
        self.used = bytearray(len(self.got))  # 이미 짝지은 글자는 1
        self.at = {}  # {문단 번호: 결과 글에서의 (시작, 끝)}
        self.count, self.bad = Counter(n=sum(len(p.text) for p in self.parts), paras=len(self.parts)), []

    def match_exactly(self, part):
        """똑같은 글을 찾아 짝짓는다. 여러 곳이면 있을 만한 자리에 가까운 것. 없으면 거짓."""
        found, q = [], self.got.find(part.text)
        while q >= 0 and len(found) < 200:
            if not any(self.used[q:q + len(part.text)]):
                found.append(q)
            q = self.got.find(part.text, q + 1)
        if not found:
            return False
        expected = self._expected(part)
        whole = lambda q: len(part.text) >= 4 or q == 0 or self.gaps.get(q) == PARAGRAPH  # 짧은 말은 문단의 처음이어야 한다
        start = min(found, key=lambda q: (0 if whole(q) else 40) + abs(q - expected))
        self._take(part, start, start + len(part.text), {k: k for k in range(len(part.text) + 1)})
        return True

    def match_roughly(self, part):
        """비슷한 글을 찾아 짝짓고 틀린 글자를 센다."""
        found = self._similar(part)
        if not found:
            self.count["missing"] += len(part.text)
            self.bad.append(("빠짐", part.text[:60]))
            return
        a, (start, end) = part.text, found
        steps = Levenshtein.opcodes(a, self.got[start:end])
        # 앞이나 뒤가 모자라면 넓힌다
        if steps and steps[-1].tag == "delete":
            wider = min(len(self.got), end + steps[-1].src_end - steps[-1].src_start)
            if not any(self.used[end:wider]):
                end = wider
                steps = Levenshtein.opcodes(a, self.got[start:end])
        if steps and steps[0].tag == "delete":
            wider = max(0, start - (steps[0].src_end - steps[0].src_start))
            if not any(self.used[wider:start]):
                start = wider
                steps = Levenshtein.opcodes(a, self.got[start:end])
        b, pairs = self.got[start:end], {}
        for s in steps:
            long, wide = s.src_end - s.src_start, s.dest_end - s.dest_start
            if s.tag == "equal" or s.tag == "replace" and long == wide:
                pairs.update((s.src_start + k, s.dest_start + k) for k in range(long + 1))
            if s.tag != "equal":
                self.count["char"] += max(long, wide)
                around = lambda text, start, end: text[max(0, start - 6):end + 6]
                self.bad.append(("글자", around(a, s.src_start, s.src_end), around(b, s.dest_start, s.dest_end)))
        self._take(part, start, end, pairs)

    def count_added(self, optional):
        """아무 문단과도 짝짓지 못한 결과 글."""
        for start, end in self._unused():
            text = self.got[start:end]
            if text not in optional:
                self.count["added"] += len(text)
                self.bad.append(("더함", text[:60]))

    def _unused(self):
        return [m.span() for m in re.finditer(b"\0+", bytes(self.used))]

    def _similar(self, part):
        """짝짓지 않은 글에서 60점 넘게 닮고 있을 만한 자리에 가까운 (시작, 끝)."""
        best, a, expected = None, part.text, self._expected(part)
        for start, end in self._unused():
            piece = self.got[start:end]
            if len(piece) < 0.4 * len(a):
                continue
            z = fuzz.partial_ratio_alignment(a, piece, score_cutoff=60) if len(a) <= len(piece) else None
            score, x0, x1 = (z.score, z.dest_start, z.dest_end) if z else (fuzz.ratio(a, piece), 0, len(piece))
            if len(a) >= 3 and score >= 60:
                score -= abs(start + x0 - expected) / len(self.got) * 5
                if best is None or score > best[0]:
                    best = score, (start + x0, start + x1)
        return best and best[1]

    def _expected(self, part):
        """이 문단이 있을 만한 자리. 이미 짝지은 앞 문단의 끝이고, 없으면 뒤 문단의 앞이다."""
        before = max((i for i in self.at if i < part.i), default=None)
        after = min((i for i in self.at if i > part.i), default=None)
        if before is not None:
            return self.at[before][1]
        if after is not None:
            return self.at[after][0] - len(part.text)
        return sum(len(p.text) for p in self.parts[:part.i]) / max(1, self.count["n"]) * len(self.got)

    def _take(self, part, start, end, pairs):
        """part를 결과의 start~end와 짝짓고 글자 사이를 견준다. pairs는 {정답 글자의 차례: 결과 글자의 차례}."""
        self.used[start:end] = b"\1" * (end - start)
        self.at[part.i] = start, end
        for k, j in pairs.items():
            q = start + j
            want, have = self._wanted_gap(part, k), self.gaps.get(q, 0) if q else PARAGRAPH
            if want == have or want == NEXT_CELL and have or (want, have) == (PARAGRAPH, TAB) \
                    or BREAK in (want, have) and have:
                continue
            kind = "para" if PARAGRAPH in (want, have) or want == NEXT_CELL else "space"
            self.count[kind] += 1
            self.bad.append((kind, self.got[max(0, q - 12):q] + "|" + self.got[q:q + 12], want, have))

    def _wanted_gap(self, part, k):
        """정답에서 k번째 글자 앞에 있어야 할 것."""
        if k == len(part.text):
            return part.gaps.get(k, PARAGRAPH)
        if k == 0:
            return NEXT_CELL if part.i and self.parts[part.i - 1].end == NEXT_CELL else PARAGRAPH
        return part.gaps.get(k, 0)


# ---------------------------------------------------------------- 요약

def summary(count):
    """센 값들을 한 줄로."""
    wrong = {k: count[k] for k in ("char", "missing", "added", "space", "para")}
    n, paras = max(1, count["n"]), max(1, count["paras"])
    return (f"글자 {count['n']} 문단 {count['paras']} | {wrong} 합 {sum(wrong.values())} "
            f"| 글자정확도 {100 - 100 * (count['char'] + count['missing']) / n:.3f}% "
            f"띄어쓰기 {1e4 * count['space'] / n:.1f}/만자 문단 {100 * count['para'] / paras:.1f}%")
