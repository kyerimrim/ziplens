"""실제 PostgreSQL로 저장과 롤백을 확인한다."""

import pytest
from sqlalchemy import Engine, create_engine, event

from backend.law import embedding, loader, service, snapshot
from backend.law.citations import verify_citations
from backend.law.repository import LawRepository
from backend.law.schemas import (
    Citation,
    CitationRequest,
    LawData,
    LawSearchRequest,
)
from backend.tests.law import fakes

pytestmark = pytest.mark.integration


def _sorted(data: LawData) -> tuple:
    """행 순서와 무관하게 비교한다."""
    return (
        sorted(data.laws, key=lambda law: law.law_name),
        sorted(data.articles, key=lambda a: (a.law_name, a.article_no, a.branch_no)),
    )


def _loaded(engine: Engine) -> tuple[LawRepository, tuple]:
    """모델 A로 적재한 저장소와 그 내용을 돌려준다."""
    repository = LawRepository(engine)
    loader.load(fakes.snapshot_of(), fakes.FakeModel(), repository)
    return repository, _sorted(repository.read())


def test_law01_ac16_write_error_rolls_back(law_engine: Engine) -> None:
    """DB에 쓰는 중 오류가 나면 모두 이전과 같다."""
    # given
    repository, before = _loaded(law_engine)

    def fail(_conn, _cursor, statement: str, *_args: object) -> None:
        if statement.startswith("INSERT INTO law_articles"):
            raise OSError("disk")

    event.listen(law_engine, "before_cursor_execute", fail)

    # when
    with pytest.raises(OSError, match="disk"):
        loader.load(
            fakes.snapshot_of("2026-02-03"), fakes.FakeModel("B", 5), repository
        )
    event.remove(law_engine, "before_cursor_execute", fail)

    # then
    assert _sorted(repository.read()) == before


def test_law01_ac16_too_long_article_keeps_old_data(law_engine: Engine) -> None:
    """8,192토큰을 넘는 조문이 있으면 실제 모델이 거부하고 이전 자료가 남는다."""
    # given
    repository, before = _loaded(law_engine)
    data = fakes.snapshot_of("2026-02-03")
    data.laws[0].articles[0].text = "보증금 " * 9000

    # when
    with pytest.raises(ValueError, match="8192"):
        loader.load(data, embedding.BgeM3(), repository)

    # then
    assert _sorted(repository.read()) == before


def test_law01_ac16_other_dimension_replaces_or_keeps(law_engine: Engine) -> None:
    """다른 차원의 적재는 중간에 실패하면 그대로고, 성공하면 스키마 변경 없이 바뀐다."""
    # given
    repository, before = _loaded(law_engine)
    broken = fakes.FakeModel("B", 5)
    broken.embed = lambda texts: [[1.0] * 5] + [[1.0]] * (len(texts) - 1)

    # when
    with pytest.raises(ValueError, match="차원"):
        loader.load(fakes.snapshot_of("2026-02-03"), broken, repository)

    # then
    assert _sorted(repository.read()) == before

    # when
    loader.load(fakes.snapshot_of("2026-02-03"), fakes.FakeModel("B", 5), repository)

    # then
    after = repository.read().articles
    assert {(a.model_id, a.dimension, len(a.embedding)) for a in after} == {("B", 5, 5)}


def _connect(monkeypatch: pytest.MonkeyPatch, engine: Engine, model: object) -> None:
    """검색이 임시 DB와 주어진 모델을 쓰게 한다."""
    monkeypatch.setattr(service, "LawRepository", lambda: LawRepository(engine))
    monkeypatch.setattr(service.embedding, "get_model", lambda: model)
    monkeypatch.setattr(service.settings, "LAW_MIN_SIMILARITY", -1.0)


def test_law01_ac16_old_model_still_searches_after_failure(
    law_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """적재가 실패하면 이전 모델로 계속 검색된다."""
    # given
    repository, _ = _loaded(law_engine)
    broken = fakes.FakeModel("B", 5)
    broken.embed = lambda _texts: []
    with pytest.raises(ValueError, match="개수"):
        loader.load(fakes.snapshot_of("2026-02-03"), broken, repository)
    _connect(monkeypatch, law_engine, fakes.FakeModel())

    # when
    result = service.search_laws(LawSearchRequest(query="보증금"))

    # then
    assert len(result.hits) == 5


def test_law01_ac17_committed_snapshot_status_and_search(
    law_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """커밋된 수집본의 조문 수와 날짜가 상태에 있고 모든 필드에 값이 있다."""
    # given
    data, model = snapshot.read(), fakes.FakeModel()
    loader.load(data, model, LawRepository(law_engine))
    _connect(monkeypatch, law_engine, model)

    # when
    statuses = service.get_law_statuses()
    hits = service.search_laws(LawSearchRequest(query="보증금", top_k=20)).hits
    articles = [
        service.find_article(law.law_name, a.article_number)
        for law in data.laws
        for a in law.articles
    ]

    # then
    assert [(s.law_name, s.article_count, s.effective_date) for s in statuses] == [
        (law.law_name, len(law.articles), law.effective_date) for law in data.laws
    ]
    assert {s.collected_at for s in statuses} == {data.collected_at}
    assert len(hits) == 20
    for article in articles + [hit.article for hit in hits]:
        assert all(article.model_dump().values())
        assert article.source_url.startswith("https://www.law.go.kr/")


def test_law01_ac25_search_sees_one_point_in_time(
    law_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """조회 사이에 적재가 커밋돼도 그 검색은 이전 자료만 본다."""
    # given
    model = fakes.FakeModel()
    loader.load(fakes.snapshot_of(), model, LawRepository(law_engine))
    _connect(monkeypatch, law_engine, model)
    writer = create_engine(law_engine.url)
    done: list[bool] = []

    def reload(_conn, _cursor, statement: str, *_args: object) -> None:
        if "FROM law_articles" in statement and not done:
            done.append(True)
            newer = fakes.snapshot_of("2026-02-03", decree=["제9조"])
            loader.load(newer, model, LawRepository(writer))

    event.listen(law_engine, "before_cursor_execute", reload)

    def seen() -> tuple:
        hits = service.search_laws(LawSearchRequest(query="보증금", top_k=20)).hits
        return (
            {str(h.article.collected_at) for h in hits},
            {h.article.article_number for h in hits} & {"제8조", "제9조"},
        )

    # when
    during, after = seen(), seen()
    writer.dispose()

    # then
    assert done == [True]
    assert during == ({"2026-01-02"}, {"제8조"})
    assert after == ({"2026-02-03"}, {"제9조"})


def test_law02_ac15_citations_against_real_db(
    law_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """실제 DB에서 읽은 조문을 근거로 인용을 검증한다."""
    # given
    model = fakes.FakeModel()
    loader.load(snapshot.read(), model, LawRepository(law_engine))
    _connect(monkeypatch, law_engine, model)
    article = service.find_article(fakes.CIVIL, "제623조")
    quote = "임대인은 목적물을 임차인에게 인도하고"

    # when
    result = verify_citations(
        CitationRequest(
            citations=[
                Citation(law_name=fakes.CIVIL, article_number=number, quote=quote)
                for number in ("제623조", "제750조")
            ],
            text="",
            evidence=[article],
        )
    )

    # then
    assert [c.status for c in result.checks] == ["VERIFIED", "NOT_IN_EVIDENCE"]
    assert result.checks[0].article.source_url.startswith("https://www.law.go.kr/")
