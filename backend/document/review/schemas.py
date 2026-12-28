"""검토·수정 요청과 응답 모델 (DOC-03 4장)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from backend.analysis.schemas import ContractFields, RegistryFields, SpecialTerm
from backend.document.schemas import MaskedDocument


class _Private(BaseModel):
    """검증 오류 메시지에 입력값을 넣지 않는 모델."""

    model_config = ConfigDict(hide_input_in_errors=True)


class DocumentResult[T](_Private):
    """문서 하나의 처리 결과."""

    status: Literal["success", "failed"]
    fields: T | None = None
    review_document: MaskedDocument | None = None
    error_code: str | None = None
    error_message: str | None = None


class IdentityMatch(_Private):
    """임대인 한 명의 신원 비교 결과. 번호는 담지 않는다."""

    party_id: str
    landlord_name: str | None
    owner_id: str | None
    owner_name: str | None
    result: Literal["일치", "불일치", "확인 불가"]
    token: str | None


class MaskingState(_Private):
    """서명한 마스킹 후보."""

    names: list[str]
    addresses: list[str]
    extraction_ids: list[str]
    overflow: bool
    removal_failed: bool
    token: str


class ExtractResponse(_Private):
    """/extract 응답."""

    contract: DocumentResult[ContractFields] | None
    registry: DocumentResult[RegistryFields] | None
    identity_matches: list[IdentityMatch]
    extraction_id: str
    masking_state: MaskingState


class PendingField(_Private):
    """점검을 보류할 항목."""

    path: str
    reason: Literal["missing", "unconfirmed", "unknown"]


class ExternalPreview(_Private):
    """외부로 보낼 특약 미리보기."""

    terms: list[SpecialTerm]
    token: str


class ExternalApproval(_Private):
    """사용자가 승인한 미리보기."""

    terms: list[SpecialTerm]
    token: str


class ReviewRequest(_Private):
    """/review 요청."""

    contract: ContractFields | None
    registry: RegistryFields | None
    identity_matches: list[IdentityMatch]
    contract_extraction_id: str | None
    registry_extraction_id: str | None
    masking_states: list[MaskingState]
    extra_phrases: list[str] = []


class AnalyzeRequest(ReviewRequest):
    """분석 요청. approval이 None이면 미승인이다."""

    approval: ExternalApproval | None = None


class ReviewResponse(_Private):
    """/review 응답. 모두 서버가 정리한 값이다."""

    contract: ContractFields | None
    registry: RegistryFields | None
    identity_matches: list[IdentityMatch]
    masking_state: MaskingState | None
    extra_phrases: list[str]
    excluded_phrase_count: int
    cleared_fields: list[str]
    pending_fields: list[PendingField]
    preview: ExternalPreview | None
    preview_error: str | None


class AnalysisInput(_Private):
    """분석에 쓰는 값. 서버 안에서만 쓴다."""

    contract: ContractFields | None
    registry: RegistryFields | None
    identity_matches: list[IdentityMatch]
    pending_fields: list[PendingField]
    approved_terms: list[SpecialTerm] | None
    block_reason: str | None
