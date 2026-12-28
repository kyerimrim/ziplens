"""마스킹 후보의 수집, 합치기, 서명 (R23)."""

from typing import NamedTuple

from backend.analysis.schemas import ContractFields, RegistryFields
from backend.document.review import tokens
from backend.document.review.schemas import MaskingState

MAX_CANDIDATES = 100


class Candidates(NamedTuple):
    """서명하기 전의 후보."""

    names: list[str]
    addresses: list[str]
    extraction_ids: list[str]
    overflow: bool
    removal_failed: bool


def current_values(
    contract: ContractFields | None, registry: RegistryFields | None
) -> tuple[list[str], list[str]]:
    """지금 값에 있는 이름과 주소를 모은다. 2자 미만은 뺀다."""
    names, addresses = [], []
    people = []
    if contract:
        addresses.append(contract.property_address)
        people += [*contract.landlords, *contract.tenants, *contract.agents]
    if registry:
        addresses += [registry.property_address, registry.road_address]
        people += registry.owners.value or []
    names += [p.name for p in people]
    addresses += [p.address for p in people]

    def valid(fields: list) -> list[str]:
        return [f.value for f in fields if len("".join((f.value or "").split())) >= 2]

    return valid(names), valid(addresses)


def _add(base: list[str], new: list[str]) -> tuple[list[str], bool]:
    """공백을 뺀 값이 처음인 것만 더한다. 상한을 넘으면 더하지 않고 알린다."""
    result = {}
    overflow = False
    for value in [*base, *new]:
        key = "".join(value.split())
        if key in result:
            continue
        if len(result) >= MAX_CANDIDATES:
            overflow = True
        else:
            result[key] = value
    return list(result.values()), overflow


def _signed(state: Candidates | MaskingState) -> dict:
    return {name: getattr(state, name) for name in Candidates._fields}


def issue(candidates: Candidates) -> MaskingState:
    """후보에 서명한다."""
    token = tokens.sign("masking", _signed(candidates), tokens.DAY)
    return MaskingState(**candidates._asdict(), token=token)


def merge(
    states: list[MaskingState],
    contract: ContractFields | None,
    registry: RegistryFields | None,
    contract_id: str | None,
    registry_id: str | None,
    removal_failed: bool = False,
) -> Candidates | None:
    """받은 후보를 합치고 지금 값을 더한다. 믿을 수 없으면 None이다."""
    ids = [
        value
        for document, value in ((contract, contract_id), (registry, registry_id))
        if document is not None
    ]
    known = {i for state in states for i in state.extraction_ids}
    if not all(tokens.verify("masking", _signed(s), s.token) for s in states):
        return None
    if not states or not all(i is not None and i in known for i in ids):
        return None
    names, addresses = current_values(contract, registry)
    names, many_names = _add([v for s in states for v in s.names], names)
    addresses, many_addresses = _add(
        [v for s in states for v in s.addresses], addresses
    )
    return Candidates(
        names=names,
        addresses=addresses,
        extraction_ids=list(dict.fromkeys(ids)),
        overflow=many_names or many_addresses or any(s.overflow for s in states),
        removal_failed=removal_failed or any(s.removal_failed for s in states),
    )


def first(
    contract: ContractFields | None,
    registry: RegistryFields | None,
    extraction_id: str,
) -> MaskingState:
    """/extract가 만드는 첫 후보."""
    names, addresses = current_values(contract, registry)
    names, many_names = _add([], names)
    addresses, many_addresses = _add([], addresses)
    return issue(
        Candidates(
            names, addresses, [extraction_id], many_names or many_addresses, False
        )
    )
