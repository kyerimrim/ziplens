"""명세 ANL-03 7장의 기준 문서와 값을 바꾸는 헬퍼."""

from datetime import date, datetime, timedelta, timezone

from backend.analysis.check import check_documents
from backend.analysis.schemas import (
    ContractFields,
    ContractParty,
    DocumentCheckResult,
    Field,
    Mortgage,
    Owner,
    RegistryFields,
    Restriction,
    RightStatus,
)
from backend.core.signals import Signal
from backend.document.review import pending
from backend.document.review.schemas import AnalysisInput, IdentityMatch

KST = timezone(timedelta(hours=9))
TODAY = date(2026, 12, 28)
NOW = datetime(2026, 12, 28, 12, tzinfo=KST)
CONTRACT_ADDRESS = "서울특별시 강남구 가상동 12-3 202호"
ADDRESS = "서울특별시 강남구 가상동 12-3 가상빌라 제2층 제202호"
ROAD = "서울특별시 강남구 가상로 12"


def value(item, confirmed: bool = True, source: str | None = None) -> Field:
    """확인 여부를 고른 필드를 만든다."""
    return Field(value=item, source_text=source, confirmed=confirmed)


def parties(*names) -> list[ContractParty]:
    """이름(또는 Field)마다 임대인을 만든다."""
    return [
        ContractParty(
            party_id=f"landlord-{n}",
            name=name if isinstance(name, Field) else value(name),
        )
        for n, name in enumerate(names, 1)
    ]


def owners(*names) -> list[Owner]:
    """이름(또는 Field)마다 소유자를 만든다."""
    return [
        Owner(
            owner_id=f"owner-{n}",
            name=name if isinstance(name, Field) else value(name),
        )
        for n, name in enumerate(names, 1)
    ]


def mortgage(
    number: int = 1,
    status: RightStatus = RightStatus.ACTIVE,
    confirmed: bool = True,
    amount: Field | None = None,
    kind: str = "근저당권",
    partial: bool = False,
) -> Mortgage:
    """근저당권 또는 저당권을 만든다."""
    if amount is None and kind == "근저당권":
        amount = value(120_000_000)
    return Mortgage(
        right_id=f"mortgage-{number}",
        rank_number=str(number),
        status=value(status, confirmed),
        partially_cancelled=partial,
        kind=kind,
        max_claim_amount=amount,
    )


def restriction(
    number: int = 1,
    status: RightStatus = RightStatus.ACTIVE,
    confirmed: bool = True,
    kind: str = "가압류",
    partial: bool = False,
) -> Restriction:
    """갑구·을구의 권리를 만든다."""
    return Restriction(
        right_id=f"right-{number}",
        rank_number=str(number),
        status=value(status, confirmed),
        partially_cancelled=partial,
        kind=kind,
    )


def contract(
    address: str | Field = CONTRACT_ADDRESS, landlords: list | None = None
) -> ContractFields:
    """기준 계약서를 만든다."""
    empty = Field()
    return ContractFields(
        property_address=address if isinstance(address, Field) else value(address),
        landlords=parties("김철수") if landlords is None else landlords,
        tenants=[],
        agents=[],
        deposit=empty,
        monthly_rent=empty,
        start_date=empty,
        end_date=empty,
        contract_date=empty,
        special_terms=value([]),
        unreadable_pages=[],
    )


def registry(address: str = ADDRESS, mark: str | None = "[집합건물]", **changes):
    """기준 등기부를 만든다. changes는 필드를 통째로 바꾼다."""
    source = f"{mark} {address}" if mark is not None else None
    fields = {
        "property_address": value(address, source=source),
        "road_address": value(ROAD),
        "owners": value(owners("김철수")),
        "gapgu_restrictions": value([]),
        "mortgages": value([]),
        "eulgu_restrictions": value([]),
        "issued_date": value(TODAY),
        "unreadable_pages": [],
    }
    return RegistryFields(**{**fields, **changes})


_DEFAULT = object()


def data(c=_DEFAULT, r=_DEFAULT, results: list[str] | None = None) -> AnalysisInput:
    """분석 입력을 만든다. 신원 비교는 첫 소유자와 비교한 것으로 둔다."""
    c = contract() if c is _DEFAULT else c
    r = registry() if r is _DEFAULT else r
    landlords = c.landlords if c else []
    first = (r.owners.value or [None])[0] if r else None
    matches = [
        IdentityMatch(
            party_id=party.party_id,
            landlord_name=party.name.value,
            owner_id=first.owner_id if first and result != "확인 불가" else None,
            owner_name=None,
            result=result,
            token=None,
        )
        for party, result in zip(landlords, results or ["일치"] * len(landlords))
    ]
    return AnalysisInput(
        contract=c,
        registry=r,
        identity_matches=matches,
        pending_fields=pending.compute(c, r),
        approved_terms=None,
        block_reason=None,
    )


def run(c=_DEFAULT, r=_DEFAULT, now: datetime = NOW, **kw) -> DocumentCheckResult:
    """입력을 만들어 대조한다."""
    return check_documents(data(c, r, **kw), now)


def of(result: DocumentCheckResult, rule_id: str) -> list[Signal]:
    """한 규칙의 Signal만 고른다."""
    return [s for s in result.signals if s.rule_id == rule_id]


def codes(result: DocumentCheckResult, rule_id: str) -> list[str]:
    """한 규칙의 reason_code를 순서대로 돌려준다."""
    return [s.reason_code for s in of(result, rule_id)]
