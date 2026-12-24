"""문단 맨 앞의 목록 기호(•, ▶, - 따위)를 뺀다."""
import re
from dataclasses import replace

# 뒤에 내용이 오는 목록 기호만 뺀다. 내용인 것은 남긴다('※'는 참고 표시라 넣지 않는다)
# 기호를 더할 때는 paragraphs._BULLET(새 문단의 시작)에도 넣는다. 큰 글씨로 쓴 항목이 제목이 되지 않게 하려면 writer._ITEM에도 넣는다
_SYMBOL = re.compile(r"\s*(?:" + "|".join((
    r"[•∙▪◦●◆◇◎★☆▶▷►▸▹◈❖❍❏❑∎⦁➢➤✦\uf000-\uf0ff]\s*",
    r"[·ㆍ・]\s*(?=[^\W\d])",
    r"○(?:\s+|(?=[「『(\"'“‘<\[]))",  # '○○○'은 가린 이름이다
    r"[-–—]\s+(?![\d,.]+\s*%?\s*$|[-–—\s]+$)",  # '-5,000'이나 '- 5.2'는 음수, '- -'는 빈 값이다
    r"[oοㅇ]\s+(?=[가-힣A-Z\d「『(\[<‘“'\"])",
    r"[□■]\s*(?!.*[□■☑☒✓✔])",  # '□ 예 □ 아니오'는 고르는 칸이다
)) + r")(?=[^\s○●□■])")


def without_symbol(text):
    """맨 앞의 목록 기호를 뺀 글."""
    m = _SYMBOL.match(text)
    return text[m.end():] if m else text


def drop_symbol(lines, runs):
    """문단의 Run들에서 맨 앞의 목록 기호를 뺀다. 기호 뒤의 탭도 함께 없앤다. (줄들, Run들)"""
    m = _SYMBOL.match("".join(r.text for r in runs))
    if not m:
        return lines, runs
    if m[0].strip() in ("-", "–", "—") and re.search(r"\s[-–—]\s*$", runs[-1].text):  # '- 부제목 -'
        runs[-1].text = re.sub(r"\s+[-–—]\s*$", "", runs[-1].text)
    left, tabs = m.end(), m[0].count("\t")
    for r in runs:
        cut = min(left, len(r.text))
        r.text, left = r.text[cut:], left - cut
    first = replace(lines[0], tabs=lines[0].tabs[tabs:])
    return [first] + lines[1:], [r for r in runs if r.text]
