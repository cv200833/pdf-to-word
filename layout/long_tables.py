"""쪽을 넘어 이어진 표를 하나로 합친다."""
from letters import solid
from model import Line, Table


def join_tables(items):
    """다음 쪽으로 이어진 표를 하나로 합친다. 되풀이된 제목 행은 한 번만 남긴다."""
    out = []
    for t in items:
        if out and _is_continued(out[-1], t):
            _append_rows(out[-1], t)
        else:
            out.append(t)
    return out


def _is_continued(a, b):
    """b가 앞쪽 표 a의 이어진 부분인가: 다음 쪽에 있고 세로줄의 자리가 같다."""
    return isinstance(a, Table) and isinstance(b, Table) and a.cols == b.cols > 1 and b.page > a.page \
        and all(abs((x - a.xs[0]) - (y - b.xs[0])) < 5 for x, y in zip(a.xs, b.xs))


def _append_rows(a, b):
    """b의 행들을 a 아래에 옮긴다. a의 제목 행을 b가 되풀이했으면 그만큼 뺀다."""
    same = (k for k in (3, 2, 1) if a.rows > k and b.rows > k and any(_head(b, k)) and _head(a, k) == _head(b, k))
    skip = next(same, 0)
    down = a.rows - skip
    for c in b.cells:
        if c.r0 >= skip:
            c.r0, c.r1 = c.r0 + down, c.r1 + down
            a.cells.append(c)
    a.rows, a.page = down + b.rows, b.page


def _head(t, k):
    """맨 위 k행이 제목일 때 칸마다의 글. 제목 행이 여럿이면 칸을 합쳐 묶여 있다. 아니면 빈 목록."""
    top = sorted((c for c in t.cells if c.r0 < k), key=lambda c: (c.r0, c.c0))
    joined = {c.r0 for c in top if c.r1 - c.r0 > 1 or c.c1 - c.c0 > 1}
    if any(c.r1 > k for c in top) or not joined.issuperset(range(k - 1)):
        return []
    return [solid("".join(l.text for l in c.items if isinstance(l, Line))) for c in top]
