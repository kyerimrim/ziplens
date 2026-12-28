"""임대인·소유자 이름 대조와 신원 비교 (R12~R16)."""

import unicodedata
from collections import Counter

from backend.analysis.check.common import evidence, hold, signal
from backend.analysis.schemas import ContractFields, RegistryFields
from backend.core.signals import Signal, SignalEvidence
from backend.document.review.schemas import IdentityMatch

_RESULTS = {
    "일치": "IDENTITY_MATCH",
    "불일치": "IDENTITY_MISMATCH",
    "확인 불가": "IDENTITY_UNAVAILABLE",
}


def _key(name: str | None) -> str:
    """전각 문자, 공백, 법인 표기를 통일한다. NFKC가 ㈜를 (주)로 바꾼다."""
    name = "".join(unicodedata.normalize("NFKC", name or "").split())
    return name.replace("주식회사", "(주)")


def _landlord_path(party) -> str:
    return f"contract.landlords[{party.party_id}].name"


def _owner_path(owner) -> str:
    return f"registry.owners[{owner.owner_id}].name"


def _ambiguous(landlords: list, owners: list) -> set[str]:
    """양쪽에 있고 한쪽이라도 2명 이상인 이름."""
    left = Counter(_key(p.name.value) for p in landlords)
    right = Counter(_key(o.name.value) for o in owners)
    return {k for k in left.keys() & right.keys() if k and left[k] + right[k] > 2}


def _names(people: list, path, pending: dict[str, str]) -> list[SignalEvidence]:
    return [evidence(path(p), p.name, path(p) not in pending) for p in people]


def check_owner(
    contract: ContractFields, registry: RegistryFields, pending: dict[str, str]
) -> list[Signal]:
    """임대인마다, 그리고 계약서에 없는 소유자마다 판정한다."""
    landlords = contract.landlords
    if not landlords:
        path = "contract.landlords"
        items = [evidence(path, None, False)]
        return [signal("OWNER", path, "FIELD_MISSING", items)]
    if code := hold(pending, "registry.owners"):
        items = [evidence("registry.owners", registry.owners, False)]
        return [signal("OWNER", "registry.owners", code, items)]
    owners = registry.owners.value or []
    ambiguous = _ambiguous(landlords, owners)
    sure_owners = {_key(o.name.value) for o in owners if _owner_path(o) not in pending}
    sure_landlords = {
        _key(p.name.value) for p in landlords if _landlord_path(p) not in pending
    }
    owner_pending = any(_owner_path(o) in pending for o in owners)
    landlord_pending = any(_landlord_path(p) in pending for p in landlords)

    signals = []
    for party in landlords:
        path = _landlord_path(party)
        key = _key(party.name.value)
        code = hold(pending, path)
        items = _names([party], _landlord_path, pending)
        if not code:
            items += _names(owners, _owner_path, pending)
            if key in ambiguous:
                code = "NAME_AMBIGUOUS"
            elif key in sure_owners:
                code = "OWNER_MATCH"
            else:
                code = "NAME_UNCONFIRMED" if owner_pending else "LANDLORD_NOT_OWNER"
        signals.append(signal("OWNER", path, code, items))

    for owner in owners:
        path = _owner_path(owner)
        code = hold(pending, path)
        if not code and _key(owner.name.value) in sure_landlords:
            continue
        items = _names([owner], _owner_path, pending)
        if not code:
            items += _names(landlords, _landlord_path, pending)
            code = "NAME_UNCONFIRMED" if landlord_pending else "OWNER_NOT_IN_CONTRACT"
        signals.append(signal("OWNER", path, code, items))
    return signals


def check_identity(
    contract: ContractFields,
    registry: RegistryFields,
    matches: list[IdentityMatch],
    pending: dict[str, str],
) -> list[Signal]:
    """임대인마다 신원 비교 결과를 판정한다."""
    if not contract.landlords:
        path = "contract.landlords"
        items = [evidence(path, None, False)]
        return [signal("IDENTITY", path, "FIELD_MISSING", items)]
    owners = registry.owners.value or []
    ambiguous = _ambiguous(contract.landlords, owners)
    by_party = {m.party_id: m for m in matches}
    signals = []
    for party in contract.landlords:
        path = _landlord_path(party)
        match = by_party.get(party.party_id)
        compared = [o for o in owners if match and o.owner_id == match.owner_id]
        code = hold(pending, path, *map(_owner_path, compared))
        if not code and _key(party.name.value) in ambiguous:
            code = "NAME_AMBIGUOUS"
        if not code:
            code = _RESULTS[match.result if match else "확인 불가"]
        items = _names([party], _landlord_path, pending)
        items += _names(compared, _owner_path, pending)
        signals.append(signal("IDENTITY", path, code, items))
    return signals
