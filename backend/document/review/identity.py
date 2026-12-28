"""임대인과 소유자의 신원 비교와 결과 재검증 (R3, R5, R6)."""

from backend.analysis.schemas import (
    ContractExtraction,
    ContractFields,
    RegistryExtraction,
    RegistryFields,
)
from backend.document.review import tokens
from backend.document.review.schemas import IdentityMatch


def _key(name: str | None) -> str:
    return "".join((name or "").split())


def _signed(match: IdentityMatch, extraction_id: str | None) -> dict:
    return {**match.model_dump(exclude={"token"}), "extraction_id": extraction_id}


def unknown(party_id: str, name: str | None) -> IdentityMatch:
    """확인 불가 결과를 만든다."""
    return IdentityMatch(
        party_id=party_id,
        landlord_name=name,
        owner_id=None,
        owner_name=None,
        result="확인 불가",
        token=None,
    )


def compare(
    contract: ContractExtraction | None,
    registry: RegistryExtraction | None,
    extraction_id: str,
) -> list[IdentityMatch]:
    """임대인마다 한 번 비교한다. 이름이 다르다고 불일치로 두지 않는다."""
    if contract is None:
        return []
    landlords = contract.fields.landlords
    owners = (registry.fields.owners.value or []) if registry else []
    fronts = {
        i.party_id: i.resident_number_front for i in contract.landlord_identifiers
    }
    owner_fronts = (
        {i.owner_id: i.resident_number_front for i in registry.owner_identifiers}
        if registry
        else {}
    )
    matches = []
    for landlord in landlords:
        name = _key(landlord.name.value)
        same = [o for o in owners if _key(o.name.value) == name]
        front = fronts.get(landlord.party_id)
        if not (
            name
            and len(same) == 1
            and sum(_key(x.name.value) == name for x in landlords) == 1
            and front
            and owner_fronts.get(same[0].owner_id)
        ):
            matches.append(unknown(landlord.party_id, landlord.name.value))
            continue
        match = IdentityMatch(
            party_id=landlord.party_id,
            landlord_name=landlord.name.value,
            owner_id=same[0].owner_id,
            owner_name=same[0].name.value,
            result="일치" if front == owner_fronts[same[0].owner_id] else "불일치",
            token=None,
        )
        match.token = tokens.sign("identity", _signed(match, extraction_id), tokens.DAY)
        matches.append(match)
    return matches


def recheck(
    matches: list[IdentityMatch],
    contract: ContractFields | None,
    registry: RegistryFields | None,
    contract_id: str | None,
    registry_id: str | None,
) -> list[IdentityMatch]:
    """지금의 임대인마다 결과를 하나씩 돌려준다. 어긋나면 확인 불가다."""
    if contract is None:
        return []
    received = {m.party_id: m for m in reversed(matches)}
    owners = (registry.owners.value or []) if registry else []
    owner_names = {o.owner_id: _key(o.name.value) for o in owners}
    result = []
    for landlord in contract.landlords:
        match = received.get(landlord.party_id)
        if (
            match
            and match.result != "확인 불가"
            and contract_id is not None
            and contract_id == registry_id
            and tokens.verify("identity", _signed(match, contract_id), match.token)
            and _key(landlord.name.value) == _key(match.landlord_name)
            and owner_names.get(match.owner_id) == _key(match.owner_name)
        ):
            result.append(match)
        else:
            result.append(unknown(landlord.party_id, landlord.name.value))
    return result
