"""소유권 등기를 순서대로 적용해 현재 소유자를 구하고 앞 6자리를 연결한다."""

import re

from backend.analysis.common import (
    _RESIDENT_MARK,
    _address,
    _field,
    _follows,
    _Found,
    _front,
    _join,
    _Line,
    _resident_numbers,
    _spaced,
    _without_masks,
)
from backend.analysis.registry.cancellation import _State
from backend.analysis.registry.entries import _Entry
from backend.analysis.registry.sections import _Section
from backend.analysis.schemas import Field, Owner, OwnerIdentifier
from backend.document.schemas import ExtractedDocument, MaskedDocument

_LABELS = "|".join(map(_spaced, ("소유자", "공유자", "합유자", "수탁자")))
_LABEL = re.compile(rf"(?<![가-힣])(?:{_LABELS})(?![가-힣])")
_SHARE = re.compile(r"지분\s{0,3}\d{1,9}\s{0,3}분의\s{0,3}\d{1,9}")
_AREA_END = re.compile(
    "|".join(map(_spaced, ("거래가액", "매매목록", "신탁원부", "공동담보", "처분제한")))
)
_ADDRESS_START = re.compile(
    r"(?:(?:서울|부산|대구|인천|광주|대전|울산|세종|제주)(?:특별시|광역시|특별자치시|특별자치도)?"
    r"|[가-힣]{1,5}(?:특별자치도|도)|[가-힣]{1,5}[시군구])(?=\s)"
)
_NAME = re.compile(r"[가-힣A-Za-z·.()\s]{2,200}")
_COMPANY = ("주식회사", "(주)", "유한회사", "법인", "조합", "은행", "공사")
_MAX_NAME = 50


class _Person:
    """소유권 등기에서 읽은 소유자 한 명."""

    def __init__(self, name: str, line: _Line, entry: _Entry) -> None:
        self.name = "".join(name.split())
        self.name_lines = (line,)
        self.parts: list[str] = []
        self.address_lines: tuple[_Line, ...] = ()
        self.numbers: list[tuple[int, int]] = []
        self.entry = entry
        self.sources = [entry]

    @property
    def address(self) -> str:
        return _join(self.parts, " ")

    def add_address(self, text: str, line: _Line) -> None:
        # 상한(200자)을 넘긴 뒤에는 더 모으지 않는다.
        if len("".join(self.parts)) <= 400:
            self.parts.append(text.strip())
        self.address_lines = tuple(dict.fromkeys([*self.address_lines, line]))


def _people(entry: _Entry) -> list[_Person]:
    """소유자 라벨 뒤에서 이름, 번호, 주소를 읽는다."""
    people: list[_Person] = []
    started = expecting = False
    for line in entry.lines:
        text = line.text
        if started and (end := _AREA_END.search(text)):
            text = text[: end.start()]
        number = line.first_number
        position = 0
        # 라벨과 지분 표시가 있는 곳에서 나눈다.
        marks = [(m.start(), m.end(), True) for m in _LABEL.finditer(text)]
        marks += [(m.start(), m.end(), False) for m in _SHARE.finditer(text)]
        for start, stop, is_label in [*sorted(marks), (len(text), len(text), False)]:
            segment = text[position:start].strip(" \t|:：,")
            position = stop
            if started and segment:
                count = segment.count(_RESIDENT_MARK)
                address = _ADDRESS_START.search(segment)
                if count:
                    name, _, rest = segment.partition(_RESIDENT_MARK)
                    if _NAME.fullmatch(name.strip()):
                        people.append(_Person(name, line, entry))
                        people[-1].numbers = [(line.page, number)]
                    elif not name.strip() and people:
                        people[-1].numbers.append((line.page, number))
                    number += count
                    expecting = False
                    if rest.strip(" ,|") and people:
                        people[-1].add_address(rest.strip(" ,|"), line)
                elif expecting and (not address or address.start()):
                    name = segment[: address.start()] if address else segment
                    if _NAME.fullmatch(name.strip()):
                        people.append(_Person(name, line, entry))
                        expecting = False
                        if address:
                            people[-1].add_address(segment[address.start() :], line)
                elif people and (address or people[-1].address):
                    people[-1].add_address(segment, line)
            if stop > start:
                started = started or is_label
                expecting = started
        if started and _AREA_END.search(line.text):
            break
    return people


def _renamed(entry: _Entry, owners: list[_Person]) -> None:
    """표시변경·경정 등기의 이름과 주소를 해당 소유자에게 반영한다."""
    pattern = re.compile(
        r"([가-힣A-Za-z]{2,50})의\s{1,3}(주소|성명(?:\(명칭\))?|명칭)\s{1,3}(.{2,300})"
    )
    for index, line in enumerate(entry.lines):
        for name, what, value in pattern.findall(line.text):
            if what == "주소" and _follows(list(entry.lines), index, 1):
                value = f"{value} {entry.lines[index + 1].text.strip()}"
            for person in owners:
                if person.name != name:
                    continue
                if what == "주소":
                    person.parts, person.address_lines = [], ()
                    person.add_address(value.strip(" |"), line)
                else:
                    person.name = "".join(value.split())
                    person.name_lines = (line,)
                person.sources.append(entry)
    # '소유자 …'로 다시 적은 경정
    targets = [p for p in owners if p.entry.rank in entry.targets]
    fixed = _people(entry)
    if fixed and len(fixed) == len(targets):
        for old, new in zip(targets, fixed, strict=True):
            owners[owners.index(old)] = new
            new.sources = [*old.sources, entry]


def _apply(states: list[_State]) -> tuple[list[_Person], bool]:
    """현재 소유자와, 빠질 사람을 찾지 못했는지를 돌려준다."""
    owners: list[_Person] = []
    unclear = False
    for state in states:
        entry = state.entry
        if state.gu != "gapgu" or state.cancelled:
            continue
        if entry.action == "rename":
            _renamed(entry, owners)
        if entry.action != "own":
            continue
        new = _people(entry)
        purpose = entry.purpose
        if not new:
            unclear = True
        elif "공유자전원" in purpose:
            owners = new
        elif "지분" in purpose and "일부" not in purpose:
            for name in re.findall(r"번([가-힣A-Za-z]{2,50}?)지분", purpose) or [""]:
                matched = [p for p in owners if p.name == name]
                if len(matched) != 1:
                    unclear = True
                    continue
                owners.remove(matched[0])
                for person in new:
                    person.sources.append(entry)
            owners += new
        elif "일부" in purpose:
            owners += new
        else:
            owners = new
    return owners, unclear


def _number(person: _Person, numbers: dict[tuple[int, int], str]) -> str | None:
    if any(word in person.name for word in _COMPANY):
        return None
    return _front(person.numbers, numbers)


def _merge(people: list[_Person], numbers: dict[tuple[int, int], str]) -> list[_Person]:
    """이름, 앞 6자리, 주소가 모두 있고 같은 사람만 하나로 합친다."""
    merged: list[_Person] = []
    seen: dict[tuple[str, str, str], _Person] = {}
    for person in people:
        front = _number(person, numbers)
        address = "".join(person.address.split())
        key = (person.name, front, address) if front and address else None
        if key in seen:
            seen[key].numbers += person.numbers
            seen[key].sources += person.sources
        else:
            merged.append(person)
            if key:
                seen[key] = person
    return merged


def _owners(
    states: list[_State],
    section: _Section | None,
    document: ExtractedDocument,
    masked: MaskedDocument,
    unclear: bool,
    summary_names: list[tuple[str, _Line]],
) -> tuple[Field, list[OwnerIdentifier]]:
    """현재 소유자 목록을 만든다. 확정할 수 없으면 후보 원문만 남긴다."""
    people, absent = _apply(states)
    names = {person.name for person in people}
    stated = {name for name, _ in summary_names}
    if unclear or absent or (names and stated and names != stated):
        texts = [s.entry.text for s in states if s.entry.action in ("own", "rename")]
        texts += [line.text.strip() for _, line in summary_names]
        source = _join(list(dict.fromkeys(texts)), "\n") or None
        return Field(source_text=source), []
    if not people:
        return Field(), []
    numbers = _resident_numbers(document, masked)
    people = _merge(people, numbers)
    last = max(person.entry.lines[0].block for person in people)
    cut = section is not None and last < section.end_block
    owners, identifiers = [], []
    for order, person in enumerate(people, 1):
        owner_id = f"owner-{order}"
        value = person.name if len(person.name) <= _MAX_NAME else None
        name = _field([_Found(value, person.name_lines)])
        address = _without_masks(
            _field([_Found(v, person.address_lines) for v in _address(person.address)])
        )
        if sum(p.name == person.name for p in people) > 1:
            name.confidence = "low"
        if cut:
            name.confidence = address.confidence = "low"
        owners.append(
            Owner(owner_id=owner_id, name=_without_masks(name), address=address)
        )
        identifiers.append(
            OwnerIdentifier(
                owner_id=owner_id, resident_number_front=_number(person, numbers)
            )
        )
    sources = dict.fromkeys(e.text for p in people for e in p.sources)
    is_text = all(
        x.method == "text" for p in people for e in p.sources for x in e.lines
    )
    field = Field[list[Owner]](
        value=owners,
        source_text=_join(list(sources), "\n"),
        confidence="high" if is_text and not cut else "low",
    )
    return field, identifiers
