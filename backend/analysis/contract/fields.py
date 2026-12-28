"""소재지, 금액, 날짜를 추출한다."""

import re
from bisect import bisect_right
from collections.abc import Callable
from itertools import accumulate

from backend.analysis.common import (
    _address,
    _follows,
    _Found,
    _Line,
    _spaced,
)
from backend.analysis.values import _DATE, _to_date

_LABEL_WORDS = (
    "소재지",
    "토지",
    "건물",
    "임차할 부분",
    "임대할 부분",
    "보증금",
    "계약금",
    "중도금",
    "잔금",
    "차임",
    "월세",
    "관리비",
    "특약사항",
    "임대인",
    "임차인",
    "대리인",
    "성명",
    "주소",
    "주민등록번호",
    "전화",
    "계약일",
    "임대차기간",
    "존속기간",
)


def _label(*words: str) -> re.Pattern[str]:
    """줄 처음이나 구분 기호·넓은 공백 뒤에 있고 조사가 붙지 않은 라벨을 찾는다."""
    start = (
        r"(?:^[^\S\n]{0,20}(?:(?:[-•*]|\d{1,2}[.)]|[①-⑳])[^\S\n]{0,3})?"
        r"|(?<=[:：|\]·,\t/])[^\S\n]{0,10}|(?<=\s\s))"
    )
    body = "|".join(map(_spaced, words))
    # 라벨 바로 뒤의 괄호('차임(월세)')는 라벨의 일부로 본다.
    return re.compile(
        rf"{start}(?:{body})(?![가-힣])(?:[^\S\n]{{0,3}}\([^()\n]{{0,30}}\))?"
    )


_ANY_LABEL = _label(*_LABEL_WORDS)


_DEPOSIT = _label("보증금")


_RENT = _label("차임", "월세")


_ADDRESS = _label("소재지")


_LEASED_PART = _label("임차할 부분", "임대할 부분")


_CONTRACT_DATE = _label("계약일")


_UNIT = re.compile(r"(?<![A-Za-z\d])[A-Za-z]?\d{1,5}[^\S\n]{0,3}[동층호](?![가-힣])")


_PERIODS = (
    re.compile(rf"({_DATE})\s{{0,10}}부터\s{{0,10}}({_DATE})\s{{0,10}}까지"),
    re.compile(
        rf"({_DATE})\s{{0,10}}까지[^\d\x00]{{0,80}}?인도일(?:로)?\s{{0,3}}부터"
        rf"\s{{0,10}}({_DATE})\s{{0,10}}까지"
    ),
)


# 금액 칸을 비워 둔 인쇄 문구
_BLANK_AMOUNT = re.compile(r"(?:[₩￦금金()_\-.,:|]|\s)*(?:원|$)")


_VALUE_SEPARATOR = re.compile(r"[^\S\n]{0,10}[:：|]|[^\S\n]{2}")


_SENTENCE_END = re.compile(r"[다요.]$")


def _property_addresses(lines: list[_Line]) -> list[_Found]:
    """소재지에, 임차할 부분에만 있는 동·층·호를 붙인다."""
    parts = _labeled(lines, _LEASED_PART, lambda text: _UNIT.findall(text))
    found = []
    for address in _labeled(lines, _ADDRESS, _address):
        value = address.value
        if value is None:
            found.append(address)
            continue
        known = {"".join(unit.split()) for unit in _UNIT.findall(value)}
        added = [p for p in parts if "".join(p.value.split()) not in known]
        value = " ".join([value, *dict.fromkeys(p.value for p in added)])
        sources = [line for p in added for line in p.lines]
        found.append(_Found(value, tuple(dict.fromkeys([*address.lines, *sources]))))
    return found


def _periods(lines: list[_Line]) -> tuple[list[_Found], list[_Found]]:
    """'A부터 B까지' 형태의 기간에서 시작일과 종료일을 찾는다."""
    # \x00은 패턴의 공백에 맞지 않아 읽지 못한 페이지를 넘는 기간을 막는다.
    text = "\n".join(
        ("\x00" if n and line.block != lines[n - 1].block else "") + line.text
        for n, line in enumerate(lines)
    )
    # 줄마다의 시작 위치. 날짜가 있던 줄을 찾는 데 쓴다.
    starts = list(accumulate((len(t) + 1 for t in text.split("\n")), initial=0))
    found: tuple[list[_Found], list[_Found]] = ([], [])
    for pattern in _PERIODS:
        for match in pattern.finditer(text):
            for group, result in enumerate(found, 1):
                first = bisect_right(starts, match.start(group)) - 1
                last = bisect_right(starts, match.end(group) - 1) - 1
                value = _to_date(match.group(group))
                result.append(_Found(value, tuple(lines[first : last + 1])))
    return found


def _labeled[T](
    lines: list[_Line],
    label: re.Pattern[str],
    parse: Callable[[str], list[T | None]],
    is_wrong: Callable[[str, bool], bool] | None = None,
) -> list[_Found]:
    """라벨 뒤의 같은 줄, 없으면 다음 2줄에서 값을 찾는다.

    값을 하나도 찾지 못했을 때만 is_wrong에 맞는 글을 형식 오류로 돌려준다.
    """
    found = []
    wrong = []
    for index, line in enumerate(lines):
        for match in label.finditer(line.text):
            rest = line.text[match.end() :]
            separated = bool(_VALUE_SEPARATOR.match(rest))
            candidate = None
            blank = False
            for offset in range(3):
                if offset:
                    if not _follows(lines, index, offset):
                        break
                    rest = lines[index + offset].text
                next_label = _ANY_LABEL.search(rest)
                part = rest[: next_label.start()] if next_label else rest
                text = part.strip(" \t:：|")
                source = tuple(lines[index : index + offset + 1])
                if values := parse(text):
                    found += [_Found(value, source) for value in values]
                    candidate = None
                    break
                if is_wrong and text and candidate is None and not blank:
                    # 빈 칸이 인쇄돼 있으면 뒤의 글은 이 라벨의 값이 아니다.
                    blank = bool(_BLANK_AMOUNT.match(text))
                    if not blank and is_wrong(text, separated and not offset):
                        candidate = _Found(None, source)
                if next_label:
                    break
            if candidate:
                wrong.append(candidate)
    return found or wrong


def _is_wrong_amount(text: str, separated: bool) -> bool:
    """금액으로 바꾸지 못한 글이 조항 문장이 아니라 적어 넣은 값인지 본다."""
    if separated:
        return not _SENTENCE_END.search(text)
    words = text.removeprefix("금").split()
    return len(words) == 1 and not _SENTENCE_END.search(words[0])
