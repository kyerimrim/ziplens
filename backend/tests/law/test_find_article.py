import logging
from pathlib import Path

import pytest
from sqlalchemy.exc import OperationalError

from backend.core.exceptions import BadRequestException, ServiceUnavailableException
from backend.law import embedding, loader, service
from backend.tests.law import fakes


@pytest.fixture
def repository(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> fakes.FakeRepository:
    """다른 모델 ID로 적재한 자료를 두고, 모델은 파일이 없는 것으로 바꾼다."""
    repo = fakes.FakeRepository()
    loader.load(fakes.snapshot_of(), fakes.FakeModel("other"), repo)
    missing = embedding.BgeM3(tmp_path)
    monkeypatch.setattr(service, "LawRepository", lambda: repo)
    monkeypatch.setattr(service.embedding, "get_model", lambda: missing)
    return repo


@pytest.mark.parametrize(
    ("law_name", "number", "expected"),
    [
        ("주임법", "제3조의2", "제3조의2"),
        ("주택 임대차 보호법", "제 3 조", "제3조"),
        (fakes.ACT, "제99조", None),
        (fakes.CIVIL, "제750조", None),
        ("상가건물 임대차보호법", "제3조", None),
        ("난민법", "제3조", None),
    ],
)
def test_law01_ac21_exact_article_only(
    repository: fakes.FakeRepository,
    law_name: str,
    number: str,
    expected: str | None,
) -> None:
    """모델 없이 법령명과 조문번호가 같은 조문만 돌려준다."""
    # when
    article = service.find_article(law_name, number)

    # then
    assert (article and article.article_number) == expected
    if article:
        assert article.law_name == fakes.ACT
        assert article.source_url.endswith(f"/{expected}")


@pytest.mark.parametrize(
    ("law_name", "number"),
    [
        (" ", "제3조"),
        (fakes.ACT, "3조의"),
        (fakes.ACT, "제3조제1항"),
        (fakes.ACT, "제0조"),
        (fakes.ACT, ""),
    ],
)
def test_law01_ac22_bad_format(
    repository: fakes.FakeRepository,
    caplog: pytest.LogCaptureFixture,
    law_name: str,
    number: str,
) -> None:
    """형식이 다르면 입력값 없는 메시지로 거부한다."""
    # given
    caplog.set_level(logging.DEBUG)

    # when
    with pytest.raises(BadRequestException) as error:
        service.find_article(law_name, number)

    # then
    assert (
        error.value.message
        == "법령명과 '제3조', '제3조의2' 형식의 조문번호가 필요합니다."
    )
    assert caplog.text == ""


@pytest.mark.parametrize("case", ["one_law", "db"])
def test_law01_ac22_failure_is_not_none(
    repository: fakes.FakeRepository, case: str
) -> None:
    """법령이 빠졌거나 DB 오류면 None이 아니라 예외다."""

    # given
    def fail() -> None:
        raise OperationalError("select", {}, Exception("down"))

    if case == "db":
        repository.read = fail
        message = "법령 검색을 일시적으로 이용할 수 없습니다."
    else:
        repository.data.laws.pop()
        message = "법령 자료가 준비되지 않았습니다."

    # when / then
    with pytest.raises(ServiceUnavailableException, match=message):
        service.find_article(fakes.ACT, "제99조")


def test_law01_ac17_statuses_in_law_order(repository: fakes.FakeRepository) -> None:
    """상태 조회는 법령 순서로 돌려준다."""
    # given
    repository.data.laws.reverse()

    # when
    statuses = service.get_law_statuses()

    # then
    assert [s.law_name for s in statuses] == [fakes.ACT, fakes.DECREE, fakes.CIVIL]
    assert [s.article_count for s in statuses] == [3, 1, 3]
