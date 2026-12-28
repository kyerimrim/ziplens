"""비교 실험용 키워드 검색: 글자 2개 단위의 BM25."""

import math
from collections import Counter
from collections.abc import Callable

from backend.law.evaluation.metrics import Ranked

K1, B = 1.5, 0.75


def _bigrams(text: str) -> list[str]:
    return [word[i : i + 2] for word in text.split() for i in range(len(word) - 1)]


def ranker(docs: dict[str, str]) -> Callable[[str], Ranked]:
    """겹치는 글자가 있는 조문만 점수 순으로 돌려주는 검색 함수를 만든다."""
    counts = {name: Counter(_bigrams(text)) for name, text in docs.items()}
    average = sum(c.total() for c in counts.values()) / len(counts)
    frequency = Counter(term for c in counts.values() for term in c)

    def rank(query: str) -> Ranked:
        scores = {}
        for name, terms in counts.items():
            norm = K1 * (1 - B + B * terms.total() / average)
            score = sum(
                math.log(1 + (len(docs) - frequency[t] + 0.5) / (frequency[t] + 0.5))
                * terms[t]
                * (K1 + 1)
                / (terms[t] + norm)
                for t in set(_bigrams(query))
                if terms[t]
            )
            if score:
                scores[name] = score
        return sorted(scores.items(), key=lambda pair: -pair[1])

    return rank
