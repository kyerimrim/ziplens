"""ANL-03 발급일, 규칙의 독립, 문서 없음, 문구, 비노출."""

import logging
import socket
from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker

from backend.analysis.check import check_documents
from backend.analysis.schemas import RightStatus
from backend.core.signals import Signal, SignalEvidence
from backend.document.review.schemas import PendingField
from backend.tests.analysis.check_samples import (
    ADDRESS,
    NOW,
    TODAY,
    codes,
    contract,
    data,
    mortgage,
    of,
    owners,
    parties,
    registry,
    restriction,
    run,
    value,
)

RULES = [
    "ADDRESS",
    "OWNER",
    "IDENTITY",
    "GAPGU_RIGHT",
    "MORTGAGE",
    "EULGU_RIGHT",
    "ISSUED_DATE",
]


def test_anl03_ac1_clean_documents():
    """기준 문서는 7개 모두 신호 없음인지 확인한다."""
    # when
    result = run()
    # then
    assert [s.rule_id for s in result.signals] == RULES
    assert {s.status for s in result.signals} == {"신호 없음"}
    assert [s.reason_code for s in result.signals] == [
        "ADDRESS_MATCH",
        "OWNER_MATCH",
        "IDENTITY_MATCH",
        *["NO_ACTIVE_RIGHT"] * 3,
        "REGISTRY_ISSUED_TODAY",
    ]
    assert result.cancelled_rights == []
    assert result.analysis_date == result.issued_date == TODAY
    assert result.elapsed_days == 0
    assert "동일인이라는 뜻은 아닙" in result.signals[1].reason


@pytest.mark.parametrize(
    ("issued", "code", "elapsed"),
    [
        (value(TODAY), "REGISTRY_ISSUED_TODAY", 0),
        (value(date(2026, 12, 27)), "REGISTRY_OUTDATED", 1),
        (value(date(2026, 12, 29)), "ISSUED_DATE_IN_FUTURE", None),
        (value(None), "FIELD_MISSING", None),
        (value(TODAY, confirmed=False), "FIELD_UNCONFIRMED", None),
    ],
)
def test_anl03_ac16_issued_date(issued, code, elapsed):
    """발급일마다 코드, 재열람 안내, 날짜 정보를 확인한다."""
    # when
    result = run(r=registry(issued_date=issued))
    signal = of(result, "ISSUED_DATE")[0]
    # then
    assert signal.reason_code == code
    assert "다시 열람" in signal.reason
    assert ("이 서비스" in signal.reason) is (code == "REGISTRY_OUTDATED")
    assert (result.elapsed_days, result.issued_date) == (elapsed, issued.value)
    assert result.analysis_date == TODAY


@pytest.mark.parametrize(
    ("hour", "minute", "code", "elapsed"),
    [(14, 59, "REGISTRY_ISSUED_TODAY", 0), (15, 0, "REGISTRY_OUTDATED", 1)],
)
def test_anl03_ac17_korea_date(hour, minute, code, elapsed):
    """분석일이 한국 시간의 날짜인지 확인한다."""
    result = run(now=datetime(2026, 12, 28, hour, minute, tzinfo=UTC))
    assert codes(result, "ISSUED_DATE") == [code]
    assert result.elapsed_days == elapsed


def test_anl03_ac17_naive_now():
    """시간대가 없는 now는 오류인지 확인한다."""
    with pytest.raises(ValueError):
        check_documents(data(), datetime(2026, 12, 28))


def test_anl03_ac18_issued_date_is_independent():
    """발급일이 달라도 다른 Signal은 같은지 확인한다."""
    others = [
        [s for s in run(r=registry(issued_date=value(day))).signals[:-1]]
        for day in (TODAY, date(2025, 12, 28), None)
    ]
    assert others[0] == others[1] == others[2]


def test_anl03_ac19_registry_only():
    """계약서가 없으면 필요한 규칙만 보류인지 확인한다."""
    result = run(c=None, r=registry(mortgages=value([mortgage()])))
    assert [s.signal_id for s in result.signals[:3]] == [
        f"{rule}:contract" for rule in RULES[:3]
    ]
    assert {s.reason_code for s in result.signals[:3]} == {"DOCUMENT_MISSING"}
    assert codes(result, "MORTGAGE") == ["RIGHT_ACTIVE"]
    assert codes(result, "ISSUED_DATE") == ["REGISTRY_ISSUED_TODAY"]


def test_anl03_ac19_contract_only():
    """등기부가 없으면 7개 모두 보류이고 날짜 정보가 없는지 확인한다."""
    result = run(r=None)
    assert [(s.signal_id, s.reason_code) for s in result.signals] == [
        (f"{rule}:registry", "DOCUMENT_MISSING") for rule in RULES
    ]
    assert (result.analysis_date, result.issued_date, result.elapsed_days) == (
        TODAY,
        None,
        None,
    )


def test_anl03_ac20_unrelated_pending_fields():
    """판정에 쓰지 않는 보류 항목은 결과를 바꾸지 않는지 확인한다."""
    # given
    base = data().model_copy(update={"pending_fields": []})
    extra = [
        PendingField(path=f"contract.{name}", reason="missing")
        for name in ("deposit", "start_date")
    ]
    changed = base.model_copy(update={"pending_fields": extra})
    # when / then
    assert check_documents(base, NOW) == check_documents(changed, NOW)


def test_anl03_ac20_reason_priority():
    """보류 사유가 여럿이면 값 없음이 먼저인지 확인한다."""
    reg = registry(property_address=value(ADDRESS, confirmed=False))
    result = run(contract(value(None)), reg)
    assert codes(result, "ADDRESS") == ["FIELD_MISSING"]


def _every_case() -> list:
    """명세 4장의 모든 reason_code가 나오는 입력들."""
    base = "서울특별시 강남구 가상동 12-3"
    road = "서울특별시 강남구 가상로 12 202호"
    addresses = [
        "서울특별시 강남구 가상동 99 202호",
        f"{base} 203호",
        f"{base} 202호",
        "강남구 가상동 12-3 202호",
        base,
        "협의",
    ]
    cases = [run(contract(a)) for a in addresses]
    cases += [
        run(contract(f"{base} 202호"), registry(base, "[건물]")),
        run(contract(road), registry(road_address=value(None))),
        run(contract(road), registry(road_address=value(base))),
        run(contract(landlords=parties("이영희")), results=["불일치"]),
        run(contract(landlords=parties("김철수", "김철수"))),
        run(contract(landlords=parties(value("김철수", confirmed=False)))),
        run(results=["확인 불가"]),
        run(
            r=registry(
                gapgu_restrictions=value([restriction()]),
                mortgages=value([mortgage(status=RightStatus.UNKNOWN)]),
                issued_date=value(date(2020, 1, 1)),
                owners=value(owners("김철수", "박민수")),
            )
        ),
        run(r=registry(issued_date=value(date(2030, 1, 1)))),
        run(r=registry(issued_date=value(None))),
        run(r=None),
    ]
    return cases


def test_anl03_ac21_reasons():
    """모든 코드가 표의 상태로 나오고 사유에 값과 금지어가 없는지 확인한다."""
    # when
    signals = [s for result in _every_case() for s in result.signals]
    # then
    by_status: dict[str, set[str]] = {}
    for s in signals:
        by_status.setdefault(s.status.value, set()).add(s.reason_code)
    assert by_status == {
        "확인 필요": {
            "ADDRESS_MISMATCH",
            "UNIT_MISMATCH",
            "LANDLORD_NOT_OWNER",
            "OWNER_NOT_IN_CONTRACT",
            "IDENTITY_MISMATCH",
            "RIGHT_ACTIVE",
            "REGISTRY_OUTDATED",
        },
        "신호 없음": {
            "ADDRESS_MATCH",
            "ADDRESS_MATCH_NO_UNIT",
            "OWNER_MATCH",
            "IDENTITY_MATCH",
            "NO_ACTIVE_RIGHT",
            "REGISTRY_ISSUED_TODAY",
        },
        "점검 보류": {
            "ADDRESS_INCOMPLETE",
            "UNIT_MISSING",
            "ROAD_ADDRESS_UNAVAILABLE",
            "ADDRESS_TYPE_MISMATCH",
            "ADDRESS_UNPARSABLE",
            "NAME_AMBIGUOUS",
            "NAME_UNCONFIRMED",
            "IDENTITY_UNAVAILABLE",
            "ISSUED_DATE_IN_FUTURE",
            "DOCUMENT_MISSING",
            "FIELD_MISSING",
            "FIELD_UNKNOWN",
            "FIELD_UNCONFIRMED",
        },
    }
    banned = ["안전", "확률", "점수", "사기", "김철수", "이영희", "박민수"]
    banned += ["가상동", "가상로", "120000000", "2026", "2020", "2030"]
    for s in signals:
        assert not [word for word in banned if word in s.reason]


def test_anl03_ac22_pure_and_silent(monkeypatch, caplog, capsys, tmp_path):
    """네트워크, DB, 로그, 파일 없이 같은 결과를 내는지 확인한다."""

    def blocked(*args, **kwargs):
        raise AssertionError("blocked")

    # given
    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(sessionmaker, "__call__", blocked)
    monkeypatch.chdir(tmp_path)
    caplog.set_level(logging.DEBUG)
    given = data(
        contract(landlords=parties("김철수", "이영희")),
        registry(
            owners=value(owners("김철수", "박민수")),
            mortgages=value([mortgage(1), mortgage(2)]),
            gapgu_restrictions=value([restriction(1), restriction(2)]),
        ),
    )
    before = given.model_copy(deep=True)
    # when
    first, second = check_documents(given, NOW), check_documents(given, NOW)
    # then
    ids = [s.signal_id for s in first.signals]
    assert first == second
    assert len(ids) == len(set(ids))
    assert given == before
    assert (caplog.text, *capsys.readouterr()) == ("", "", "")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("model", [Signal, SignalEvidence])
def test_anl03_ac22_validation_error_hides_input(model):
    """검증 오류 메시지에 입력값이 없는지 확인한다."""
    with pytest.raises(ValidationError) as error:
        model(**{name: {"표식문자열": 1} for name in model.model_fields})
    assert "표식문자열" not in str(error.value)
