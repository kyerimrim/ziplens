"""reason_code별 상태·문구와 Signal 만들기 (R4)."""

from backend.core.signals import Signal, SignalEvidence, SignalStatus
from backend.law.schemas import LawArticle

_CHECK, _NONE, _HOLD = SignalStatus.CHECK, SignalStatus.NONE, SignalStatus.HOLD

_RETRY = "잠시 뒤 다시 분석하세요."
_ORIGINAL = "계약서 원문을 직접 확인하세요."

_CODES = {
    "NO_TERMS": (_NONE, "확인한 특약이 없습니다."),
    "DOCUMENT_MISSING": (
        _HOLD,
        "계약서가 없어 특약을 점검할 수 없습니다. 계약서를 올리고 다시 분석하세요.",
    ),
    "FIELD_MISSING": (
        _HOLD,
        "특약을 읽지 못해 점검할 수 없습니다. 특약을 입력한 뒤 다시 분석하세요.",
    ),
    "LLM_RISK_FOUND": (
        _CHECK,
        "AI 점검에서 다시 확인할 내용을 찾았습니다. 설명과 조문을 확인하세요.",
    ),
    "LLM_NO_ISSUE": (_NONE, "AI 점검에서 확인할 내용을 찾지 못했습니다."),
    "EXTERNAL_BLOCKED": (
        _HOLD,
        "외부 AI 점검을 하지 않았습니다. 전송을 승인한 뒤 다시 분석하세요.",
    ),
    "TERM_LIMIT": (
        _HOLD,
        f"AI로 점검하는 특약 수를 넘어 점검하지 않았습니다. {_ORIGINAL}",
    ),
    "TERM_EMPTY": (
        _HOLD,
        (
            "특약의 내용이 비어 있습니다. "
            "원본을 보고 내용을 채우거나 특약을 지운 뒤 다시 분석하세요."
        ),
    ),
    "TERM_TOO_LONG": (
        _HOLD,
        f"특약이 너무 길어 AI로 점검하지 않았습니다. {_ORIGINAL}",
    ),
    "TIME_LIMIT": (_HOLD, f"제한 시간 안에 점검을 끝내지 못했습니다. {_RETRY}"),
    "LAW_UNAVAILABLE": (_HOLD, f"법령 자료를 이용할 수 없습니다. {_RETRY}"),
    "NO_RELATED_ARTICLE": (_HOLD, f"관련 조문을 찾지 못했습니다. {_ORIGINAL}"),
    "LLM_UNAVAILABLE": (_HOLD, f"AI 점검을 이용할 수 없습니다. {_RETRY}"),
    "LLM_INVALID_OUTPUT": (_HOLD, f"AI의 응답을 사용할 수 없습니다. {_ORIGINAL}"),
    "LLM_UNSURE": (_HOLD, f"AI가 판단하지 못했습니다. {_ORIGINAL}"),
    "CITATION_UNVERIFIED": (
        _HOLD,
        f"근거로 쓸 수 있는 검증된 인용이 없습니다. {_ORIGINAL}",
    ),
    "EXPLANATION_UNVERIFIED": (
        _HOLD,
        f"AI의 설명을 검증하지 못해 보여 주지 않습니다. {_ORIGINAL}",
    ),
    "JUDGEMENT_CONFLICT": (
        _HOLD,
        f"규칙 점검과 AI 점검의 판정이 다릅니다. {_ORIGINAL}",
    ),
    "FIELD_UNCONFIRMED": (
        _HOLD,
        (
            "특약을 확인하지 않았습니다. 빠지거나 잘못 읽은 특약이 있을 수 있으니 "
            "원본과 대조해 확인한 뒤 다시 분석하세요."
        ),
    ),
}

_RULE_REASONS = {
    "TERM_REGISTRATION": "전입신고나 확정일자를 막거나 미루는 표현이 있습니다.",
    "TERM_DEPOSIT_RETURN": "보증금 반환을 다른 조건 뒤로 미루는 표현이 있습니다.",
    "TERM_RENEWAL": "계약갱신요구권을 제한하는 표현이 있습니다.",
    "TERM_PERIOD": "2년의 임대차기간을 주장하지 못하게 하는 표현이 있습니다.",
    "TERM_RENT_INCREASE": "차임이나 보증금의 증액 범위를 넓히는 표현이 있습니다.",
    "TERM_TERMINATION": "적은 연체로도 계약을 끝내는 표현이 있습니다.",
    "TERM_REPAIR": (
        "원인이나 범위를 가리지 않고 수선을 임차인에게 맡기는 표현이 있습니다."
    ),
    "TERM_REIMBURSEMENT": ("비용 상환이나 부속물매수 청구를 포기하는 표현이 있습니다."),
}

ARTICLES_MISSING = "근거 조문의 일부 또는 전부를 불러오지 못했습니다."
MAY_NEED_CHECK = "검토가 필요한 내용이 있을 수 있으니 원문을 확인하세요."
UNCONFIRMED_NOTE = "아직 확인하지 않은 특약입니다. 계약서 원문과 같은지 확인하세요."


def signal(
    rule_id: str,
    target: str,
    code: str,
    evidence: list[SignalEvidence],
    *extra: str,
    articles: list[LawArticle] | None = None,
    explanation: str | None = None,
) -> Signal:
    """표의 상태와 문구로 Signal을 만든다. extra에는 정해진 문장만 넣는다."""
    if code == "TERM_RISK_FOUND":
        status, reason = _CHECK, f"{_RULE_REASONS[rule_id]} 계약 전에 확인하세요."
    else:
        status, reason = _CODES[code]
    return Signal(
        signal_id=f"{rule_id}:{target}",
        rule_id=rule_id,
        status=status,
        reason_code=code,
        reason=" ".join((reason, *extra)),
        evidence=evidence,
        articles=articles or [],
        explanation=explanation,
    )
