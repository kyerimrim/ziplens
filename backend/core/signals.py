"""ANL-03과 ANL-04가 함께 쓰는 판정 결과 모델."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from backend.law.schemas import LawArticle


class _Private(BaseModel):
    """검증 오류 메시지에 입력값을 넣지 않는 모델."""

    model_config = ConfigDict(hide_input_in_errors=True)


class SignalStatus(StrEnum):
    """점검 결과의 상태."""

    CHECK = "확인 필요"
    NONE = "신호 없음"
    HOLD = "점검 보류"


class SignalEvidence(_Private):
    """판정에 쓴 값 하나."""

    path: str
    value: str | None
    source_text: str | None
    confirmed: bool


class Signal(_Private):
    """규칙 하나의 판정 결과."""

    signal_id: str
    rule_id: str
    status: SignalStatus
    reason_code: str
    reason: str
    evidence: list[SignalEvidence]
    articles: list[LawArticle] = Field(default_factory=list)
    explanation: str | None = None
