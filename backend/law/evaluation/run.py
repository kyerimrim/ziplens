"""평가 실행: uv run python -m backend.law.evaluation.run tune|validate [--int8]"""

import json
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from backend.core.config import settings
from backend.law import embedding, loader, service, snapshot
from backend.law.evaluation import dataset, keyword, metrics
from backend.law.schemas import LawSearchRequest

INT8_DIRECTORY = embedding.WEIGHTS / "int8"


def _documents(data: snapshot.Snapshot) -> dict[str, str]:
    """`법령명 제N조`마다 적재할 때 임베딩하는 글."""
    return {
        f"{law.law_name} {a.article_number}": loader.embed_text(
            law.law_name, a.article_number, a.title, a.text
        )
        for law in data.laws
        for a in law.articles
    }


def _memory_ranker(
    model: embedding.EmbeddingModel, docs: dict[str, str]
) -> Callable[[str], metrics.Ranked]:
    """DB를 바꾸지 않고 메모리에서 비교한다. 벡터는 길이가 1이 아니어도 된다."""
    matrix = np.array(embedding.embed_checked(model, list(docs.values())))
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)

    def rank(query: str) -> metrics.Ranked:
        vector = np.array(embedding.embed_checked(model, [query])[0])
        scores = matrix @ (vector / np.linalg.norm(vector))
        order = np.argsort(-scores, kind="stable")
        names = list(docs)
        return [(names[i], float(scores[i])) for i in order]

    return rank


def _search_ranker(threshold: float, top_k: int) -> Callable[[str], metrics.Ranked]:
    """실제 검색 경로(`search_laws`와 DB)로 순위를 만든다."""

    def rank(query: str) -> metrics.Ranked:
        original = settings.LAW_MIN_SIMILARITY
        settings.LAW_MIN_SIMILARITY = threshold
        try:
            result = service.search_laws(LawSearchRequest(query=query, top_k=top_k))
        finally:
            settings.LAW_MIN_SIMILARITY = original
        return [
            (f"{h.article.law_name} {h.article.article_number}", h.similarity)
            for h in result.hits
        ]

    return rank


def _timed(
    rank: Callable[[str], metrics.Ranked], seconds: list[float]
) -> Callable[[str], metrics.Ranked]:
    def timed(query: str) -> metrics.Ranked:
        started = time.perf_counter()
        ranked = rank(query)
        seconds.append(time.perf_counter() - started)
        return ranked

    return timed


def _report(
    questions: list[dataset.Question],
    ranked: dict[str, metrics.Ranked],
    by_keyword: dict[str, metrics.Ranked],
    threshold: float,
) -> dict:
    def measure(results: Callable[[str], list[str]]) -> dict:
        items = [(q.answers, results(q.id)) for q in questions]
        return metrics.evaluate(items).model_dump()

    return {
        "threshold": threshold,
        "metrics": measure(lambda i: metrics.apply(ranked[i], threshold)),
        # 비교 실험은 임계값 없이 상위 5개로 한다.
        "embedding_top5": measure(lambda i: metrics.apply(ranked[i], -1)),
        "keyword_top5": measure(
            lambda i: [name for name, _ in by_keyword[i][: metrics.K]]
        ),
        "failures": [
            {"id": q.id, "question": q.question, "missed": missed}
            for q in questions
            if (missed := metrics.failures(q.answers, ranked[q.id], threshold))
        ],
    }


def main(
    argv: list[str],
    path: Path = dataset.QUESTIONS,
    model: embedding.EmbeddingModel | None = None,
) -> int:
    if not argv or argv[0] not in ("tune", "validate"):
        print("사용법: run tune|validate [--int8]")
        return 1
    mode = argv[0]
    try:
        data = snapshot.read()
        questions = dataset.load(path)
        dataset.check(questions, data)
    except ValueError as error:
        print(f"평가 데이터가 어긋나 측정하지 않습니다.\n{error}")
        return 1

    questions = [q for q in questions if q.split == mode]
    docs = _documents(data)
    seconds: list[float] = []
    if mode == "tune":
        if model is None:
            model = (
                embedding.BgeM3(INT8_DIRECTORY, "INT8")
                if "--int8" in argv
                else embedding.get_model()
            )
        rank = _memory_ranker(model, docs)
    else:
        rank = _search_ranker(-1.0, service.MAX_TOP_K)
    # 모델을 읽는 시간은 응답 시간에서 뺀다.
    rank(questions[0].question)
    ranked = metrics.rank_all(questions, _timed(rank, seconds))

    if mode == "tune":
        related = [(q.answers, ranked[q.id]) for q in questions if q.answers]
        threshold = metrics.choose_threshold(related)
        if threshold is None:
            print("95% 이상이 통과하는 임계값이 없습니다. 완료 기준 미달입니다.")
            threshold = 1.0
    else:
        threshold = settings.LAW_MIN_SIMILARITY

    by_keyword = metrics.rank_all(questions, keyword.ranker(docs))
    report = _report(questions, ranked, by_keyword, threshold)
    report["model_id"] = (model or embedding.get_model()).model_id
    report["median_ms"] = round(statistics.median(seconds) * 1000)
    report["p95_ms"] = round(statistics.quantiles(seconds, n=20)[-1] * 1000)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
