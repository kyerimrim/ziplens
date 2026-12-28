"""LLM 설명을 보여 줄 수 있는지 검사한다 (R12, R19). 일부만 가리지 않는다."""

import unicodedata

from backend.analysis.schemas import ContractFields, RegistryFields
from backend.core.exceptions import MaskingFailedException
from backend.document.masking import mask_for_external
from backend.document.review.candidates import current_values
from backend.law import statutes
from backend.law.citation_text import find_text_issues, paragraph_numbers
from backend.law.schemas import (
    Citation,
    CitationResult,
    CitationStatus,
    TextIssue,
)

_BANNED = ("안전", "사기", "확률")
COPY_LENGTH = 30


def _spaceless(value: str) -> str:
    return "".join(unicodedata.normalize("NFKC", value).split())


def _relies_on_verified(
    text: str, citations: list[Citation], result: CitationResult
) -> bool:
    """실패한 인용이 섞여도 설명이 정상 인용에만 근거했는지 확인한다."""
    failed = [
        (citation, check.status)
        for citation, check in zip(citations, result.checks, strict=True)
        if check.status is not CitationStatus.VERIFIED
    ]
    if not failed:
        return not result.text_issues
    if any(status is CitationStatus.INVALID_FORMAT for _, status in failed):
        return False
    # 검증된 조문을 비우고 부르면 설명에 조문이 적혔는지 알 수 있다.
    if TextIssue.UNVERIFIED_ARTICLE not in find_text_issues(text, {}):
        return False
    wrong_quote = {
        (statutes.normalize_law_name(c.law_name), c.article_number.replace(" ", ""))
        for c, status in failed
        if status is CitationStatus.QUOTE_MISMATCH
    }
    verified = {
        (
            check.article.law_name,
            *statutes.parse_article_number(check.article.article_number),
        ): paragraph_numbers(check.article.text)
        for check in result.checks
        if check.status is CitationStatus.VERIFIED
        and (check.article.law_name, check.article.article_number) not in wrong_quote
    }
    return not find_text_issues(text, verified)


def _has_pii(
    text: str, contract: ContractFields | None, registry: RegistryFields | None
) -> bool:
    names, addresses = current_values(contract, registry)
    try:
        return mask_for_external(text, names, addresses) != text
    except MaskingFailedException:
        return True


def _copies(text: str, term: str) -> bool:
    text, term = _spaceless(text), _spaceless(term)
    return any(
        term[start : start + COPY_LENGTH] in text
        for start in range(len(term) - COPY_LENGTH + 1)
    )


def acceptable(
    text: str,
    term: str,
    citations: list[Citation],
    result: CitationResult,
    contract: ContractFields | None,
    registry: RegistryFields | None,
) -> bool:
    return (
        _relies_on_verified(text, citations, result)
        and not any(word in _spaceless(text) for word in _BANNED)
        and not _has_pii(text, contract, registry)
        and not _copies(text, term)
    )
