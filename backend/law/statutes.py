"""수집 대상 법령의 정의와 이름·조문번호·출처 URL의 표기."""

import re

ACT = "주택임대차보호법"
DECREE = "주택임대차보호법 시행령"
CIVIL = "민법"
# 결과를 정렬할 때 쓰는 순서다.
LAWS = (ACT, DECREE, CIVIL)
CIVIL_FIRST, CIVIL_LAST = 618, 654

_ARTICLE = re.compile(r"제([1-9]\d*)조(?:의([1-9]\d*))?")
_NAMES = {name.replace(" ", ""): name for name in LAWS} | {"주임법": ACT}


def normalize_law_name(name: str) -> str | None:
    """띄어쓰기를 무시하고 수집 대상의 법령명을 돌려준다."""
    return _NAMES.get("".join(name.split()))


def parse_article_number(value: str) -> tuple[int, int] | None:
    """`제3조의2`를 (3, 2)로 바꾼다. 가지번호가 없으면 0이다."""
    match = _ARTICLE.fullmatch("".join(value.split()))
    return (int(match[1]), int(match[2] or 0)) if match else None


def article_label(number: int, branch: int = 0) -> str:
    return f"제{number}조" + (f"의{branch}" if branch else "")


def source_url(law_name: str, article_number: str = "") -> str:
    url = f"https://www.law.go.kr/법령/{law_name.replace(' ', '')}"
    return f"{url}/{article_number}" if article_number else url
