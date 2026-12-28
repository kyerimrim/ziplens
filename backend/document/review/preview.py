"""외부 전송 미리보기와 승인 서명 (R11, R14)."""

from backend.analysis.schemas import ContractFields, RegistryFields, SpecialTerm
from backend.core.exceptions import MaskingFailedException
from backend.document.masking import mask_for_external
from backend.document.review import tokens
from backend.document.review.candidates import Candidates, current_values

SPLIT_ERROR = (
    "개인정보가 두 특약에 걸쳐 있어 외부 AI 점검을 할 수 없습니다. "
    "특약을 수정한 뒤 다시 시도해 주세요."
)


def build(
    contract: ContractFields | None,
    registry: RegistryFields | None,
    candidates: Candidates,
    extra_phrases: list[str],
) -> tuple[list[SpecialTerm] | None, str | None]:
    """특약 전체를 한 번에 마스킹한 뒤 원래 번호로 나눈다."""
    terms = (contract.special_terms.value or []) if contract else []
    if not terms:
        return None, None
    # 지금 값에 이름이나 주소가 없으면 예전 후보가 있어도 보내지 않는다.
    names, addresses = current_values(contract, registry)
    try:
        masked = mask_for_external(
            "\n".join(t.text for t in terms),
            candidates.names if names else [],
            candidates.addresses if addresses else [],
            extra_phrases,
        )
    except MaskingFailedException as error:
        return None, error.message
    lines = masked.split("\n")
    if len(lines) != len(terms):
        return None, SPLIT_ERROR
    return [
        SpecialTerm(number=t.number, text=line)
        for t, line in zip(terms, lines, strict=True)
    ], None


def _without_marks(value: object) -> object:
    """승인과 관계없는 확인 표시를 뺀다."""
    if isinstance(value, dict):
        return {k: _without_marks(v) for k, v in value.items() if k != "confirmed"}
    if isinstance(value, list):
        return [_without_marks(v) for v in value]
    return value


def _signed(
    contract: ContractFields | None,
    registry: RegistryFields | None,
    candidates: Candidates,
    extra_phrases: list[str],
    ids: tuple[str | None, str | None],
    terms: list[SpecialTerm],
) -> dict:
    return {
        "contract": _without_marks(contract.model_dump(mode="json"))
        if contract
        else None,
        "registry": _without_marks(registry.model_dump(mode="json"))
        if registry
        else None,
        "names": sorted(candidates.names),
        "addresses": sorted(candidates.addresses),
        "extra_phrases": extra_phrases,
        "extraction_ids": list(ids),
        "terms": [t.model_dump() for t in terms],
    }


def sign(*values: object) -> str:
    """미리보기에 서명한다. 인자는 _signed와 같다."""
    return tokens.sign("approval", _signed(*values), tokens.HOUR)


def verify(token: str, *values: object) -> bool:
    """승인 토큰이 지금 값과 같은지 확인한다."""
    return tokens.verify("approval", _signed(*values), token)
