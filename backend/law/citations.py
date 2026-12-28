"""LLM이 낸 인용과 본문을 근거 조문과 대조한다. 입력은 저장하거나 남기지 않는다."""

import re

from backend.core.exceptions import BadRequestException
from backend.law import service, statutes
from backend.law.citation_text import find_text_issues, paragraph_numbers, unify_dots
from backend.law.schemas import (
    Citation,
    CitationCheck,
    CitationRequest,
    CitationResult,
    CitationStatus,
    LawArticle,
)

MAX_TEXT = 20_000
MAX_CITATIONS = 100
MAX_EVIDENCE = 20
MAX_QUOTE = 10_000
MAX_LAW_NAME = 200
MAX_ARTICLE_NUMBER = 50
MIN_QUOTE = 10

# 다음 `<`나 `>`에서 멈춰 긴 입력에서도 다시 읽지 않는다.
_REVISION = re.compile(r"<(?:개정|신설)[^<>]*>")
_HANJA = re.compile(r"\([㐀-䶿一-鿿豈-﫿]+\)")

Key = tuple[str, int, int]


def _check_limits(request: CitationRequest) -> None:
    sizes = [
        ("text", len(request.text), MAX_TEXT),
        ("citations", len(request.citations), MAX_CITATIONS),
        ("evidence", len(request.evidence), MAX_EVIDENCE),
    ]
    for citation in request.citations:
        sizes += [
            ("quote", len(citation.quote), MAX_QUOTE),
            ("law_name", len(citation.law_name), MAX_LAW_NAME),
            ("article_number", len(citation.article_number), MAX_ARTICLE_NUMBER),
        ]
    for name, size, limit in sizes:
        if size > limit:
            raise BadRequestException(f"{name}의 상한({limit})을 넘었습니다.")


def _clean(value: str) -> str:
    """구절 대조에서 무시하는 표기를 지운다."""
    value = unify_dots("".join(value.split()))
    return _HANJA.sub("", _REVISION.sub("", value))


def _quoted(quote: str, article: LawArticle) -> bool:
    heading = _clean(f"{article.article_number}({article.title})")
    cleaned = _clean(quote)
    body = _clean(article.text).removeprefix(heading)
    return len(cleaned) >= MIN_QUOTE and cleaned in body


def _check(
    citation: Citation,
    evidence: list[LawArticle],
    found: dict[Key, LawArticle | None],
) -> tuple[CitationStatus, Key | None]:
    """처음 어긋난 상태를 돌려준다. 조회한 조문은 `found`에 보관한다."""
    number = statutes.parse_article_number(citation.article_number)
    if not citation.law_name.strip() or number is None:
        return CitationStatus.INVALID_FORMAT, None
    law_name = statutes.normalize_law_name(citation.law_name)
    # 수집 대상 밖은 `None`끼리 같다고 보지 않는다.
    same = [
        e
        for e in evidence
        if law_name is not None
        and statutes.normalize_law_name(e.law_name) == law_name
        and statutes.parse_article_number(e.article_number) == number
    ]
    if not same:
        return CitationStatus.NOT_IN_EVIDENCE, None
    key = (law_name, *number)
    if key not in found:
        found[key] = service.find_article(law_name, statutes.article_label(*number))
    article = found[key]
    if article is None:
        return CitationStatus.NOT_FOUND, None
    if any(
        (e.effective_date, e.text) != (article.effective_date, article.text)
        for e in same
    ):
        return CitationStatus.EVIDENCE_MISMATCH, None
    if not _quoted(citation.quote, article):
        return CitationStatus.QUOTE_MISMATCH, None
    return CitationStatus.VERIFIED, key


def verify_citations(request: CitationRequest) -> CitationResult:
    """인용마다 판정하고, 검증된 조문만으로 본문을 확인한다."""
    _check_limits(request)
    found: dict[Key, LawArticle | None] = {}
    checks = []
    verified: dict[Key, set[int]] = {}
    for citation in request.citations:
        status, key = _check(citation, request.evidence, found)
        article = None
        if key is not None:
            article = found[key]
            verified[key] = paragraph_numbers(article.text)
        checks.append(CitationCheck(status=status, article=article))
    return CitationResult(
        checks=checks, text_issues=find_text_issues(request.text, verified)
    )
