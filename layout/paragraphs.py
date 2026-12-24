"""이어지는 글줄을 문단으로 묶고, 한 문단의 줄들을 한 줄의 글로 잇는다."""
import re
from dataclasses import replace

from layout import spacing
from letters import is_cjk, is_hangul, solid
from model import Line, Table

# 새 문단이 시작한다는 표시. 기호를 빼는 것은 symbols._SYMBOL이다
_BULLET = re.compile(r"\s*(?:" + "|".join((
    r"(?:https?|file)://|www\.",
    r"[-–—•·∙▪■□◆◇○●◎※★☆▶▷►▸▹◈❍❏❑∎⦁√◦*✓✔ㆍ➊-➓❶-❿⇨☞\uf000-\uf0ff]\s*\S",
    r"ㅇ\s*[^ㄱ-ㅎ\s]",
    r"<[^<>]{1,12}>",
    r"\(?\d{1,3}[.)](?!\d)|\(?[가-하][.)]\s|\(?[A-Za-z][.)]\s",
    r"[①-⑳㉠-㉻ⓐ-ⓩ]|\[\d+\]",
    r"제\s*\d+\s*(?:조|장|절|편|항)(?:의\s*\d+)?\s*[(\s]",
    r"[IVXⅠ-Ⅻ]+\.\s",
)) + ")")
# 문장 가운데서 줄이 바뀌면 줄 첫머리에 올 수도 있는 것: '…이|다. ', '신체적|·정신적', '2009. 9.|10.', '…법|제3조 '
_MAYBE = re.compile(r"\s*(?:[가-하][.)]\s|[·ㆍ∙]\S|\(?\d{1,3}[.)]|제\s*\d+\s*[조장절편항]|\([가-하]\)|\(?[A-Za-z][.)]\s)")
_OUTLINE = re.compile(r"\s*\d+(\.\d+)*\s*")  # '2.1'
_ENDED = re.compile(r"[.?!。:;…][\"'”’)\]」』]*\s*$")
_CLOSED = re.compile(r"[다음함임됨]\s*$")  # 마침표 없이 끝맺은 말


def group_lines(rows):
    """줄 목록을 문단(줄 묶음) 목록으로. 표와 그림은 그대로 둔다."""
    groups = []
    for r in rows:
        last = groups[-1] if groups else None
        if isinstance(r, Line) and isinstance(last, list) and _continues(last[-1], r, len(last)):
            last.append(r)
        else:
            groups.append([r] if isinstance(r, Line) else r)
    return groups


# ---------------------------------------------------------------- 같은 문단인가

def _continues(a, b, para_len):
    """b가 a와 같은 문단의 다음 줄인가. para_len은 a까지의 줄 수."""
    if a.path is not None or b.path is not None:
        return bool(b.follows) and a.path == b.path
    if _has_columns(a, b) or a.quote != b.quote or a.apart:
        return False
    ended = bool(_ENDED.search(a.text))
    open_end = not ended and not _CLOSED.search(a.text)
    if not _same_look(a, b, open_end and a.room < 1.5 * a.size):
        return False
    word_width = _first_word_width(a, b)
    if _BULLET.match(b.text) and not _is_mid_sentence(a, b, word_width, ended):
        return False
    if a.even and b.even and a.right - a.x1 > 0.3 * a.size and ended:  # 양쪽 맞춤인데 끝이 비었으면 문단의 마지막 줄이다
        return False
    if _stops_early(a, b, word_width, open_end):
        return False
    if (a.page, a.column) != (b.page, b.column):
        return not ended and _resumes(a, b)
    return _is_next_line(a, b, para_len, open_end)


def _has_columns(a, b):
    """탭으로 칸을 나눈 줄이 있는가. "(1)<탭>내용"의 탭은 칸 구분이 아니다."""
    marker, tab, rest = a.text.partition("\t")
    numbered = len(marker.strip()) <= 6 and (_BULLET.match(a.text) or tab and _OUTLINE.fullmatch(marker))
    return "\t" in (rest if numbered else a.text) or "\t" in b.text


def _same_look(a, b, flows):
    """글자 크기와 굵기가 한 문단으로 볼 만한가. flows는 문장이 줄 끝까지 차서 넘어갔는지."""
    size, end, start = a.size, _edge_style(a, -1), _edge_style(b, 0)
    if abs(size - b.size) > 0.15 * size and not (flows and abs(end.size - start.size) <= 0.15 * end.size):
        return False
    return a.bold == b.bold or end.bold == start.bold or flows


def _edge_style(line, end):
    """줄의 처음(0)이나 끝(-1)에 있는 글자 모양. 문단 가운데부터 굵어지는 글도 한 문단이다."""
    return [r.style for r in line.runs if r.text.strip()][end]


def _first_word_width(a, b):
    """b의 첫 낱말을 a의 끝에 붙이는 데 드는 폭."""
    text, size = b.text, a.size
    word = text.split()[0]
    width = min(8 * size, (b.x1 - b.x0) * len(word) / max(1, len(text.strip())))
    centered = a.spare and b.spare and len(solid(a.text)) > 12 and a.x1 - a.x0 > 5 * a.spare
    if a.snug and not centered:  # 글자 단위로 줄을 바꾸므로 한 글자만 들어갈 자리가 남아도 문단이 끝난 것이다
        width = min(width, size * (1 if is_hangul(word[0]) else 1.5))
    return width


def _is_mid_sentence(a, b, word_width, ended):
    """b의 첫머리가 번호처럼 보여도 사실은 앞줄에서 넘어온 말인가."""
    tight = a.x1 + min(word_width, 2 * a.size) >= a.right - 0.5 * a.size
    date = re.search(r"\d\.\s*$", a.text) and re.match(r"\s*\d{1,2}\.", b.text)
    return bool(_MAYBE.match(b.text) and tight and (date or not ended))


def _stops_early(a, b, word_width, open_end):
    """다음 낱말이 들어갈 자리가 있는데도 줄을 바꿨는가."""
    if not a.x1 + word_width < a.right + (a.spare if b.spare else 0) - 0.5 * a.size:
        return False
    return not (open_end and a.x1 - a.left > 0.85 * (a.right - a.left) and abs(b.x0 - a.x0) < a.size)


def _resumes(a, b):
    """다른 단이나 쪽으로 넘어간 문단이 b에서 이어질 만한가."""
    if not a.x1 - a.x0 > 10 * a.size:
        return False
    indent = b.x0 - b.left
    return indent < 0.8 * b.size or abs(indent - (a.x0 - a.left)) < 0.8 * b.size or _lines_up(a, b)


def _is_next_line(a, b, para_len, open_end):
    """같은 단에서 b가 a의 바로 아래에, 문단의 다음 줄이 놓일 자리에 있는가."""
    size = a.size
    start = a.tabs[0].x if a.tabs else a.x0  # 번호 뒤에서 시작하는 글의 왼쪽
    if start - b.x0 > 4 * size and not (a.spare and b.spare):  # 오른쪽에 따로 놓인 날짜·서명
        return False
    pitch = b.y0 - a.y0
    wide = 3.4 if pitch < 1.05 * a.pitch else 2.7  # 줄 간격을 아주 넓게 잡은 문서
    if pitch <= 0 or pitch > wide * size or a.pitch and pitch > 1.25 * a.pitch:
        return False
    if b.x0 - start < 0.8 * size:
        return True
    if para_len > 1:
        return False
    # 첫 줄보다 들여 쓴 둘째 줄: 목록이거나, '참석자 : ' 뒤에 맞춰 두었거나
    return bool(_BULLET.match(a.text)) or open_end and (b.x0 - start < 3.5 * size or _lines_up(a, b))


def _lines_up(a, b):
    """b가 a의 어느 낱말이 시작하는 자리에 맞춰 시작하는가."""
    return any(abs(x - b.x0) < 0.15 * a.size for x in a.starts)


# ---------------------------------------------------------------- 문서의 버릇

def mark_snug(items):
    """본문과 표에서 각각, 줄을 낱말 가운데서도 바꾸는지 알아본다. items는 문서의 줄과 표."""
    body = [i for i in items if isinstance(i, Line)]
    cells = [[l for l in c.items if isinstance(l, Line)]
             for t in items if isinstance(t, Table) for c in t.cells if len(c.items) > 1]
    inside, between = _count_breaks([body])
    if inside >= 2 and inside > 0.5 * between:
        _set_snug([body])
    inside, between = _count_breaks(cells)
    if inside >= 2 and inside > 0.5 * between or between < 3 and inside >= between:  # 칸은 좁아서 웬만하면 그렇다고 본다
        _set_snug(cells)


def _set_snug(groups):
    for lines in groups:
        for l in lines:
            l.snug = True


def _count_breaks(groups):
    """(꽉 찬 줄을 낱말 가운데서 바꾼 수, 자리가 남았는데 낱말 사이에서 바꾼 수)"""
    inside = between = 0
    for lines in groups:
        for a, b in zip(lines, lines[1:]):
            if not _breaks_hangul(a, b):
                continue
            score = spacing.score(a.text, b.text)
            if a.room < 1.2 * a.size:
                inside += score < -2 and not a.text.endswith(" ")
            elif len(lines) > 2 and score > 0 and a.x1 - a.x0 > 8 * a.size and a.room < 5 * a.size \
                    and abs(a.x0 - b.x0) < a.size:
                between += 1
    return inside, between


def _breaks_hangul(a, b):
    """한 문단일 법한 위아래 두 줄이 한글과 한글 사이에서 나뉘었는가."""
    return a.column == b.column and a.page == b.page and a.size == b.size and not a.tabs and not b.tabs \
        and not _BULLET.match(b.text) and 0 < b.y0 - a.y0 < 2.7 * a.size \
        and is_hangul(a.text.rstrip()[-1:]) and is_hangul(b.text.lstrip()[:1])


def keeps_line_end_space(groups):
    """줄 끝 빈칸을 남기는 PDF인가. 그렇다면 빈칸 없는 줄 끝은 낱말 중간이다."""
    ends = [l.text.endswith(" ") for g in groups if isinstance(g, list) for l in g[:-1]]
    return sum(ends) >= max(1, 0.2 * len(ends))


# ---------------------------------------------------------------- 줄 잇기

def merge_runs(lines, keeps_space):
    """한 문단의 줄들을 이어 붙인 Run 목록. 줄들은 그대로 둔다."""
    runs, above = [], None
    for line in lines:
        new = [replace(r) for r in line.runs if r.text]
        if runs:
            before = "".join(r.text for r in runs)
            room = above.room / max(1, above.size)
            if above.glued:
                text, glue = runs[-1].text.rstrip(), " " if runs[-1].text != runs[-1].text.rstrip() else ""
            else:
                text, glue = _join(runs[-1].text, line.text, before, keeps_space, room)
            runs[-1].text = text + glue
            new[0].text = new[0].text.lstrip()
        for r in new:
            if runs and runs[-1].style == r.style:
                runs[-1].text += r.text
            else:
                runs.append(r)
        above = line
    runs[0].text = runs[0].text.lstrip()
    runs[-1].text = runs[-1].text.rstrip()
    for r in runs:
        r.text = re.sub(r" {2,}", " ", r.text.replace("\u00ad", ""))
    return [r for r in runs if r.text]


def _join(a_text, b_text, before, keeps_space, room):
    """앞줄 끝과 뒷줄 처음을 이을 때 (앞줄, 사이 글자)를 정한다.

    before는 문단의 앞부분 전체, keeps_space는 줄 끝 빈칸을 남기는 PDF인지, room은 앞줄 끝에 남은 글자 수."""
    a = a_text.rstrip()
    x, y = a[-1:], b_text[:1]
    if room > 1.6 and is_hangul(x) and is_hangul(y):  # 글자가 더 들어갈 자리가 있는데 줄을 바꿨으면 낱말 사이다
        return a, " "
    if a != a_text or y.isspace():
        return a, " "
    if re.search(r"(^|[^-\w])[A-Za-z]+[-\u00ad]$", a) and re.match(r"[a-z]", b_text):
        return a[:-1], ""
    if a.endswith(("-", "\u00ad")) and re.match(r"[A-Za-z]", b_text):
        return a.rstrip("\u00ad"), ""
    if re.search(r"\d-$", a) and y.isdigit():  # 줄이 나뉜 전화번호
        return a, ""
    if is_cjk(x) and is_cjk(y):
        return a, ""
    if x.isdigit() and re.match(r"[년월일시분초개명원조항호회차건억만천백세위대권쪽부]", y):
        return a, ""
    if is_hangul(x) or is_hangul(y):
        return a, " " if spacing.score(before, b_text) > (1 if keeps_space else 0) else ""
    return a, " "
