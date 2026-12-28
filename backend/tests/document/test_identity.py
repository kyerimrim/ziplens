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
from backend.tests.document.review_samples import extracted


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
