"""분석 결과 응답 모델 (RPT-01 4장)."""

from pydantic import BaseModel, ConfigDict

from backend.analysis.schemas import DocumentCheckResult
from backend.core.signals import Signal


class AnalyzeResponse(BaseModel):
    """None은 그 점검이 실패했다는 뜻이다."""

    model_config = ConfigDict(hide_input_in_errors=True)

    documents: DocumentCheckResult | None
    term_signals: list[Signal] | None
