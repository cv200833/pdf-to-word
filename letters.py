"""글자 한 자, 글 한 토막을 다루는 작은 도구."""
import re
import unicodedata
from functools import lru_cache

_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x84\x86-\x9f\ud800-\udfff\ufffe\uffff\u200b\ufeff]")
_SYMBOLS = str.maketrans({  # Wingdings 등 기호 글꼴의 글자를 어디서나 보이는 기호로
    "\uf000": "", "\uf028": "☎", "\uf02a": "✉", "\uf02d": "-", "\uf046": "☞", "\uf04a": "☺",
    "\uf06c": "●", "\uf06d": "○", "\uf06e": "■", "\uf06f": "□", "\uf070": "□", "\uf071": "□", "\uf072": "□",
    "\uf075": "◆", "\uf076": "❖", "\uf077": "◆", "\uf09e": "·", "\uf09f": "•", "\uf0a0": "▪", "\uf0a1": "○",
    "\uf0a2": "○", "\uf0a4": "◎", "\uf0a7": "▪", "\uf0a8": "□", "\uf0ab": "★", "\uf0b7": "•", "\uf0d8": "▶",
    "\uf0dc": "▶", "\uf0df": "←", "\uf0e0": "→", "\uf0e1": "↑", "\uf0e2": "↓", "\uf0e8": "➔", "\uf0ef": "⇦",
    "\uf0f0": "⇨", "\uf0fb": "✗", "\uf0fc": "✓", "\uf0fd": "☒", "\uf0fe": "☑",
    **{chr(0xF081 + i): chr(0x2460 + i) for i in range(10)}, **{chr(0xF08C + i): chr(0x2776 + i) for i in range(10)},
    # 한글(HWP)의 네모 숫자와 겹낫표
    **{chr(0xF02B1 + i): chr(0x2460 + i) for i in range(10)}, "\U000f0854": "『", "\U000f0855": "』"})


def solid(s):
    """빈칸을 모두 뺀 글."""
    return "".join(s.split())


def is_hangul(c):
    return "가" <= c <= "힣"


def is_cjk(c):
    """일본 글자나 한자인가."""
    return "\u3040" <= c <= "\u30ff" or "\u4e00" <= c <= "\u9fff"


def symbols(s):
    return s.translate(_SYMBOLS)


def clean(s):
    """워드에 넣을 수 있는 글로. 워드가 못 여는 글자를 지우고 풀린 자모를 합친다."""
    return unicodedata.normalize("NFC", _BAD_XML.sub("", symbols(s)).replace("\u00a0", " "))


@lru_cache(8192)
def is_blank(c):
    """워드에 넣으면 아무것도 보이지 않을 글자인가. 빈칸뿐 아니라 지워질 제어문자와 너비 없는 빈칸도 그렇다."""
    return not clean(c).strip()


def from_wingdings(c):
    """기호 글꼴의 글자가 'm'이나 'à'처럼 보통 글자로 저장되어 있으면 기호 자리로 옮긴다."""
    try:
        code = ord(c) if ord(c) < 0x100 else c.encode("cp1252")[0]
    except UnicodeEncodeError:
        return c
    return chr(0xF000 + code) if code > 0x20 and 0xF000 + code in _SYMBOLS else c


def is_garbled(text):
    """글꼴 정보가 없어 엉뚱한 글자로 나오는 PDF인가."""
    s = solid(text)
    bad = sum(c == "\ufffd" or 0xE000 <= ord(c) <= 0xF8FF for c in s)
    return bad > 0.3 * len(s)
