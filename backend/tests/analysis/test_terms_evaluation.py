"""ANL-04 측정 계산, 평가 자료, 이어서 실행하기."""

import json
from pathlib import Path

import pytest

from backend.analysis.terms import rules
from backend.analysis.terms.evaluation import dataset, run
from backend.analysis.terms.evaluation.metrics import Record, measure
from backend.llm import LlmReply
from backend.tests.analysis.terms_samples import FakeClient, FakeLaws


def _record(number, expected, rule_ids, llm, final, expected_rules=None) -> Record:
    """결과가 정해진 가짜 자료."""
    return Record(
        id=str(number),
        expected_rule_ids=rule_ids if expected_rules is None else expected_rules,
        expected_verdict=expected,
        rule_ids=rule_ids,
        llm_verdict=llm,
        final_verdict=final,
        initial_status="점검 보류" if final == "hold" else "확인 필요",
        reason_code="X",
    )


def test_anl04_ac23_three_measures() -> None:
    """규칙, 순수 LLM, 최종 시스템을 서로 다른 기준으로 센다."""
    # given
    records = [
        _record(1, "needs_check", [], "needs_check", "needs_check"),
        _record(2, "needs_check", [], "needs_check", "hold"),
        _record(3, "needs_check", ["TERM_RENEWAL"], "no_issue", "needs_check"),
        _record(4, "no_issue", [], "no_issue", "no_issue"),
        _record(5, "no_issue", [], None, "hold"),
    ]

    # when
    result = measure(records)

    # then
    assert result["rule_match"] == 1
    assert (result["llm"]["count"], result["llm"]["found"]) == (4, 2)
    assert result["llm"]["missed"] == 1
    assert (result["final"]["count"], result["final"]["found"]) == (5, 2)
    assert result["final"]["missed"] == 1


def test_anl04_ac21_dataset() -> None:
    """개수와 라벨의 짝이 맞고, 규칙이 라벨과 같으며 LAW-01 질문과 겹치지 않는다."""
    # given
    questions = Path("backend/law/evaluation/questions.json").read_text("utf-8")

    # when
    terms = dataset.load()

    # then
    assert len(terms) == 40
    for term in terms:
        assert rules.match(term.text) == term.expected_rule_ids, term.id
        assert term.text not in questions
        assert not (term.expected_rule_ids and term.expected_verdict == "no_issue")


def test_anl04_ac21_broken_dataset_fails() -> None:
    """구성이 다르면 읽지 않는다."""
    # when / then
    with pytest.raises(ValueError):
        dataset.check(dataset.load()[1:])


def test_anl04_ac21_resumes_after_failure(monkeypatch, tmp_path) -> None:
    """끝난 특약은 건너뛰고 응답을 받지 못한 특약만 다시 실행하며 글은 남기지 않는다."""
    # given
    FakeLaws(monkeypatch)
    path = tmp_path / "tune.jsonl"
    stopped = dataset.load()[0].text
    first = FakeClient(
        lambda term: (
            LlmReply(failure="rejected")
            if term == stopped
            else {"verdict": "unsure", "explanation": "모름", "citations": []}
        )
    )
    second = FakeClient()

    # when
    before = run.run_split("tune", first, path)
    after = run.run_split("tune", second, path)

    # then
    assert (len(before), len(after)) == (19, 20)
    assert second.terms == [stopped]
    saved = path.read_text("utf-8")
    assert stopped not in saved
    assert len([json.loads(line) for line in saved.splitlines()]) == 20
