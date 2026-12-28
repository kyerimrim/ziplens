"""부동산 주소, 도로명주소, 열람·발급일을 추출한다."""

import re

from backend.analysis.common import (
    _address,
    _field,
    _follows,
    _Found,
    _join,
    _Line,
    _spaced,
    _without_masks,
)
from backend.analysis.registry.sections import _DATE_LABEL, _DISPLAY, _Document
from backend.analysis.schemas import Field
from backend.analysis.values import _dates

_ROAD_LABEL = re.compile(rf"\[\s{{0,3}}{_spaced('도로명주소')}\s{{0,3}}\]")
_ROAD_END = re.compile(r"(?:로|길)\s{0,3}\d")
# '…동 12-3'으로 끝나는 지번 주소와 뒤의 건물명칭
_LOT = re.compile(
    r"(?<![가-힣])([가-힣]{2,10}(?:특별시|광역시|특별자치시|특별자치도|도|시|군|구)\s"
    r"[^\[\]|\n]{0,60}?(?:동|리|가)\s{1,3}(?:산\s{0,3})?\d{1,5}(?:-\d{1,5})?)"
    r"(?![\d\-로길])([^\[|\n]{0,60})"
)
_UNIT = re.compile(r"제?\s{0,3}[A-Za-z]?\d{1,3}층\s{0,3}제?\s{0,3}[A-Za-z]?\d{1,5}호")


def _spacing(text: str) -> str:
    return " ".join(text.split())


def _property_address(document: _Document) -> Field[str]:
    """부동산 표시를 쓰고, 없으면 표제부의 지번·건물명칭·건물번호를 잇는다."""
    found = [
        _Found(value and _spacing(value), (line,))
        for line in document.displays
        for value in _address(_DISPLAY.sub("", line.text))
    ]
    return _without_masks(_field(found or _from_title(document)))


def _from_title(document: _Document) -> list[_Found]:
    lines = document.title.lines if document.title else []
    lot = name = unit = None
    exclusive = False
    for index, line in enumerate(lines):
        exclusive = exclusive or "전유부분" in line.text.replace(" ", "")
        if exclusive:
            if match := _UNIT.search(line.text):
                unit = (match.group(), line)
        elif match := _LOT.search(line.text):
            lot = (match.group(1), line)
            name = None
            after = match.group(2).strip()
            if not after and _follows(lines, index, 1):
                after = lines[index + 1].text.strip()
                line = lines[index + 1]
            if re.fullmatch(r"[가-힣A-Za-z][가-힣A-Za-z\d ]{0,30}", after):
                name = (after, line)
    if not lot:
        return []
    parts = [part for part in (lot, name, unit) if part]
    value = _spacing(_join([text for text, _ in parts], " "))
    return [_Found(v, tuple(line for _, line in parts)) for v in _address(value)]


def _road_address(document: _Document) -> Field[str]:
    """'[도로명주소]' 뒤의 마지막 주소."""
    lines = document.title.lines if document.title else []
    last = []
    for index, line in enumerate(lines):
        if not (match := _ROAD_LABEL.search(line.text)):
            continue
        parts: list[tuple[str, _Line]] = []
        for offset in range(4):
            if not _follows(lines, index, offset):
                break
            text = lines[index + offset].text[0 if offset else match.end() :]
            text = text.split("|")[0].strip()
            if offset and text.startswith(("[", "【")):
                break
            if text:
                parts.append((text, lines[index + offset]))
                if _ROAD_END.search(text):
                    break
        value = _spacing(_join([text for text, _ in parts], " "))
        source = tuple(line for _, line in parts)
        last = [_Found(v, source) for v in _address(value)]
    return _without_masks(_field(last))


def _issued_date(document: _Document) -> Field:
    """'열람일시'·'발급일'·'발행일' 뒤의 날짜."""
    found = []
    for line in document.dates:
        label = _DATE_LABEL.search(line.text)
        found += [_Found(v, (line,)) for v in _dates(line.text[label.end() :])[:1]]
    return _field(found)
