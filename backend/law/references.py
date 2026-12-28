"""질문에서 수집 대상 법령의 이름과 조문번호를 찾는다."""

import re

from backend.law import statutes

_NAMES = sorted(
    [name.replace(" ", "") for name in statutes.LAWS] + ["주임법"],
    key=len,
    reverse=True,
)
_NUMBER = r"(?:제\s*)?([1-9]\d*)\s*조(?:\s*의\s*([1-9]\d*))?"
# 앞에 한글이 붙으면 `난민법`처럼 다른 법령의 이름이다.
_FIRST = re.compile(
    r"(?<![가-힣])("
    + "|".join(r"\s*".join(name) for name in _NAMES)
    + r")(?:\s*」)?(?:\s*[의상])?\s*"
    + _NUMBER
)
# 항·호를 건너뛰고 쉼표, 가운뎃점, `및`으로 이어진 조문번호.
_NEXT = re.compile(r"(?:\s*제\s*\d+\s*[항호목])*\s*(?:,|·|ㆍ|및)\s*" + _NUMBER)


def find_references(query: str) -> list[tuple[str, int, int]]:
    """(법령명, 조, 가지번호)를 적힌 순서대로 한 번씩 돌려준다."""
    found: dict[tuple[str, int, int], None] = {}
    for first in _FIRST.finditer(query):
        law_name = statutes.normalize_law_name(first[1])
        match, number, branch = first, first[2], first[3]
        while match:
            found[law_name, int(number), int(branch or 0)] = None
            match = _NEXT.match(query, match.end())
            if match:
                number, branch = match[1], match[2]
    return list(found)
