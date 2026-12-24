"""스캔본에서 글자와 표를 읽는지."""
import numpy as np
import pymupdf
import pytest

from art import Art
from helpers import BODY, BOLD, FONT, bold, convert, convert_text, fill, media, tables, texts
from letters import solid
from ocr import photo, rules
from ocr.strips import Strip, find_strips, light_boxes, rows_in
from reading import scan


def test_스캔본은_글자를_인식해_글로_넣는다(pdf):
    p = pdf().page().lines(72, 120, ["제1조(목적) 이 계약은 물품 공급에 관한 사항을 정한다.", "", "을은 2024년 3월 15일까지 납품한다."], 13, 24).scan().save()
    res, paras, _ = convert_text(p)
    assert res.ocr_pages == 1
    assert "물품 공급에 관한 사항을 정한다" in " ".join(paras)
    assert "2024년 3월 15일까지 납품한다" in " ".join(paras)


@pytest.mark.parametrize("angle", [90, 180, 270])
def test_옆으로_누운_스캔본도_읽는다(pdf, angle):
    lines = ["회의록 작성 안내문입니다", "참석자는 회의 내용을 확인한다", "담당 부서는 결과를 정리한다", "다음 회의는 월요일에 진행한다"]
    text = solid("".join(convert_text(pdf().page().lines(72, 120, lines, 16, 34).scan(angle).save())[1]))
    assert sum(solid(l) in text for l in lines) >= 3


def test_글자쪽과_스캔쪽이_섞여도_각각_처리한다(pdf):
    q = pdf().page().text(72, 100, "글자로 된 첫 쪽이다.")
    p = q.page().text(72, 120, "스캔으로 된 둘째 쪽이다.", 16).scan().save()
    res, paras, _ = convert_text(p)
    assert (res.pages, res.ocr_pages) == (2, 1)
    assert paras[0] == "글자로 된 첫 쪽이다." and "둘째 쪽" in " ".join(paras[1:])


def test_스캔본은_통째_사진을_넣지_않는다(pdf):
    assert not media(convert(pdf().page().lines(72, 120, ["스캔한 문서의 첫째 줄이다.", "스캔한 문서의 둘째 줄이다."], 13, 24).scan().save()))
    q = pdf("b.pdf").page().lines(72, 120, ["글자가 숨어 있는 스캔본이다."] * 6, 13, 24).scan()
    q.p.insert_font(fontname="kr", fontfile=FONT)
    for i in range(6):
        q.text(72, 120 + 24 * i, "글자가 숨어 있는 스캔본이며 여섯 줄로 되어 있다.", 13, render_mode=3)
    d = convert(q.save())
    assert not media(d) and "숨어 있는" in " ".join(texts(d))


def test_스캔한_표도_표로_만든다(pdf):
    q = pdf().page().text(72, 80, "아래 표를 참고하여 신청서를 작성한다.", 13)
    q.grid([72, 202, 332, 462], [110, 145, 180, 215],
           [["품목", "수량", "단가"], ["사과", "10상자", "35,000원"], ["복숭아", "20상자", "42,500원"]], 13)
    d = convert(q.scan().save())
    assert len(d.tables) == 1
    got = ["".join(c.text.split()) for r in d.tables[0].rows for c in r.cells]
    want = ["품목", "수량", "단가", "사과", "10상자", "35,000원", "복숭아", "20상자", "42,500원"]
    assert sum(a == b for a, b in zip(got, want)) >= 7


def test_전면_사진_위의_진짜_글자를_인식_결과로_바꾸지_않는다(pdf):
    pic = pymupdf.open()
    pg = pic.new_page(width=595, height=842)
    pg.insert_font(fontname="kr", fontfile=BOLD)
    for i, s in enumerate(("부가가치세 신고 안내", "사업자 등록 번호 확인", "신고 기한을 지켜 주세요")):
        pg.insert_text((72, 100 + i * 40), s, fontname="kr", fontsize=18)
    q = pdf().page()
    q.p.insert_image(q.p.rect, pixmap=pg.get_pixmap(dpi=150))
    whole = " ".join(texts(convert(q.text(72, 400, "Ⅲ◆ 도시ㆍ빌딩 O0l1 제122호", 14).save())))
    assert "Ⅲ◆ 도시ㆍ빌딩 O0l1 제122호" in whole and whole.count("122") == 1
    assert "부가가치세" in whole and "사업자" in whole


def test_스캔본의_흐린_점선도_표의_선으로_본다(pdf):
    q = pdf().page()
    q.text(60, 60, "아래 표는 지역별 접수 현황을 정리한 것이다.", 11)
    for y in (100, 130, 160, 190):
        q.p.draw_line((60, y), (480, y), width=0.8)
    for x in (60, 480):
        q.p.draw_line((x, 100), (x, 190), width=0.8)
    for x in (200, 340):
        q.p.draw_line((x, 100), (x, 190), width=0.4, color=(0.5, 0.5, 0.5), dashes="[1 1] 0")
    for r, row in enumerate((("지역", "접수 건수", "처리 건수"), ("서울", "236", "100"), ("부산", "58", "36"))):
        for x, t in zip((90, 240, 380), row):
            q.text(x, 120 + 30 * r, t, 11)
    t = tables(q.scan().save())
    assert len(t) == 1 and len(t[0].columns) == 3
    assert [c.text.strip() for c in t[0].rows[1].cells] == ["서울", "236", "100"]


def test_스캔본의_외톨이_글자도_빠뜨리지_않는다(pdf):
    q = pdf().page().lines(60, 100, BODY, 11)
    for x in (100, 200, 300):
        q.p.draw_line((x, 300), (x, 380), width=0.8)
    for y in (300, 340, 380):
        q.p.draw_line((100, y), (300, y), width=0.8)
    for (x, y), t in {(145, 324): "후", (245, 324): "7", (145, 364): "및", (245, 364): "3"}.items():
        q.text(x, y, t, 11)
    t = tables(q.scan().save())
    assert [[c.text.strip() for c in r.cells] for r in t[0].rows] == [["후", "7"], ["및", "3"]]


def test_스캔본의_두_줄로_쌓인_굵은_글자를_표의_선으로_보지_않는다(pdf):
    q = pdf().page()
    for y in (100, 134, 160):
        q.p.draw_line((60, y), (480, y), width=0.8)
    for x in (60, 200, 340, 480):
        q.p.draw_line((x, 100), (x, 160), width=0.8)
    q.p.insert_font(fontname="kb", fontfile=BOLD)
    for x, a, b in ((100, "재해위험", "개선지구"), (240, "급경사지", "붕괴위험"), (380, "풍수해시", "생활권시")):
        q.p.insert_text((x, 114), a, fontname="kb", fontsize=12)
        q.p.insert_text((x, 129), b, fontname="kb", fontsize=12)
        q.text(x, 152, "427", 11)
    t = tables(q.scan().save())
    assert len(t) == 1 and len(t[0].columns) == 3
    assert ["".join(c.text.split()) for c in t[0].rows[0].cells] == ["재해위험개선지구", "급경사지붕괴위험", "풍수해시생활권시"]


def test_스캔본의_세로로_쓴_글자도_읽는다(pdf):
    q = pdf().page()
    for x in (60, 90, 480):
        q.p.draw_line((x, 100), (x, 260), width=0.8)
    for y in (100, 260):
        q.p.draw_line((60, y), (480, y), width=0.8)
    for i, c in enumerate("청년수기"):
        q.text(69, 150 + 16 * i, c, 11)
    q.lines(100, 130, ["지난해 일경험 사업에 참여한 청년의 이야기를 담았다.", "올해는 더 많은 청년이 참여할 수 있도록 지원한다.", "자세한 내용은 누리집에서 확인할 수 있다."], 11, 30)
    t = tables(q.scan().save())
    assert "".join(t[0].rows[0].cells[0].text.split()) == "청년수기"


def test_스캔본에서_일부만_뚜렷한_선을_끝까지_잇는다():
    noise = np.random.default_rng(1).normal(0, 3, (700, 900))
    page = np.full((700, 900), 230.0)
    for x in (100, 101, 800, 801):
        page[100:600, x] = 40
    for y in (100, 101, 600, 601):
        page[y, 100:802] = 40
    page[350, 100:802] -= 6  # 흐린 선
    page[350, 600:802] -= 40  # 오른쪽만 뚜렷하다
    art = rules.find(np.clip(page + noise, 0, 255).astype(np.uint8), 200)
    middle = [s for s in art.h if abs(s.y0 - 350 * 0.36) < 2]
    assert len(middle) == 1 and middle[0].x0 < 40 and middle[0].x1 > 285


def test_스캔본에서_줄지어_선_괄호를_표의_선으로_보지_않는다(pdf):
    q = pdf().page()
    for x in (60, 200, 480):
        q.p.draw_line((x, 100), (x, 276), width=0.8)
    for i in range(9):
        q.p.draw_line((60, 100 + 22 * i), (480, 100 + 22 * i), width=0.8)
    for i in range(8):
        q.text(100, 115 + 22 * i, "담당자", 11).text(230, 115 + 22 * i, "김나윤", 11).text(330, 115 + 22 * i, "(044-215-2850)" if i % 2 else "(kny218@korea.kr)", 11)
    t = tables(q.scan().save())
    assert len(t[0].columns) == 2


@pytest.mark.parametrize("s", ["총 칙", "부 칙", "결 론", "목 차"])
def test_글자가_몇_자뿐인_스캔_쪽을_돌려_읽지_않는다(pdf, s):
    paras = convert_text(pdf().page().text(250, 400, s, 22).scan().save())[1]
    assert solid("".join(paras)) == solid(s)


def test_아주_큰_종이의_작은_글씨도_끝없이_다시_읽지_않는다(pdf, monkeypatch):
    seen = []

    def read(gray, turn, dpi):
        """어느 해상도에서나 글씨가 작다고 답하는 가짜 읽기."""
        seen.append(round(dpi))
        assert len(seen) < 4
        words = [photo.Word(0, 0, 40, 10, "작은", (10, 30))]
        return photo.Sheet(gray.shape[1], gray.shape[0], [photo.OcrLine(10, "작은", 1, words)], 0, Art(), None, 0)

    monkeypatch.setattr(photo, "read", read)
    for size, dpis in (((595, 842), [200, 300]), ((620, 1800), [200, 240]), ((1684, 2384), [181])):
        page = pdf().page(*size).p
        assert scan.read(page, page.rect, True).lines and seen == dpis
        seen.clear()


def test_흑백으로_저장한_스캔본도_읽는다(pdf):
    """팩스처럼 점마다 1비트인 사진은 PDF에 '그림'이 아니라 '도장(image mask)'으로 들어 있기도 하다."""
    q = pdf().page().lines(72, 120, ["흑백으로 스캔한 문서이다.", "글자가 도장처럼 찍혀 있다."], 15, 30)
    pix = q.p.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
    white = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width] > 128
    q.doc.delete_page(0)
    q.p = q.doc.new_page()
    q.p.insert_image(q.p.rect, pixmap=pix)
    xref = q.p.get_images()[0][0]
    q.doc.update_object(xref, "<</Type/XObject/Subtype/Image/ImageMask true/BitsPerComponent 1"
                              f"/Width {pix.width}/Height {pix.height}>>")
    q.doc.update_stream(xref, np.packbits(white, axis=1).tobytes())
    res, paras, _ = convert_text(q.save())
    assert res.ocr_pages == 1 and "흑백으로 스캔한 문서이다." in paras


def test_조금_기운_스캔본은_바로잡고_읽는다(pdf):
    q = pdf().page().lines(72, 80, ["아래 표를 참고하여 신청서를 작성한 다음 담당 부서에 내야 한다."] * 4, 13, 24)
    q.grid([72, 202, 332, 462], [180, 215, 250, 285],
           [["품목", "수량", "단가"], ["사과", "10상자", "35,000원"], ["복숭아", "20상자", "42,500원"]], 13)
    pix = q.p.get_pixmap(matrix=pymupdf.Matrix(200 / 72, 200 / 72).prerotate(3))
    p = pdf("기움.pdf").page()
    p.p.insert_image(p.p.rect, pixmap=pix)
    t = tables(p.save())
    assert len(t) == 1 and [c.text for c in t[0].rows[1].cells] == ["사과", "10상자", "35,000원"]


def test_혼자_기운_글줄은_기운_대로_펴서_오려_낸다():
    gray = np.full((200, 400), 255, np.uint8)
    for x in range(400):
        gray[80 + x // 10:90 + x // 10, x] = 0  # 오른쪽으로 갈수록 내려가는 굵은 선
    dark = (photo._crop(gray, Strip(0, 400, 85, 125, 30)) < 128).any(axis=1)
    assert dark.sum() < 0.5 * len(dark)  # 펴지 않고 오리면 선이 그림의 위에서 아래까지 걸친다


def reread(monkeypatch, *answers):
    """글줄마다의 (글, 확률)을 차례로 답하게 하고 읽는다. (읽은 글들, 읽어 달라고 한 (글줄들, 모델)들)"""
    asked = []

    def recognize(gray, strips, model=photo.networks.FORMAL):
        asked.append((strips, model))
        return [[photo.Letter(c, sure, 0) for c in text] for text, sure in answers[len(asked) - 1]]
    monkeypatch.setattr(photo, "_recognize", recognize)
    monkeypatch.setattr(photo, "_fit", lambda gray, strip: strip)
    _, got = photo._read_strips(None, [Strip(0, 100, 20 * i, 20 * i, 10) for i in range(len(answers[0]))])
    return ["".join(l.char for l in letters) for letters in got], asked


def test_헷갈린_줄만_넓게_잘라_다시_읽고_더_확실한_쪽을_쓴다(monkeypatch):
    got, asked = reread(monkeypatch, [("가", .99), ("나", .5), ("다", .5)], [("너", .96), ("더", .3)], [("도", .2)])
    assert got == ["가", "너", "다"]
    assert [(s.left_y, round(s.size, 3)) for s in asked[1][0]] == [(20, 11.5), (40, 11.5)]


def test_그래도_헷갈린_줄은_말투를_배운_모델이_더_확실할_때만_그_답을_쓴다(monkeypatch):
    got, asked = reread(monkeypatch, [("가", .99), ("나", .5), ("다", .5)], [("나", .4), ("다", .4)], [("너", .8), ("더", .3)])
    assert got == ["가", "너", "다"]
    assert [(s.left_y, s.size) for s in asked[2][0]] == [(20, 10), (40, 10)] and asked[2][1] == photo.networks.CASUAL


@pytest.mark.parametrize("read, better, sure, want", [
    ("아크크크", "아ㅋㅋㅋ", .9, "아ㅋㅋㅋ"),  # 처음 모델은 ㅋ을 몰라 '크'라고 자신 있게 읽는다
    ("네TT", "네ㅠㅠ", .9, "네ㅠㅠ"),
    ("아크크크", "아ㅋㅋㅋ", .5, "아크크크"),
    ("HTTP", "HTIP", .9, "HTTP")])
def test_웃음과_울음을_다른_글자로_읽은_줄은_확실해_보여도_다시_본다(monkeypatch, read, better, sure, want):
    got, _ = reread(monkeypatch, [("가", .99), (read, .98)], [], [(better, sure)])
    assert got == ["가", want]


def test_다시_읽은_답은_처음_모델이_믿은_만큼만_믿는다(monkeypatch):
    """새 답이 아무리 확실해도, 무늬를 글자로 읽은 줄이 진짜 글줄로 바뀌면 안 된다."""
    asked = []

    def recognize(gray, strips, model=photo.networks.FORMAL):
        asked.append(model)
        return [[photo.Letter("7", .99 if model == photo.networks.CASUAL else .5, 0)] for _ in strips]
    monkeypatch.setattr(photo, "_recognize", recognize)
    monkeypatch.setattr(photo, "_fit", lambda gray, strip: strip)
    _, (letters,) = photo._read_strips(None, [Strip(0, 100, 20, 20, 10)])
    assert photo.networks.CASUAL in asked and round(letters[0].sure, 3) == .5


def tilted(q, angle, dpi=200):
    """지금 쪽을 조금 돌려 찍은 회색조 사진."""
    pix = q.p.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72).prerotate(angle), colorspace=pymupdf.csGRAY)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]


def test_긴_글줄이_없는_표뿐인_쪽도_선을_보고_기울기를_바로잡는다(pdf):
    xs, ys = [72, 152, 232, 312, 392, 472], list(range(100, 420, 16))
    q = pdf().page().grid(xs, ys, [[str((r * 7 + c * 3) % 10) for c in range(5)] for r in range(len(ys) - 1)], 9)
    for angle in (0.4, -0.7):
        assert abs(find_strips(tilted(q, angle)).slope - np.tan(np.radians(angle))) < 0.0015


def test_본문보다_작은_표_속_숫자도_읽는다(pdf):
    q = pdf().page().lines(72, 80, ["제목처럼 큰 글씨로 적은 안내문이다"] * 6, 21, 34)
    q.grid([72, 172, 272, 372], [300, 325, 350, 375], [["5", "8", "4"], ["6", "3", "9"], ["2", "7", "1"]], 8)
    t, = tables(q.scan().save())
    assert [[c.text for c in r.cells] for r in t.rows] == [["5", "8", "4"], ["6", "3", "9"], ["2", "7", "1"]]


def test_짙은_상자_속의_흰_글씨도_읽는다(pdf):
    q = pdf().page().lines(180, 120, ["짙은 상자의 오른쪽에 놓인 설명 글이다."] * 6, 12, 30)
    q.p.draw_rect((72, 90, 150, 300), color=None, fill=(0.25, 0.25, 0.27))
    for i, s in enumerate(("추진", "분야", "과제")):
        bold(q, 95, 140 + 55 * i, s, 15, color=(1, 1, 1))
    text = " ".join(convert_text(q.scan().save())[1])
    assert all(s in text for s in ("추진", "분야", "과제")) and text.count("설명 글이다") == 6


@pytest.mark.parametrize("dpi", [200, 153.7])  # 쪽에 놓인 사진은 해상도가 딱 떨어지지 않는다
def test_짙은_상자를_뒤집으면_흰_글씨가_검어진다(dpi):
    gray = np.full((400, 400), 240, np.uint8)
    gray[100:180, 100:300] = 60
    gray[130:150, 120:280:4] = 240
    plain = light_boxes(gray, dpi)
    assert plain[140, 120] < 80 and plain[110, 150] > 220 and (plain[:90] == gray[:90]).all()


def test_사진처럼_고르지_않은_짙은_곳은_뒤집지_않는다():
    gray = np.full((400, 400), 240, np.uint8)
    gray[100:300, 100:300] = np.random.default_rng(0).integers(20, 120, (200, 200))
    assert light_boxes(gray, 200) is gray
    gray[100:300, 100:300] = 60  # 글씨가 없는 상자
    assert light_boxes(gray, 200) is gray


def test_한_칸에_바짝_붙여_쓴_두_줄을_한_줄로_읽지_않는다(monkeypatch):
    gray = np.full((100, 200), 255, np.uint8)
    gray[22:46, 20:180:3] = gray[50:74, 20:180:3] = 0  # 두 줄
    line = Strip(10, 190, 48, 48, 60)
    assert [(round(s.middle), 20 < s.size < 40) for s in rows_in(gray, line)] == [(34, True), (62, True)]
    letter = lambda c, sure: [photo.Letter(c, sure, 0)]
    for whole, parts, want in ((.4, (.99, .9), ["위", "래"]), (.99, (.9, .5), ["급"])):  # 큰 글자 하나를 쪼개면 더 흐리게 읽힌다
        monkeypatch.setattr(photo, "_read_strips", lambda gray, strips: (strips, [letter("위", parts[0]), letter("래", parts[1])]))
        assert [l[0].char for l in photo._split_rows(gray, [line], [letter("급", whole)])[1]] == want


@pytest.mark.parametrize("read, want", [
    ([("광", .2), (" ", .8), ("1", 1)], "1"),
    ([("1", 1), ("1", 1), ("원", .3)], "11"),
    ([("다", .4), ("음", 1), ("달", 1), ("에", 1), ("한", 1), ("다", 1)], "다음달에한다"),  # 긴 줄의 흐린 글자는 진짜 글자다
    ([("3", .97), ("쪽", .7)], "3쪽")])
def test_또렷한_짧은_글의_옆에서_잘못_읽은_글자를_뗀다(read, want):
    assert photo._text(photo._trim([photo.Letter(c, sure, 0) for c, sure in read])) == want


@pytest.mark.parametrize("text, sure, want", [("⇨", .99, True), ("(%)", .97, True), ("→", .6, False), ("()", .99, False), ("*#", .99, False)])
def test_혼자_있는_화살표와_단위도_글로_본다(text, sure, want):
    assert bool(photo._believable(photo.OcrLine(12, text, sure, []), 12)) == want


def test_같은_사진은_다시_읽지_않는다():
    blank = np.full((300, 200), 255, np.uint8)
    assert photo.read(blank, True, 200) is photo.read(blank.copy(), True, 200)


def color_scan(pdf, angle=0, paper=(1, 1, 1), shadow=0.0, ruled=(0, 0, 0)):
    """첫 행은 남색에 흰 글자, 둘째 행의 첫 칸은 하늘색인 표를 스캔한 PDF. paper는 종이의 색, shadow는 오른쪽이 그늘진 정도, ruled는 첫 행을 나누는 선의 색."""
    xs, ys = [72, 202, 332, 462], [180, 215, 250, 285]
    q = pdf().page().lines(72, 80, ["아래 표를 참고하여 신청서를 작성한 다음 담당 부서에 내야 한다."] * 4, 13, 24)
    q.p.draw_rect((72, 180, 462, 215), color=None, fill=(0.1, 0.2, 0.4))
    q.p.draw_rect((72, 215, 202, 250), color=None, fill=(0.85, 0.92, 0.97))
    q.grid(xs, ys, [["", "", ""], ["사과", "10상자", "35,000원"], ["복숭아", "20상자", "42,500원"]], 13)
    for x in xs[1:3]:
        q.p.draw_line((x, 181), (x, 214.5), color=ruled, width=1.5)
    for x, s in zip(xs, ("과일 이름", "수량", "단가")):
        q.text(x + 8, 203, s, 13, color=(1, 1, 1))
    pix = q.p.get_pixmap(matrix=pymupdf.Matrix(200 / 72, 200 / 72).prerotate(angle), alpha=False)
    seen = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :3 * pix.width]
    seen = seen.reshape(pix.height, pix.width, 3) * np.array(paper) * np.linspace(1, 1 - shadow, pix.width)[None, :, None]
    p = pdf("컬러.pdf").page()
    p.p.insert_image(p.p.rect, pixmap=pymupdf.Pixmap(pymupdf.csRGB, pix.width, pix.height, seen.astype(np.uint8).tobytes(), False))
    return p.save()


@pytest.mark.parametrize("how", [{}, {"ruled": (1, 1, 1)}, {"angle": 2}, {"paper": (0.95, 0.9, 0.78)}, {"paper": (0.9, 0.88, 0.85), "shadow": 0.3}])
def test_스캔한_표의_칸_색도_옮긴다(pdf, how):
    t, = tables(color_scan(pdf, **how))
    shades = [[fill(c) for c in r.cells] for r in t.rows]
    near = lambda a, b: a and all(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) < 16 for i in (0, 2, 4))
    assert all(near(s, "1A3366") for s in shades[0]) and near(shades[1][0], "D9EBF7")
    assert shades[1][1:] + shades[2] == [None] * 5  # 누렇거나 그늘진 종이는 칸의 색이 아니다
    assert [c.text for c in t.rows[0].cells] == ["과일 이름", "수량", "단가"]
    assert {str(c.paragraphs[0].runs[0].font.color.rgb) for c in t.rows[0].cells} == {"FFFFFF"}


def test_스캔한_짙은_로고를_표로_보지_않는다(pdf):
    q = pdf().page().lines(72, 80, ["표가 없는 문서를 스캔하였다. 아래에는 짙은 로고가 있다."] * 5, 13, 24)
    q.p.draw_rect((440, 740, 530, 768), width=2)
    q.p.draw_rect((490, 740, 530, 768), color=None, fill=(0, 0, 0))
    q.text(446, 760, "OPEN", 14).text(496, 760, "공공", 13, color=(1, 1, 1))
    assert not convert(q.scan().save()).tables
