from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic import Field as PydanticField

from backend.core.signals import Signal


class _Private(BaseModel):
    """검증 오류 메시지에 입력값을 넣지 않는 모델."""

    model_config = ConfigDict(hide_input_in_errors=True)


class Field[T](_Private):
    """추출한 항목 하나와 근거."""

    value: T | None = None
    source_text: str | None = None
    confidence: Literal["high", "low"] = "low"
    confirmed: bool = False


class ContractParty(_Private):
    """계약 당사자 한 명. party_id는 역할과 순서로 만든다."""

    party_id: str
    name: Field[str] = PydanticField(default_factory=Field[str])
    address: Field[str] = PydanticField(default_factory=Field[str])


class SpecialTerm(_Private):
    """특약 하나."""

    number: int = PydanticField(ge=1)
    text: str


class ContractFields(_Private):
    """화면으로 보낼 수 있는 계약서 구조화 결과."""

    property_address: Field[str]
    landlords: list[ContractParty]
    tenants: list[ContractParty]
    agents: list[ContractParty]
    deposit: Field[int]
    monthly_rent: Field[int]
    start_date: Field[date]
    end_date: Field[date]
    contract_date: Field[date]
    special_terms: Field[list[SpecialTerm]]
    unreadable_pages: list[int]


class LandlordIdentifier(_Private):
    """임대인 비교용 정보. 서버 안에서만 쓴다."""

    party_id: str
    resident_number_front: str | None = PydanticField(
        default=None, repr=False, exclude=True
    )


class ContractExtraction(_Private):
    """계약서 구조화 결과. API 응답에 쓰지 않는다."""

    fields: ContractFields
    landlord_identifiers: list[LandlordIdentifier]


class RightStatus(StrEnum):
    """권리의 상태. ACTIVE는 문서에 말소 기록이 없다는 뜻이다."""

    ACTIVE = "ACTIVE"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


class Owner(_Private):
    """현재 소유자 한 명."""

    owner_id: str
    name: Field[str] = PydanticField(default_factory=Field[str])
    address: Field[str] = PydanticField(default_factory=Field[str])


class _Right(_Private):
    """갑구·을구의 권리에 공통인 항목."""

    right_id: str
    rank_number: str
    status: Field[RightStatus]
    partially_cancelled: bool = False


class Restriction(_Right):
    """근저당권·저당권이 아닌 권리."""

    kind: Literal[
        "압류",
        "가압류",
        "가처분",
        "가등기",
        "경매개시결정",
        "신탁",
        "전세권",
        "임차권",
        "기타",
    ]


class Mortgage(_Right):
    """근저당권 또는 저당권. 채권최고액이 없는 저당권은 None이다."""

    kind: Literal["근저당권", "저당권"]
    max_claim_amount: Field[int] | None = None


class RegistryFields(_Private):
    """화면으로 보낼 수 있는 등기부 구조화 결과."""

    property_address: Field[str]
    road_address: Field[str]
    owners: Field[list[Owner]]
    gapgu_restrictions: Field[list[Restriction]]
    mortgages: Field[list[Mortgage]]
    eulgu_restrictions: Field[list[Restriction]]
    issued_date: Field[date]
    unreadable_pages: list[int]


class OwnerIdentifier(_Private):
    """소유자 비교용 정보. 서버 안에서만 쓴다."""

    owner_id: str
    resident_number_front: str | None = PydanticField(
        default=None, repr=False, exclude=True
    )


class RegistryExtraction(_Private):
    """등기부 구조화 결과. API 응답에 쓰지 않는다."""

    fields: RegistryFields
    owner_identifiers: list[OwnerIdentifier]


class DocumentCheckResult(_Private):
    """문서 대조 결과."""

    signals: list[Signal]
    cancelled_rights: list[str]
    analysis_date: date
    issued_date: date | None
    elapsed_days: int | None
