"""평가 특약을 읽고 개수와 라벨을 검사한다."""

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from backend.analysis.terms import rules

PATH = Path(__file__).with_name("terms.json")


class EvalTerm(BaseModel):
    id: str
    split: Literal["tune", "final"]
    text: str
    expected_rule_ids: list[str]
    expected_verdict: Literal["needs_check", "no_issue"]


def check(terms: list[EvalTerm]) -> None:
    """R18의 구성을 어기면 ValueError다."""
    if len({t.text for t in terms}) != len(terms) or len({t.id for t in terms}) != len(
        terms
    ):
        raise ValueError("특약이나 ID가 겹칩니다.")
    for split in ("tune", "final"):
        chosen = [t for t in terms if t.split == split]
        risky = [t for t in chosen if t.expected_verdict == "needs_check"]
        covered = {rule for t in risky for rule in t.expected_rule_ids}
        if (
            (len(risky), len(chosen) - len(risky)) != (12, 8)
            or covered != set(rules.ARTICLES)
            or sum(not t.expected_rule_ids for t in risky) < 2
        ):
            raise ValueError(f"{split}의 구성이 R18과 다릅니다.")


def load() -> list[EvalTerm]:
    terms = [EvalTerm(**item) for item in json.loads(PATH.read_text("utf-8"))]
    check(terms)
    return terms
