"""추가 문구의 개인정보를 빼고, 특약에서 변형된 표기까지 가린다 (R24)."""

import itertools
import logging
import unicodedata

from backend.analysis.schemas import ContractFields, SpecialTerm
from backend.document.masking import find_review_pii

logger = logging.getLogger(__name__)

MAX_GAP = 3
# (치환 문구, 원문). 요청을 처리하는 동안만 가진다.
Removed = list[tuple[str, str]]


def split(phrases: list[str]) -> tuple[list[str], Removed]:
    """개인정보가 든 문구는 통째로 빼고, 그 개인정보를 돌려준다."""
    kept: list[str] = []
    removed: Removed = []
    for phrase in phrases:
        found = find_review_pii(phrase)
        removed += found
        if not found:
            kept.append(phrase)
    return kept, removed


def _compact(text: str) -> tuple[str, list[int]]:
    """글자와 숫자만 남기고 원래 위치를 기억한다. 전각과 대소문자는 통일한다."""
    chars, positions = [], []
    for position, char in enumerate(text):
        if not char.isalnum():
            continue
        plain = unicodedata.normalize("NFKC", char)
        chars.append((plain if len(plain) == 1 else char).lower()[0])
        positions.append(position)
    return "".join(chars), positions


def _in_longer_number(text: str, start: int, end: int) -> bool:
    """앞뒤가 숫자로, 또는 쉼표와 숫자로 이어지면 더 긴 번호의 일부다."""
    before, after = text[max(0, start - 2) : start], text[end : end + 2]
    if text[start].isdigit() and (
        before[-1:].isdigit() or (before[-1:] == "," and before[:-1].isdigit())
    ):
        return True
    return text[end - 1].isdigit() and (
        after[:1].isdigit() or (after[:1] == "," and after[1:].isdigit())
    )


def _find(text: str, removed: Removed) -> list[tuple[int, int, str]]:
    compact, positions = _compact(text)
    found = []
    for label, value in removed:
        needle = _compact(value)[0]
        index = compact.find(needle) if needle else -1
        while index >= 0:
            spots = positions[index : index + len(needle)]
            start, end = spots[0], spots[-1] + 1
            if all(
                b - a - 1 <= MAX_GAP for a, b in itertools.pairwise(spots)
            ) and not _in_longer_number(text, start, end):
                found.append((start, end, label))
            index = compact.find(needle, index + 1)
    return found


def _replace(texts: list[str], removed: Removed) -> list[str]:
    """글 사이에 걸친 것도 찾아, 글마다 겹친 부분을 치환 문구로 바꾼다."""
    spans = sorted(_find("\n".join(texts), removed))
    result, offset = [], 0
    for text in texts:
        parts, last = [], 0
        for start, end, label in spans:
            start = max(start - offset, last)
            end = min(end - offset, len(text))
            if start < end:
                parts += [text[last:start], f"[{label}]"]
                last = end
        result.append("".join(parts) + text[last:])
        offset += len(text) + 1
    return result


def remains(terms: list[SpecialTerm], removed: Removed) -> bool:
    """특약에 뺀 개인정보가 남았는지 확인한다."""
    return bool(_find("\n".join(t.text for t in terms), removed))


def remove(contract: ContractFields | None, removed: Removed) -> bool:
    """특약과 근거에서 가린다. 가리지 못했으면 True다."""
    if not (contract and removed):
        return False
    field = contract.special_terms
    terms = field.value or []
    try:
        texts = _replace([t.text for t in terms], removed)
        source = field.source_text
        source = _replace([source], removed)[0] if source else source
        for term, text in zip(terms, texts, strict=True):
            if term.text != text:
                term.text, field.confirmed = text, False
        field.source_text = source
        return remains(terms, removed)
    except Exception:  # noqa: BLE001
        # 예외 메시지에 문서 내용이 담길 수 있어 남기지 않는다.
        logger.error("특약의 개인정보를 가리지 못했습니다.")
        return True
