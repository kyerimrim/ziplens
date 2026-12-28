"""사용자가 고친 값까지 검토용으로 다시 마스킹한다 (R8)."""

from collections.abc import Callable
from functools import cache

from backend.analysis.schemas import ContractFields, Field, RegistryFields
from backend.document.masking import mask_for_review
from backend.document.schemas import ExtractedDocument, PageText

_RIGHT_LISTS = ("gapgu_restrictions", "mortgages", "eulgu_restrictions")


def _mask(text: str) -> str:
    page = PageText(page_number=1, text=text, method="text", readable=True)
    return mask_for_review(ExtractedDocument(pages=[page])).pages[0].text


def _source(field: Field, mask: Callable[[str], str]) -> None:
    if field.source_text:
        field.source_text = mask(field.source_text)


def _personal(
    field: Field[str], path: str, mask: Callable[[str], str], cleared: list[str]
) -> None:
    """이름과 주소에 개인정보가 있으면 값 전체를 비운다."""
    if field.value and mask(field.value) != field.value:
        field.value, field.confirmed = None, False
        cleared.append(path)
    _source(field, mask)


def sanitize(
    contract: ContractFields | None, registry: RegistryFields | None
) -> tuple[ContractFields | None, RegistryFields | None, list[str]]:
    """정리한 사본과 비운 항목의 경로를 돌려준다."""
    # source_text는 여러 항목에 반복되므로 요청 안에서 한 번만 마스킹한다.
    mask = cache(_mask)
    cleared: list[str] = []
    contract = contract.model_copy(deep=True) if contract else None
    registry = registry.model_copy(deep=True) if registry else None
    if contract:
        _personal(contract.property_address, "contract.property_address", mask, cleared)
        for group in ("landlords", "tenants", "agents"):
            for person in getattr(contract, group):
                path = f"contract.{group}[{person.party_id}]"
                _personal(person.name, f"{path}.name", mask, cleared)
                _personal(person.address, f"{path}.address", mask, cleared)
        for name in ("deposit", "monthly_rent", "start_date", "end_date"):
            _source(getattr(contract, name), mask)
        _source(contract.contract_date, mask)
        terms = contract.special_terms
        _source(terms, mask)
        for term in terms.value or []:
            text = mask(" ".join(term.text.split()))
            if text != term.text:
                term.text, terms.confirmed = text, False
    if registry:
        for name in ("property_address", "road_address"):
            _personal(getattr(registry, name), f"registry.{name}", mask, cleared)
        _source(registry.issued_date, mask)
        owners = registry.owners
        _source(owners, mask)
        # 소유자가 없는 부동산은 없으므로 빈 목록은 '없음'이 아니다.
        if owners.value == []:
            owners.value, owners.confirmed = None, False
        for owner in owners.value or []:
            path = f"registry.owners[{owner.owner_id}]"
            _personal(owner.name, f"{path}.name", mask, cleared)
            _personal(owner.address, f"{path}.address", mask, cleared)
        for name in _RIGHT_LISTS:
            rights = getattr(registry, name)
            _source(rights, mask)
            for right in rights.value or []:
                right.rank_number = mask(right.rank_number)
                _source(right.status, mask)
                if amount := getattr(right, "max_claim_amount", None):
                    _source(amount, mask)
    return contract, registry, cleared
