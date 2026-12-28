"""분석일, 문서 없음, 규칙 순서, 발급일 규칙 (R1, R3, R20, R21)."""

from datetime import date, datetime, timedelta, timezone

from backend.analysis.check.address_rule import check_address
from backend.analysis.check.common import evidence, signal
from backend.analysis.check.people import check_identity, check_owner
from backend.analysis.check.rights import RIGHT_RULES, check_rights
from backend.analysis.schemas import DocumentCheckResult, RegistryFields
from backend.core.signals import Signal
from backend.document.review.schemas import AnalysisInput

_KST = timezone(timedelta(hours=9))
_REISSUE = (
    "발급일이 최신이어도 현재 권리관계를 보장하지 않습니다. "
    "계약 체결 직전과 잔금 지급 직전에 등기부를 다시 열람하세요."
)


def check_documents(data: AnalysisInput, now: datetime) -> DocumentCheckResult:
    """확인한 계약서와 등기부의 값을 대조한다."""
    if now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    today = now.astimezone(_KST).date()
    contract, registry = data.contract, data.registry
    pending = {p.path: p.reason for p in data.pending_fields}
    signals: list[Signal] = []
    cancelled: list[str] = []

    missing = "contract" if contract is None else "registry"
    for rule_id in ("ADDRESS", "OWNER", "IDENTITY"):
        if contract is None or registry is None:
            signals.append(signal(rule_id, missing, "DOCUMENT_MISSING", []))
        elif rule_id == "ADDRESS":
            signals.append(check_address(contract, registry, pending))
        elif rule_id == "OWNER":
            signals += check_owner(contract, registry, pending)
        else:
            signals += check_identity(
                contract, registry, data.identity_matches, pending
            )

    if registry is None:
        signals += [
            signal(rule_id, "registry", "DOCUMENT_MISSING", [])
            for rule_id, _ in RIGHT_RULES
        ]
        signals.append(
            signal("ISSUED_DATE", "registry", "DOCUMENT_MISSING", [], _REISSUE)
        )
    else:
        right_signals, cancelled = check_rights(registry, pending)
        signals += right_signals
        signals.append(_issued(registry, today))

    field = registry.issued_date if registry else None
    issued = field.value if field else None
    valid = field and field.confirmed and issued and issued <= today
    return DocumentCheckResult(
        signals=signals,
        cancelled_rights=cancelled,
        analysis_date=today,
        issued_date=issued,
        elapsed_days=(today - issued).days if valid else None,
    )


def _issued(registry: RegistryFields, today: date) -> Signal:
    field = registry.issued_date
    path = "registry.issued_date"
    confirmed = field.value is not None and field.confirmed
    if field.value is None:
        code = "FIELD_MISSING"
    elif not field.confirmed:
        code = "FIELD_UNCONFIRMED"
    elif field.value == today:
        code = "REGISTRY_ISSUED_TODAY"
    else:
        code = "REGISTRY_OUTDATED" if field.value < today else "ISSUED_DATE_IN_FUTURE"
    items = [evidence(path, field, confirmed)]
    return signal("ISSUED_DATE", path, code, items, _REISSUE)
