"""크롬으로 인쇄한 웹페이지의 항목들을 웹페이지에 적힌 차례대로 늘어놓는다."""
from layout.long_tables import join_tables
from model import Line


def in_web_order(read):
    """쪽을 넘어가며 나뉜 본문과 옆 메뉴를 뼈대의 차례로 다시 모은다. 쪽마다 따라다니는 단추줄은 한 번만 남긴다."""
    found, seen, place = [], set(), ()
    for i, page in enumerate(read):
        kept = [item for item in page.items if not (isinstance(item, Line) and (item.path, item.text) in seen)]
        seen |= {(item.path, item.text) for item in kept if isinstance(item, Line)}
        for item in kept:
            item.page = i
            place = tuple(n for _, n in item.leaf) if item.leaf else place  # 자리를 모르면 앞의 것을 따라간다
            found.append((place, len(found), item))
    items = [item for *_, item in sorted(found, key=lambda f: f[:2])]
    for a, b in zip(items, items[1:]):
        if isinstance(a, Line) and isinstance(b, Line) and a.page < b.page and a.leaf == b.leaf:  # 쪽이 바뀌며 잘린 문단
            b.follows = True
    return join_tables(items)
