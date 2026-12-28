"""본문의 조문·항·호·목·판례 표기를 찾아 검증된 조문과 대조한다. DB를 모른다."""

import re
import unicodedata

from backend.law import statutes
from backend.law.schemas import TextIssue

_DOTS = str.maketrans("ㆍ・", "··")
# NFKC가 `①`을 `1`로 바꾸면 항 표시를 번호와 구별할 수 없어 그대로 둔다.
_CIRCLED = r"\u2460-\u249b\u3251-\u325f\u32b1-\u32bf"
_KEEP = re.compile(f"([{_CIRCLED}])")
_PARAGRAPH_LINE = re.compile(r"^[ \t]*([①-⑳㉑-㉟㊱-㊿])", re.MULTILINE)

_NAMES = sorted(
    [name.replace(" ", "") for name in statutes.LAWS] + ["주임법"],
    key=len,
    reverse=True,
)
# 숫자는 덩어리의 첫 글자에서만, 쉼표와 점까지 통째로 읽는다.
_NUM = r"(?<!\d)(?<!\d[,.])\d++(?:[,.]\d++)*+"
_ARTICLE = (
    rf"(?:(?P<je>제 ?)?(?P<num>{_NUM})"
    r"|(?<![가-힣])제 ?(?P<word>[일이삼사오육칠팔구십백천]{1,10}+))"
    rf" ?조(?: ?의 ?(?P<branch>{_NUM}))?"
)
# 띄어쓰기는 한 칸으로 줄인 뒤라 ` ?`면 된다.
_TOKEN = re.compile(
    r"(?:(?:(?P<law>"
    + "|".join(" ?".join(name) for name in _NAMES)
    + r")(?: ?」)?|(?P<contract>계약서|계약|특약사항|특약))(?: ?[의상])? ?)?"
    + rf"(?:{_ARTICLE}|제 ?(?P<para>{_NUM}) ?항)"
)
_SUB = (
    rf"(?:(?:제 ?)?(?P<para>{_NUM}) ?항(?!목)"
    rf"|(?P<item>(?:제 ?)?{_NUM} ?호"
    r"|(?:제 ?)?[가나다라마바사아자차카타파하] ?목(?![적록표])))"
)
_ATTACHED = re.compile(rf"(?: ?의)? ?{_SUB}")
_LINK = r" ?(?:,|·|및|와|과|또는) ?"
_LINKED_SUB = re.compile(_LINK + _SUB)
_LINKED_ARTICLE = re.compile(_LINK + _ARTICLE)
# 조문 뒤에 이어져 번호를 일부만 읽게 되는 표기.
_TRAILING = re.compile(rf" ?의 ?\d| ?- ?\d| ?[{_CIRCLED}]")
_VALID = re.compile(r"[1-9]\d{0,3}")
_AMOUNT = re.compile(
    r"(?: ?\d{1,4}(?:,\d{3}){0,3}[십백천]?[억만]){0,3} ?원(?![칙상인래문본])"
)
# 법령명 앞에 있으면 다른 법령이 되는 말.
_MODIFIER = re.compile(
    r"(?<![가-힣A-Za-z])\(?"
    r"(?:구|옛|종전|개정 ?전|(?:독일|일본|프랑스|스위스|중국|대만|북한)(?: ?의)?)"
    r"\)? ?「?$"
)
_CASE = re.compile(
    r"(?<!\d)(?:\d\d){1,2}"
    r"(?:가단|가합|가소|나|다|라|마|카단|카합|고단|고합|고정|노|도|모|구단|구합|누|두"
    r"|헌가|헌나|헌다|헌라|헌마|헌바)\d"
)


def unify_dots(value: str) -> str:
    return value.translate(_DOTS)


def paragraph_numbers(article_text: str) -> set[int]:
    """원문에서 줄 맨 앞의 `①`, `②` …를 항 번호로 읽는다."""
    return {
        int(unicodedata.numeric(mark)) for mark in _PARAGRAPH_LINE.findall(article_text)
    }


def _normalize(text: str) -> str:
    """찾기 위한 사본을 만든다."""
    parts = _KEEP.split(unify_dots(text))
    parts[::2] = [unicodedata.normalize("NFKC", part) for part in parts[::2]]
    text = unify_dots("".join(parts))
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return " ".join(text.split())


def _source(text: str, token: re.Match[str]) -> str | None:
    """바로 앞에 적힌 법령명. 다른 법령이거나 없으면 `None`이다."""
    if token["law"] is None:
        return None
    start = token.start("law")
    if text[max(0, start - 1) : start].isalpha():
        return None
    if _MODIFIER.search(text, max(0, start - 15), start):
        return None
    return statutes.normalize_law_name(token["law"])


def find_text_issues(
    text: str, verified: dict[tuple[str, int, int], set[int]]
) -> list[TextIssue]:
    """`verified`는 검증된 조문마다 원문에 있는 항 번호다."""
    text = _normalize(text)
    issues: set[TextIssue] = set()
    if _CASE.search(text):
        issues.add(TextIssue.CASE_NUMBER)

    position = 0
    while token := _TOKEN.search(text, position):
        position = token.end()
        contract = token["contract"] is not None
        law_name = _source(text, token)
        if (
            token["num"]
            and not (token["law"] or contract or token["je"])
            and _AMOUNT.match(text, position)
        ):
            continue
        # 조문 없이 항부터 적혔으면 어느 조문의 항인지 알 수 없다.
        if token["para"] and not contract:
            issues.add(TextIssue.UNKNOWN_SOURCE)

        unit, paragraphs = token, None
        while unit:
            found = unit.groupdict()
            if found.get("num") or found.get("word"):
                paragraphs = None
                if not contract:
                    numbers = (found["num"], found["branch"] or "1")
                    if (
                        law_name is None
                        or found["word"]
                        or not all(_VALID.fullmatch(n) for n in numbers)
                        or _TRAILING.match(text, position)
                    ):
                        issues.add(TextIssue.UNKNOWN_SOURCE)
                    else:
                        key = law_name, int(found["num"]), int(found["branch"] or 0)
                        paragraphs = verified.get(key)
                        if paragraphs is None:
                            issues.add(TextIssue.UNVERIFIED_ARTICLE)
            elif found.get("item"):
                if not contract:
                    issues.add(TextIssue.UNVERIFIABLE_ITEM)
            elif not contract:
                number = found["para"]
                if not _VALID.fullmatch(number):
                    issues.add(TextIssue.UNKNOWN_SOURCE)
                elif paragraphs is not None and int(number) not in paragraphs:
                    issues.add(TextIssue.PARAGRAPH_NOT_FOUND)

            unit = (
                _ATTACHED.match(text, position)
                or _LINKED_SUB.match(text, position)
                or _LINKED_ARTICLE.match(text, position)
            )
            if unit:
                # 이어 읽은 `3조 원`도 금액이다.
                amount = unit.groupdict()
                if (
                    amount.get("num")
                    and not amount["je"]
                    and _AMOUNT.match(text, unit.end())
                ):
                    break
                position = unit.end()
    return [issue for issue in TextIssue if issue in issues]
