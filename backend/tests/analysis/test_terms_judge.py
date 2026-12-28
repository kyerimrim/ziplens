"""ANL-04 근거 조문, 출력, 인용, 설명."""

import pytest

from backend.core.exceptions import ServiceUnavailableException
from backend.llm import LlmReply
from backend.tests.analysis.terms_samples import (
    ACT,
    CIVIL,
    PLAIN,
    FakeClient,
    FakeLaws,
    answer,
    article,
    check,
    cite,
    codes,
    data,
)


@pytest.fixture
def laws(monkeypatch):
    """가짜 법령."""
    return FakeLaws(monkeypatch)


def _hits(*numbers):
    return [article(ACT, f"제{n}조") for n in numbers]


@pytest.mark.parametrize(
    ("numbers", "sent"), [((1, 2, 3, 4, 5), 7), ((1, 2, 3, 4, 10), 6)]
)
def test_anl04_ac12_evidence_includes_mandatory(laws, numbers, sent) -> None:
    """검색 결과에 강행규정 두 조문을 겹치지 않게 더한다."""
    # given
    laws.hits = _hits(*numbers)
    client = FakeClient(
        lambda term: answer(citations=[cite(number="제1조")], explanation="확인하세요.")
    )

    # when
    check(data(PLAIN, "주차는 1대만 한다."), client)

    # then
    assert all(c.count('"article_number"') == sent for c in client.contents)
    assert laws.lookups.count((CIVIL, "제652조")) == 1
    assert laws.lookups.count((ACT, "제10조")) == (0 if 10 in numbers else 1)


def _raise(*args):
    raise ServiceUnavailableException()


def _no_652(law, number):
    if number == "제652조":
        raise ServiceUnavailableException()
    return article(law, number)


@pytest.mark.parametrize(
    ("hits", "find", "code"),
    [
        ([], article, "NO_RELATED_ARTICLE"),
        (_raise, article, "LAW_UNAVAILABLE"),
        (None, _no_652, "LAW_UNAVAILABLE"),
    ],
)
def test_anl04_ac12_law_failures_skip_llm(laws, hits, find, code) -> None:
    """조문이 없거나 조회하지 못하면 LLM을 부르지 않는다."""
    # given
    if hits is not None:
        laws.hits = hits
    laws.find = find
    client = FakeClient()

    # when
    result = check(data(PLAIN), client)

    # then
    assert codes(result) == [code]
    assert client.contents == []


def _rejected(failure="invalid_output"):
    return LlmReply(failure=failure)


@pytest.mark.parametrize(
    ("output", "code"),
    [
        (answer("unsure"), "LLM_UNSURE"),
        ({"verdict": "maybe"}, "LLM_INVALID_OUTPUT"),
        (_rejected(), "LLM_INVALID_OUTPUT"),
        (answer(explanation="   "), "LLM_INVALID_OUTPUT"),
        (answer() | {"explanation": ""}, "LLM_INVALID_OUTPUT"),
        (answer(explanation="가" * 1001), "LLM_INVALID_OUTPUT"),
        (answer(citations=[cite()] * 11), "LLM_INVALID_OUTPUT"),
    ],
)
def test_anl04_ac13_bad_output_is_not_retried(laws, output, code) -> None:
    """쓸 수 없는 출력은 다시 요청하지 않고 조문과 설명을 버린다."""
    # given
    client = FakeClient(lambda term: output)

    # when
    signal = check(data(PLAIN), client).signals[0]

    # then
    assert signal.reason_code == code
    assert signal.articles == [] and signal.explanation is None
    assert len(client.contents) == 1


def test_anl04_ac13_limits_are_inclusive(laws) -> None:
    """1,000자 설명과 인용 10개는 통과한다."""
    # given
    client = FakeClient(
        lambda term: answer(explanation="가" * 1000, citations=[cite()] * 10)
    )

    # when / then
    assert codes(check(data(PLAIN), client)) == ["LLM_NO_ISSUE"]


@pytest.mark.parametrize("verdict", ["no_issue", "needs_check"])
@pytest.mark.parametrize(
    ("citations", "numbers"),
    [
        ([], []),
        ([cite(quote="원문에 없는 구절을 적었습니다")], []),
        ([cite(number="제99조")], []),
        ([cite(CIVIL, "제652조")], ["제652조"]),
    ],
)
def test_anl04_ac14_unverified_citations(laws, verdict, citations, numbers) -> None:
    """검색 결과 조문의 올바른 인용이 없으면 보류한다."""
    # given
    client = FakeClient(
        lambda term: answer(verdict, "확인하세요.", citations=citations)
    )

    # when
    signal = check(data(PLAIN), client).signals[0]

    # then
    assert signal.reason_code == "CITATION_UNVERIFIED"
    assert [a.article_number for a in signal.articles] == numbers
    assert ("검토가 필요한" in signal.reason) == (verdict == "needs_check")


def test_anl04_ac14_mandatory_in_search_results_counts(laws) -> None:
    """강행규정이 검색 결과에도 있으면 정상 판정이다."""
    # given
    laws.hits = [article(CIVIL, "제652조")]
    client = FakeClient(
        lambda term: answer(
            explanation="확인하세요.", citations=[cite(CIVIL, "제652조")]
        )
    )

    # when / then
    assert codes(check(data(PLAIN), client)) == ["LLM_NO_ISSUE"]


@pytest.mark.parametrize(
    "text", ["민법 제750조를 보세요.", "제3조를 보세요.", "안전한 특약입니다."]
)
def test_anl04_ac15_bad_explanation(laws, text) -> None:
    """검증할 수 없는 설명은 버리고 검증된 조문은 남긴다."""
    # given
    client = FakeClient(lambda term: answer(explanation=text))

    # when
    result = check(data(PLAIN), client)
    signal = result.signals[0]

    # then
    assert signal.reason_code == "EXPLANATION_UNVERIFIED"
    assert signal.explanation is None and signal.articles
    assert text not in result.model_dump_json()


FAILED = cite(number="제99조", quote="근거에 없는 조문의 구절입니다")


@pytest.mark.parametrize(
    ("text", "failed", "code"),
    [
        (f"{ACT} 제6조의3을 확인하세요.", FAILED, "LLM_RISK_FOUND"),
        (f"{ACT} 제6조의3과 {ACT} 제99조", FAILED, "EXPLANATION_UNVERIFIED"),
        ("원문을 확인하세요.", FAILED, "EXPLANATION_UNVERIFIED"),
        (
            f"{ACT} 제6조의3을 확인하세요.",
            cite(quote="원문에 없는 구절을 적었습니다"),
            "EXPLANATION_UNVERIFIED",
        ),
        (
            f"{ACT} 제6조의3을 확인하세요.",
            cite(number="6의3"),
            "EXPLANATION_UNVERIFIED",
        ),
    ],
)
def test_anl04_ac25_mixed_citations(laws, text, failed, code) -> None:
    """실패한 인용이 섞이면 정상 인용에만 근거한 설명만 쓴다."""
    # given
    client = FakeClient(
        lambda term: answer("needs_check", text, citations=[cite(), failed])
    )

    # when
    result = check(data(PLAIN), client)
    signal = result.signals[0]

    # then
    assert signal.reason_code == code
    assert (signal.explanation is None) == (code != "LLM_RISK_FOUND")
    assert [a.article_number for a in signal.articles] == ["제6조의3"]
    assert failed["quote"] not in result.model_dump_json()
    trace = result.llm_traces[signal.signal_id]
    assert (trace.citation_count, trace.verified_count) == (2, 1)
