"""LAW-01의 입출력 모델."""

from datetime import date
from typing import Literal

from pydantic import BaseModel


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
