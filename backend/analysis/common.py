"""여러 모듈이 함께 쓰는 줄·값 타입과 Field 조립."""

import re
from datetime import datetime
from typing import Literal, NamedTuple

from backend.analysis.schemas import Field
from backend.document.masking import find_resident_numbers, mask_for_review
from backend.document.schemas import ExtractedDocument, MaskedDocument, PageText

# 글자 사이의 공백. 반복에는 상한을 둔다.
_GAP = r"[^\S\n]{0,10}"


def _spaced(word: str) -> str:
    """글자 사이의 공백을 무시하는 패턴을 만든다."""
    return _GAP.join(map(re.escape, word.replace(" ", "")))


_RESIDENT_MARK = "[주민등록번호]"


_MASKS = re.compile(r"\[(?:주민등록번호|생년월일|전화번호|이메일|계좌번호)\]")


_MAX_ADDRESS = 200


_MAX_ERROR_SOURCE = 200


class _Line(NamedTuple):
    """마스킹한 한 줄과 그 줄이 있던 페이지 정보."""

    text: str
    page: int
    method: Literal["text", "ocr"]
    # 페이지 안에서 몇 번째 주민등록번호부터 이 줄에 있는지
    first_number: int
    # 앞에 있는 읽지 못한 페이지 수. 다르면 서로 잇지 않는다.
    block: int


class _Found(NamedTuple):
    """라벨에서 찾은 값 하나와 근거 줄."""

    value: object
    lines: tuple[_Line, ...]


def _address(text: str) -> list[str | None]:
    """글이 있으면 주소로 쓰되 상한을 넘으면 형식 오류로 둔다."""
    text = text.strip(" \t|")
    if not text:
        return []
    return [text if len("".join(text.split())) <= _MAX_ADDRESS else None]


def _follows(lines: list[_Line], index: int, offset: int) -> bool:
    """index에서 offset만큼 뒤의 줄이 끊김 없이 이어지는지 확인한다."""
    end = index + offset
    return end < len(lines) and lines[end].block == lines[index].block


def _join(parts: list[str], separator: str) -> str:
    """여러 줄을 잇고, 줄이 나뉘어 놓친 개인정보가 있으면 가린다."""
    joined = separator.join(parts)
    if len(parts) < 2:
        return joined
    spaced = " ".join(parts)
    page = PageText(page_number=1, text=spaced, method="text", readable=True)
    masked = mask_for_review(ExtractedDocument(pages=[page])).pages[0].text
    return masked if masked != spaced else joined


def _without_masks(field: Field[str]) -> Field[str]:
    """이름과 주소의 값은 첫 치환 문구 앞까지만 쓴다."""
    if field.value:
        value = _MASKS.split(field.value)[0].strip(" ,(|")
        field.value = value or None
        if not value:
            field.confidence = "low"
    return field


def _field(found: list[_Found]) -> Field:
    """찾은 값들을 하나의 항목으로 만든다. 서로 다르면 충돌로 비운다."""
    if not found:
        return Field()
    sources = [_join([line.text.strip() for line in f.lines], "\n") for f in found]
    source = _join(list(dict.fromkeys(sources)), "\n")
    values = [f.value for f in found]
    if all(value is None for value in values):
        return Field(source_text=source[:_MAX_ERROR_SOURCE])
    if any(value != values[0] for value in values):
        return Field(source_text=source)
    is_text = all(line.method == "text" for f in found for line in f.lines)
    return Field(
        value=values[0], source_text=source, confidence="high" if is_text else "low"
    )


def _resident_numbers(
    document: ExtractedDocument, masked: MaskedDocument
) -> dict[tuple[int, int], str]:
    """원문의 번호를 (페이지, 순서)로 찾는다. 마스킹 결과와 개수가 다르면 뺀다."""
    numbers = {}
    for page, masked_page in zip(document.pages, masked.pages, strict=True):
        found = find_resident_numbers(page.text)
        # 확실하지 않은 번호를 다른 사람에게 붙이지 않는다.
        if len(found) == masked_page.text.count(_RESIDENT_MARK):
            for order, number in enumerate(found):
                numbers[page.page_number, order] = number
    return numbers


def _front(
    places: list[tuple[int, int]], numbers: dict[tuple[int, int], str]
) -> str | None:
    """앞 6자리를 돌려준다. 번호가 여러 가지거나 날짜가 아니면 None이다."""
    found = {re.sub(r"[^\d*]", "", numbers.get(key, "")) for key in places}
    if len(found) != 1:
        return None
    front = found.pop()[:6]
    try:
        datetime.strptime(front, "%y%m%d")
    except ValueError:
        return None
    return front
