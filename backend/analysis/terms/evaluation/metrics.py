"""규칙 탐지, 순수 LLM 판정, 최종 시스템 판정의 측정값 (R18)."""

import math
import statistics
from collections import Counter

from pydantic import BaseModel


class Record(BaseModel):
    """특약 하나의 결과. 특약과 설명의 글은 담지 않는다."""

    id: str
    expected_rule_ids: list[str]
    expected_verdict: str
    rule_ids: list[str]
    # 형식이 틀린 응답은 "invalid", 응답을 받지 못했으면 None이다.
    llm_verdict: str | None
    final_verdict: str  # needs_check, no_issue, hold
    initial_status: str
    reason_code: str
    citation_count: int = 0
    verified_count: int = 0
    unverified_articles: int = 0
    call_seconds: list[float] = []
    seconds: float = 0
    input_tokens: int = 0
    output_tokens: int = 0


def _score(pairs: list[tuple[str, str]]) -> dict:
    """(정답, 판정) 쌍에서 needs_check를 찾는 성능을 잰다."""
    hit = sum(e == p == "needs_check" for e, p in pairs)
    expected = sum(e == "needs_check" for e, _ in pairs)
    predicted = sum(p == "needs_check" for _, p in pairs)
    precision = hit / predicted if predicted else 0.0
    recall = hit / expected if expected else 0.0
    total = precision + recall
    return {
        "count": len(pairs),
        "found": hit,
        "missed": expected - hit,
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / total if total else 0.0,
    }


def _spread(values: list[float]) -> dict:
    """중앙값과 95백분위수(가장 가까운 순위)."""
    if not values:
        return {"median": None, "p95": None}
    ordered = sorted(values)
    return {
        "median": statistics.median(ordered),
        "p95": ordered[math.ceil(0.95 * len(ordered)) - 1],
    }


def measure(records: list[Record]) -> dict:
    total = len(records) or 1
    answered = [r for r in records if r.llm_verdict is not None]
    citations = sum(r.citation_count for r in records)

    def hold_rates(held: list[Record]) -> dict:
        return {k: v / total for k, v in Counter(r.reason_code for r in held).items()}

    return {
        "rule_match": sum(set(r.rule_ids) == set(r.expected_rule_ids) for r in records)
        / total,
        "llm": _score([(r.expected_verdict, r.llm_verdict) for r in answered]),
        "llm_excluded": dict(
            Counter(r.reason_code for r in records if r.llm_verdict is None)
        ),
        "final": _score([(r.expected_verdict, r.final_verdict) for r in records]),
        "hold_rate_stage2": hold_rates(
            [r for r in records if r.initial_status == "점검 보류"]
        ),
        "hold_rate_stage3": hold_rates(
            [r for r in records if r.final_verdict == "hold"]
        ),
        "citation_pass_rate": sum(r.verified_count for r in records) / citations
        if citations
        else None,
        "explanation_dropped_rate": sum(
            r.reason_code == "EXPLANATION_UNVERIFIED" for r in records
        )
        / total,
        "fake_citations": sum(r.unverified_articles for r in records),
        "call_seconds": _spread([s for r in records for s in r.call_seconds]),
        "term_seconds": _spread([r.seconds for r in records]),
        "input_tokens_per_term": sum(r.input_tokens for r in records) / total,
        "output_tokens_per_term": sum(r.output_tokens for r in records) / total,
    }
