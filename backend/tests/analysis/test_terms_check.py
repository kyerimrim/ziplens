"""ANL-04 목록 상태, 신호, 최종 상태, 재점검."""

import json

import pytest

from backend.analysis.terms.checker import run
from backend.core.exceptions import ServiceUnavailableException
from backend.core.signals import Signal, SignalStatus
from backend.document.review.service import prepare_analysis
from backend.tests.analysis import check_samples
from backend.tests.analysis.terms_samples import (
    ACT,
    PLAIN,
    RENEWAL,
    FakeClient,
    FakeClock,
    FakeLaws,
    answer,
    article,
    check,
    cite,
    codes,
    data,
    llm,
)

CHECK, NONE, HOLD = SignalStatus.CHECK, SignalStatus.NONE, SignalStatus.HOLD


@pytest.fixture
def laws(monkeypatch):
    """가짜 법령."""
    return FakeLaws(monkeypatch)


def test_anl04_ac22_signal_new_fields_default_empty() -> None:
    """ANL-03의 신호는 두 필드가 비어 있다."""
    # when
    signals = check_samples.run().signals

    # then
    assert all(isinstance(s, Signal) for s in signals)
    assert all(s.articles == [] and s.explanation is None for s in signals)


def test_anl04_ac1_signals_order_status_and_evidence(laws) -> None:
    """신호의 순서와 상태, LLM 신호의 조문과 설명."""
    # given
    client = FakeClient(
        lambda term: answer("needs_check" if term == RENEWAL else "no_issue")
    )

    # when
    result = check(data(PLAIN, RENEWAL), client)

    # then
    assert [s.signal_id for s in result.signals] == [
        "TERM_LLM:contract.special_terms[1]",
        "TERM_RENEWAL:contract.special_terms[2]",
        "TERM_LLM:contract.special_terms[2]",
    ]
    assert [s.status for s in result.signals] == [NONE, CHECK, CHECK]
    assert all(s.articles and s.explanation for s in llm(result))
    assert result.signals[1].evidence[0].value == RENEWAL


@pytest.mark.parametrize(
    ("special", "code"),
    [
        ("no_contract", "DOCUMENT_MISSING"),
        (None, "FIELD_MISSING"),
        (True, "NO_TERMS"),
        (False, "FIELD_UNCONFIRMED"),
    ],
)
def test_anl04_ac2_list_states(laws, special, code) -> None:
    """목록을 점검할 수 없으면 신호 하나만 내고 LLM을 부르지 않는다."""
    # given
    input_data = data(confirmed=special is not False)
    if special == "no_contract":
        input_data = input_data.model_copy(update={"contract": None})
    elif special is None:
        fields = input_data.contract.model_copy(
            update={"special_terms": check_samples.value(None)}
        )
        input_data = input_data.model_copy(update={"contract": fields})
    client = FakeClient()

    # when
    result = check(input_data, client)

    # then
    assert codes(result) == [code]
    assert client.contents == [] and laws.searches == []


def _all(law, number):
    return article(law, number)


def _none(law, number):
    return None


def _down(law, number):
    raise ServiceUnavailableException()


def _one(law, number):
    if number == "제3조의2":
        raise ServiceUnavailableException()
    return article(law, number)


@pytest.mark.parametrize(
    ("find", "numbers"),
    [
        (_all, ["제3조", "제3조의2", "제10조"]),
        (_none, []),
        (_down, []),
        (_one, ["제3조", "제10조"]),
    ],
)
def test_anl04_ac6_rule_articles(laws, find, numbers) -> None:
    """조회한 조문만 담고 빠지면 사유에 알린다."""
    # given
    laws.find = find

    # when
    signal = check(data("전입신고를 하지 않기로 한다.", approved=None)).signals[0]

    # then
    assert signal.status == CHECK
    assert [a.article_number for a in signal.articles] == numbers
    assert ("불러오지 못했습니다" in signal.reason) == (len(numbers) < 3)


def test_anl04_ac7_blocked_keeps_rules(laws) -> None:
    """미승인이면 규칙만 점검하고 보류 하나를 맨 뒤에 낸다."""
    # given
    client = FakeClient()

    # when
    result = check(data(RENEWAL, PLAIN, approved=None, block="승인 전입니다."), client)

    # then
    assert codes(result) == ["TERM_RISK_FOUND", "EXTERNAL_BLOCKED"]
    assert result.signals[-1].signal_id == "TERM_LLM:contract.special_terms"
    assert "승인 전입니다." in result.signals[-1].reason
    assert client.contents == [] and laws.searches == []


def test_anl04_ac16_unconfirmed_terms(laws) -> None:
    """미확인이면 위험은 알리고 신호 없음은 보류한다."""
    # given
    both, only_llm, neither = RENEWAL, "애완동물을 금지한다.", PLAIN
    client = FakeClient(
        lambda term: answer("no_issue" if term == neither else "needs_check")
    )

    # when
    result = check(data(both, only_llm, neither, confirmed=False), client)
    confirmed = check(data(both, only_llm, neither), client)
    unreadable = check(
        data(both, only_llm, neither, confirmed=False, unreadable=[2]), client
    )

    # then
    assert result.signals[0].rule_id == "TERMS"
    assert result.signals[0].reason_code == "FIELD_UNCONFIRMED"
    assert [s.status for s in result.signals[1:]] == [CHECK, CHECK, CHECK, HOLD]
    assert result.signals[-1].reason_code == "FIELD_UNCONFIRMED"
    assert all("원문" in s.reason or "원본" in s.reason for s in result.signals)
    assert llm(confirmed)[-1].status == NONE
    assert "아직 확인하지 않은" not in "".join(s.reason for s in confirmed.signals)
    assert unreadable.signals == result.signals


@pytest.mark.parametrize("confirmed", [True, False])
def test_anl04_ac17_stages(laws, confirmed) -> None:
    """원시, 검증 후, 최종 판정을 구분하고 서버 전용 필드는 직렬화하지 않는다."""
    # given
    bad = [cite(quote="원문에 없는 구절을 적었습니다")]
    outputs = {
        RENEWAL: answer("no_issue"),
        "틀린 인용 특약": answer("needs_check", citations=bad),
        "형식 오류 특약": {"verdict": "no_issue"},
    }
    client = FakeClient(lambda term: outputs[term])

    # when
    result = check(data(*outputs, confirmed=confirmed), client)

    # then
    ids = [f"TERM_LLM:contract.special_terms[{n}]" for n in (1, 2, 3)]
    finals = {s.signal_id: s for s in result.signals}
    assert result.signals[0 if confirmed else 1].status == CHECK
    assert finals[ids[0]].reason_code == "JUDGEMENT_CONFLICT"
    assert finals[ids[0]].explanation is None and finals[ids[0]].articles
    assert [result.llm_traces[i].verdict for i in ids[:2]] == [
        "no_issue",
        "needs_check",
    ]
    assert ids[2] not in result.llm_traces
    assert [result.initial_statuses[i] for i in ids] == [NONE, HOLD, HOLD]
    assert [finals[i].status for i in ids] == [HOLD, HOLD, HOLD]
    dumped = json.loads(result.model_dump_json())
    assert set(dumped) == {"signals"}


def test_anl04_ac18_rechecks_edited_terms(laws) -> None:
    """고친 특약은 처음부터 다시 점검하고, 승인하지 않으면 전송하지 않는다."""
    # given
    client = FakeClient()
    check(data("이전 특약 문장입니다."), client)

    # when
    after = check(data("고친 특약 문장입니다."), client)

    # then
    assert laws.searches == ["이전 특약 문장입니다.", "고친 특약 문장입니다."]
    assert len(client.contents) == 2
    assert "이전 특약" not in after.model_dump_json()

    # when: 승인 없이 DOC-03의 분석 준비를 거친다
    request = _unapproved_request()
    blocked = run(prepare_analysis(request), client, FakeClock())

    # then
    assert llm(blocked)[0].reason_code == "EXTERNAL_BLOCKED"
    assert len(client.contents) == 2
    assert ACT


def _unapproved_request():
    from backend.analysis.schemas import SpecialTerm
    from backend.document.review.candidates import first
    from backend.document.review.schemas import AnalyzeRequest

    fields = check_samples.contract().model_copy(
        update={
            "special_terms": check_samples.value(
                [SpecialTerm(number=1, text="고친 특약 문장입니다.")]
            )
        }
    )
    return AnalyzeRequest(
        contract=fields,
        registry=None,
        identity_matches=[],
        contract_extraction_id="c1",
        registry_extraction_id=None,
        masking_states=[first(fields, None, "c1")],
    )
