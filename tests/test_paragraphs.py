"""줄을 문단으로 바르게 잇고 나누는지, 목록 기호를 바르게 빼는지."""
import pytest

from helpers import BODY, bold, convert, convert_text, para, put, texts, width


def test_화면폭_때문에_나뉜_줄은_한_문단으로_잇는다(pdf):
    p = pdf().page().lines(72, 100, [
        "이 문서는 여러 줄에 걸쳐 이어지는 하나의 문단을 확인하기 위한 것으로 줄이",
        "바뀌더라도 워드에서는 끊기지 않고 이어져야 복사해서 붙여넣기가 편리하다는",
        "점을 확인한다.",
        "두 번째 문단은 따로 있어야 한다."]).save()
    _, paras, _ = convert_text(p)
    assert len(paras) == 2
    assert "줄이 바뀌더라도" in paras[0] and "편리하다는 점을 확인한다." in paras[0]
    assert paras[1] == "두 번째 문단은 따로 있어야 한다."


def test_단어_중간에서_나뉜_한글은_공백_없이_붙인다(pdf):
    # 한글(HWP)에서 만든 PDF는 단어 사이에서 줄이 바뀌면 줄 끝에 공백이 남는다
    p = pdf().page().lines(72, 100, [
        "가나다라 마바사아 자차카타 파하가나 다라마바 사아자차 카타파하 가나다라 마바 ",
        "가나다라 마바사아 자차카타 파하가나 다라마바 사아자차 카타파하 가나다라 프로",
        "그램을 만든다."]).save()
    _, paras, _ = convert_text(p)
    assert len(paras) == 1
    assert "마바 가나다라" in paras[0] and "프로그램을 만든다." in paras[0]


def test_번호_목록은_항목마다_문단을_나눈다(pdf):
    p = pdf().page().lines(72, 100, ["1. 신청서를 작성한다", "2. 서류를 제출한다", "① 주민등록등본", "- 통장 사본"]).save()
    assert convert_text(p)[1] == ["1. 신청서를 작성한다", "2. 서류를 제출한다", "① 주민등록등본", "통장 사본"]


def test_영어_하이픈_줄바꿈을_복원한다(pdf):
    p = pdf().page().lines(72, 100, [
        "This paragraph explains how the document conversion process handles hyphen-",
        "ation at the end of a line."]).save()
    assert "handles hyphenation at the end" in convert_text(p)[1][0]


def test_표_칸_안에서_나뉜_줄은_잇고_별개_항목은_나눈다(pdf):
    q = pdf().page().grid([72, 172, 400], [100, 150, 200], [["제품", ""], ["수량", ""]])
    q.text(76, 135, "", 10)
    q.text(176, 115, "사과", 10).text(176, 132, "배", 10)
    q.text(76, 180, "", 10)
    q.text(176, 165, "이 칸에는 긴 설명이 들어가서 칸의 오른쪽 끝까지 차서", 9).text(176, 182, "다음 줄로 넘어간다.", 9)
    t = convert_text(q.save())[2].tables[0]
    assert t.cell(0, 1).text == "사과\n배"
    assert t.cell(1, 1).text == "이 칸에는 긴 설명이 들어가서 칸의 오른쪽 끝까지 차서 다음 줄로 넘어간다."


def test_본문보다_튀어나온_머리글이_있어도_문단을_잇는다(pdf):
    q = pdf().page().text(500, 40, "문서번호 2024-1")
    q.lines(72, 100, [
        "이 문서는 여러 줄에 걸쳐 이어지는 하나의 문단을 확인하기 위한 것으로 줄이",
        "바뀌더라도 워드에서는 끊기지 않고 이어져야 복사해서 붙여넣기가 편리하다는",
        "점을 확인하며 머리글이 본문보다 오른쪽으로 더 나와 있어도 영향을 받지 않고",
        "자연스럽게 이어진다."])
    assert len(convert_text(q.save())[1]) == 2


def test_줄_끝_공백이_없는_PDF도_단어_중간과_사이를_구분한다(pdf):
    p = pdf().page().lines(72, 100, [
        "정부는 디지털 전환을 가속화하기 위하여 공공 데이터의 개방 범위를 확대하고 민",
        "간 기업이 이를 활용하여 새로운 서비스를 만들 수 있도록 제도적 기반을 마련하",
        "였다. 특히 품질 인증을 받은 데이터에 대하여 우선적으로 활용할 수 있도록 2024",
        "년부터 기준을 새로 정하고 이를 널리 알리기 위하여 전국의 모든 지방자치단체와",
        "협력하기로 하였다."]).save()
    _, paras, _ = convert_text(p)
    assert len(paras) == 1
    for good in ("확대하고 민간 기업이", "마련하였다.", "2024년부터", "지방자치단체와 협력하기로"):
        assert good in paras[0]


def test_오른쪽에_놓인_서명은_다음_줄과_합치지_않는다(pdf):
    q = pdf().page().lines(72, 100, ["위와 같이 신청하며 제출한 내용이 사실과 다름이 없음을 확인하고 이에 서명합니다."])
    q.text(400, 130, "신청인: 홍길동 (서명)").text(72, 148, "서울특별시장 귀하")
    assert convert_text(q.save())[1][-2:] == ["신청인: 홍길동 (서명)", "서울특별시장 귀하"]


@pytest.mark.parametrize("scanned", [False, True])
def test_오른쪽_구석의_쪽번호가_문단_잇기를_방해하지_않는다(pdf, scanned):
    q = pdf().page().lines(60, 100, BODY, 11).text(500, 800, "문서 관리 1/3", 9)
    if scanned:
        q.scan()
    paras = convert_text(q.save())[1]
    assert len(paras) == 2, paras


def test_문단_뒤의_긴_인터넷_주소는_따로_둔다(pdf):
    q = pdf().page().lines(60, 100, BODY + ["https://www.example.go.kr/board/view.do?articleNumber=1234567890"], 11)
    assert len(convert_text(q.save())[1]) == 2


def test_번호_뒤를_띄운_목록도_이어지는_줄을_잇는다(pdf):
    q = pdf().page()
    for i, y in ((1, 100), (2, 150)):
        q.text(60, y, f"({i})").text(95, y, "신청인은 접수 기간 안에 필요한 서류를 모두 갖추어 담당 부서에 직접 제출하거나")
        q.text(95, y + 18, "우편으로 보내야 한다.")
    assert convert_text(q.save())[1] == [
        f"({i}) 신청인은 접수 기간 안에 필요한 서류를 모두 갖추어 담당 부서에 직접 제출하거나 우편으로 보내야 한다." for i in (1, 2)]


def test_본문보다_폭이_좁은_요약문도_잇는다(pdf):
    q = pdf().page().lines(110, 100, [
        "이 연구는 문서를 자동으로 변환하는 방법을 제안하고 그 효과를 여러",
        "자료로 확인하였으며 기존 방법보다 오류가 크게 줄어드는 것을 여러",
        "차례의 실험으로 밝히고 앞으로의 활용 방안을 폭넓게 논의하였으며",
        "한계도 살펴보았다."], 11)
    q.lines(60, 220, BODY * 2, 11)
    paras = convert_text(q.save())[1]
    assert paras[0].endswith("한계도 살펴보았다.") and len(paras) == 3


def test_줄이_나뉜_전화번호를_붙인다(pdf):
    q = pdf().page().grid([72, 172, 240], [100, 150], [["전화", ""]])
    c = convert(q.text(176, 118, "010-1234-", 11).text(176, 134, "5678", 11).save()).tables[0].cell(0, 1)
    assert "010-1234-5678" in c.text.replace("\n", "|")


def test_번호_뒤에서_시작한_글의_다음_줄을_잇는다(pdf):
    q = pdf().page().lines(72, 60, BODY, 11)
    q.text(90, 200, "2.1").text(126, 200, "계열사란 직접 또는 간접으로 지배하거나 지배받는 모든 법인을 말하며 이 계약의 어느")
    d = convert(q.text(126, 216, "당사자와 함께 지배받는 법인을 포함한다.").save())
    assert para(d, "2.1").text.endswith("포함한다.")


def test_첫_줄보다_들여_쓴_다음_줄도_꽉_찬_줄이면_잇는다(pdf):
    q = pdf().page().lines(72, 60, BODY, 11)
    q.text(72, 200, "조세특례제한법 제107조의3 대통령령으로 정하는 외국인관광객이 특례적용의료기관에서 2017년")
    d = convert(q.text(94, 216, "3월까지 공급받은 의료용역은 세액을 환급할 수 있다.").save())
    assert para(d, "조세특례").text.endswith("있다.")


def test_가운데_놓인_좁은_요약문을_끊지_않는다(pdf):
    q = pdf()
    q.page()
    s = "요약 이 연구는 문서를 자동으로 변환하는 방법을 제안하고 그 효과를 여러 자료로 확인하였다. 제안한 방법은 기존 방법보다 오류가 크게 줄어드는 것을 실험으로 밝혔으며, 앞으로의 활용 방안과 한계도 함께 논의하였다. 실험에는 공공 문서와 연구 보고서를 고루 썼다."
    rows, line = [], ""
    for c in s:
        if width(line + c, 9) > 330:
            rows.append(line)
            line = ""
        line += c
    q.lines(132, 80, rows + [line], 9, 14).lines(72, 200, BODY * 3, 11)
    assert para(convert(q.save()), "요약").text.endswith("고루 썼다.")


def test_문장_끝_글자가_줄_첫머리에_와도_번호로_보지_않는다(pdf):
    q = pdf().page()
    put(q, 72, 100, "과일 주스는 과일이나 채소를 눌러 짜서 만든 액체이며 여러 나라에서 즐겨 마시는 음료이", right=520)
    put(q, 72, 118, "다. 농축한 것을 물에 타서 만들기도 하고 갓 짜서 그대로 마시기도 하며 요리에도 쓴", right=520)
    q.text(72, 136, "다. 맛이 달다.")
    assert len(texts(convert(q.save()))) == 1


def test_가운뎃점으로_시작하는_줄도_앞줄에_잇는다(pdf):
    q = pdf().page()
    put(q, 72, 100, "이 사업은 뇌의 구조와 기능에 생긴 결함과 노화에서 비롯한 여러 가지 문제 곧 신체적", right=520)
    put(q, 72, 118, "·정신적 질환의 원인을 밝히고 이를 치료하고 예방하는 방법을 연구하려는 것이다.")
    assert texts(convert(q.save()))[0].count("신체적·정신적") == 1


def test_두_줄로_나뉜_큰_제목을_잇는다(pdf):
    q = bold(bold(pdf().page(), 72, 80, "지능형 해상교통정보서비스의 제공과 그 이용의", 20), 72, 114, "활성화에 관한 법률", 20)
    q.lines(72, 160, ["이 법은 해상교통의 안전과 효율을 높이고 국민의 편의를 늘리기 위하여 필요한 사항을", "정하는 것을 목적으로 하며 모든 국민과 관련 기관이", "함께 지킨다.", "이 법에서 쓰는 말의 뜻은 다음과 같다."], 11, 17)
    assert "이용의 활성화에 관한 법률" in texts(convert(q.save()))[0]


def test_진짜_번호와_목록은_그대로_나눈다(pdf):
    q = pdf().page().lines(72, 100, ["신청할 때 내는 서류는 다음과 같다", "가. 신청서", "나. 주민등록등본", "다. 통장 사본", "1. 접수", "2. 심사"])
    assert texts(convert(q.save()))[1:] == ["가. 신청서", "나. 주민등록등본", "다. 통장 사본", "1. 접수", "2. 심사"]


def test_목록_기호는_빼고_내용만_남긴다(pdf):
    rows = {"• 조사 대상": "조사 대상", "○「조세특례제한법」 근거": "「조세특례제한법」 근거", "- 1억까지 세율 10%": "1억까지 세율 10%", "■ 적용 기간": "적용 기간",
            "ㆍ교육 장소": "교육 장소", "o 로그인 방법": "로그인 방법", "▶ 접수 방법": "접수 방법", "◆ 준비물": "준비물", "□ 목 적": "목 적"}
    q = pdf().page()
    for i, t in enumerate(rows):
        q.text(72, 100 + i * 24, t)
    assert texts(convert(q.save())) == list(rows.values())


def test_기호처럼_보여도_내용이면_남긴다(pdf):
    keep = ["1. 처분의 경위", "가. 조사 개요", "① 적용 대상", "○○○ 대구시 거주", "○씨는 원고이다", "-5,000원", "□ 기초 과정 □ 심화 과정", "※ 별첨 참고", "* 별첨 참고"]
    q = pdf().page()
    for i, t in enumerate(keep):
        q.text(72, 100 + i * 24, t)
    assert texts(convert(q.save())) == keep


def test_표_칸의_목록_기호도_뺀다(pdf):
    q = pdf().page().grid([72, 272, 472], [100, 130, 160], [["- 사과", "-"], ["• 감", "□ 예  □ 아니오"]])
    assert [c.text for c in convert(q.save()).tables[0]._cells] == ["사과", "-", "감", "□ 예 □ 아니오"]


def test_기호를_빼도_글자_모양은_그대로다(pdf):
    q = pdf().page().text(72, 100, "•")
    q.text(90, 100, "중요한 항목", color=(1, 0, 0))
    r = [r for r in convert(q.save()).paragraphs[0].runs if r.text.strip()]
    assert [x.text for x in r] == ["중요한 항목"] and str(r[0].font.color.rgb) == "FF0000"


def test_앞뒤에_줄표를_두른_부제목은_줄표를_모두_뺀다(pdf):
    assert texts(convert(pdf().page().text(72, 100, "- 상반기 중 지정 예정 -").save())) == ["상반기 중 지정 예정"]
