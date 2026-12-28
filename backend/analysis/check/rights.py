"""갑구 제한, 근저당권·저당권, 을구 권리 (R17~R19)."""

from backend.analysis.check.common import evidence, hold, signal, text
from backend.analysis.schemas import Mortgage, RegistryFields, RightStatus
from backend.core.signals import Signal, SignalEvidence

RIGHT_RULES = (
    ("GAPGU_RIGHT", "gapgu_restrictions"),
    ("MORTGAGE", "mortgages"),
    ("EULGU_RIGHT", "eulgu_restrictions"),
)


def check_rights(
    registry: RegistryFields, pending: dict[str, str]
) -> tuple[list[Signal], list[str]]:
    """목록의 Signal, 권리마다의 Signal, 말소로 확인된 권리의 경로를 만든다."""
    signals, cancelled = [], []
    for rule_id, name in RIGHT_RULES:
        field = getattr(registry, name)
        path = f"registry.{name}"
        listed = path not in pending
        items = []
        for right in field.value or []:
            target = f"{path}[{right.right_id}]"
            code = hold(pending, f"{target}.status")
            if not code and right.status.value == RightStatus.CANCELLED:
                cancelled.append(target)
                continue
            facts = _facts(right, target, listed, pending)
            extra = []
            if not code:
                code = "RIGHT_ACTIVE"
                if listed and right.partially_cancelled:
                    extra.append("일부 말소된 기록이 있습니다.")
                if not all(fact.confirmed for fact in facts):
                    extra.append("권리의 일부 정보가 아직 확인되지 않았습니다.")
            items.append(signal(rule_id, target, code, facts, *extra))

        code = hold(pending, path)
        extra = ["빠진 권리가 있을 수 있습니다."] if code else []
        if code or not items:
            code = code or "NO_ACTIVE_RIGHT"
            summary = [evidence(path, field, listed)]
            signals.append(signal(rule_id, path, code, summary, *extra))
        signals += items
    return signals, cancelled


def _facts(
    right, target: str, listed: bool, pending: dict[str, str]
) -> list[SignalEvidence]:
    """상태, 종류, 순위번호, 일부 말소, 채권최고액의 순서로 담는다."""
    status = f"{target}.status"
    facts = [evidence(status, right.status, status not in pending)]
    facts += [
        SignalEvidence(
            path=f"{target}.{name}",
            value=text(getattr(right, name)),
            source_text=None,
            confirmed=listed,
        )
        for name in ("kind", "rank_number", "partially_cancelled")
    ]
    if isinstance(right, Mortgage):
        amount = right.max_claim_amount
        if right.kind == "근저당권" or (amount and amount.value is not None):
            path = f"{target}.max_claim_amount"
            facts.append(evidence(path, amount, path not in pending))
    return facts
