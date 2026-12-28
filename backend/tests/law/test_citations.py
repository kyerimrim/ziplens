import logging
import time

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from backend.core.exceptions import BadRequestException, ServiceUnavailableException
from backend.law import service
from backend.law.citations import verify_citations
from backend.law.schemas import Citation, CitationRequest, CitationResult, LawArticle
from backend.tests.law import fakes

QUOTE = "임대인은 목적물을 임차인에게 인도하고"
ACT_QUOTE = "임대차는 그 등기(登記)가 없는 경우에도"
MARK = "표식문자열XYZ123"


@pytest.fixture
def evidence(law_repository: fakes.FakeRepository) -> list[LawArticle]:
    """근거로 쓰는 주택임대차보호법 제3조, 민법 제618조와 제623조."""
    return [
        service.find_article(law, number)
        for law, number in (
            (fakes.ACT, "제3조"),
            (fakes.CIVIL, "제618조"),
            (fakes.CIVIL, "제623조"),
        )
    ]


def cite(
    law_name: str = fakes.CIVIL, number: str = "제623조", quote: str = QUOTE
) -> Citation:
    """인용 하나를 만든다. 기본값은 올바른 민법 제623조 인용이다."""
    return Citation(law_name=law_name, article_number=number, quote=quote)


def verify(
    evidence: list[LawArticle], *citations: Citation, text: str = ""
) -> CitationResult:
    """인용과 본문을 검증한다."""
    return verify_citations(
        CitationRequest(citations=list(citations), text=text, evidence=evidence)
    )


def statuses(result: object) -> list[str]:
    """판정 상태의 목록."""
    return [check.status for check in result.checks]


def test_law02_ac1_verified_article_comes_from_db(
    evidence: list[LawArticle],
) -> None:
    """통과한 인용의 조문은 DB의 값이다. 근거의 수집일만 달라도 통과한다."""
    # given
    stored = evidence[2]
    other = stored.model_copy(update={"collected_at": "2000-01-01"})

    # when
    result = verify([other], cite())
    spaced = verify(evidence, cite("주 임 법", "제 3 조", ACT_QUOTE))

    # then
    assert statuses(result) == ["VERIFIED"]
    assert result.checks[0].article == stored
    article = spaced.checks[0].article
    assert (article.law_name, article.article_number) == (fakes.ACT, "제3조")


def test_law02_ac2_not_in_evidence(evidence: list[LawArticle]) -> None:
    """근거에 없는 조문은 DB에 있든 없든 거부한다."""
    # when
    result = verify(
        evidence,
        cite(number="제635조"),
        cite("형법", "제347조"),
        cite(number="제999조"),
    )

    # then
    assert statuses(result) == ["NOT_IN_EVIDENCE"] * 3
    assert [c.article for c in result.checks] == [None] * 3


def test_law02_ac3_deleted_article_is_not_found(
    evidence: list[LawArticle], law_repository: fakes.FakeRepository
) -> None:
    """근거에 있어도 DB에서 지워졌으면 NOT_FOUND다."""
    # given
    data = law_repository.data
    data.articles = [a for a in data.articles if a.article_no != 623]

    # when
    result = verify(evidence, cite())

    # then
    assert statuses(result) == ["NOT_FOUND"]


def test_law02_ac4_bad_format_keeps_order(evidence: list[LawArticle]) -> None:
    """형식이 틀린 인용은 예외 없이 INVALID_FORMAT이고 순서가 유지된다."""
    # when
    result = verify(
        evidence,
        cite(law_name=" "),
        cite(number="제3조제1항"),
        cite(number="623조"),
        cite(number=""),
        cite(),
    )

    # then
    assert statuses(result) == ["INVALID_FORMAT"] * 4 + ["VERIFIED"]


def test_law02_ac5_ignored_notation(evidence: list[LawArticle]) -> None:
    """줄바꿈, 한자 괄호, 개정 표시, 가운뎃점 차이는 무시한다."""
    # given
    quote = "마쳤을 때에는 제1항을 준용한다. 임대차가 끝나기 전에"
    paragraph = "경우에는 「민법」 제575조제1항·제3항 및 같은 법 제578조를 준용한다. ⑥"
    plain = "임차주택의 양수인(그 밖에 임대할 권리를\n승계한 자를 포함한다)은 임대인의"

    # when
    result = verify(
        evidence,
        cite(fakes.ACT, "제3조", quote),
        cite(fakes.ACT, "제3조", paragraph),
        cite(fakes.ACT, "제3조", plain),
    )

    # then
    assert statuses(result) == ["VERIFIED"] * 3


@pytest.mark.parametrize(
    "quote",
    [
        "임대인은 목적물을 임차인에게 인도하지",
        "필요한 상태를 유지하게 할 의무를 부담하지 아니한다",
        "임대차는 그 등기가 없는 경우에도",
        "임대인은 목적물을…의무를 부담한다.",
        "임대인은 목적물을 유지하게 할 의무를",
        "",
        "임대인은 목적물을 임",
        "제623조(임대인의 의무)",
    ],
)
def test_law02_ac6_quote_mismatch(evidence: list[LawArticle], quote: str) -> None:
    """원문에 이어진 그대로 없거나 짧은 구절은 거부한다."""
    # when
    result = verify(evidence, cite(quote=quote))

    # then
    assert statuses(result) == ["QUOTE_MISMATCH"]


def test_law02_ac6_ten_characters_pass(evidence: list[LawArticle]) -> None:
    """정리한 뒤 10자인 올바른 구절은 통과한다."""
    # when
    result = verify(evidence, cite(quote="임대인은 목적물을 임차"))

    # then
    assert statuses(result) == ["VERIFIED"]


@pytest.mark.parametrize("case", ["date", "text", "one_of_two"])
def test_law02_ac16_evidence_version_mismatch(
    evidence: list[LawArticle], case: str
) -> None:
    """근거의 시행일이나 원문이 DB와 다르면 구절보다 먼저 거부한다."""
    # given
    stored = evidence[2]
    update = {"effective_date": "2000-01-01"} if case == "date" else {}
    changed = stored.model_copy(update=update or {"text": stored.text + "."})
    used = [stored, changed] if case == "one_of_two" else [changed]

    # when
    result = verify(
        used, cite(), cite(quote="없는 구절입니다 정말로"), text="민법 제623조"
    )

    # then
    assert statuses(result) == ["EVIDENCE_MISMATCH"] * 2
    assert result.checks[0].article is None
    assert result.text_issues == ["UNVERIFIED_ARTICLE"]


@pytest.mark.parametrize("name", ["독일 민법", "구 민법", "난민법"])
def test_law02_ac17_other_law_in_citations(
    evidence: list[LawArticle], name: str
) -> None:
    """수식어가 붙은 법령명의 인용은 근거에 없는 것이다."""
    # when
    result = verify(evidence, cite(law_name=name))

    # then
    assert statuses(result) == ["NOT_IN_EVIDENCE"]


@pytest.mark.parametrize("number", ["제0623조", "제623조의02", "제3조의2의3"])
def test_law02_ac18_bad_number_in_citations(
    evidence: list[LawArticle], number: str
) -> None:
    """잘못된 조문번호는 INVALID_FORMAT이다."""
    # when
    result = verify(evidence, cite(number=number))

    # then
    assert statuses(result) == ["INVALID_FORMAT"]


def limit_cases(extra: int) -> dict[str, dict]:
    """항목마다 상한에 extra를 더한 요청 값."""
    article = LawArticle(
        law_name=fakes.CIVIL,
        article_number="제623조",
        title="t",
        text="t",
        effective_date="2020-01-01",
        collected_at="2020-01-01",
        source_url="u",
    )
    base = {"citations": [], "text": "", "evidence": []}
    return {
        "text": base | {"text": "가" * (20_000 + extra)},
        "citations": base | {"citations": [cite()] * (100 + extra)},
        "evidence": base | {"evidence": [article] * (20 + extra)},
        "quote": base | {"citations": [cite(), cite(quote="가" * (10_000 + extra))]},
        "law_name": base | {"citations": [cite(law_name="가" * (200 + extra))]},
        "article_number": base | {"citations": [cite(number="가" * (50 + extra))]},
    }


@pytest.mark.parametrize("name", list(limit_cases(0)))
def test_law02_ac20_limits(law_repository: fakes.FakeRepository, name: str) -> None:
    """상한과 같으면 받고 넘으면 입력값 없이 전체를 거부한다."""
    # given
    reads: list[int] = []
    read = law_repository.read
    law_repository.read = lambda: reads.append(1) or read()

    # when
    verify_citations(CitationRequest(**limit_cases(0)[name]))
    reads.clear()
    with pytest.raises(BadRequestException) as error:
        verify_citations(CitationRequest(**limit_cases(1)[name]))

    # then
    assert name in error.value.message
    assert "가가" not in error.value.message
    assert any(c.isdigit() for c in error.value.message)
    assert reads == []


def test_law02_ac22_validation_error_hides_input() -> None:
    """타입이 틀린 입력의 오류 문자열에 입력값이 없다."""
    # when
    with pytest.raises(ValidationError) as first:
        Citation(law_name="민법", article_number="제1조", quote=[MARK])
    with pytest.raises(ValidationError) as second:
        CitationRequest(citations=[], text=[MARK], evidence=[])

    # then
    for error in (first.value, second.value):
        assert MARK not in str(error) + repr(error)


@pytest.mark.parametrize("case", ["db", "one_law"])
def test_law02_ac12_failure_is_raised(
    evidence: list[LawArticle], law_repository: fakes.FakeRepository, case: str
) -> None:
    """DB 오류나 자료 누락은 판정이 아니라 예외다."""

    # given
    def fail() -> None:
        raise OperationalError("select", {}, Exception("down"))

    if case == "db":
        law_repository.read = fail
    else:
        law_repository.data.laws.pop()

    # when / then
    with pytest.raises(ServiceUnavailableException):
        verify(evidence, cite())


def test_law02_ac12_calls(
    evidence: list[LawArticle], monkeypatch: pytest.MonkeyPatch
) -> None:
    """근거가 없으면 조회하지 않고, 같은 조문은 한 번만 조회하며 모델은 안 쓴다."""
    # given
    calls: list[str] = []
    find = service.find_article
    monkeypatch.setattr(service, "find_article", lambda *a: calls.append(a) or find(*a))
    monkeypatch.setattr(service.embedding, "get_model", lambda: pytest.fail("model"))

    # when
    empty = verify([], cite(), cite())
    empty_calls = len(calls)
    result = verify(evidence, cite(), cite(quote="가" * 20), cite())

    # then
    assert statuses(empty) == ["NOT_IN_EVIDENCE"] * 2
    assert empty_calls == 0
    assert len(calls) == 1
    assert statuses(result) == ["VERIFIED", "QUOTE_MISMATCH", "VERIFIED"]


def test_law02_ac13_input_is_not_exposed(
    evidence: list[LawArticle],
    law_repository: fakes.FakeRepository,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """입력의 표식 문자열은 로그, 예외, 결과 어디에도 없다."""
    # given
    caplog.set_level(logging.DEBUG)

    # when
    passed = verify(evidence, cite(), text=MARK)
    failed = verify(
        evidence,
        cite(law_name=MARK),
        cite(number=MARK),
        cite(quote=MARK),
        text=MARK,
    )

    def fail() -> None:
        raise OperationalError(MARK, {}, Exception(MARK))

    law_repository.read = fail
    with pytest.raises(ServiceUnavailableException) as error:
        verify(evidence, cite(), text=MARK)

    # then
    assert MARK not in passed.model_dump_json() + failed.model_dump_json()
    assert MARK not in caplog.text + str(error.value)
    assert passed.checks[0].article == evidence[2]
    assert [c.model_dump(exclude={"status"}) for c in failed.checks] == [
        {"article": None}
    ] * 3


def test_law02_ac14_committed_snapshot(
    law_repository: fakes.FakeRepository,
) -> None:
    """수집본의 모든 조문이 원문 전체 인용과 모든 항 표기를 통과한다."""
    for stored in law_repository.data.articles:
        # given
        number = f"제{stored.article_no}조" + (
            f"의{stored.branch_no}" if stored.branch_no else ""
        )
        article = service.find_article(stored.law_name, number)
        quote = article.text.removeprefix(f"{number}({article.title})")
        last = sum(
            line.lstrip()[:1] in "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳" and bool(line.strip())
            for line in article.text.splitlines()
        )
        head = f"{stored.law_name} {number}"
        text = head + "".join(f", {head} 제{n}항" for n in range(1, last + 1))
        citation = cite(stored.law_name, number, quote)

        # when
        result = verify([article], citation, text=text)
        over = verify([article], citation, text=f"{head} 제{last + 1}항")

        # then
        assert statuses(result) == ["VERIFIED"], head
        assert result.text_issues == [], head
        assert over.text_issues == ["PARAGRAPH_NOT_FOUND"], head


@pytest.mark.parametrize("unit", ["<개정", "(賃", " "])
def test_law02_ac21_long_quotes_are_fast(evidence: list[LawArticle], unit: str) -> None:
    """반복 구절 100개도 1초 안에 끝난다."""
    # given
    quote = (unit * 10_000)[:10_000]

    # when
    start = time.perf_counter()
    result = verify(evidence, *[cite(quote=quote)] * 100)

    # then
    assert time.perf_counter() - start < 1
    assert statuses(result) == ["QUOTE_MISMATCH"] * 100
