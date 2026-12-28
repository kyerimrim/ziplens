"""ANL-03 임대인·소유자와 신원 비교."""

import pytest

from backend.analysis.check import check_documents
from backend.document.review.schemas import AnalyzeRequest
from backend.document.review.service import prepare_analysis
from backend.tests.analysis.check_samples import (
    NOW,
    codes,
    contract,
    of,
    owners,
    parties,
    registry,
    run,
    value,
)
from backend.tests.document.review_samples import request

UNSURE = value("김철수", confirmed=False)


def people(landlords: list, names: list, **kw):
    """임대인과 소유자 이름을 바꿔 대조한다."""
    return run(
        contract(landlords=parties(*landlords)),
        registry(owners=value(owners(*names))),
        **kw,
    )


def test_anl03_ac8_different_names():
    """이름이 다르면 양쪽 모두 확인 필요인지 확인한다."""
    result = people(["이영희"], ["김철수"])
    assert codes(result, "OWNER") == ["LANDLORD_NOT_OWNER", "OWNER_NOT_IN_CONTRACT"]
    assert {s.status for s in of(result, "OWNER")} == {"확인 필요"}


def test_anl03_ac8_missing_co_owner():
    """빠진 공유자에게 동의와 위임을 확인하라고 알리는지 확인한다."""
    result = people(["김철수"], ["김철수", "이영희"])
    assert codes(result, "OWNER") == ["OWNER_MATCH", "OWNER_NOT_IN_CONTRACT"]
    reason = of(result, "OWNER")[1].reason
    assert "동의" in reason and "위임" in reason


@pytest.mark.parametrize(
    ("left", "right"), [("주식회사 가상", "㈜가상"), ("김 철 수", "김철수")]
)
def test_anl03_ac8_notation(left, right):
    """표기만 다른 이름은 같은지 확인한다."""
    assert codes(people([left], [right]), "OWNER") == ["OWNER_MATCH"]


@pytest.mark.parametrize(("left", "right"), [(1, 2), (2, 1), (2, 2)])
def test_anl03_ac9_same_name(left, right):
    """동명이인은 인원수와 관계없이 보류인지 확인한다."""
    result = people(["김철수"] * left, ["김철수"] * right)
    assert codes(result, "OWNER") == ["NAME_AMBIGUOUS"] * left


def test_anl03_ac9_unconfirmed_same_name_owner():
    """미확인 동명이인 소유자도 세고 그 항목을 따로 알리는지 확인한다."""
    result = people(["김철수"], ["김철수", UNSURE])
    assert codes(result, "OWNER") == ["NAME_AMBIGUOUS", "FIELD_UNCONFIRMED"]


def test_anl03_ac9_two_landlords_without_owner():
    """상대 문서에 없는 같은 이름은 확인 필요인지 확인한다."""
    result = people(["김철수", "김철수"], ["이영희"])
    assert codes(result, "OWNER")[:2] == ["LANDLORD_NOT_OWNER"] * 2


def test_anl03_ac9_unconfirmed_names():
    """미확인 이름이 있으면 상대의 판정도 보류인지 확인한다."""
    owner_side = people(["박민수"], [UNSURE, "이영희"])
    landlord_side = people([UNSURE], ["김철수"])
    assert codes(owner_side, "OWNER") == [
        "NAME_UNCONFIRMED",
        "FIELD_UNCONFIRMED",
        "OWNER_NOT_IN_CONTRACT",
    ]
    assert codes(landlord_side, "OWNER") == ["FIELD_UNCONFIRMED", "NAME_UNCONFIRMED"]


@pytest.mark.parametrize(
    ("landlords", "owner_field", "path", "code"),
    [
        ([], value(owners("김철수")), "contract.landlords", "FIELD_MISSING"),
        (parties("김철수"), value(None), "registry.owners", "FIELD_MISSING"),
        (
            parties("김철수"),
            value(owners("김철수"), confirmed=False),
            "registry.owners",
            "FIELD_UNCONFIRMED",
        ),
    ],
)
def test_anl03_ac10_list_level(landlords, owner_field, path, code):
    """목록이 없거나 보류면 Signal이 1개인지 확인한다."""
    result = run(contract(landlords=landlords), registry(owners=owner_field))
    signals = of(result, "OWNER")
    assert [(s.signal_id, s.reason_code) for s in signals] == [(f"OWNER:{path}", code)]


def test_anl03_ac11_identity_results():
    """신원 비교 결과마다 상태와 안내를 확인한다."""
    result = people(["가", "나", "다"], ["가"], results=["일치", "불일치", "확인 불가"])
    assert codes(result, "IDENTITY") == [
        "IDENTITY_MATCH",
        "IDENTITY_MISMATCH",
        "IDENTITY_UNAVAILABLE",
    ]
    assert [s.status for s in of(result, "IDENTITY")] == [
        "신호 없음",
        "확인 필요",
        "점검 보류",
    ]
    assert "본인 확인이 아닙" in of(result, "IDENTITY")[0].reason


@pytest.mark.parametrize(("left", "right"), [(UNSURE, "김철수"), ("김철수", UNSURE)])
def test_anl03_ac11_unconfirmed_name(left, right):
    """이름이 미확인이면 불일치 결과를 쓰지 않는지 확인한다."""
    result = people([left], [right], results=["불일치"])
    assert codes(result, "IDENTITY") == ["FIELD_UNCONFIRMED"]


def test_anl03_ac11_no_landlords():
    """임대인이 없으면 FIELD_MISSING 1개인지 확인한다."""
    assert codes(people([], ["김철수"]), "IDENTITY") == ["FIELD_MISSING"]


def _confirmed_request() -> dict:
    """모든 이름을 확인한 기준 요청을 만든다."""
    body = request()
    for party in body["contract"]["landlords"]:
        party["name"]["confirmed"] = True
    body["registry"]["owners"]["confirmed"] = True
    for owner in body["registry"]["owners"]["value"]:
        owner["name"]["confirmed"] = True
    return body


def _analyzed(body: dict):
    """분석 준비 함수를 거쳐 대조한다."""
    return check_documents(prepare_analysis(AnalyzeRequest.model_validate(body)), NOW)


@pytest.mark.parametrize("target", ["landlords", "owners"])
@pytest.mark.parametrize("confirmed", [True, False])
def test_anl03_ac26_added_same_name(target, confirmed):
    """일치 뒤에 같은 이름을 추가하면 모두 보류인지 확인한다."""
    # given
    body = _confirmed_request()
    assert codes(_analyzed(body), "IDENTITY") == ["IDENTITY_MATCH"]
    if target == "landlords":
        items, key = body["contract"]["landlords"], "party_id"
    else:
        items, key = body["registry"]["owners"]["value"], "owner_id"
    name = {**items[0]["name"], "confirmed": confirmed}
    items.append({**items[0], key: f"{items[0][key]}-added", "name": name})
    # when
    result = _analyzed(body)
    # then
    expected = ["NAME_AMBIGUOUS"]
    if target == "landlords":
        expected.append("NAME_AMBIGUOUS" if confirmed else "FIELD_UNCONFIRMED")
    assert codes(result, "IDENTITY") == expected
    assert codes(result, "OWNER")[: len(expected)] == expected


def test_anl03_ac26_ambiguous_overrides_mismatch():
    """기존 결과가 불일치여도 동명이인이면 보류인지 확인한다."""
    result = people(["김철수"], ["김철수", "김철수"], results=["불일치"])
    assert codes(result, "IDENTITY") == ["NAME_AMBIGUOUS"]
