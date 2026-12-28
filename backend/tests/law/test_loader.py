from datetime import date
from pathlib import Path

import pytest

from backend.law import loader, snapshot
from backend.tests.law import fakes


def test_law01_ac4_reembeds_only_changes() -> None:
    """고친 조문과 추가한 조문만 임베딩하고 지운 조문은 남기지 않는다."""
    # given
    repository, model = fakes.FakeRepository(), fakes.FakeModel()
    loader.load(fakes.snapshot_of(), model, repository)
    changed = fakes.snapshot_of("2026-02-03", act=["제1조", "제3조", "제4조"])
    changed.laws[0].articles[1].text = "고친 본문"
    model.texts.clear()

    # when
    counts = loader.load(changed, model, repository)

    # then
    assert counts == loader.LoadCounts(added=1, changed=1, deleted=1, kept=5)
    assert len(model.texts) == 2
    assert model.texts[0] == f"{fakes.ACT} 제3조(제목)\n고친 본문"
    keys = [(a.law_name, a.article_no, a.branch_no) for a in repository.data.articles]
    assert (fakes.ACT, 3, 2) not in keys
    assert {law.collected_at for law in repository.data.laws} == {date(2026, 2, 3)}
    assert [law.article_count for law in repository.data.laws] == [3, 1, 3]

    # when
    model.texts.clear()
    again = loader.load(changed, model, repository)

    # then
    assert model.texts == []
    assert again == loader.LoadCounts(added=0, changed=0, deleted=0, kept=7)


@pytest.mark.parametrize("vectors", [[[1.0]], [[float("nan")] * 3], [[0.0] * 3], []])
def test_law01_ac23_bad_vectors_keep_old_data(vectors: list) -> None:
    """잘못된 벡터면 적재하지 않고 이전 자료가 남는다."""
    # given
    repository = fakes.FakeRepository()
    loader.load(fakes.snapshot_of(), fakes.FakeModel(), repository)
    before = repository.data
    broken = fakes.FakeModel("B")
    broken.embed = lambda _texts: vectors

    # when / then
    with pytest.raises(ValueError, match="벡터"):
        loader.load(fakes.snapshot_of(), broken, repository)
    assert repository.data is before


def test_law01_ac16_command_fails_without_snapshot(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    """수집본이 없으면 DB를 바꾸지 않고 실패한다."""
    # given
    repository = fakes.FakeRepository()

    # when
    code = loader.main(tmp_path / "none.json", fakes.FakeModel(), repository)

    # then
    assert code == 1
    assert repository.data.laws == []
    assert "적재 실패" in capsys.readouterr().out


def test_law01_ac4_command_prints_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    """명령은 추가·변경·삭제·유지 수를 출력한다."""
    # given
    path = tmp_path / "statutes.json"
    snapshot.write(fakes.snapshot_of(), path)

    # when
    code = loader.main(path, fakes.FakeModel(), fakes.FakeRepository())

    # then
    assert code == 0
    assert "추가 7, 변경 0, 삭제 0, 유지 0" in capsys.readouterr().out
