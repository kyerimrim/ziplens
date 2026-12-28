"""계약서 구조화. 라벨과 정규식으로만 추출하며 원문과 값은 남기지 않는다."""

import re
from bisect import bisect_right
from collections.abc import Callable
from datetime import date, datetime
from itertools import accumulate
from typing import Literal, NamedTuple

from backend.analysis.schemas import (
    ContractExtraction,
    ContractFields,
    ContractParty,
    Field,
    LandlordIdentifier,
    SpecialTerm,
)
from backend.document.masking import find_resident_numbers, mask_for_review
from backend.document.schemas import ExtractedDocument, MaskedDocument, PageText

# 글자 사이의 공백. 반복에는 상한을 둔다.
_GAP = r"[^\S\n]{0,10}"


def _spaced(word: str) -> str:
    """글자 사이의 공백을 무시하는 패턴을 만든다."""
    return _GAP.join(map(re.escape, word.replace(" ", "")))


_LABEL_WORDS = (
    "소재지",
    "토지",
    "건물",
    "임차할 부분",
    "임대할 부분",
    "보증금",
    "계약금",
    "중도금",
    "잔금",
    "차임",
    "월세",
    "관리비",
    "특약사항",
    "임대인",
    "임차인",
    "대리인",
    "성명",
    "주소",
    "주민등록번호",
    "전화",
    "계약일",
    "임대차기간",
    "존속기간",
)


def _label(*words: str) -> re.Pattern[str]:
    """줄 처음이나 구분 기호·넓은 공백 뒤에 있고 조사가 붙지 않은 라벨을 찾는다."""
    start = (
        r"(?:^[^\S\n]{0,20}(?:(?:[-•*]|\d{1,2}[.)]|[①-⑳])[^\S\n]{0,3})?"
        r"|(?<=[:：|\]·,\t/])[^\S\n]{0,10}|(?<=\s\s))"
    )
    body = "|".join(map(_spaced, words))
    # 라벨 바로 뒤의 괄호('차임(월세)')는 라벨의 일부로 본다.
    return re.compile(
        rf"{start}(?:{body})(?![가-힣])(?:[^\S\n]{{0,3}}\([^()\n]{{0,30}}\))?"
    )


_ANY_LABEL = _label(*_LABEL_WORDS)
_DEPOSIT = _label("보증금")
_RENT = _label("차임", "월세")
_ADDRESS = _label("소재지")
_LEASED_PART = _label("임차할 부분", "임대할 부분")
_CONTRACT_DATE = _label("계약일")
_UNIT = re.compile(r"(?<![A-Za-z\d])[A-Za-z]?\d{1,5}[^\S\n]{0,3}[동층호](?![가-힣])")

_DATE = (
    r"(?<!\d)\d{4}(?:\s{0,3}년\s{0,3}\d{1,2}\s{0,3}월\s{0,3}\d{1,2}\s{0,3}일"
    r"|\s{0,3}[.\-]\s{0,3}\d{1,2}\s{0,3}[.\-]\s{0,3}\d{1,2}(?!\d)\.?)"
)
_PERIODS = (
    re.compile(rf"({_DATE})\s{{0,10}}부터\s{{0,10}}({_DATE})\s{{0,10}}까지"),
    re.compile(
        rf"({_DATE})\s{{0,10}}까지[^\d\x00]{{0,80}}?인도일(?:로)?\s{{0,3}}부터"
        rf"\s{{0,10}}({_DATE})\s{{0,10}}까지"
    ),
)

_SPECIAL_TITLE = re.compile(rf"^[^가-힣\n]{{0,10}}{_spaced('특약사항')}(?![가-힣])")
_PROOF = re.compile(_spaced("계약을 증명하기 위하여"))
_SIGNATURE = re.compile(
    rf"^[^가-힣\n]{{0,10}}{_spaced('임대인')}"
    rf"{_GAP}(?:$|[:：\]]|{_spaced('성명')}|{_spaced('주소')}|{_spaced('주민')})"
)
_TERM_MARKER = re.compile(
    r"^[^\S\n]{0,20}(?:\d{1,2}\.(?!\d)|\d{1,2}\)|[①-⑳]|[-•](?!\d{3}))[^\S\n]{0,10}"
)
_NO_TERMS = re.compile(rf"(?:(?:{_spaced('해당')}){_GAP})?{_spaced('없음')}{_GAP}\.?")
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
_RESIDENT_MARK = "[주민등록번호]"
_MASKS = re.compile(r"\[(?:주민등록번호|생년월일|전화번호|이메일|계좌번호)\]")
_HEADER = re.compile(
    rf"{_spaced('임대인')}{_GAP}\(([^()\n]{{0,60}})\){_GAP}[과와]{_GAP}"
    rf"{_spaced('임차인')}{_GAP}\(([^()\n]{{0,60}})\)"
)
_AMOUNT_CHAR = r"[\d일이삼사오육칠팔구십백천만억조,]"
# 문자와 사이 공백이 겹치지 않아 반복해도 되돌아가지 않는다.
_AMOUNT = re.compile(
    rf"[₩￦]?[^\S\n]{{0,3}}{_AMOUNT_CHAR}(?:[ ]?{_AMOUNT_CHAR}){{0,30000}}+"
)
# 금액 칸을 비워 둔 인쇄 문구
_BLANK_AMOUNT = re.compile(r"(?:[₩￦금金()_\-.,:|]|\s)*(?:원|$)")
_VALUE_SEPARATOR = re.compile(r"[^\S\n]{0,10}[:：|]|[^\S\n]{2}")
_SENTENCE_END = re.compile(r"[다요.]$")
# 상한. 넘으면 값의 형식 오류로 본다.
_MAX_NAME = 20
_MAX_ADDRESS = 200
_MAX_AMOUNT = 10**12
_MAX_AMOUNT_CHARS = 30
_MAX_ERROR_SOURCE = 200
_HANGUL_DIGITS = {
    char: str(number) for number, char in enumerate("일이삼사오육칠팔구", 1)
}
_SMALL_UNITS = {"십": 10, "백": 100, "천": 1000}
_BIG_UNITS = {"만": 10**4, "억": 10**8, "조": 10**12}


# 별지 제목부터 문서 끝까지는 계약 내용이 아니다.
_APPENDIX = re.compile(
    rf"^[^\w\n]{{0,10}}별{_GAP}지{_GAP}"
    rf"(?:\d{{1,2}}{_GAP}\)(?![에의을를와과은는])|\d{{0,2}}[^\w\n]{{0,5}}$)"
)
_PREVIOUS = re.compile(
    rf"^[^가-힣\n]{{0,10}}{_spaced('갱신 전 임대차계약')}(?![과와의에을를은는])"
)
# 이전 계약 칸 안에 이어지는 줄
_PREVIOUS_ROW = re.compile(
    rf"^[^가-힣\d\n]{{0,10}}(?:\d{{4}}|(?:{_spaced('계약')}{_GAP})?{_spaced('기간')}"
    rf"|{_spaced('보증금')}|{_spaced('차임')}|{_spaced('월세')}|{_spaced('금액')})"
)
# 값이 아닌 인쇄된 안내 문구와 쪽번호
_NOISE = re.compile(
    rf"\({_GAP}{_spaced('도로명주소')}{_GAP}\)"
    rf"|\(?{_spaced('상세주소가 있는 경우')}[^()\n]{{0,30}}?{_spaced('기재')}{_GAP}\)?"
    rf"|{_spaced('서명 또는 날인')}(?:{_GAP}\(?인\)?(?![가-힣]))?"
    r"|^\s{0,10}-\s{0,3}\d{1,3}\s{0,3}/\s{0,3}\d{1,3}\s{0,3}-\s{0,10}$"
)
_VERTICAL_WORDS = ("임대인", "임차인", "대리인", "개업공인중개사")
_BROKER = re.compile(
    rf"{_spaced('개업공인중개사')}|{_spaced('사무소')}{_GAP}"
    rf"(?:{_spaced('소재지')}|{_spaced('명칭')})"
)


class _Line(NamedTuple):
    """마스킹한 한 줄과 그 줄이 있던 페이지 정보."""

    text: str
    page: int
    method: Literal["text", "ocr"]
    # 페이지 안에서 몇 번째 주민등록번호부터 이 줄에 있는지
    first_number: int
    # 앞에 있는 읽지 못한 페이지 수. 다르면 서로 잇지 않는다.
    block: int


class _Sections(NamedTuple):
    """계약서를 나눈 구역. 특약란 제목이 없으면 special은 None이다."""

    body: list[_Line]
    special: list[_Line] | None
    closing: list[_Line]
    signature: list[_Line]
    # 특약란 안이나 바로 뒤에 읽지 못한 페이지가 있는지
    cut: bool


class _Person:
    """서명란에서 모은 당사자 한 명."""

    def __init__(self, role: str) -> None:
        self.role = role
        self.labels: list[str] = []
        self.names: list[_Found] = []
        self.addresses: list[_Found] = []
        # 주민등록번호의 위치. (페이지, 페이지 안의 순서)
        self.numbers: list[tuple[int, int]] = []


class _Found(NamedTuple):
    """라벨에서 찾은 값 하나와 근거 줄."""

    value: object
    lines: tuple[_Line, ...]


def structure_contract(document: ExtractedDocument) -> ContractExtraction:
    """계약서 1건에서 계약 조건을 추출한다."""
    # 마스킹은 긴 글에서 느리므로 한 번만 한다.
    masked = mask_for_review(document)
    unreadable = [p.page_number for p in document.pages if not p.readable]
    sections = _split(_lines(document, masked), len(unreadable))
    # 특약에 적힌 금액과 날짜는 계약 조건이 아니다.
    lines = sections.body + sections.closing + sections.signature
    parties, identifiers = _parties(sections, document, masked)
    start_dates, end_dates = _periods(sections.body)
    start, end = _field(start_dates), _field(end_dates)
    if start.value and end.value and end.value <= start.value:
        start.confidence = end.confidence = "low"
    contract_dates = _labeled(lines, _CONTRACT_DATE, _dates)
    contract_dates += [
        _Found(value, (line,))
        for line in sections.closing
        for value in _dates(line.text)
    ]
    return ContractExtraction(
        fields=ContractFields(
            property_address=_without_masks(_field(_property_addresses(sections.body))),
            landlords=parties["landlord"],
            tenants=parties["tenant"],
            agents=parties["agent"],
            deposit=_field(_labeled(lines, _DEPOSIT, _amounts, _is_wrong_amount)),
            monthly_rent=_field(_labeled(lines, _RENT, _amounts, _is_wrong_amount)),
            start_date=start,
            end_date=end,
            contract_date=_field(contract_dates),
            special_terms=_special_terms(sections.special, sections.cut),
            unreadable_pages=unreadable,
        ),
        landlord_identifiers=identifiers,
    )


def _lines(document: ExtractedDocument, masked: MaskedDocument) -> list[_Line]:
    """먼저 마스킹한 문서를 줄 목록으로 바꾼다."""
    lines = []
    block = 0
    for page, masked_page in zip(document.pages, masked.pages, strict=True):
        if not page.readable:
            block += 1
            continue
        count = 0
        for raw in masked_page.text.splitlines():
            text = _NOISE.sub("", raw)
            if text.strip():
                lines.append(_Line(text, page.page_number, page.method, count, block))
            count += raw.count(_RESIDENT_MARK)
    lines = _join_vertical(lines)
    for index, line in enumerate(lines):
        if _APPENDIX.match(line.text):
            return lines[:index]
    return lines


def _join_vertical(lines: list[_Line]) -> list[_Line]:
    """한 글자씩 나뉜 세로 라벨을 한 줄로 합친다."""
    joined: list[_Line] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        for word in _VERTICAL_WORDS:
            chunk = lines[index : index + len(word)]
            if [part.text.strip() for part in chunk] == list(word):
                line = line._replace(text=word)
                index += len(word) - 1
                break
        joined.append(line)
        index += 1
    return joined


def _split(lines: list[_Line], total_blocks: int) -> _Sections:
    """본문, 특약란, 계약 증명 문구, 서명란으로 나눈다."""
    body: list[_Line] = []
    special: list[_Line] | None = None
    closing: list[_Line] = []
    signature: list[_Line] = []
    current = body
    title_block = 0
    last_block = None  # 특약란 다음 첫 줄의 block
    previous = broker = False
    for line in lines:
        if current is body and (title := _SPECIAL_TITLE.match(line.text)):
            current = special = []
            title_block = line.block
            # 제목과 같은 줄에 적은 내용도 특약이다.
            rest = line.text[title.end() :].lstrip(" \t]):：】")
            if rest:
                current.append(line._replace(text=rest))
            previous = False
            continue
        if current is not special:
            if _PREVIOUS.match(line.text):
                previous = True
                continue
            if previous and _PREVIOUS_ROW.match(line.text):
                continue
        previous = False
        # 서명란은 개업공인중개사 칸 앞에서 끝난다.
        broker = broker or (current is signature and bool(_BROKER.search(line.text)))
        if broker:
            continue
        if current is not signature and _SIGNATURE.match(line.text):
            current = signature
        elif current in (body, special) and _PROOF.search(line.text):
            current = closing
        if special is not None and current not in (body, special):
            last_block = line.block if last_block is None else last_block
        current.append(line)
    # 특약란 뒤에 줄이 없으면 문서 끝까지를 본다.
    end_block = total_blocks if last_block is None else last_block
    cut = special is not None and end_block != title_block
    return _Sections(body, special, closing, signature, cut)


def _special_terms(lines: list[_Line] | None, cut: bool) -> Field[list[SpecialTerm]]:
    """특약란을 번호나 기호에 따라 나눈다."""
    if lines is None:
        return Field()
    terms: list[list[str]] = []
    marked = False
    block = None
    for line in lines:
        marker = _TERM_MARKER.match(line.text)
        text = line.text[marker.end() if marker else 0 :].strip()
        if marker or not terms or line.block != block:
            terms.append([text])
        else:
            terms[-1].append(text)
        marked = marked or marker is not None
        block = line.block
    texts = [_join(list(filter(None, parts)), " ") for parts in terms]
    texts = [text for text in texts if text and not _NO_TERMS.fullmatch(text)]
    stated_none = any(_NO_TERMS.fullmatch(" ".join(parts)) for parts in terms)
    # 읽지 못한 페이지에 특약이 있을 수 있으면 '특약 없음'으로 보지 않는다.
    if cut and not texts and not stated_none:
        return Field()
    sure = (
        not cut
        and (marked or not texts)
        and all(line.method == "text" for line in lines)
    )
    return Field(
        value=[SpecialTerm(number=n, text=text) for n, text in enumerate(texts, 1)],
        source_text=_join([line.text.strip() for line in lines], "\n") or None,
        confidence="high" if sure else "low",
    )


def _parties(
    sections: _Sections, document: ExtractedDocument, masked: MaskedDocument
) -> tuple[dict[str, list[ContractParty]], list[LandlordIdentifier]]:
    """서명란의 당사자를 찾고 머리말의 이름과 대조한다."""
    # 빈 대리인 칸은 담지 않는다. 임대인·임차인은 번호만 있어도 남긴다.
    people = [
        p
        for p in _people(sections.signature)
        if p.names or p.addresses or (p.role != "agent" and p.numbers)
    ]
    header: dict[str, list[_Found]] = {"landlord": [], "tenant": []}
    for line in sections.body:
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


def _address(text: str) -> list[str | None]:
    """글이 있으면 주소로 쓰되 상한을 넘으면 형식 오류로 둔다."""
    text = text.strip(" \t|")
    if not text:
        return []
    return [text if len("".join(text.split())) <= _MAX_ADDRESS else None]


def _property_addresses(lines: list[_Line]) -> list[_Found]:
    """소재지에, 임차할 부분에만 있는 동·층·호를 붙인다."""
    parts = _labeled(lines, _LEASED_PART, lambda text: _UNIT.findall(text))
    found = []
    for address in _labeled(lines, _ADDRESS, _address):
        value = address.value
        if value is None:
            found.append(address)
            continue
        known = {"".join(unit.split()) for unit in _UNIT.findall(value)}
        added = [p for p in parts if "".join(p.value.split()) not in known]
        value = " ".join([value, *dict.fromkeys(p.value for p in added)])
        sources = [line for p in added for line in p.lines]
        found.append(_Found(value, tuple(dict.fromkeys([*address.lines, *sources]))))
    return found


def _periods(lines: list[_Line]) -> tuple[list[_Found], list[_Found]]:
    """'A부터 B까지' 형태의 기간에서 시작일과 종료일을 찾는다."""
    # \x00은 패턴의 공백에 맞지 않아 읽지 못한 페이지를 넘는 기간을 막는다.
    text = "\n".join(
        ("\x00" if n and line.block != lines[n - 1].block else "") + line.text
        for n, line in enumerate(lines)
    )
    # 줄마다의 시작 위치. 날짜가 있던 줄을 찾는 데 쓴다.
    starts = list(accumulate((len(t) + 1 for t in text.split("\n")), initial=0))
    found: tuple[list[_Found], list[_Found]] = ([], [])
    for pattern in _PERIODS:
        for match in pattern.finditer(text):
            for group, result in enumerate(found, 1):
                first = bisect_right(starts, match.start(group)) - 1
                last = bisect_right(starts, match.end(group) - 1) - 1
                value = _to_date(match.group(group))
                result.append(_Found(value, tuple(lines[first : last + 1])))
    return found


def _dates(text: str) -> list[date | None]:
    """글에서 날짜를 모두 찾는다. 없는 날짜는 None으로 둔다."""
    return [_to_date(match) for match in re.findall(_DATE, text)]


def _to_date(text: str) -> date | None:
    """날짜 표기를 date로 바꾼다."""
    try:
        return date(*map(int, re.findall(r"\d+", text)))
    except ValueError:
        return None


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


def _labeled[T](
    lines: list[_Line],
    label: re.Pattern[str],
    parse: Callable[[str], list[T | None]],
    is_wrong: Callable[[str, bool], bool] | None = None,
) -> list[_Found]:
    """라벨 뒤의 같은 줄, 없으면 다음 2줄에서 값을 찾는다.

    값을 하나도 찾지 못했을 때만 is_wrong에 맞는 글을 형식 오류로 돌려준다.
    """
    found = []
    wrong = []
    for index, line in enumerate(lines):
        for match in label.finditer(line.text):
            rest = line.text[match.end() :]
            separated = bool(_VALUE_SEPARATOR.match(rest))
            candidate = None
            blank = False
            for offset in range(3):
                if offset:
                    if not _follows(lines, index, offset):
                        break
                    rest = lines[index + offset].text
                next_label = _ANY_LABEL.search(rest)
                part = rest[: next_label.start()] if next_label else rest
                text = part.strip(" \t:：|")
                source = tuple(lines[index : index + offset + 1])
                if values := parse(text):
                    found += [_Found(value, source) for value in values]
                    candidate = None
                    break
                if is_wrong and text and candidate is None and not blank:
                    # 빈 칸이 인쇄돼 있으면 뒤의 글은 이 라벨의 값이 아니다.
                    blank = bool(_BLANK_AMOUNT.match(text))
                    if not blank and is_wrong(text, separated and not offset):
                        candidate = _Found(None, source)
                if next_label:
                    break
            if candidate:
                wrong.append(candidate)
    return found or wrong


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


def _amounts(text: str) -> list[int | None]:
    """글에서 금액을 모두 찾는다. 금액 모양이 아닌 숫자는 버린다."""
    if text.startswith("없음"):
        return [0]
    values = []
    for match in _AMOUNT.finditer(text):
        token = match.group().strip()
        # '매월 25일' 같은 숫자를 금액으로 보지 않는다.
        if not (
            token.startswith(("₩", "￦"))
            or text[match.end() :].lstrip().startswith("원")
            or "," in token.rstrip(",")
            or token.endswith(("만", "억"))
            or token == text
        ):
            continue
        number = token.lstrip("₩￦ ").replace(",", "").replace(" ", "")
        if len(number) > _MAX_AMOUNT_CHARS:
            values.append(None)
        elif number:
            value = _to_number(number)
            values.append(value if value < _MAX_AMOUNT else None)
    return values


def _is_wrong_amount(text: str, separated: bool) -> bool:
    """금액으로 바꾸지 못한 글이 조항 문장이 아니라 적어 넣은 값인지 본다."""
    if separated:
        return not _SENTENCE_END.search(text)
    words = text.removeprefix("금").split()
    return len(words) == 1 and not _SENTENCE_END.search(words[0])


def _to_number(text: str) -> int:
    """숫자와 한글 단위가 섞인 금액을 정수로 바꾼다."""
    total = section = 0
    digits = ""
    for char in text:
        if char in _SMALL_UNITS:
            section += int(digits or 1) * _SMALL_UNITS[char]
            digits = ""
        elif char in _BIG_UNITS:
            section += int(digits or 0)
            total += (section or 1) * _BIG_UNITS[char]
            section, digits = 0, ""
        else:
            digits += _HANGUL_DIGITS.get(char, char)
    return total + section + int(digits or 0)
