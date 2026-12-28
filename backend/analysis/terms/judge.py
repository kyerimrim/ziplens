"""특약 하나의 LLM 판정과 재시도 (R9~R13). 특약과 LLM 입출력은 남기지 않는다."""

import logging
from typing import NamedTuple

from backend.analysis.schemas import LlmTermJudgement, LlmTrace
from backend.analysis.terms import explanation, prompt
from backend.analysis.terms.budget import Articles, Budget
from backend.core.config import settings
from backend.core.exceptions import BadRequestException
from backend.document.review.schemas import AnalysisInput
from backend.law import service
from backend.law.citations import verify_citations
from backend.law.schemas import (
    CitationRequest,
    CitationStatus,
    LawArticle,
    LawSearchRequest,
)
from backend.law.statutes import ACT, CIVIL
from backend.llm import LLMClient, LlmReply

logger = logging.getLogger(__name__)

SEARCH_TOP_K = 5
# 검색이 자주 놓치는 강행규정은 항상 근거에 넣는다.
MANDATORY = ((ACT, "제10조"), (CIVIL, "제652조"))


class Judged(NamedTuple):
    """검증 후 판정."""

    code: str
    articles: tuple | list[LawArticle] = ()
    explanation: str | None = None
    trace: LlmTrace | None = None


def _ask(
    client: LLMClient, content: str, budget: Budget
) -> tuple[LlmReply | None, str | None]:
    """최대 2번 요청한다. 응답을 쓸 수 없으면 코드를 함께 돌려준다."""
    for attempt in (1, 2):
        if not budget.wait_turn():
            return None, "LLM_UNAVAILABLE"
        if budget.expired:
            return None, "TIME_LIMIT"
        remaining = budget.remaining()
        timeout = min(settings.LLM_TIMEOUT_SECONDS, remaining)
        reply = client.complete(prompt.INSTRUCTIONS, content, LlmTermJudgement, timeout)
        if reply.rate_limited:
            budget.block(reply.retry_after or 1.0)
        if reply.failure != "retryable":
            break
        # 남은 전체 시간까지 기다린 호출이 끝나지 않은 것이다.
        if timeout == remaining and budget.remaining() < 0.1:
            return None, "TIME_LIMIT"
        if attempt == 1 and not reply.rate_limited:
            delay = 1.0 if reply.retry_after is None else reply.retry_after
            if delay >= budget.remaining():
                break
            budget.clock.sleep(delay)
    if reply.failure in ("retryable", "rejected"):
        return None, "LLM_UNAVAILABLE"
    if reply.failure or reply.output is None:
        return None, "LLM_INVALID_OUTPUT"
    return reply, None


def _judge(
    term: str,
    data: AnalysisInput,
    client: LLMClient,
    budget: Budget,
    articles: Articles,
) -> Judged:
    if budget.expired:
        return Judged("TIME_LIMIT")
    try:
        request = LawSearchRequest(query=term, top_k=SEARCH_TOP_K)
        found = [hit.article for hit in service.search_laws(request).hits]
        if not found:
            return Judged("NO_RELATED_ARTICLE")
        searched = {(a.law_name, a.article_number) for a in found}
        evidence = list(found)
        for law_name, number in MANDATORY:
            if (law_name, number) in searched:
                continue
            if budget.expired:
                return Judged("TIME_LIMIT")
            article = articles.get(law_name, number)
            if article is None:
                return Judged("LAW_UNAVAILABLE")
            evidence.append(article)
    except Exception as error:  # noqa: BLE001
        logger.warning("법령 조회 실패: %s", type(error).__name__)
        return Judged("LAW_UNAVAILABLE")

    reply, code = _ask(client, prompt.content(term, evidence), budget)
    if code:
        return Judged(code)
    output: LlmTermJudgement = reply.output
    count = len(output.citations)
    trace = LlmTrace(verdict=output.verdict, citation_count=count, verified_count=0)
    if output.verdict == "unsure":
        return Judged("LLM_UNSURE", trace=trace)
    if budget.expired:
        return Judged("TIME_LIMIT", trace=trace)
    try:
        result = verify_citations(
            CitationRequest(
                citations=output.citations,
                text=output.explanation,
                evidence=evidence,
            )
        )
    except BadRequestException:
        return Judged("LLM_INVALID_OUTPUT", trace=trace)
    except Exception as error:  # noqa: BLE001
        logger.warning("인용 검증 실패: %s", type(error).__name__)
        return Judged("LAW_UNAVAILABLE", trace=trace)

    verified = [
        check.article
        for check in result.checks
        if check.status is CitationStatus.VERIFIED
    ]
    trace = trace.model_copy(update={"verified_count": len(verified)})
    shown = list({(a.law_name, a.article_number): a for a in verified}.values())
    # 더해 넣은 강행규정만으로는 특약과의 관련성을 보여 주지 못한다.
    if not any((a.law_name, a.article_number) in searched for a in shown):
        return Judged("CITATION_UNVERIFIED", shown, trace=trace)
    if not explanation.acceptable(
        output.explanation,
        term,
        output.citations,
        result,
        data.contract,
        data.registry,
    ):
        return Judged("EXPLANATION_UNVERIFIED", shown, trace=trace)
    code = "LLM_RISK_FOUND" if output.verdict == "needs_check" else "LLM_NO_ISSUE"
    return Judged(code, shown, output.explanation, trace)


def judge(
    term: str,
    data: AnalysisInput,
    client: LLMClient,
    budget: Budget,
    articles: Articles,
) -> Judged:
    """제한 시간 안에 끝나지 않은 결과는 어느 단계였든 TIME_LIMIT이다."""
    started = budget.clock.monotonic()
    result = _judge(term, data, client, budget, articles)
    if budget.expired:
        result = Judged("TIME_LIMIT", trace=result.trace)
    logger.info("특약 점검: %s %.1fs", result.code, budget.clock.monotonic() - started)
    return result
