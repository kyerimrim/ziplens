"""검색 지표, 임계값 선정, 실패 분류."""

from collections.abc import Callable
from decimal import ROUND_FLOOR, Decimal

from pydantic import BaseModel

from backend.law.evaluation.dataset import Question

K = 5
# (조문 이름, 점수)를 점수가 높은 순서로 담는다.
Ranked = list[tuple[str, float]]


class Metrics(BaseModel):
    hit: float
    recall: float
    precision: float
    mrr: float
    rejection: float


def rank_all(
    questions: list[Question], ranker: Callable[[str], Ranked]
) -> dict[str, Ranked]:
    return {q.id: ranker(q.question) for q in questions}


def apply(ranked: Ranked, threshold: float) -> list[str]:
    """상위 5개 가운데 임계값 이상인 조문."""
    return [name for name, score in ranked[:K] if score >= threshold]


def choose_threshold(items: list[tuple[list[str], Ranked]]) -> float | None:
    """관련 질문의 95% 이상이 통과하는 가장 높은 값. 없으면 `None`."""
    needed = (95 * len(items) + 99) // 100
    # 질문마다 상위 5개 안의 가장 높은 정답 점수까지는 통과한다.
    best = [
        max(score for name, score in ranked[:K] if name in answers)
        for answers, ranked in items
        if any(name in answers for name, _ in ranked[:K])
    ]
    if not needed or len(best) < needed:
        return None
    value = Decimal(str(sorted(best, reverse=True)[needed - 1]))
    return float(value.quantize(Decimal("0.0001"), rounding=ROUND_FLOOR))


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def evaluate(items: list[tuple[list[str], list[str]]]) -> Metrics:
    """(정답 목록, 결과 목록)들의 지표. 정답이 빈 것은 무관 질문이다."""
    related = [(set(answers), results) for answers, results in items if answers]
    found = [len(answers & set(results)) for answers, results in related]
    first = [
        next((1 / i for i, name in enumerate(results, 1) if name in answers), 0.0)
        for answers, results in related
    ]
    return Metrics(
        hit=_mean([float(n > 0) for n in found]),
        recall=_mean([n / len(a) for n, (a, _) in zip(found, related, strict=True)]),
        precision=_mean(
            [n / len(r) if r else 0.0 for n, (_, r) in zip(found, related, strict=True)]
        ),
        mrr=_mean(first),
        rejection=_mean([float(not r) for answers, r in items if not answers]),
    )


def failures(
    answers: list[str], ranked: Ranked, threshold: float
) -> list[tuple[str, str]]:
    """(조문, 분류). 실패가 없으면 빈 목록이다."""
    results = apply(ranked, threshold)
    if not answers:
        return [(name, "무관 질문 통과") for name in results]
    top = {name for name, _ in ranked[:K]}
    return [
        (name, "임계값 미만" if name in top else "순위 밖")
        for name in answers
        if name not in results
    ]
