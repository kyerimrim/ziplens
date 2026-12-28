import pytest

from backend.analysis.schemas import (
    ContractExtraction,
    ContractParty,
    Field,
    LandlordIdentifier,
    Owner,
    OwnerIdentifier,
    RegistryExtraction,
)
from backend.document.review import identity
from backend.tests.document.review_samples import extracted, request, review


def _pair(
    landlords: list[tuple[str, str | None]], owners: list[tuple[str, str | None]]
) -> tuple[ContractExtraction, RegistryExtraction]:
    """이름과 앞 6자리만 바꾼 두 구조화 결과를 만든다."""
    data = extracted()
    contract = data["contract"]["fields"]
    registry = data["registry"]["fields"]
    contract["landlords"] = [
        ContractParty(party_id=f"landlord-{i}", name=Field[str](value=name))
        for i, (name, _) in enumerate(landlords, 1)
    ]
    registry["owners"]["value"] = [
        Owner(owner_id=f"owner-{i}", name=Field[str](value=name))
        for i, (name, _) in enumerate(owners, 1)
    ]
    return (
        ContractExtraction(
            fields=contract,
            landlord_identifiers=[
                LandlordIdentifier(
                    party_id=f"landlord-{i}", resident_number_front=front
                )
                for i, (_, front) in enumerate(landlords, 1)
            ],
        ),
        RegistryExtraction(
            fields=registry,
            owner_identifiers=[
                OwnerIdentifier(owner_id=f"owner-{i}", resident_number_front=front)
                for i, (_, front) in enumerate(owners, 1)
            ],
        ),
    )


A = ("홍길동", "800101")


@pytest.mark.parametrize(
    ("landlords", "owners", "expected"),
    [
        ([A], [A], ["일치"]),
        ([A], [("홍길동", "900101")], ["불일치"]),
        ([A], [("홍길동", None)], ["확인 불가"]),
        ([A], [("김철수", "800101")], ["확인 불가"]),
        ([A], [A, A], ["확인 불가"]),
        ([A, A], [A], ["확인 불가", "확인 불가"]),
    ],
)
def test_doc03_ac6_compare(landlords: list, owners: list, expected: list[str]) -> None:
    """이름이 같은 소유자가 1명이고 번호가 모두 있을 때만 판단한다."""
    # when
    matches = identity.compare(*_pair(landlords, owners), "id")

    # then
    assert [m.result for m in matches] == expected


def test_doc03_ac7_only_matching_landlord() -> None:
    """임대인 2명 중 맞는 사람만 일치다."""
    # when
    first, second = identity.compare(
        *_pair([A, ("이영희", "700101")], [("김철수", "1"), A]), "id"
    )

    # then
    assert (first.result, first.owner_id) == ("일치", "owner-2")
    assert (second.result, second.owner_id, second.token) == ("확인 불가", None, None)


def _two_matches() -> dict:
    """임대인과 소유자가 2명씩이고 모두 일치인 요청을 만든다."""
    people = [A, ("이영희", "700101")]
    contract, registry = _pair(people, people)
    matches = identity.compare(contract, registry, "id")
    body = request(
        identity_matches=[m.model_dump() for m in matches],
        contract_extraction_id="id",
        registry_extraction_id="id",
    )
    body["contract"] = contract.fields.model_dump(mode="json")
    body["registry"] = registry.fields.model_dump(mode="json")
    return body


def _results(body: dict) -> dict:
    """임대인별 비교 결과를 돌려준다."""
    return {m["party_id"]: m["result"] for m in review(body)["identity_matches"]}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (
            lambda b: b["contract"]["landlords"][0]["name"].update(value="박민수"),
            {"landlord-1": "확인 불가", "landlord-2": "일치"},
        ),
        (lambda b: b["contract"]["landlords"].pop(0), {"landlord-2": "일치"}),
        (
            lambda b: b["registry"]["owners"]["value"][0]["name"].update(value="박"),
            {"landlord-1": "확인 불가", "landlord-2": "일치"},
        ),
        (
            lambda b: b["registry"]["owners"]["value"].pop(0),
            {"landlord-1": "확인 불가", "landlord-2": "일치"},
        ),
        (
            lambda b: b["contract"]["landlords"].append({"party_id": "landlord-3"}),
            {"landlord-1": "일치", "landlord-2": "일치", "landlord-3": "확인 불가"},
        ),
    ],
)
def test_doc03_ac9_changes_invalidate_only_affected(
    change: object, expected: dict
) -> None:
    """이름을 고치거나 지운 사람의 결과만 무효가 된다."""
    # given
    body = _two_matches()
    change(body)

    # when / then
    assert _results(body) == expected


def test_doc03_ac10_spaces_keep_and_unknown_stays() -> None:
    """공백과 다른 항목만 바꾸면 유지하고, 확인 불가는 되돌려도 그대로다."""
    # given
    body = _two_matches()
    name = body["contract"]["landlords"][0]["name"]
    name.update(value="홍 길 동", confirmed=True)
    body["contract"]["deposit"]["value"] = 1
    kept = _results(body)

    # when
    name["value"] = "박민수"
    body["identity_matches"] = review(body)["identity_matches"]
    name["value"] = "홍길동"

    # then
    assert kept["landlord-1"] == "일치"
    assert _results(body)["landlord-1"] == "확인 불가"


def test_doc03_ac33_new_registry_extraction_invalidates() -> None:
    """등기부만 다시 추출하면 ID와 이름이 같아도 확인 불가다."""
    # given
    body = _two_matches()
    body["registry_extraction_id"] = "new"

    # when / then
    assert set(_results(body).values()) == {"확인 불가"}
