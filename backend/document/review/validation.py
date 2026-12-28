"""개수·길이·금액 상한과 ID 검사 (E7, E9, E19)."""

from backend.analysis.schemas import ContractFields, RegistryFields
from backend.core.exceptions import BadRequestException
from backend.document.review.schemas import AnalyzeRequest, ReviewRequest

MAX_PEOPLE = 100
MAX_RIGHTS = 500
MAX_TERMS = 500
MAX_TERM_CHARS = 20_000
MAX_SOURCE = 100_000
MAX_PARTY_NAME = 20
MAX_OWNER_NAME = 50
MAX_ADDRESS = 200
MAX_AMOUNT = 999_999_999_999
MAX_PHRASES = 50
MAX_PHRASE = 200
MAX_MATCHES = 100
MAX_STATES = 2
MAX_CANDIDATES = 100
MAX_PAGES = 20
MAX_ID = 200

INVALID = "검토 내용이 올바르지 않습니다. 화면을 새로 고친 뒤 다시 시도해 주세요."
_RIGHT_LISTS = ("gapgu_restrictions", "mortgages", "eulgu_restrictions")


def _limit(label: str, size: int, limit: int, unit: str) -> None:
    if size > limit:
        raise BadRequestException(f"{label}의 한도는 {limit:,}{unit}입니다.")


def _length(label: str, value: str | None, limit: int) -> None:
    """이름과 주소는 공백을 빼고 센다."""
    _limit(label, len("".join((value or "").split())), limit, "자")


def _fields(document: ContractFields | RegistryFields) -> list:
    """문서 안의 모든 Field를 모은다."""
    found = []

    def walk(value: object) -> None:
        if isinstance(value, list):
            for item in value:
                walk(item)
        elif hasattr(value, "source_text"):
            found.append(value)
            walk(value.value)
        elif hasattr(value, "model_fields_set"):
            for name in type(value).model_fields:
                walk(getattr(value, name))

    walk(document)
    return found


def _rights(registry: RegistryFields) -> list[list]:
    return [getattr(registry, name).value or [] for name in _RIGHT_LISTS]


def check_counts(document: ContractFields | RegistryFields) -> None:
    """당사자·소유자·권리·특약의 개수와 source_text의 길이를 검사한다."""
    if isinstance(document, ContractFields):
        for label, people in (
            ("임대인", document.landlords),
            ("임차인", document.tenants),
            ("대리인", document.agents),
        ):
            _limit(label, len(people), MAX_PEOPLE, "명")
        _limit("특약", len(document.special_terms.value or []), MAX_TERMS, "개")
    else:
        _limit("소유자", len(document.owners.value or []), MAX_PEOPLE, "명")
        for rights in _rights(document):
            _limit("권리", len(rights), MAX_RIGHTS, "건")
    for field in _fields(document):
        _limit("근거 문장", len(field.source_text or ""), MAX_SOURCE, "자")


def _check_contract(contract: ContractFields) -> None:
    people = [*contract.landlords, *contract.tenants, *contract.agents]
    _check_unique([p.party_id for p in people])
    terms = contract.special_terms.value or []
    if [t.number for t in terms] != list(range(1, len(terms) + 1)):
        raise BadRequestException(INVALID)
    _limit("특약 글자 수", sum(len(t.text) for t in terms), MAX_TERM_CHARS, "자")
    for person in people:
        _length("당사자 이름", person.name.value, MAX_PARTY_NAME)
        _length("주소", person.address.value, MAX_ADDRESS)
    _length("주소", contract.property_address.value, MAX_ADDRESS)
    _check_amounts([contract.deposit.value, contract.monthly_rent.value])


def _check_registry(registry: RegistryFields) -> None:
    owners = registry.owners.value or []
    _check_unique([o.owner_id for o in owners])
    amounts = []
    for rights in _rights(registry):
        _check_unique([r.right_id for r in rights])
        for right in rights:
            _limit("순위번호", len(right.rank_number), MAX_ID, "자")
            amount = getattr(right, "max_claim_amount", None)
            amounts.append(amount.value if amount else None)
    for owner in owners:
        _length("소유자 이름", owner.name.value, MAX_OWNER_NAME)
        _length("주소", owner.address.value, MAX_ADDRESS)
    _length("주소", registry.property_address.value, MAX_ADDRESS)
    _length("주소", registry.road_address.value, MAX_ADDRESS)
    _check_amounts(amounts)


def _check_unique(ids: list[str]) -> None:
    for value in ids:
        _limit("ID", len(value), MAX_ID, "자")
    if len(set(ids)) != len(ids):
        raise BadRequestException(INVALID)


def _check_amounts(amounts: list[int | None]) -> None:
    if any(a is not None and not 0 <= a <= MAX_AMOUNT for a in amounts):
        raise BadRequestException("금액은 0원부터 999,999,999,999원까지입니다.")


def check_request(request: ReviewRequest) -> None:
    """/review와 분석 준비 함수가 함께 쓰는 입력 검증."""
    if request.contract is None and request.registry is None:
        raise BadRequestException(INVALID)
    for document, check in (
        (request.contract, _check_contract),
        (request.registry, _check_registry),
    ):
        if document is not None:
            check_counts(document)
            check(document)
            _limit("읽지 못한 페이지", len(document.unreadable_pages), MAX_PAGES, "개")
    _limit("추가 문구", len(request.extra_phrases), MAX_PHRASES, "개")
    for phrase in request.extra_phrases:
        _limit("추가 문구", len(phrase), MAX_PHRASE, "자")
    _limit("신원 비교 결과", len(request.identity_matches), MAX_MATCHES, "개")
    _limit("마스킹 후보", len(request.masking_states), MAX_STATES, "개")
    ids = [request.contract_extraction_id, request.registry_extraction_id]
    for match in request.identity_matches:
        ids += [match.party_id, match.owner_id, match.token]
        _length("당사자 이름", match.landlord_name, MAX_PARTY_NAME)
        _length("소유자 이름", match.owner_name, MAX_OWNER_NAME)
    for state in request.masking_states:
        _limit("마스킹 후보 이름", len(state.names), MAX_CANDIDATES, "개")
        _limit("마스킹 후보 주소", len(state.addresses), MAX_CANDIDATES, "개")
        _limit("추출 ID", len(state.extraction_ids), MAX_STATES, "개")
        ids += [state.token, *state.extraction_ids]
        for name in state.names:
            _length("소유자 이름", name, MAX_OWNER_NAME)
        for address in state.addresses:
            _length("주소", address, MAX_ADDRESS)
    if isinstance(request, AnalyzeRequest) and request.approval:
        terms = request.approval.terms
        ids.append(request.approval.token)
        _limit("특약", len(terms), MAX_TERMS, "개")
        _limit("특약 글자 수", sum(len(t.text) for t in terms), MAX_TERM_CHARS, "자")
    for value in ids:
        _limit("ID", len(value or ""), MAX_ID, "자")
