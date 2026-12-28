"""금액과 날짜 표기를 값으로 바꾼다."""

import re
from datetime import date

_DATE = (
    r"(?<!\d)\d{4}(?:\s{0,3}년\s{0,3}\d{1,2}\s{0,3}월\s{0,3}\d{1,2}\s{0,3}일"
    r"|\s{0,3}[.\-]\s{0,3}\d{1,2}\s{0,3}[.\-]\s{0,3}\d{1,2}(?!\d)\.?)"
)


_AMOUNT_CHAR = r"[\d일이삼사오육칠팔구십백천만억조,]"


# 문자와 사이 공백이 겹치지 않아 반복해도 되돌아가지 않는다.
_AMOUNT = re.compile(
    rf"[₩￦]?[^\S\n]{{0,3}}{_AMOUNT_CHAR}(?:[ ]?{_AMOUNT_CHAR}){{0,30000}}+"
)


_MAX_AMOUNT = 10**12


_MAX_AMOUNT_CHARS = 30


_HANGUL_DIGITS = {
    char: str(number) for number, char in enumerate("일이삼사오육칠팔구", 1)
}


_SMALL_UNITS = {"십": 10, "백": 100, "천": 1000}


_BIG_UNITS = {"만": 10**4, "억": 10**8, "조": 10**12}


def _dates(text: str) -> list[date | None]:
    """글에서 날짜를 모두 찾는다. 없는 날짜는 None으로 둔다."""
    return [_to_date(match) for match in re.findall(_DATE, text)]


def _to_date(text: str) -> date | None:
    """날짜 표기를 date로 바꾼다."""
    try:
        return date(*map(int, re.findall(r"\d+", text)))
    except ValueError:
        return None


def _amounts(text: str) -> list[int | None]:
    """글에서 금액을 모두 찾는다. 금액 모양이 아닌 숫자는 버린다."""
    if text.startswith("없음"):
        return [0]
    values = []
    for match in _AMOUNT.finditer(text):
        token = match.group().strip()
        # '매월 25일' 같은 숫자를 금액으로 보지 않는다.
        if not (
            token.startswith(("₩", "￦"))
            or text[match.end() :].lstrip().startswith("원")
            or "," in token.rstrip(",")
            or token.endswith(("만", "억"))
            or token == text
        ):
            continue
        number = token.lstrip("₩￦ ").replace(",", "").replace(" ", "")
        if len(number) > _MAX_AMOUNT_CHARS:
            values.append(None)
        elif number:
            value = _to_number(number)
            values.append(value if value < _MAX_AMOUNT else None)
    return values


def _to_number(text: str) -> int:
    """숫자와 한글 단위가 섞인 금액을 정수로 바꾼다."""
    total = section = 0
    digits = ""
    for char in text:
        if char in _SMALL_UNITS:
            section += int(digits or 1) * _SMALL_UNITS[char]
            digits = ""
        elif char in _BIG_UNITS:
            section += int(digits or 0)
            total += (section or 1) * _BIG_UNITS[char]
            section, digits = 0, ""
        else:
            digits += _HANGUL_DIGITS.get(char, char)
    return total + section + int(digits or 0)
