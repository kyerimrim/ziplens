"""두 문서를 추출해 응답을 만든다. 주민등록번호는 여기서 끝난다 (R1, R4)."""

import logging
import secrets
from collections.abc import Callable
from typing import NamedTuple

from backend.analysis.contract import structure_contract
from backend.analysis.registry import structure_registry
from backend.core.exceptions import (
    AppException,
    BadRequestException,
    UnreadableDocumentException,
)
from backend.document.masking import mask_for_review
from backend.document.review import candidates, identity, validation
from backend.document.review.schemas import (
    DocumentResult,
    ExtractResponse,
    IdentityMatch,
)
from backend.document.service import extract_document

logger = logging.getLogger(__name__)

NO_FILES = "계약서나 등기부를 1개 이상 올려 주세요."
FAILED = "문서를 처리하지 못했습니다. 다시 시도해 주세요."
TOO_MANY_ITEMS = "문서의 항목이 너무 많아 처리할 수 없습니다."


class _Processed(NamedTuple):
    extraction: object
    result: DocumentResult
    # 예외 객체는 추적 정보에 식별 번호를 붙들고 있어 종류만 남긴다.
    error: type[AppException] | None


def _failed(error: type[AppException], message: str) -> _Processed:
    result = DocumentResult(
        status="failed", error_code=error.code, error_message=message
    )
    return _Processed(None, result, error)


def _process(label: str, files: list[bytes], structure: Callable) -> _Processed:
    try:
        document = extract_document(files)
        # 마스킹한 문서를 넘기면 같은 사람인지 판단할 수 없어 원문을 넘긴다.
        extraction = structure(document)
        try:
            validation.check_counts(extraction.fields)
        except BadRequestException:
            return _failed(UnreadableDocumentException, TOO_MANY_ITEMS)
        result = DocumentResult(
            status="success",
            fields=extraction.fields,
            review_document=mask_for_review(document),
        )
        return _Processed(extraction, result, None)
    except AppException as error:
        return _failed(type(error), error.message)
    except Exception:  # noqa: BLE001
        logger.error("문서 처리에 실패했습니다. document=%s", label)
        return _failed(AppException, FAILED)


def _compare(
    contract: object, registry: object, extraction_id: str
) -> list[IdentityMatch]:
    try:
        return identity.compare(contract, registry, extraction_id)
    except Exception:  # noqa: BLE001
        logger.error("신원 비교에 실패했습니다.")
        landlords = contract.fields.landlords if contract else []
        return [identity.unknown(p.party_id, p.name.value) for p in landlords]


def extract(
    contract_files: list[bytes], registry_files: list[bytes]
) -> ExtractResponse:
    """올린 문서를 각각 처리한다. 모두 실패하면 요청이 실패한다."""
    if not (contract_files or registry_files):
        raise BadRequestException(NO_FILES)
    extraction_id = secrets.token_hex(16)
    documents = {
        label: _process(label, files, structure)
        for label, files, structure in (
            ("계약서", contract_files, structure_contract),
            ("등기부", registry_files, structure_registry),
        )
        if files
    }
    if all(d.error for d in documents.values()):
        message = " ".join(
            f"{label}: {d.result.error_message}" for label, d in documents.items()
        )
        raise next(iter(documents.values())).error(message)

    contract, registry = documents.get("계약서"), documents.get("등기부")
    matches = _compare(
        contract.extraction if contract else None,
        registry.extraction if registry else None,
        extraction_id,
    )
    fields = [d.result.fields if d else None for d in (contract, registry)]
    return ExtractResponse(
        contract=contract.result if contract else None,
        registry=registry.result if registry else None,
        identity_matches=matches,
        extraction_id=extraction_id,
        masking_state=candidates.first(*fields, extraction_id),
    )
