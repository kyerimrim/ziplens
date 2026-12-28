"""점검을 보류할 ★필드를 계산한다 (R9)."""

from backend.analysis.schemas import (
    ContractFields,
    Field,
    RegistryFields,
    RightStatus,
)
from backend.document.review.schemas import PendingField


def _reason(field: Field | None) -> str | None:
    if field is None or field.value is None:
        return "missing"
    if field.value == RightStatus.UNKNOWN:
        return "unknown"
    return None if field.confirmed else "unconfirmed"


def _contract(contract: ContractFields) -> list[tuple[str, str | None]]:
    items = [("property_address", _reason(contract.property_address))]
    if not contract.landlords:
        items.append(("landlords", "missing"))
    items += [
        (f"landlords[{p.party_id}].name", _reason(p.name)) for p in contract.landlords
    ]
    items += [
        (name, _reason(getattr(contract, name)))
        for name in ("deposit", "start_date", "end_date")
    ]
    # 특약은 ★가 아니므로 읽지 못한 페이지가 있을 때만 확인을 요구한다.
    terms = contract.special_terms
    if terms.value is None:
        items.append(("special_terms", "missing"))
    elif contract.unreadable_pages and not terms.confirmed:
        items.append(("special_terms", "unconfirmed"))
    return items


def _registry(registry: RegistryFields) -> list[tuple[str, str | None]]:
    items = [("property_address", _reason(registry.property_address))]
    items.append(("owners", _reason(registry.owners)))
    items += [
        (f"owners[{o.owner_id}].name", _reason(o.name))
        for o in registry.owners.value or []
    ]
    for name in ("gapgu_restrictions", "mortgages", "eulgu_restrictions"):
        field = getattr(registry, name)
        items.append((name, _reason(field)))
        for right in field.value or []:
            path = f"{name}[{right.right_id}]"
            items.append((f"{path}.status", _reason(right.status)))
            if name != "mortgages":
                continue
            amount = right.max_claim_amount
            if amount is not None or right.kind == "근저당권":
                items.append((f"{path}.max_claim_amount", _reason(amount)))
    return items


def compute(
    contract: ContractFields | None, registry: RegistryFields | None
) -> list[PendingField]:
    """필드 순서와 목록 순서대로 담는다. 문서가 없으면 문서 경로만 담는다."""
    result = []
    for prefix, document, collect in (
        ("contract", contract, _contract),
        ("registry", registry, _registry),
    ):
        if document is None:
            result.append(PendingField(path=prefix, reason="missing"))
            continue
        result += [
            PendingField(path=f"{prefix}.{path}", reason=reason)
            for path, reason in collect(document)
            if reason
        ]
    return result
