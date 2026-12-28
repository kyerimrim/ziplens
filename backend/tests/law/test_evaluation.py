import json
from pathlib import Path

import pytest

from backend.law import loader, snapshot
from backend.law.evaluation import dataset, keyword, metrics, run
from backend.tests.law import fakes


def _rows() -> list[dict]:
    """커밋된 평가 데이터."""
    return json.loads(dataset.QUESTIONS.read_text(encoding="utf-8"))


def _write(tmp_path: Path, rows: list[dict]) -> Path:
    path = tmp_path / "questions.json"
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return path


def test_law01_ac15_metrics_match_hand_calculation() -> None:
    """손으로 계산한 지표와 같다."""
    # given
    items = [
        (["a", "b"], ["x", "a", "y"]),
        (["c"], []),
        ([], []),
        ([], ["z"]),
    ]

    # when
    result = metrics.evaluate(items)

    # then
    assert result.hit == 0.5
    assert result.recall == 0.25
    assert result.precision == pytest.approx(1 / 6)
    assert result.mrr == 0.25
    assert result.rejection == 0.5


def test_law01_ac15_threshold_is_highest_passing_value() -> None:
    """95% 이상이 통과하는 가장 높은 값을 소수 넷째 자리까지 내림한다."""
    # given
    items = [(["a"], [("a", 0.51239 + i * 0.01)]) for i in range(20)]
    missing = (["a"], [("x", 0.9)] * 5 + [("a", 0.8)])

    # when / then
    assert metrics.choose_threshold(items) == 0.5223
    assert metrics.choose_threshold([*items[2:], missing, missing]) is None
    assert metrics.apply([("a", 0.6), ("b", 0.4)], 0.5) == ["a"]


def test_law01_ac15_failures_are_classified() -> None:
    """놓친 정답과 통과한 무관 질문을 나눈다."""
    # given
    ranked = [("a", 0.9), ("b", 0.3), *[("x", 0.2)] * 3, ("c", 0.1)]

    # when / then
    assert metrics.failures(["a", "b", "c"], ranked, 0.5) == [
        ("b", "임계값 미만"),
        ("c", "순위 밖"),
    ]
    assert metrics.failures([], ranked, 0.5) == [("a", "무관 질문 통과")]
    assert metrics.failures([], ranked, 0.95) == []


def test_law01_ac15_keyword_and_embedding_get_same_questions(tmp_path: Path) -> None:
    """데이터에 질문을 더하면 코드 수정 없이 두 검색이 같은 ID를 받는다."""
    # given
    extra = {
        "id": "x-1",
        "split": "tune",
        "kind": "colloquial",
        "question": "새로 더한 질문",
        "answers": [f"{fakes.CIVIL} 제623조"],
    }
    questions = dataset.load(_write(tmp_path, [*_rows(), extra]))
    docs = {"가": "새로 더한 조문", "나": "관계없음"}

    # when
    by_keyword = metrics.rank_all(questions, keyword.ranker(docs))
    by_embedding = metrics.rank_all(questions, lambda _query: [("가", 1.0)])

    # then
    assert list(by_keyword) == list(by_embedding)
    assert [name for name, _ in by_keyword["x-1"]] == ["가"]


def test_law01_ac24_committed_data_passes() -> None:
    """커밋된 평가 데이터는 검사를 통과한다."""
    # when / then
    dataset.check(dataset.load(), snapshot.read())


def _break(rows: list[dict], case: str) -> None:
    """평가 데이터를 한 가지 방식으로 망가뜨린다."""
    first = next(r for r in rows if r["answers"])
    unrelated = next(r for r in rows if not r["answers"])
    if case == "no_answer":
        first["answers"] = []
    elif case == "unrelated_answer":
        unrelated["answers"] = [f"{fakes.CIVIL} 제623조"]
    elif case == "unknown_answer":
        first["answers"] = [f"{fakes.CIVIL} 제750조"]
    elif case == "duplicate_id":
        rows[1]["id"] = rows[0]["id"]
    elif case == "shared_question":
        rows[-1]["question"] = rows[0]["question"]
    elif case == "article_number":
        first["question"] += " 제3조"
    elif case == "few_multi":
        multi = [r for r in rows if r["split"] == "tune" and len(r["answers"]) > 1]
        for row in multi[4:]:
            row["answers"] = row["answers"][:1]


@pytest.mark.parametrize(
    "case",
    [
        "no_answer",
        "unrelated_answer",
        "unknown_answer",
        "duplicate_id",
        "shared_question",
        "article_number",
        "few_multi",
    ],
)
def test_law01_ac24_bad_data_is_not_measured(
    tmp_path: Path, capsys: pytest.CaptureFixture, case: str
) -> None:
    """데이터가 어긋나면 모델을 부르지 않고 실패한다."""
    # given
    rows = _rows()
    _break(rows, case)
    model = fakes.FakeModel()

    # when
    code = run.main(["tune"], _write(tmp_path, rows), model)

    # then
    assert code == 1
    assert model.texts == []
    assert "평가 데이터" in capsys.readouterr().out


@pytest.mark.parametrize("mode", ["tune", "validate"])
def test_law01_ac15_run_reports_metrics(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, mode: str
) -> None:
    """가짜 모델과 저장소로 두 평가 명령이 끝까지 돌고 지표를 출력한다."""
    # given
    model, repository = fakes.FakeModel(), fakes.FakeRepository()
    loader.load(snapshot.read(), model, repository)
    monkeypatch.setattr(run.service, "LawRepository", lambda: repository)
    monkeypatch.setattr(run.embedding, "get_model", lambda: model)
    original = run.settings.LAW_MIN_SIMILARITY

    # when
    code = run.main([mode])

    # then
    output = capsys.readouterr().out
    report = json.loads(output[output.index("{") :])
    assert code == 0
    assert set(report["metrics"]) == {"hit", "recall", "precision", "mrr", "rejection"}
    assert report["model_id"] == "A"
    assert run.settings.LAW_MIN_SIMILARITY == original
