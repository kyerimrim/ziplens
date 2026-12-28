"""서명란의 당사자를 찾고 주민등록번호 앞 6자리를 연결한다."""

import re
from collections.abc import Callable
from datetime import datetime

from backend.analysis.contract.common import (
    _GAP,
    _RESIDENT_MARK,
    _address,
    _field,
    _follows,
    _Found,
    _join,
    _Line,
    _spaced,
    _without_masks,
)
from backend.analysis.schemas import ContractParty, Field, LandlordIdentifier
from backend.document.masking import find_resident_numbers
from backend.document.schemas import ExtractedDocument, MaskedDocument

# 서명란의 라벨. 한 칸만 띄고 이어 적으므로 앞에 한글이 없는지만 본다.
_SIGNATURE_LABEL = re.compile(
    r"(?<![가-힣\[])(?:"
    + "|".join(
        f"(?P<{key}>{_spaced(word)})"
        for key, word in (
            ("landlord", "임대인"),
            ("tenant", "임차인"),
            ("agent", "대리인"),
            ("name", "성명"),
            ("address", "주소"),
            ("number", "주민등록번호"),
            ("phone", "전화번호"),
            ("phone_", "전화"),
            ("sign", "서명"),
        )
    )
    + r")(?![가-힣])"
)


_PARTY_LABELS = ("name", "address", "number")


_HEADER = re.compile(
    rf"{_spaced('임대인')}{_GAP}\(([^()\n]{{0,60}})\){_GAP}[과와]{_GAP}"
    rf"{_spaced('임차인')}{_GAP}\(([^()\n]{{0,60}})\)"
)


# 상한. 넘으면 값의 형식 오류로 본다.
_MAX_NAME = 20


class _Person:
    """서명란에서 모은 당사자 한 명."""

    def __init__(self, role: str) -> None:
        self.role = role
        self.labels: list[str] = []
        self.names: list[_Found] = []
        self.addresses: list[_Found] = []
        # 주민등록번호의 위치. (페이지, 페이지 안의 순서)
        self.numbers: list[tuple[int, int]] = []


def _parties(
    body: list[_Line],
    signature: list[_Line],
    document: ExtractedDocument,
    masked: MaskedDocument,
) -> tuple[dict[str, list[ContractParty]], list[LandlordIdentifier]]:
    """서명란의 당사자를 찾고 머리말의 이름과 대조한다."""
    # 빈 대리인 칸은 담지 않는다. 임대인·임차인은 번호만 있어도 남긴다.
    people = [
        p
        for p in _people(signature)
        if p.names or p.addresses or (p.role != "agent" and p.numbers)
    ]
    header: dict[str, list[_Found]] = {"landlord": [], "tenant": []}
    for line in body:
        for match in _HEADER.finditer(line.text):
            for role, text in zip(header, match.groups(), strict=True):
                header[role] += [_Found(name, (line,)) for name in _name(text)]
    parties = {}
    identifiers = []
    numbers = _resident_numbers(document, masked)
    for role in ("landlord", "tenant", "agent"):
        members = _merge_same([p for p in people if p.role == role], numbers)
        # 사람마다 라벨 구성이 다르면 주소와 번호의 주인을 확정할 수 없다.
        uneven = len({tuple(p.labels) for p in members}) > 1
        if not members and role != "agent":
            members = [_Person(role)]
        names = [_field(p.names) for p in members]
        _apply_header(names, header.get(role, []))
        values = [name.value for name in names]
        for name in names:
            if name.value and values.count(name.value) > 1:
                name.confidence = "low"
        addresses = [_field(person.addresses) for person in members]
        if uneven:
            for address in addresses:
                address.confidence = "low"
        parties[role] = [
            ContractParty(
                party_id=f"{role}-{number}",
                name=name,
                address=_without_masks(address),
            )
            for number, (name, address) in enumerate(
                zip(names, addresses, strict=True), 1
            )
        ]
        if role == "landlord":
            identifiers = [
                LandlordIdentifier(
                    party_id=party.party_id,
                    resident_number_front=None if uneven else _front(person, numbers),
                )
                for party, person in zip(parties[role], members, strict=True)
            ]
    return parties, identifiers


def _merge_same(
    people: list[_Person], numbers: dict[tuple[int, int], str]
) -> list[_Person]:
    """이름과 주민등록번호 13자리가 모두 같은 사람만 하나로 합친다."""
    merged: list[_Person] = []
    seen: dict[tuple[str, str], _Person] = {}
    for person in people:
        name = _field(person.names).value
        found = {re.sub(r"[^\d*]", "", numbers.get(k, "")) for k in person.numbers}
        full = found.pop() if len(found) == 1 else ""
        # 번호가 없거나 가려졌으면 같은 사람인지 알 수 없다.
        key = (name, full) if name and full.isdigit() else None
        if key in seen:
            first = seen[key]
            first.names += person.names
            first.addresses += person.addresses
            first.numbers += person.numbers
        else:
            merged.append(person)
            if key:
                seen[key] = person
    return merged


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


def _front(person: _Person, numbers: dict[tuple[int, int], str]) -> str | None:
    """앞 6자리를 돌려준다. 번호가 여러 가지거나 날짜가 아니면 None이다."""
    found = {re.sub(r"[^\d*]", "", numbers.get(key, "")) for key in person.numbers}
    if len(found) != 1:
        return None
    front = found.pop()[:6]
    try:
        datetime.strptime(front, "%y%m%d")
    except ValueError:
        return None
    return front


def _apply_header(names: list[Field[str]], header: list[_Found]) -> None:
    """서명란에 이름이 없으면 머리말을 쓰고, 다르면 모두 충돌로 둔다."""
    if not header:
        return
    stated = _field(header)
    signed = [name for name in names if name.value]
    if not signed:
        names[0] = stated
    elif stated.value not in [name.value for name in signed]:
        for index, name in enumerate(names):
            sources = [stated.source_text, name.source_text]
            source = _join(list(filter(None, sources)), "\n")
            names[index] = Field(source_text=source)


def _people(lines: list[_Line]) -> list[_Person]:
    """서명란을 역할 구역과 당사자로 나눈다."""
    people: list[_Person] = []
    person = None
    for index, line in enumerate(lines):
        for match in _SIGNATURE_LABEL.finditer(line.text):
            key = match.lastgroup
            if key in ("landlord", "tenant", "agent"):
                person = _Person(key)
                people.append(person)
                continue
            if person is None or key not in _PARTY_LABELS:
                continue
            # 같은 라벨이 다시 나오면 다음 사람이다.
            if key in person.labels:
                person = _Person(person.role)
                people.append(person)
            person.labels.append(key)
            if key == "name":
                person.names += _signed(lines, index, match.end(), _name)
            elif key == "address":
                person.addresses += _signed(lines, index, match.end(), _address)
            else:
                person.numbers += _number_places(lines, index, match.end())
    return people


def _signed(
    lines: list[_Line],
    index: int,
    start: int,
    parse: Callable[[str], list[str | None]],
) -> list[_Found]:
    """서명란 라벨 뒤의 같은 줄, 없으면 다음 2줄에서 값 하나를 찾는다."""
    for offset in range(3):
        if not _follows(lines, index, offset):
            break
        rest = lines[index + offset].text[0 if offset else start :]
        next_label = _SIGNATURE_LABEL.search(rest)
        part = rest[: next_label.start()] if next_label else rest
        if values := parse(part.strip(" \t:：|")):
            source = tuple(lines[index : index + offset + 1])
            return [_Found(values[0], source)]
        if next_label:
            break
    return []


def _number_places(lines: list[_Line], index: int, start: int) -> list[tuple[int, int]]:
    """'주민등록번호' 라벨 뒤에 있는 번호의 위치를 찾는다."""
    for offset in range(3):
        if not _follows(lines, index, offset):
            break
        line = lines[index + offset]
        begin = 0 if offset else start
        next_label = _SIGNATURE_LABEL.search(line.text, begin)
        end = next_label.start() if next_label else len(line.text)
        if count := line.text.count(_RESIDENT_MARK, begin, end):
            first = line.first_number + line.text.count(_RESIDENT_MARK, 0, begin)
            return [(line.page, first + n) for n in range(count)]
        if next_label:
            break
    return []


def _name(text: str) -> list[str | None]:
    """이름을 뽑아 공백을 없앤다. 이름 모양이 아니면 버린다."""
    text = re.split(r"[(\[|㊞]", text)[0].strip()
    # '홍길동 인'의 도장 표시는 뺀다.
    text = re.sub(r"(?<=[가-힣]{2})[^\S\n]{1,10}인$", "", text)
    name = "".join(text.split())
    valid = len(name) > 1 and re.fullmatch(r"[가-힣A-Za-z·.]+", name)
    if not valid or name.startswith("이하"):
        return []
    return [name if len(name) <= _MAX_NAME else None]
