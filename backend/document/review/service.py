"""검토 처리 순서(R7)와 분석 준비(R25)."""

from typing import NamedTuple

from backend.document.review import (
    candidates,
    identity,
    pending,
    phrases,
    preview,
    validation,
)
from backend.document.review.sanitize import sanitize
from backend.document.review.schemas import (
    AnalysisInput,
    AnalyzeRequest,
    ExternalPreview,
    ReviewRequest,
    ReviewResponse,
)

NO_STATE = (
    "가릴 정보를 확인할 수 없어 외부 AI 점검을 할 수 없습니다. "
    "문서를 모두 다시 올려 주세요."
)
NOT_REMOVED = (
    "특약에 가리지 못한 개인정보가 있어 외부 AI 점검을 할 수 없습니다. "
    "문서를 모두 다시 올려 주세요."
)
TOO_MANY = (
    "가릴 이름이나 주소가 너무 많아 외부 AI 점검을 할 수 없습니다. "
    "문서를 모두 다시 올려 주세요."
)
NO_TERMS = "점검할 특약이 없습니다."
NOT_APPROVED = "외부 전송을 승인하지 않았습니다."
STALE = (
    "승인한 뒤 내용이 바뀌었거나 승인 시간이 지났습니다. 미리보기를 다시 확인해 주세요."
)


class _Processed(NamedTuple):
    response: ReviewResponse
    merged: candidates.Candidates | None


def _ids(request: ReviewRequest) -> tuple[str | None, str | None]:
    return request.contract_extraction_id, request.registry_extraction_id


def _process(request: ReviewRequest) -> _Processed:
    """R7의 1~9를 순서대로 실행한다."""
    validation.check_request(request)
    kept, removed = phrases.split(request.extra_phrases)
    contract, registry, cleared = sanitize(request.contract, request.registry)
    failed = phrases.remove(contract, removed)
    matches = identity.recheck(
        request.identity_matches, contract, registry, *_ids(request)
    )
    pending_fields = pending.compute(contract, registry)
    merged = candidates.merge(
        request.masking_states, contract, registry, *_ids(request), failed
    )

    terms = error = None
    has_terms = bool(contract and contract.special_terms.value)
    if merged and not (merged.removal_failed or merged.overflow):
        terms, error = preview.build(contract, registry, merged, kept)
        if terms and phrases.remains(terms, removed):
            merged = merged._replace(removal_failed=True)
            terms = None
    if has_terms:
        if merged is None:
            error = NO_STATE
        elif merged.removal_failed:
            error = NOT_REMOVED
        elif merged.overflow:
            error = TOO_MANY

    shown = None
    if terms:
        token = preview.sign(contract, registry, merged, kept, _ids(request), terms)
        shown = ExternalPreview(terms=terms, token=token)
    response = ReviewResponse(
        contract=contract,
        registry=registry,
        identity_matches=matches,
        masking_state=candidates.issue(merged) if merged else None,
        extra_phrases=kept,
        excluded_phrase_count=len(request.extra_phrases) - len(kept),
        cleared_fields=cleared,
        pending_fields=pending_fields,
        preview=shown,
        preview_error=error,
    )
    return _Processed(response, merged)


def review(request: ReviewRequest) -> ReviewResponse:
    """사용자가 고친 값을 정리해 돌려준다. 서버에는 남기지 않는다."""
    return _process(request).response


def prepare_analysis(request: AnalyzeRequest) -> AnalysisInput:
    """/review를 거쳤는지 믿지 않고 다시 처리한 뒤 승인을 검증한다."""
    response, merged = _process(request)
    terms = response.preview.terms if response.preview else None
    contract = response.contract
    approval = request.approval
    reason = None
    if not (contract and contract.special_terms.value):
        reason = NO_TERMS
    elif terms is None:
        reason = response.preview_error
    elif approval is None:
        reason = NOT_APPROVED
    elif not (
        approval.terms == terms
        and contract == request.contract
        and response.registry == request.registry
        and response.extra_phrases == request.extra_phrases
        and preview.verify(
            approval.token,
            contract,
            response.registry,
            merged,
            response.extra_phrases,
            _ids(request),
            approval.terms,
        )
    ):
        reason = STALE
    return AnalysisInput(
        contract=contract,
        registry=response.registry,
        identity_matches=response.identity_matches,
        pending_fields=response.pending_fields,
        approved_terms=None if reason else terms,
        block_reason=reason,
    )
