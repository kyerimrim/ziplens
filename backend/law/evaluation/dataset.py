"""평가 질문의 읽기와 검사."""

import json
import re
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from backend.law.snapshot import Snapshot

QUESTIONS = Path(__file__).parent / "questions.json"
RELATED = ("colloquial", "clause")
# 설정용과 검증용 각각의 종류별 최소 개수.
MINIMUM = {"colloquial": 10, "clause": 10, "unrelated_general": 5, "unrelated_law": 5}


class Question(BaseModel):
    id: str
    split: Literal["tune", "validate"]
    kind: Literal["colloquial", "clause", "unrelated_general", "unrelated_law"]
    question: str
    # `법령명 제N조` 형식. 무관 질문은 빈 목록이다.
    answers: list[str]


def load(path: Path = QUESTIONS) -> list[Question]:
    return [Question(**row) for row in json.loads(path.read_text(encoding="utf-8"))]


def check(questions: list[Question], data: Snapshot) -> None:
    """어긋난 것이 있으면 질문 ID와 사유를 모아 `ValueError`를 낸다."""
    known = {
        f"{law.law_name} {article.article_number}"
        for law in data.laws
        for article in law.articles
    }
    ids = Counter(q.id for q in questions)
    texts = Counter("".join(q.question.split()) for q in questions)
    errors = []
    for q in questions:
        if q.kind in RELATED and not q.answers:
            errors.append(f"{q.id}: 관련 질문에 정답이 없습니다.")
        if q.kind not in RELATED and q.answers:
            errors.append(f"{q.id}: 무관 질문에 정답이 있습니다.")
        if set(q.answers) - known:
            errors.append(f"{q.id}: 수집본에 없는 정답 조문입니다.")
        if ids[q.id] > 1:
            errors.append(f"{q.id}: ID가 겹칩니다.")
        if texts["".join(q.question.split())] > 1:
            errors.append(f"{q.id}: 질문이 겹칩니다.")
        if re.search(r"제\s*\d+\s*조", q.question):
            errors.append(f"{q.id}: 질문에 조문번호가 있습니다.")
    for split in ("tune", "validate"):
        rows = [q for q in questions if q.split == split]
        for kind, minimum in MINIMUM.items():
            if sum(q.kind == kind for q in rows) < minimum:
                errors.append(f"{split}: {kind} 질문이 {minimum}개보다 적습니다.")
        answers = [len(q.answers) for q in rows if q.kind in RELATED]
        if answers.count(1) < 10 or sum(n > 1 for n in answers) < 5:
            errors.append(f"{split}: 단일 10개, 복수 5개 이상이어야 합니다.")
    if errors:
        raise ValueError("\n".join(errors))
