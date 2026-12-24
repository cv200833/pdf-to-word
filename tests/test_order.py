"""사람이 읽는 순서: 단, 모아 찍은 쪽, 머리글과 쪽 번호."""
import pymupdf
import pytest

from helpers import BODY, TWO, convert, convert_text, media, photo, put, texts, width


def test_2단_편집은_왼쪽_단을_다_읽고_오른쪽을_읽는다(pdf):
    left = [f"왼쪽 단의 {i}번째 줄이며 내용이 이어진다" for i in range(1, 9)]
    right = [f"오른쪽 단의 {i}번째 줄이며 내용 이어짐" for i in range(1, 9)]
    q = pdf().page().text(150, 70, "두 단에 걸친 매우 긴 논문 제목입니다 정말로", 16)
    for i in range(8):  # 일부러 좌우를 번갈아 그려 넣는다
        q.text(60, 120 + i * 18, left[i], 11).text(320, 120 + i * 18, right[i], 11)
    text = "\n".join(convert_text(q.save())[1])
    assert text.index("논문 제목") < text.index("왼쪽 단의 1번째")
    assert text.index("왼쪽 단의 8번째") < text.index("오른쪽 단의 1번째")


def test_선_없는_항목과_값은_같은_줄에_둔다(pdf):
    q = pdf().page()
    rows = [("성명", "홍길동"), ("주소", "서울시 중구"), ("전화", "02-123-4567"), ("직업", "회사원"), ("비고", "없음"), ("등급", "A")]
    for i, (a, b) in enumerate(rows):
        q.text(72, 100 + i * 20, a).text(320, 100 + i * 20, b)
    assert convert_text(q.save())[1] == [f"{a}\t{b}" for a, b in rows]


def test_양쪽_정렬로_조각난_2단_글도_단별로_읽는다(pdf):
    q = pdf().page().text(24, 30, "26. 12. 22. 오후", 8)
    for i in range(12):
        y = 100 + i * 16
        q.text(60, y, f"왼쪽{i:02d} 내용을", 10).text(170, y, "나누어 적은 글이다", 10)
        q.text(310, y, f"오른쪽{i:02d} 내용을", 10).text(430, y, "나누어 적은 글이다", 10)
    text = "\n".join(convert_text(q.save())[1])
    assert text.index("왼쪽11") < text.index("오른쪽00")


def test_잘게_조각난_글을_두_단으로_오해하지_않는다(pdf):
    q = pdf().page()
    late, want = [], []
    for i in range(14):
        x, y = 72, 100 + i * 24
        for w, latin in (("주주인 원고들 및 ", 0), ("000, 000(", 1), ("이하 원고들 등이라고 한다", 0), (f"{i + 10})", 1), ("로부터 그들이 보유하고", 0), ("8.", 1)):
            if latin:
                late.append((x, y, w))
            else:
                q.text(x, y, w)
            x += pymupdf.get_text_length(w, "tiro", 11) if latin else width(w)
        want.append(f"주주인 원고들 및 000, 000(이하 원고들 등이라고 한다{i + 10})로부터 그들이 보유하고8.")
    for x, y, w in late:
        q.p.insert_text((x, y), w, fontname="tiro", fontsize=11)
    whole = " ".join(texts(convert(q.save())))
    assert [w for w in want if w not in whole] == []


def test_두_단_글에서_단과_쪽을_넘는_문단과_요약문을_잇는다(pdf):
    q = pdf()
    left = TWO + ["이번 조사는 공공기관을 대상으로 하였으며 상승하"]
    right = ["였다. 응답 기관의 필요성에 공감한다고 답하였으나"] + TWO
    for i in range(2):
        q.page()
        if not i:
            q.text(72, 60, "요약 이 연구는 문서를 자동으로 변환하는 방법을 제안하고 그 효과를 여러 자료로 확인하였다. 앞으로의 활용 방안과 한", 9)
            q.text(72, 74, "계도 함께 논의하였다.", 9)
        q.lines(72, 110, left, 9, 14).lines(320, 110, right, 9, 14).text(295, 800, str(i + 1), 9)
    t = texts(convert(q.save()))
    assert t[0].startswith("요약") and t[0].endswith("한계도 함께 논의하였다.")
    assert " ".join(t).count("상승하였다. 응답") == 2


def test_단을_넘어간_문단이_왼쪽으로_튀어나오지_않는다(pdf):
    q = pdf().page().lines(72, 80, TWO, 9, 14).lines(310, 80, TWO, 9, 14)
    for p in convert(q.save()).paragraphs:
        assert (p.paragraph_format.left_indent or 0) >= 0


def test_양쪽_맞춤으로_넓게_벌어진_칸은_탭이_아니다(pdf):
    q = pdf().page()
    put(q, 72, 100, "이 법은 지능형해상교통정보서비스를 원활하게 제공하고 그 이용을 활성화하는", right=470)
    put(q, 72, 118, "데에필요한사항을규정함으로써 해상교통의관리를과학화하고", right=470)
    put(q, 72, 136, "해상교통의 안전성과 효율성을 증진하여 국민의 편익을 높이고 산업의 발전에", right=470)
    q.text(72, 154, "이바지하는 것을 목적으로 한다.")
    t = texts(convert(q.save()))
    assert len(t) == 1 and "\t" not in t[0] and "규정함으로써 해상교통의" in t[0]


def test_두_쪽을_모아_찍은_종이는_왼쪽부터_차례로_읽는다(pdf):
    q = pdf().page(842, 595)
    for side in (40, 461):
        q.lines(side, 60, [f"{'왼' if side == 40 else '오른'}쪽 {i}번째 줄에 적힌 짧은 글이다." for i in range(16)], 11, 30)
    t = " ".join(texts(convert(q.save())))
    assert t.index("왼쪽 15번째") < t.index("오른쪽 0번째")


def test_쪽을_넘어_이어지는_문장을_잇고_쪽번호는_뺀다(pdf):
    q = pdf()
    q.page().lines(72, 740, ["첫 쪽의 마지막 문단은 오른쪽 끝까지 글자가 꽉 차 있으며 문장이 끝나지 않고"]).text(290, 820, "- 1 -")
    q.page().lines(72, 80, ["다음 쪽으로 이어진다."]).text(290, 820, "- 2 -")
    q.page().lines(72, 80, ["셋째 쪽이다."]).text(290, 820, "- 3 -")
    assert convert_text(q.save())[1] == [
        "첫 쪽의 마지막 문단은 오른쪽 끝까지 글자가 꽉 차 있으며 문장이 끝나지 않고 다음 쪽으로 이어진다.", "셋째 쪽이다."]


def test_쪽번호가_아닌_숫자는_남긴다(pdf):
    q = pdf()
    for n in ("57", "3", "941"):
        q.page().text(72, 100, "측정값은 아래와 같다.").text(290, 820, n)
    assert [t for t in convert_text(q.save())[1] if t.isdigit()] == ["57", "3", "941"]


def test_쪽마다_반복되는_머리글은_한_번만_남긴다(pdf):
    q = pdf()
    for i in range(1, 5):
        q.page().text(72, 40, "공공데이터 활용 보고서", 9).text(72, 100, "본문 제목", 11).text(72, 130, f"{i}쪽의 본문이다.")
        q.text(72, 815, f"한국연구원 | {i}", 9)
    paras = convert_text(q.save())[1]
    assert paras.count("공공데이터 활용 보고서") == 1
    assert [p for p in paras if "한국연구원" in p] == ["한국연구원 | 1"]
    assert paras.count("본문 제목") == 4  # 본문 자리에서 반복되는 글은 건드리지 않는다


def test_조금_위에_있는_쪽번호도_뺀다(pdf):
    q = pdf()
    for i in range(1, 5):
        q.page().text(72, 100, "본문이다.").text(290, 735, f"Page {i} of 4", 9)
    assert convert_text(q.save())[1] == ["본문이다."] * 4


def test_한_쪽짜리_문서의_쪽_번호도_뺀다(pdf):
    q = pdf().page().text(72, 100, "본문은 한 쪽뿐이다.").text(285, 815, "- 1 -", 9)
    assert texts(convert(q.save())) == ["본문은 한 쪽뿐이다."]


def test_처음_한_번_남긴_바닥글은_본문을_끊지_않고_맨_뒤로_보낸다(pdf):
    q = pdf()
    for i in range(3):
        q.page().text(72, 100, f"{'가나다'[i]} 본문이다.").text(72, 815, "문서번호 가-100", 9).text(480, 815, f"Page {i + 1} of 3", 14)
    assert texts(convert(q.save())) == ["가 본문이다.", "나 본문이다.", "다 본문이다.", "문서번호 가-100"]


def test_색_띠_속의_쪽_번호도_지운다(pdf):
    q = pdf()
    for i in range(4):
        q.page().lines(72, 80, [f"{'가나다라'[i]} 단원의 본문 문장이다."], 11)
        q.p.draw_rect((72, 780, 522, 800), fill=(0.4, 0.4, 0.2), color=None)
        q.text(290, 794, str(i + 1), 9)
    d = convert(q.save())
    assert not d.tables and not [t for t in texts(d) if t.strip().isdigit()]


def test_연도와_쪽_번호가_함께_있는_머리글도_지운다(pdf):
    q = pdf()
    for i in range(6):
        q.page().text(72, 40, f"{i + 4} • 2024년 귀속 신고 핵심실무" if i % 2 else f"제1장_ 부가가치세 기초 • {i + 4}", 9)
        q.lines(72, 100, [f"{'가나다라마바'[i]} 단원의 본문이다."] + (["제1장_ 부가가치세 기초"] if not i else []), 11, 30)
    t = texts(convert(q.save()))
    assert not any("•" in s and "제1장" in s for s in t) and sum("핵심실무" in s for s in t) == 1


def test_쪽마다_되풀이되는_작은_그림은_뺀다(pdf):
    q = pdf()
    for i in range(4):
        q.page().text(72, 120, f"본문 {i}번이다.")
        q.p.insert_image(pymupdf.Rect(480, 20, 550, 50), pixmap=photo(140, 60))
    assert not media(convert(q.save()))


def test_한_쪽에서_같은_숫자가_되풀이돼도_쪽_번호로_보지_않는다(pdf):
    q = pdf().page().lines(72, 100, BODY).text(72, 740, "합계").text(250, 740, "5").text(400, 740, "5")
    assert [s for s in texts(convert(q.save())) if "합계" in s] == ["합계\t5\t5"]


def test_한_쪽에서_되풀이된_줄을_머리글로_보지_않는다(pdf):
    q = pdf().page().lines(72, 100, BODY).lines(72, 765, ["1. 해당 없음", "2. 해당 없음"], pitch=16)
    q.lines(72, 797, ["해당 없음"] * 3, pitch=13)
    assert "".join(texts(convert(q.save()))).count("해당 없음") == 5


@pytest.mark.parametrize("names", [("붙임 1", "붙임 2", "붙임 3"), ("2023", "2024", "2025")])
def test_쪽마다_하나씩_있는_제목은_머리글이_아니다(pdf, names):
    q = pdf()
    for name in names:
        q.page().text(72, 66, name).lines(72, 100, BODY)
    d = convert(q.save())
    assert [s for s in texts(d) if s in names] == list(names)


def test_글자가_누운_가로_종이를_두_쪽으로_나누지_않는다(pdf):
    q = pdf().page(842, 595)
    for i in range(33):
        x = 60 + 22 * i + (60 if i > 16 else 0)
        q.text(x, 560, f"{i + 1}째 줄에 적은 글이다", rotate=90)
    whole = "".join(texts(convert(q.save())))
    assert all(f"{i + 1}째 줄" in whole for i in range(33))
