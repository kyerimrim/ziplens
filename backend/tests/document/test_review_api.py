import logging

import pytest

from backend.tests.document.review_samples import (
    client,
    request,
    review,
    set_terms,
)

PII = [
    "900101-1234567",
    "생년월일 1990.01.01",
    "010-1234-5678",
    "hong@test.com",
    "국민은행 123-456-789012",
]


def confirm_all(value: object) -> None:
    """모든 Field를 확인한 상태로 만든다."""
    if isinstance(value, dict):
        if "confirmed" in value:
            value["confirmed"] = True
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            confirm_all(item)


def confirmed_request() -> dict:
    """★필드를 모두 확인한 요청을 만든다."""
    body = request()
    confirm_all(body["contract"])
    confirm_all(body["registry"])
    return body


def pending(body: dict) -> dict:
    """보류 경로와 사유를 돌려준다."""
    return {p["path"]: p["reason"] for p in review(body)["pending_fields"]}


def test_doc03_ac11_terms_are_masked_once() -> None:
    """특약의 개인정보를 치환하고 확인을 풀며 다시 보내도 같다."""
    # given
    body = set_terms(request(), *PII)
    body["contract"]["special_terms"]["confirmed"] = True

    # when
    first = review(body)["contract"]
    body["contract"] = first
    second = review(body)["contract"]

    # then
    texts = [t["text"] for t in first["special_terms"]["value"]]
    assert texts[0] == "[주민등록번호]" and texts[2] == "[전화번호]"
    assert all("[" in text for text in texts)
    assert first["special_terms"]["confirmed"] is False
    assert second == first


def test_doc03_ac12_name_and_address_with_pii_are_cleared() -> None:
    """이름과 주소에 번호가 섞이면 값을 비우고 경로를 알린다."""
    # given
    body = confirmed_request()
    body["contract"]["landlords"][0]["name"]["value"] = "홍길동 010-1234-5678"
    body["contract"]["tenants"][0]["address"]["value"] = (
        "서울특별시 강남구 가상로 12 900101-1234567"
    )

    # when
    data = review(body)

    # then
    for field in (
        data["contract"]["landlords"][0]["name"],
        data["contract"]["tenants"][0]["address"],
    ):
        assert (field["value"], field["confirmed"]) == (None, False)
    assert data["cleared_fields"] == [
        "contract.landlords[landlord-1].name",
        "contract.tenants[tenant-1].address",
    ]
    assert "1234567" not in str(data) and "010-1234-5678" not in str(data)


def test_doc03_ac13_no_false_positive() -> None:
    """번지, 동·호, 금액, 날짜는 바꾸지 않는다."""
    # given
    terms = ["보증금 120,000,000원", "2026년 12월 28일", "3개월"]
    body = set_terms(request(), *terms)
    address = "서울특별시 강남구 가상로 12-3, 101동 1202호"
    body["contract"]["property_address"]["value"] = address
    body["registry"]["property_address"]["value"] = "가상동 123-45번지"

    # when
    data = review(body)

    # then
    assert [t["text"] for t in data["contract"]["special_terms"]["value"]] == terms
    assert data["contract"]["property_address"]["value"] == address
    assert data["registry"]["property_address"]["value"] == "가상동 123-45번지"
    assert data["cleared_fields"] == []


def test_doc03_ac14_pending_reasons() -> None:
    """모두 확인하면 비고, 바꾼 항목만 사유와 함께 담는다."""
    # given
    body = confirmed_request()
    body["registry"]["eulgu_restrictions"] = {"value": [], "confirmed": True}
    assert pending(body) == {}

    # when
    body["contract"]["deposit"]["value"] = None
    body["registry"]["owners"]["confirmed"] = False
    body["registry"]["mortgages"]["value"][0]["status"]["value"] = "UNKNOWN"
    body["registry"]["eulgu_restrictions"]["confirmed"] = False

    # then
    assert pending(body) == {
        "contract.deposit": "missing",
        "registry.owners": "unconfirmed",
        "registry.mortgages[mortgage-1].status": "unknown",
        "registry.eulgu_restrictions": "unconfirmed",
    }


def test_doc03_ac15_missing_document_and_amount() -> None:
    """없는 문서, 빈 임대인, 없는 채권최고액은 missing이고 저당권은 뺀다."""
    # given
    body = confirmed_request()
    mortgage = body["registry"]["mortgages"]["value"][0]
    mortgage["max_claim_amount"] = {"value": None, "confirmed": True}
    other = {**mortgage, "right_id": "mortgage-2", "kind": "저당권"}
    other["max_claim_amount"] = None
    body["registry"]["mortgages"]["value"].append(other)
    body["contract"]["landlords"] = []

    # when
    paths = pending(body)
    registry_only = pending({**body, "contract": None})
    contract_only = pending({**body, "registry": None})

    # then
    assert paths == {
        "contract.landlords": "missing",
        "registry.mortgages[mortgage-1].max_claim_amount": "missing",
    }
    assert registry_only["contract"] == contract_only["registry"] == "missing"


@pytest.mark.parametrize(
    ("value", "pages", "reason"),
    [([], [2], "unconfirmed"), ([], [], None), (None, [], "missing")],
)
def test_doc03_ac16_special_terms(
    value: list | None, pages: list[int], reason: str | None
) -> None:
    """특약은 읽지 못한 페이지가 있거나 값이 없을 때만 보류한다."""
    # given
    body = confirmed_request()
    body["contract"]["special_terms"] = {"value": value, "confirmed": False}
    body["contract"]["unreadable_pages"] = pages

    # when / then
    assert pending(body).get("contract.special_terms") == reason


def _party(body: dict) -> dict:
    """첫 임대인을 돌려준다."""
    return body["contract"]["landlords"][0]


def _right(body: dict) -> dict:
    """첫 근저당권을 돌려준다."""
    return body["registry"]["mortgages"]["value"][0]


def _many(item: dict, key: str, count: int) -> list[dict]:
    """ID만 다른 항목을 여러 개 만든다."""
    return [{**item, key: f"id-{n}"} for n in range(count)]


LIMITS = {
    "parties": lambda b, n: b["contract"].update(
        tenants=_many(_party(b), "party_id", 100 + n)
    ),
    "rights": lambda b, n: b["registry"]["mortgages"].update(
        value=_many(_right(b), "right_id", 500 + n)
    ),
    "terms": lambda b, n: set_terms(b, *["가"] * (500 + n)),
    "chars": lambda b, n: set_terms(b, "가" * (20_000 + n)),
    "source": lambda b, n: b["contract"]["deposit"].update(
        source_text="가" * (100_000 + n)
    ),
    "party_name": lambda b, n: _party(b)["name"].update(value="가 " * (20 + n)),
    "owner_name": lambda b, n: b["registry"]["owners"]["value"][0]["name"].update(
        value="가" * (50 + n)
    ),
    "address": lambda b, n: b["registry"]["road_address"].update(
        value="가" * (200 + n)
    ),
    "max_amount": lambda b, n: b["contract"]["deposit"].update(
        value=999_999_999_999 + n
    ),
    "min_amount": lambda b, n: b["contract"]["monthly_rent"].update(value=-n),
    "phrases": lambda b, n: b.update(extra_phrases=["가나"] * (50 + n)),
    "phrase": lambda b, n: b.update(extra_phrases=["가" * (200 + n)]),
    "matches": lambda b, n: b.update(
        identity_matches=b["identity_matches"] * (100 + n)
    ),
    "states": lambda b, n: b.update(masking_states=b["masking_states"] * (2 + n)),
    "pages": lambda b, n: b["contract"].update(unreadable_pages=[1] * (20 + n)),
    "id": lambda b, n: _right(b).update(rank_number="1" * (200 + n)),
}


@pytest.mark.parametrize("name", LIMITS)
def test_doc03_ac22_limits(name: str) -> None:
    """상한과 같은 값은 통과하고 1만큼 넘으면 400이다."""
    # given
    exact, over = request(), request()
    LIMITS[name](exact, 0)
    LIMITS[name](over, 1)

    # when
    ok = client.post("/review", json=exact)
    bad = client.post("/review", json=over)

    # then
    assert (ok.status_code, bad.status_code) == (200, 400)


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b.update(contract=None, registry=None),
        lambda b: b["contract"]["tenants"].extend(b["contract"]["landlords"]),
        lambda b: b["contract"]["special_terms"]["value"][1].update(number=3),
    ],
)
def test_doc03_ac22_invalid_structure(change: object) -> None:
    """문서가 없거나 ID가 겹치거나 특약 번호가 어긋나면 400이다."""
    # given
    body = request()
    change(body)

    # when / then
    assert client.post("/review", json=body).status_code == 400


def test_doc03_ac22_wrong_type_hides_input(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """타입이 틀리면 422이고 응답과 로그에 입력값이 없다."""
    # given
    caplog.set_level(logging.DEBUG)
    body = request()
    body["contract"]["deposit"]["value"] = "협의"

    # when
    response = client.post("/review", json=body)

    # then
    assert response.status_code == 422
    assert "협의" not in response.text + caplog.text


def test_doc03_ac43_empty_owners_becomes_missing() -> None:
    """빈 소유자 목록은 확인했어도 None이고 missing이다."""
    # given
    body = confirmed_request()
    body["registry"]["owners"]["value"] = []

    # when
    data = review(body)

    # then
    owners = data["registry"]["owners"]
    assert (owners["value"], owners["confirmed"]) == (None, False)
    assert data["pending_fields"] == [{"path": "registry.owners", "reason": "missing"}]


@pytest.mark.parametrize(
    ("amount", "status"),
    [(0, 200), (999_999_999_999, 200), (-1, 400), (1_000_000_000_000, 400)],
)
def test_doc03_ac43_amount_bounds(amount: int, status: int) -> None:
    """금액의 경계를 확인한다."""
    # given
    body = request()
    body["contract"]["deposit"]["value"] = amount

    # when / then
    assert client.post("/review", json=body).status_code == status
