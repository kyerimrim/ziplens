"""법령 조문 검색과 조회. 질문은 저장하지 않고 로그에도 남기지 않는다."""

import logging
from collections.abc import Callable

import numpy as np

from backend.core.config import settings
from backend.core.exceptions import BadRequestException, ServiceUnavailableException
from backend.law import embedding, statutes
from backend.law.references import find_references
from backend.law.repository import LawRepository
from backend.law.schemas import (
    LawArticle,
    LawData,
    LawSearchHit,
    LawSearchRequest,
    LawSearchResult,
    LawStatus,
    StoredArticle,
)

logger = logging.getLogger(__name__)

MAX_QUERY = 2000
MAX_TOP_K = 20
NOT_READY = "법령 자료가 준비되지 않았습니다."
UNAVAILABLE = "법령 검색을 일시적으로 이용할 수 없습니다."


def _guard[T](work: Callable[[], T]) -> T:
    """모델과 DB의 실패를 E3·E4로 바꾼다."""
    try:
        return work()
    except Exception as error:  # noqa: BLE001
        # 원래 예외에는 질문이 담길 수 있어 종류만 남기고 연결을 끊는다.
        logger.error("법령 검색 실패: %s", type(error).__name__)
        raise ServiceUnavailableException(UNAVAILABLE) from None


def _require_laws(data: LawData) -> None:
    if {law.law_name for law in data.laws} != set(statutes.LAWS):
        raise ServiceUnavailableException(NOT_READY)


def _key(article: StoredArticle) -> tuple[str, int, int]:
    return article.law_name, article.article_no, article.branch_no


def _order(article: StoredArticle) -> tuple[int, int, int]:
    law = statutes.LAWS.index(article.law_name)
    return law, article.article_no, article.branch_no


def _article(data: LawData, stored: StoredArticle) -> LawArticle:
    law = next(law for law in data.laws if law.law_name == stored.law_name)
    number = statutes.article_label(stored.article_no, stored.branch_no)
    return LawArticle(
        law_name=stored.law_name,
        article_number=number,
        title=stored.title,
        text=stored.text,
        effective_date=law.effective_date,
        collected_at=law.collected_at,
        source_url=statutes.source_url(stored.law_name, number),
    )


def _similar(
    vector: list[float], articles: list[StoredArticle]
) -> list[tuple[float, StoredArticle]]:
    """임계값 이상인 조문을 코사인 유사도가 높은 순서로 돌려준다."""
    matrix = np.array([a.embedding for a in articles], dtype=np.float64)
    query = np.array(vector, dtype=np.float64)
    scores = matrix @ query / (np.linalg.norm(matrix, axis=1) * np.linalg.norm(query))
    found = [
        (float(score), article)
        for score, article in zip(scores, articles, strict=True)
        if score >= settings.LAW_MIN_SIMILARITY
    ]
    return sorted(found, key=lambda pair: (-pair[0], _order(pair[1])))


def search_laws(request: LawSearchRequest) -> LawSearchResult:
    """질문에 적힌 조문을 먼저 담고 남은 자리를 뜻이 비슷한 조문으로 채운다."""
    query = request.query.strip()
    top_k = settings.LAW_TOP_K if request.top_k is None else request.top_k
    if not 1 <= len(query) <= MAX_QUERY:
        raise BadRequestException(f"질문은 1~{MAX_QUERY}자여야 합니다.")
    if not 1 <= top_k <= MAX_TOP_K:
        raise BadRequestException(f"결과 수는 1~{MAX_TOP_K}개여야 합니다.")

    model = _guard(embedding.get_model)
    # 추론하는 동안 DB 연결을 잡아 두지 않도록 먼저 임베딩한다.
    vector = _guard(lambda: embedding.embed_checked(model, [query])[0])
    data = _guard(lambda: LawRepository().read())
    _require_laws(data)
    if any(
        (a.model_id, a.dimension, len(a.embedding))
        != (model.model_id, model.dimension, model.dimension)
        for a in data.articles
    ):
        raise ServiceUnavailableException(NOT_READY)

    stored = {_key(a): a for a in data.articles}
    hits: dict[tuple[str, int, int], LawSearchHit] = {}
    missing = []
    for law_name, number, branch in find_references(query):
        article = stored.get((law_name, number, branch))
        if article is None:
            missing.append(f"{law_name} {statutes.article_label(number, branch)}")
        else:
            hits[_key(article)] = LawSearchHit(
                article=_article(data, article), match_type="direct"
            )
    for score, article in _similar(vector, data.articles):
        if len(hits) >= top_k:
            break
        if _key(article) not in hits:
            hits[_key(article)] = LawSearchHit(
                article=_article(data, article),
                match_type="semantic",
                similarity=score,
            )
    return LawSearchResult(hits=list(hits.values())[:top_k], missing_references=missing)


def find_article(law_name: str, article_number: str) -> LawArticle | None:
    """법령명과 조문번호가 모두 같은 조문 하나. 모델을 쓰지 않는다."""
    parsed = statutes.parse_article_number(article_number)
    if not law_name.strip() or parsed is None:
        raise BadRequestException(
            "법령명과 '제3조', '제3조의2' 형식의 조문번호가 필요합니다."
        )
    data = _guard(lambda: LawRepository().read())
    _require_laws(data)
    key = (statutes.normalize_law_name(law_name), *parsed)
    found = next((a for a in data.articles if _key(a) == key), None)
    return None if found is None else _article(data, found)


def get_law_statuses() -> list[LawStatus]:
    data = _guard(lambda: LawRepository().read())
    return sorted(data.laws, key=lambda law: statutes.LAWS.index(law.law_name))
