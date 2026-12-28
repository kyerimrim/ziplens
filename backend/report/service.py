"""분석 준비와 두 점검의 실행 (R1~R3). 결과를 보관하지 않는다."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from backend.analysis.check.checker import check_documents
from backend.analysis.terms.checker import check_terms
from backend.core.exceptions import AppException
from backend.document.review.schemas import AnalyzeRequest
from backend.document.review.service import prepare_analysis
from backend.report.schemas import AnalyzeResponse

logger = logging.getLogger(__name__)

FAILED = "분석하지 못했습니다. 잠시 후 다시 시도해 주세요."


def _run[T](name: str, check: Callable[[], T]) -> T | None:
    """예외 메시지에 입력값이 담길 수 있어 점검 이름과 종류만 남긴다."""
    try:
        return check()
    except Exception as error:  # noqa: BLE001
        logger.error("%s 실패: %s", name, type(error).__name__)
        return None


def analyze(request: AnalyzeRequest) -> AnalyzeResponse:
    """서버에서 다시 준비한 값으로 두 점검을 따로 실행한다."""
    try:
        data = prepare_analysis(request)
    except AppException:
        raise
    except Exception as error:  # noqa: BLE001
        logger.error("분석 준비 실패: %s", type(error).__name__)
        raise AppException(FAILED) from None
    documents = _run("문서 대조", lambda: check_documents(data, datetime.now(UTC)))
    signals = _run("특약 점검", lambda: check_terms(data).signals)
    if documents is None and signals is None:
        raise AppException(FAILED)
    return AnalyzeResponse(documents=documents, term_signals=signals)
