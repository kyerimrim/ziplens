"""목록의 상태, 규칙 신호, 병렬 판정, 최종 상태 (R1~R3, R6, R7, R14, R20)."""

import logging
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait

from backend.analysis.schemas import LlmTrace, SpecialTerm, TermCheckResult
from backend.analysis.terms import rules
from backend.analysis.terms.budget import Articles, Budget, Clock
from backend.analysis.terms.common import (
    ARTICLES_MISSING,
    MAY_NEED_CHECK,
    UNCONFIRMED_NOTE,
    signal,
)
from backend.analysis.terms.judge import Judged, judge
from backend.core.config import settings
from backend.core.signals import Signal, SignalEvidence, SignalStatus
from backend.document.review.schemas import AnalysisInput
from backend.llm import LLMClient, get_client

logger = logging.getLogger(__name__)

_PATH = "contract.special_terms"


def check_terms(data: AnalysisInput) -> TermCheckResult:
    """특약의 위험 신호를 점검한다. 결과를 보관하지 않는다."""
    return run(data, get_client(), time)


def _evidence(path: str, value: str | None, confirmed: bool) -> SignalEvidence:
    return SignalEvidence(path=path, value=value, source_text=None, confirmed=confirmed)


def _listing(data: AnalysisInput, code: str, confirmed: bool) -> Signal:
    if code == "DOCUMENT_MISSING":
        return signal("TERMS", "contract", code, [])
    return signal("TERMS", _PATH, code, [_evidence(_PATH, None, confirmed)])


def _skip(text: str, position: int) -> str | None:
    """법령 검색과 LLM 없이 보류하는 코드."""
    if position >= settings.TERM_LLM_MAX_TERMS:
        return "TERM_LIMIT"
    if not text.strip():
        return "TERM_EMPTY"
    if len(text) > settings.TERM_LLM_MAX_CHARS:
        return "TERM_TOO_LONG"
    return None


def _result(future: Future | None) -> Judged:
    """끝나지 않았거나 시작하지 못한 판정은 TIME_LIMIT이다."""
    if future is None or not future.done() or future.cancelled():
        return Judged("TIME_LIMIT")
    if error := future.exception():
        logger.error("특약 점검 실패: %s", type(error).__name__)
        return Judged("LLM_UNAVAILABLE")
    return future.result()


def run(data: AnalysisInput, client: LLMClient, clock: Clock) -> TermCheckResult:
    budget = Budget(settings.TERM_CHECK_TIMEOUT_SECONDS, clock)
    contract = data.contract
    field = contract.special_terms if contract else None
    if field is None or field.value is None:
        code = "DOCUMENT_MISSING" if contract is None else "FIELD_MISSING"
        only = _listing(data, code, False)
        return TermCheckResult(signals=[only], initial_statuses={}, llm_traces={})

    pending = {p.path for p in data.pending_fields}
    confirmed = field.confirmed and _PATH not in pending
    terms: list[SpecialTerm] = sorted(field.value, key=lambda t: t.number)
    if not terms:
        only = _listing(
            data, "NO_TERMS" if confirmed else "FIELD_UNCONFIRMED", confirmed
        )
        return TermCheckResult(signals=[only], initial_statuses={}, llm_traces={})

    # 규칙의 문구 찾기는 외부 호출 없이 가장 먼저 끝낸다.
    hits = {term.number: rules.match(term.text) for term in terms}
    approved = (
        None
        if data.approved_terms is None
        else {term.number: term.text for term in data.approved_terms}
    )

    articles = Articles(budget)
    pool = ThreadPoolExecutor(settings.TERM_LLM_CONCURRENCY)
    law_pool = ThreadPoolExecutor(1)
    try:
        keys = dict.fromkeys(
            key
            for found in hits.values()
            for rule in found
            for key in rules.ARTICLES[rule]
        )
        lookups = {key: law_pool.submit(articles.get, *key) for key in keys}
        skipped: dict[int, str] = {}
        judging: dict[int, Future] = {}
        if approved is not None:
            for position, term in enumerate(terms):
                text = approved.get(term.number, "")
                if code := _skip(text, position):
                    skipped[term.number] = code
                else:
                    judging[term.number] = pool.submit(
                        judge, text, data, client, budget, articles
                    )
        wait([*lookups.values(), *judging.values()], timeout=budget.remaining())
        # 여기서 끝난 것만 쓴다. 뒤늦게 끝나는 작업은 결과를 바꾸지 않는다.
        judged = {number: _result(future) for number, future in judging.items()}
        loaded = {
            key: future.result()
            for key, future in lookups.items()
            if future.done() and not future.exception()
        }
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
        law_pool.shutdown(wait=False, cancel_futures=True)

    signals: list[Signal] = []
    initial: dict[str, SignalStatus] = {}
    traces: dict[str, LlmTrace] = {}
    note = () if confirmed else (UNCONFIRMED_NOTE,)
    if not confirmed:
        signals.append(_listing(data, "FIELD_UNCONFIRMED", False))

    for term in terms:
        path = f"{_PATH}[{term.number}]"
        evidence = [_evidence(path, term.text, confirmed)]
        for rule_id in hits[term.number]:
            keys = rules.ARTICLES[rule_id]
            found = [loaded[key] for key in keys if loaded.get(key)]
            missing = (ARTICLES_MISSING,) if len(found) < len(keys) else ()
            item = signal(
                rule_id,
                path,
                "TERM_RISK_FOUND",
                evidence,
                *missing,
                *note,
                articles=found,
            )
            signals.append(item)
            initial[item.signal_id] = item.status
        if approved is None:
            continue

        outcome = judged.get(term.number) or Judged(skipped[term.number])
        code = outcome.code
        extra = []
        if outcome.trace:
            traces[f"TERM_LLM:{path}"] = outcome.trace
            if (
                code in ("CITATION_UNVERIFIED", "EXPLANATION_UNVERIFIED")
                and outcome.trace.verdict == "needs_check"
            ):
                extra.append(MAY_NEED_CHECK)
        before = signal("TERM_LLM", path, code, evidence)
        initial[before.signal_id] = before.status
        # R14. 확인 필요는 낮추지 않는다.
        if code == "LLM_NO_ISSUE":
            if hits[term.number]:
                code = "JUDGEMENT_CONFLICT"
            elif not confirmed:
                code = "FIELD_UNCONFIRMED"
        if code == "LLM_RISK_FOUND":
            extra += note
        signals.append(
            signal(
                "TERM_LLM",
                path,
                code,
                evidence,
                *extra,
                articles=list(outcome.articles),
                explanation=outcome.explanation
                if code in ("LLM_RISK_FOUND", "LLM_NO_ISSUE")
                else None,
            )
        )

    if approved is None:
        blocked = (data.block_reason,) if data.block_reason else ()
        item = signal(
            "TERM_LLM",
            _PATH,
            "EXTERNAL_BLOCKED",
            [_evidence(_PATH, None, confirmed)],
            *blocked,
        )
        signals.append(item)
        initial[item.signal_id] = item.status

    return TermCheckResult(signals=signals, initial_statuses=initial, llm_traces=traces)
