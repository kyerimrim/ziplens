import logging
import threading
from pathlib import Path

import pytest
from sqlalchemy.exc import OperationalError

from backend.core.exceptions import BadRequestException, ServiceUnavailableException
from backend.law import embedding, loader, service
from backend.law.schemas import LawSearchRequest, LawSearchResult
from backend.tests.law import fakes
from backend.tests.law.test_embedding import CountingModel

NOT_READY = "법령 자료가 준비되지 않았습니다."
UNAVAILABLE = "법령 검색을 일시적으로 이용할 수 없습니다."


class QueryModel(fakes.FakeModel):
    """질문은 항상 첫 축 방향의 벡터로 바꾼다."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.texts += texts
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]


@pytest.fixture
def model() -> QueryModel:
    """4차원 가짜 모델."""
    return QueryModel(dimension=4)


@pytest.fixture
def repository(
    monkeypatch: pytest.MonkeyPatch, model: QueryModel
) -> fakes.FakeRepository:
    """가짜 모델로 적재한 자료를 검색에 연결한다. 임계값은 0.5다."""
    repo = fakes.FakeRepository()
    loader.load(
        fakes.snapshot_of(
            act=["제1조", "제3조", "제3조의2", "제4조"],
            civil=["제618조", "제623조", "제635조", "제654조"],
        ),
        model,
        repo,
    )
    model.texts.clear()
    monkeypatch.setattr(service, "LawRepository", lambda: repo)
    monkeypatch.setattr(service.embedding, "get_model", lambda: model)
    monkeypatch.setattr(service.settings, "LAW_MIN_SIMILARITY", 0.5)
    monkeypatch.setattr(service.settings, "LAW_TOP_K", 5)
    return repo


def _search(query: str, top_k: int | None = None) -> LawSearchResult:
    return service.search_laws(LawSearchRequest(query=query, top_k=top_k))


def _names(result: LawSearchResult) -> list[str]:
    return [f"{h.article.law_name} {h.article.article_number}" for h in result.hits]


def _set_vectors(repository: fakes.FakeRepository, **vectors: list[float]) -> None:
    """조문 `법_조`의 벡터를 바꾸고 나머지는 질문과 직각으로 둔다."""
    keys = {"act": fakes.ACT, "civil": fakes.CIVIL}
    for article in repository.data.articles:
        article.embedding = [0.0, 0.0, 0.0, 1.0]
    for name, vector in vectors.items():
        law, number, branch = name.split("_")
        for article in repository.data.articles:
            found = (article.law_name, article.article_no, article.branch_no)
            if found == (keys[law], int(number), int(branch)):
                article.embedding = vector


def test_law01_ac11_threshold_and_order(repository: fakes.FakeRepository) -> None:
    """임계값 이상만 유사도 순, 같으면 법령·조문번호 순으로 돌려준다."""
    # given
    half = [1.0, 1.0, 1.0, 1.0]
    _set_vectors(
        repository,
        civil_618_0=half,
        act_4_0=half,
        act_3_2=half,
        act_3_0=half,
        act_1_0=[4999.0, 8661.0, 0.0, 0.0],
        civil_623_0=[9.0, 4.3589, 0.0, 0.0],
    )

    # when
    result = _search("보증금")

    # then
    assert _names(result) == [
        "민법 제623조",
        f"{fakes.ACT} 제3조",
        f"{fakes.ACT} 제3조의2",
        f"{fakes.ACT} 제4조",
        "민법 제618조",
    ]
    assert {h.match_type for h in result.hits} == {"semantic"}
    assert result.hits[0].similarity == pytest.approx(0.9, abs=0.001)
    assert result.hits[-1].similarity == 0.5


def test_law01_ac11_nothing_above_threshold_is_empty(
    repository: fakes.FakeRepository,
) -> None:
    """모두 임계값 미만이면 빈 목록이다."""
    # given
    _set_vectors(repository)

    # when
    result = _search("이사 짐 싸기")

    # then
    assert result == LawSearchResult(hits=[], missing_references=[])


def test_law01_ac12_settings_and_request_top_k(
    repository: fakes.FakeRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """top_k가 없으면 설정값을 쓰고 임계값 설정도 적용한다."""
    # given
    near = [9.0, 4.3589, 0.0, 0.0]
    _set_vectors(
        repository,
        act_1_0=near,
        act_3_0=near,
        act_4_0=near,
        civil_618_0=[1.0, 1.0, 1.0, 1.0],
    )
    monkeypatch.setattr(service.settings, "LAW_TOP_K", 2)
    monkeypatch.setattr(service.settings, "LAW_MIN_SIMILARITY", 0.8)

    # when / then
    assert len(_search("보증금").hits) == 2
    assert len(_search("보증금", top_k=1).hits) == 1
    assert len(_search("보증금", top_k=20).hits) == 3


@pytest.mark.parametrize(
    ("query", "top_k"),
    [("   ", None), ("비밀" * 1000 + "가", None), ("비밀", 0), ("비밀", 21)],
)
def test_law01_ac13_bad_input_skips_model(
    repository: fakes.FakeRepository,
    model: QueryModel,
    query: str,
    top_k: int | None,
) -> None:
    """한도를 벗어나면 모델을 부르지 않고 질문 없는 메시지로 거부한다."""
    # when
    with pytest.raises(BadRequestException) as error:
        _search(query, top_k)

    # then
    assert "비밀" not in error.value.message
    assert model.texts == []


@pytest.mark.parametrize(
    ("query", "top_k"), [("가" * 2000, None), (" 가 ", 1), ("가", 20)]
)
def test_law01_ac13_bounds_pass(
    repository: fakes.FakeRepository, query: str, top_k: int | None
) -> None:
    """경계값은 통과한다."""
    # when / then
    assert _search(query, top_k).missing_references == []


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("주택임대차보호법 제3조의2", [f"{fakes.ACT} 제3조의2"]),
        ("주택 임대차 보호법 제3조의2 제1항", [f"{fakes.ACT} 제3조의2"]),
        ("주임법 3조의2", [f"{fakes.ACT} 제3조의2"]),
        ("주택임대차보호법 시행령 제8조", [f"{fakes.DECREE} 제8조"]),
        (
            "민법 제618조, 제623조 및 제635조",
            ["민법 제618조", "민법 제623조", "민법 제635조"],
        ),
        ("「민법」 제623조·제618조", ["민법 제623조", "민법 제618조"]),
    ],
)
def test_law01_ac8_direct_lookup(
    repository: fakes.FakeRepository, query: str, expected: list[str]
) -> None:
    """법령명과 조문번호가 있으면 적힌 순서로 직접 조회한다."""
    # given
    _set_vectors(repository)

    # when
    result = _search(query)

    # then
    assert _names(result) == expected
    assert {(h.match_type, h.similarity) for h in result.hits} == {("direct", None)}


@pytest.mark.parametrize(
    "query",
    ["난민법 제3조", "상가건물 임대차보호법 제3조", "제3조에 따라 수리한다"],
)
def test_law01_ac9_other_names_are_not_direct(
    repository: fakes.FakeRepository, query: str
) -> None:
    """다른 법령이나 법령명 없는 조문번호는 직접 조회하지 않는다."""
    # given
    _set_vectors(repository)

    # when
    result = _search(query)

    # then
    assert result == LawSearchResult(hits=[], missing_references=[])


def test_law01_ac10_direct_then_semantic(repository: fakes.FakeRepository) -> None:
    """직접 조회 뒤 남은 자리를 겹치지 않게 채우고 없는 조문을 알린다."""
    # given
    near = [9.0, 4.3589, 0.0, 0.0]
    _set_vectors(
        repository, civil_623_0=near, civil_618_0=near, act_1_0=near, act_3_0=near
    )

    # when
    result = _search("주택임대차보호법 제99조와 민법 제623조", top_k=3)

    # then
    assert _names(result) == [
        "민법 제623조",
        f"{fakes.ACT} 제1조",
        f"{fakes.ACT} 제3조",
    ]
    assert [h.match_type for h in result.hits] == ["direct", "semantic", "semantic"]
    assert result.missing_references == [f"{fakes.ACT} 제99조"]

    # when
    limited = _search("민법 제635조, 제618조, 제623조", top_k=2)

    # then
    assert _names(limited) == ["민법 제635조", "민법 제618조"]


def test_law01_ac5_other_model_is_refused(
    repository: fakes.FakeRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """모델이 다르면 유사도를 계산하지 않고, 다시 적재하면 검색된다."""
    # given
    calls: list = []
    original = service._similar
    monkeypatch.setattr(service, "_similar", lambda *a: calls.append(a) or original(*a))

    # when / then
    for other in (fakes.FakeModel("B", 5), fakes.FakeModel("C", 4)):
        monkeypatch.setattr(service.embedding, "get_model", lambda m=other: m)
        with pytest.raises(ServiceUnavailableException, match=NOT_READY):
            _search("보증금")
    assert calls == []

    # when
    newer = fakes.FakeModel("B", 5)
    monkeypatch.setattr(service.embedding, "get_model", lambda: newer)
    loader.load(fakes.snapshot_of(), newer, repository)

    # then
    assert {(a.model_id, a.dimension) for a in repository.data.articles} == {("B", 5)}
    assert _search("보증금").hits
    repository.data.articles[0].model_id = "A"
    with pytest.raises(ServiceUnavailableException, match=NOT_READY):
        _search("보증금")


def test_law01_ac6_search_loads_model_once(
    repository: fakes.FakeRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """동시에 처음 검색해도 한 번만 읽고, 실패한 읽기는 다음에 다시 한다."""
    # given
    counting = CountingModel(fail_first=True)
    loader.load(
        fakes.snapshot_of(), fakes.FakeModel(counting.model_id, 1024), repository
    )
    monkeypatch.setattr(service.embedding, "get_model", lambda: counting)

    # when
    with pytest.raises(ServiceUnavailableException, match=UNAVAILABLE):
        _search("보증금")
    threads = [threading.Thread(target=_search, args=("보증금",)) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    _search("보증금")

    # then
    assert counting.loads == 2


def test_law01_ac7_missing_model_files(
    repository: fakes.FakeRepository,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """모델 파일이 없으면 직접 조회할 조문이 있어도 E3다."""
    # given
    missing = embedding.BgeM3(tmp_path)
    monkeypatch.setattr(service.embedding, "get_model", lambda: missing)

    # when / then
    with pytest.raises(ServiceUnavailableException, match=UNAVAILABLE):
        _search("민법 제623조")


@pytest.mark.parametrize("case", ["ok", "empty", "one_law", "inference", "db"])
def test_law01_ac14_failures_hide_question(
    repository: fakes.FakeRepository,
    model: QueryModel,
    caplog: pytest.LogCaptureFixture,
    case: str,
) -> None:
    """실패마다 정해진 예외를 내고 질문을 로그와 메시지에 남기지 않는다."""
    # given
    secret = "특정문자열12345"
    caplog.set_level(logging.DEBUG)
    expected = {
        "empty": NOT_READY,
        "one_law": NOT_READY,
        "inference": UNAVAILABLE,
        "db": UNAVAILABLE,
    }

    def fail(*_args: object) -> None:
        if case == "db":
            raise OperationalError(secret, {}, Exception(secret))
        raise RuntimeError(secret)

    if case == "empty":
        repository.data = fakes.FakeRepository().data
    elif case == "one_law":
        repository.data.laws.pop()
    elif case == "inference":
        model.embed = fail
    elif case == "db":
        repository.read = fail

    # when
    message = ""
    try:
        _search(secret)
    except ServiceUnavailableException as error:
        message = error.message
        assert error.__context__ is None or error.__suppress_context__

    # then
    assert message == expected.get(case, "")
    assert secret not in caplog.text + message


@pytest.mark.parametrize("vectors", [[[1.0]], [[float("nan")] * 4], [[0.0] * 4], []])
def test_law01_ac23_bad_query_vector(
    repository: fakes.FakeRepository, model: QueryModel, vectors: list
) -> None:
    """모델이 잘못된 벡터를 주면 E3다."""
    # given
    model.embed = lambda _texts: vectors

    # when / then
    with pytest.raises(ServiceUnavailableException, match=UNAVAILABLE):
        _search("보증금")
