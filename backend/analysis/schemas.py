from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic import Field as PydanticField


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
