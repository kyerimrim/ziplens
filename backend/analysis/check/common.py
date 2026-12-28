"""reason_code별 상태·문구, 보류 조회, 근거와 Signal 만들기 (R2, R4)."""

from datetime import date

from backend.analysis.schemas import Field
from backend.core.signals import Signal, SignalEvidence, SignalStatus

_CHECK, _NONE, _HOLD = SignalStatus.CHECK, SignalStatus.NONE, SignalStatus.HOLD

_CODES = {
    "ADDRESS_MISMATCH": (_CHECK, "두 문서의 주소가 다릅니다."),
    "UNIT_MISMATCH": (_CHECK, "두 문서의 동·층·호가 다릅니다."),
    "ADDRESS_MATCH": (_NONE, "두 문서의 주소가 같습니다."),
    "ADDRESS_MATCH_NO_UNIT": (
        _NONE,
        "주소는 같지만 한 문서에만 적힌 건물 안의 위치는 비교하지 못했습니다.",
    ),
    "ADDRESS_INCOMPLETE": (
        _HOLD,
        "주소의 일부가 빠져 있어 같은 곳인지 비교할 수 없습니다.",
    ),
    "UNIT_MISSING": (
        _HOLD,
        "동·호가 빠졌거나 건물 종류를 확인할 수 없어 정확한 위치를 비교할 수 없습니다.",
    ),
    "ROAD_ADDRESS_UNAVAILABLE": (
        _HOLD,
        "확인된 등기부의 도로명주소가 없어 비교할 수 없습니다.",
    ),
    "ADDRESS_TYPE_MISMATCH": (
        _HOLD,
        "지번주소와 도로명주소가 섞여 있어 비교할 수 없습니다.",
    ),
    "ADDRESS_UNPARSABLE": (_HOLD, "주소 형식을 알 수 없어 비교할 수 없습니다."),
    "LANDLORD_NOT_OWNER": (_CHECK, "임대인과 이름이 같은 소유자가 없습니다."),
    "OWNER_NOT_IN_CONTRACT": (
        _CHECK,
        (
            "계약서의 임대인에 없는 소유자가 있습니다. "
            "공동 소유자의 동의나 위임을 확인하세요."
        ),
    ),
    "OWNER_MATCH": (
        _NONE,
        (
            "임대인과 이름이 같은 소유자가 있습니다. "
            "이름이 같다는 것이 동일인이라는 뜻은 아닙니다."
        ),
    ),
    "NAME_AMBIGUOUS": (
        _HOLD,
        "같은 이름이 여러 명이어서 누가 누구인지 정할 수 없습니다.",
    ),
    "NAME_UNCONFIRMED": (
        _HOLD,
        "상대 문서에 확인되지 않은 이름이 있어 비교할 수 없습니다.",
    ),
    "IDENTITY_MISMATCH": (_CHECK, "임대인과 소유자의 신원 비교 결과가 다릅니다."),
    "IDENTITY_MATCH": (
        _NONE,
        "신원 비교 결과가 일치합니다. 참고 신호이며 본인 확인이 아닙니다.",
    ),
    "IDENTITY_UNAVAILABLE": (_HOLD, "신원을 비교할 수 없었습니다."),
    "RIGHT_ACTIVE": (_CHECK, "말소 기록이 없는 권리가 있습니다."),
    "NO_ACTIVE_RIGHT": (_NONE, "말소되지 않은 권리를 찾지 못했습니다."),
    "REGISTRY_OUTDATED": (
        _CHECK,
        (
            "등기부 발급일이 분석일보다 이전입니다. "
            "당일 기준은 법으로 정한 기준이 아니라 이 서비스의 보수적인 점검 기준입니다."
        ),
    ),
    "REGISTRY_ISSUED_TODAY": (_NONE, "등기부 발급일이 분석일과 같습니다."),
    "ISSUED_DATE_IN_FUTURE": (_HOLD, "등기부 발급일이 분석일보다 뒤입니다."),
    "DOCUMENT_MISSING": (_HOLD, "필요한 문서가 없어 점검할 수 없습니다."),
    "FIELD_MISSING": (_HOLD, "필요한 값이 없어 점검할 수 없습니다."),
    "FIELD_UNKNOWN": (_HOLD, "상태를 알 수 없어 점검할 수 없습니다."),
    "FIELD_UNCONFIRMED": (_HOLD, "확인하지 않은 값이 있어 점검할 수 없습니다."),
}


def hold(pending: dict[str, str], *paths: str) -> str | None:
    """보류된 경로가 있으면 값 없음, 상태 불명, 미확인 순서의 코드를 돌려준다."""
    reasons = {pending.get(path) for path in paths}
    for reason in ("missing", "unknown", "unconfirmed"):
        if reason in reasons:
            return f"FIELD_{reason.upper()}"
    return None


def evidence(path: str, field: Field | None, confirmed: bool) -> SignalEvidence:
    """필드의 현재 값과 원문을 담는다. 목록은 값을 담지 않는다."""
    value = field.value if field else None
    return SignalEvidence(
        path=path,
        value=text(value),
        source_text=field.source_text if field else None,
        confirmed=confirmed,
    )


def text(value: object) -> str | None:
    if value is None or isinstance(value, list):
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return value.isoformat() if isinstance(value, date) else str(value)


def signal(
    rule_id: str,
    target: str,
    code: str,
    items: list[SignalEvidence],
    *extra: str,
) -> Signal:
    """표의 상태와 문구로 Signal을 만든다. extra에는 정해진 문장만 넣는다."""
    status, reason = _CODES[code]
    return Signal(
        signal_id=f"{rule_id}:{target}",
        rule_id=rule_id,
        status=status,
        reason_code=code,
        reason=" ".join((reason, *extra)),
        evidence=items,
    )
