"""법령 기능의 입출력 모델."""

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict


class LawSearchRequest(BaseModel):
    # 길이와 범위는 service가 검사한다. 여기서 막으면 E1의 예외가 되지 않는다.
    query: str
    top_k: int | None = None


class LawArticle(BaseModel):
    law_name: str
    article_number: str
    title: str
    text: str
    effective_date: date
    collected_at: date
    source_url: str


class LawSearchHit(BaseModel):
    article: LawArticle
    match_type: Literal["direct", "semantic"]
    similarity: float | None = None


class LawSearchResult(BaseModel):
    hits: list[LawSearchHit]
    missing_references: list[str]


class LawStatus(BaseModel):
    law_name: str
    effective_date: date
    collected_at: date
    source_url: str
    article_count: int


class StoredArticle(BaseModel):
    """DB에 두는 조문 하나. 가지번호가 없으면 0이다."""

    law_name: str
    article_no: int
    branch_no: int
    title: str
    text: str
    model_id: str
    dimension: int
    embedding: list[float]


class LawData(BaseModel):
    """한 시점의 저장 자료 전체."""

    laws: list[LawStatus]
    articles: list[StoredArticle]


class Citation(BaseModel):
    """LLM이 낸 인용 하나."""

    # LLM 출력이 오류 문자열에 남지 않게 한다.
    model_config = ConfigDict(hide_input_in_errors=True)

    law_name: str
    article_number: str
    quote: str


class CitationRequest(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    citations: list[Citation]
    text: str
    evidence: list[LawArticle]


class CitationStatus(StrEnum):
    VERIFIED = "VERIFIED"
    INVALID_FORMAT = "INVALID_FORMAT"
    NOT_IN_EVIDENCE = "NOT_IN_EVIDENCE"
    NOT_FOUND = "NOT_FOUND"
    EVIDENCE_MISMATCH = "EVIDENCE_MISMATCH"
    QUOTE_MISMATCH = "QUOTE_MISMATCH"


class TextIssue(StrEnum):
    """정의한 순서가 결과에 담는 순서다."""

    UNVERIFIED_ARTICLE = "UNVERIFIED_ARTICLE"
    UNKNOWN_SOURCE = "UNKNOWN_SOURCE"
    PARAGRAPH_NOT_FOUND = "PARAGRAPH_NOT_FOUND"
    UNVERIFIABLE_ITEM = "UNVERIFIABLE_ITEM"
    CASE_NUMBER = "CASE_NUMBER"


class CitationCheck(BaseModel):
    status: CitationStatus
    article: LawArticle | None = None


class CitationResult(BaseModel):
    checks: list[CitationCheck]
    text_issues: list[TextIssue]
